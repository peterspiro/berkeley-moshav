#!/usr/bin/env python3
"""
Compares the community's four whole-community email lists, its contact
list spreadsheet, and the Gather directory, and prints everyone who isn't
in all of them. Read-only: changes nothing.

The sources:

    all.members@           (berkeleymoshav.org)
    members-and-explorers@ (berkeleymoshav.org)
    berkeley.moshav@       (urbanmoshav.org)
    berkeley.llc@          (urbanmoshav.org)
    the contact list       (a CSV or TSV file downloaded from the sheet, -c)
    the Gather directory   (adults who haven't left)

members-and-explorers@ is made of all.members@ and explorers@, so it isn't
read itself: its members are taken to be everyone in either of those two.
explorers@ gets a column of its own in the report, but isn't one of the
sources compared.

The email lists are read as a member of them (a personal Google account),
not as admin@, which can't see the urbanmoshav.org groups, through the
Cloud Identity Groups API, which shows a non-admin the members of a group
whose "Who can view members" setting includes them. A list's member that is
itself a group is replaced by that group's members, where they can be read.

The contact list's addresses are in every column whose heading contains
"email" or "e-mail" (a cell may hold several); its names, if any, in a "Name" column or
"First Name" and "Last Name" columns. The Gather directory is read with the
Gather login in ~/.gather, like the other scripts; a member there may have
two addresses (Email and Google Email).

People are compared, not addresses: the addresses in one row of the contact
list, or of one Gather member, are taken to be one person's, who is in a
source if any of them is. Gmail's ignored dots and "+suffix" count as the
same address. A source that can't be read is reported and left out.

The Google sign-in is saved to ~/.google_member_token.json, apart from
admin@'s; delete it to sign in as someone else.

Usage:
    python compare_member_lists.py -c contacts.csv
    python compare_member_lists.py --no-gather
"""

import argparse
import contextlib
import csv
import io
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from util.gather_utils import GatherUser
from util.google_group_utils import (
    DEFAULT_CLIENT_SECRETS_PATH,
    DOMAIN,
    _AuthUrlFormatter,
    normalize_email,
)
from util.super_admins import _has_left
from util.zoom_utils import URBAN_MOSHAV_DOMAIN

TOKEN_PATH = Path.home() / ".google_member_token.json"

# Read-only: see the groups the account can see, and their members.
SCOPES = ["https://www.googleapis.com/auth/cloud-identity.groups.readonly"]

ALL_MEMBERS = f"all.members@{DOMAIN}"
EXPLORERS = f"explorers@{DOMAIN}"
MEMBERS_AND_EXPLORERS = f"members-and-explorers@{DOMAIN}"
BERKELEY_MOSHAV = f"berkeley.moshav@{URBAN_MOSHAV_DOMAIN}"
BERKELEY_LLC = f"berkeley.llc@{URBAN_MOSHAV_DOMAIN}"
CONTACTS = "contact list"
GATHER = "Gather directory"

# The groups read; the sources compared (members-and-explorers@ is the
# union of all.members@ and explorers@, not read); and the report's columns.
READ_GROUPS = [ALL_MEMBERS, EXPLORERS, BERKELEY_MOSHAV, BERKELEY_LLC]
COMPARED = [ALL_MEMBERS, MEMBERS_AND_EXPLORERS, BERKELEY_MOSHAV, BERKELEY_LLC,
            CONTACTS, GATHER]
COLUMNS = [ALL_MEMBERS, EXPLORERS, MEMBERS_AND_EXPLORERS, BERKELEY_MOSHAV, BERKELEY_LLC,
           CONTACTS, GATHER]
HEADERS = {CONTACTS: "contacts", GATHER: "gather"}

CHECK, CROSS, NA = "✓", "✗", "–"


@dataclass
class Source:
    """A source's addresses, keyed by normalize_email, each with the
    spelling first seen. `people` holds the addresses (keys) known to be one
    person's, and `names` a name for an address, where the source gives
    them. `error` says why it couldn't be read (and the rest is then empty);
    `notes` are worth reporting alongside its size."""
    label: str
    members: dict[str, str] = field(default_factory=dict)
    people: list[set[str]] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)
    error: str | None = None
    notes: list[str] = field(default_factory=list)

    def add_person(self, addresses: list[str], name: str = "") -> None:
        keys = set()
        for a in addresses:
            key = normalize_email(a)
            self.members.setdefault(key, a)
            if name:
                self.names.setdefault(key, name)
            keys.add(key)
        if len(keys) > 1:
            self.people.append(keys)


# ── Google sign-in ────────────────────────────────────────────────────────────

def get_member_credentials(client_secrets_file: str) -> Credentials:
    """The member's saved sign-in, refreshed, or a new one."""
    creds = None
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
        if set(SCOPES) - set(creds.scopes or []):
            creds = None
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    else:
        print("Sign in to Google as a member of the lists (not admin@).")
        flow = InstalledAppFlow.from_client_secrets_file(client_secrets_file, SCOPES)
        with contextlib.redirect_stdout(_AuthUrlFormatter(sys.stdout)):
            creds = flow.run_local_server(port=0, open_browser=False)
    TOKEN_PATH.write_text(creds.to_json())
    TOKEN_PATH.chmod(0o600)
    return creds


# ── Email lists ───────────────────────────────────────────────────────────────

def _http_error_text(e: HttpError) -> str:
    reason = getattr(e, "reason", "") or ""
    return f"HTTP {e.resp.status}{': ' + reason if reason else ''}"


def list_memberships(service, email: str) -> list[dict]:
    """The group's memberships, as the Cloud Identity API gives them.
    Raises HttpError if the group can't be found or its members seen."""
    name = service.groups().lookup(groupKey_id=email).execute()["name"]
    out, page_token = [], None
    while True:
        resp = service.groups().memberships().list(
            parent=name, pageSize=1000, pageToken=page_token).execute()
        out.extend(resp.get("memberships", []))
        page_token = resp.get("nextPageToken")
        if not page_token:
            return out


def read_group(service, email: str, _seen: frozenset = frozenset()) -> Source:
    """The group's members, with any member that's a group replaced by its
    own members (read the same way) where they can be read."""
    result = Source(email)
    try:
        memberships = list_memberships(service, email)
    except HttpError as e:
        result.error = _http_error_text(e)
        return result
    seen = _seen | {email.lower()}
    for m in memberships:
        address = m.get("preferredMemberKey", {}).get("id", "")
        if not address:
            continue
        if m.get("type") == "GROUP":
            if address.lower() in seen:
                result.notes.append(f"{address} (a group) contains this group; skipped")
                continue
            nested = read_group(service, address, seen)
            if nested.error:
                result.notes.append(f"{address} is a group whose members can't be read "
                                    f"({nested.error}); counted as one address")
                result.members.setdefault(normalize_email(address), address)
                continue
            result.notes.append(f"{address} is a group; its {len(nested.members)} "
                                f"members are counted instead")
            result.notes.extend(nested.notes)
            for key, spelling in nested.members.items():
                result.members.setdefault(key, spelling)
        else:
            result.members.setdefault(normalize_email(address), address)
    return result


def union(*sources: Source, label: str) -> Source:
    """A list made of the given lists: unreadable if any of them is."""
    result = Source(label)
    errors = [f"{s.label}: {s.error}" for s in sources if s.error]
    if errors:
        result.error = "made of a list that can't be read (" + "; ".join(errors) + ")"
        return result
    for s in sources:
        for key, spelling in s.members.items():
            result.members.setdefault(key, spelling)
    return result


# ── Contact list and Gather directory ─────────────────────────────────────────

_ADDRESS = re.compile(r"[^\s,;<>()\"']+@[^\s,;<>()\"']+\.[^\s,;<>()\"']+")


def read_contacts(text: str) -> Source:
    """The contact list, from its CSV or TSV text: each row one person, with
    the addresses in every column whose heading contains "email" or
    "e-mail"."""
    result = Source(CONTACTS)
    first_line = text.split("\n", 1)[0]
    reader = csv.DictReader(io.StringIO(text), delimiter="\t" if "\t" in first_line else ",")
    headings = reader.fieldnames or []
    email_columns = [h for h in headings if "email" in re.sub(r"[\s_-]", "", (h or "").lower())]
    if not email_columns:
        result.error = "no column with \"email\" in its heading (" + ", ".join(headings) + ")"
        return result
    lowered = {(h or "").strip().lower(): h for h in headings}
    result.notes.append("addresses from: " + ", ".join(email_columns))
    without = 0
    for row in reader:
        addresses = [a for h in email_columns for a in _ADDRESS.findall(row.get(h) or "")]
        if "name" in lowered:
            name = (row.get(lowered["name"]) or "").strip()
        else:
            name = " ".join((row.get(lowered[h]) or "").strip()
                            for h in ("first name", "last name") if h in lowered).strip()
        if addresses:
            result.add_person(addresses, name)
        elif name:
            without += 1
    if without:
        result.notes.append(f"{without} rows with a name but no address (left out)")
    return result


def gather_source(users: list[GatherUser], today: date) -> Source:
    """The adults in the Gather directory who haven't left."""
    result = Source(GATHER)
    without = 0
    for u in users:
        if u.child or _has_left(u.departure_date, today):
            continue
        addresses = [a for a in (u.email, u.google_email) if a]
        if addresses:
            result.add_person(addresses, u.full_name)
        else:
            without += 1
    if without:
        result.notes.append(f"{without} adults without an address (left out)")
    return result


def read_gather(today: date) -> Source:
    """The Gather directory, signed in with ~/.gather's login."""
    from playwright.sync_api import sync_playwright

    from util.credentials import load_credentials
    from util.gather_utils import (
        GATHER_BASE_URL,
        fetch_all_gather_users,
        launch_browser,
        login,
    )

    try:
        email, password = load_credentials()
        with sync_playwright() as pw:
            browser = launch_browser(pw)
            try:
                page = browser.new_page()
                login(page, GATHER_BASE_URL, email, password)
                users = fetch_all_gather_users(page, GATHER_BASE_URL)
            finally:
                browser.close()
    except Exception as e:
        return Source(GATHER, error=str(e) or type(e).__name__)
    return gather_source(users, today)


# ── Comparison ────────────────────────────────────────────────────────────────

def people(sources: dict[str, Source]) -> list[set[str]]:
    """Every address in the sources, grouped into people: addresses that a
    contact list row or a Gather member gives together are one person's."""
    parent: dict[str, str] = {}

    def find(a: str) -> str:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for s in sources.values():
        for key in s.members:
            parent.setdefault(key, key)
    for s in sources.values():
        for group in s.people:
            first, *rest = sorted(group)
            for key in rest:
                parent[find(key)] = find(first)
    grouped: dict[str, set[str]] = {}
    for key in parent:
        grouped.setdefault(find(key), set()).add(key)
    return list(grouped.values())


def comparison_rows(sources: dict[str, Source]) -> list[tuple[str, str, list[str]]]:
    """(name, addresses, a mark per COLUMNS) for everyone missing from at
    least one readable source in COMPARED, sorted by which sources they're
    in, then name and address. A source that couldn't be read is marked NA,
    and one not given is left out of `sources`, and marked NA too."""
    present = {label: s for label, s in sources.items() if not s.error}
    readable = [label for label in COMPARED if label in present]
    rows = []
    for person in people(present):
        if all(any(k in present[label].members for k in person) for label in readable):
            continue
        spelling, name = {}, ""
        for label in COLUMNS:
            s = present.get(label)
            if not s:
                continue
            for k in sorted(person):
                if k in s.members:
                    spelling.setdefault(k, s.members[k])
                    name = name or s.names.get(k, "")
        marks = [NA if label not in present
                 else CHECK if any(k in present[label].members for k in person) else CROSS
                 for label in COLUMNS]
        addresses = ", ".join(spelling[k] for k in sorted(person, key=lambda k: spelling[k].lower()))
        rows.append((name, addresses, marks))
    rows.sort(key=lambda r: ([m != CHECK for m in r[2]], r[0].lower(), r[1].lower()))
    return rows


def format_report(sources: dict[str, Source]) -> str:
    lines = []
    for label in COLUMNS:
        s = sources.get(label)
        if s is None:
            lines.append(f"{label}: not read")
            continue
        if s.error:
            lines.append(f"{label}: can't be read ({s.error})")
        else:
            lines.append(f"{label}: {len(s.members)} addresses")
        lines.extend(f"    {note}" for note in s.notes)
    lines.append("")
    readable = [label for label in COMPARED if label in sources and not sources[label].error]
    if len(readable) < 2:
        lines.append("Fewer than two of the compared sources could be read; nothing to compare.")
        return "\n".join(lines)
    rows = comparison_rows(sources)
    if not rows:
        lines.append("Everyone is in all of: " + ", ".join(readable) + ".")
        return "\n".join(lines)
    lines.append(f"{len(rows)} people aren't in all of: {', '.join(readable)}.")
    lines.append("")
    headers = [HEADERS.get(label, label.split("@")[0]) for label in COLUMNS]
    name_width = max(len("Name"), *(len(n) for n, _, _ in rows))
    lines.append("  ".join(["Name".ljust(name_width)] + headers + ["Addresses"]))
    for name, addresses, marks in rows:
        cells = [m.center(len(h)) for m, h in zip(marks, headers)]
        lines.append("  ".join([name.ljust(name_width)] + cells + [addresses]))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Show who isn't on all four whole-community email lists, the contact "
                    "list, and the Gather directory. Read-only.")
    parser.add_argument("-c", "--contacts", metavar="FILE",
                        help="the contact list, downloaded from its sheet as CSV or TSV "
                             "(left out if not given)")
    parser.add_argument("--no-gather", action="store_true",
                        help="leave out the Gather directory")
    parser.add_argument("--client-secrets", default=str(DEFAULT_CLIENT_SECRETS_PATH),
                        help="Google OAuth client file (default: client_secret.json)")
    args = parser.parse_args()

    sources: dict[str, Source] = {}
    if args.contacts:
        sources[CONTACTS] = read_contacts(Path(args.contacts).read_text(encoding="utf-8-sig"))
    if not args.no_gather:
        sources[GATHER] = read_gather(date.today())

    creds = get_member_credentials(args.client_secrets)
    service = build("cloudidentity", "v1", credentials=creds, cache_discovery=False)
    for email in READ_GROUPS:
        sources[email] = read_group(service, email)
    sources[MEMBERS_AND_EXPLORERS] = union(sources[ALL_MEMBERS], sources[EXPLORERS],
                                           label=MEMBERS_AND_EXPLORERS)
    print(format_report(sources))


if __name__ == "__main__":
    main()
