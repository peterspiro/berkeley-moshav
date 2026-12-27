#!/usr/bin/env python3
"""
Compares the community's four whole-community email lists, its contact
list spreadsheet, and the Gather directory, and prints every address
that isn't in all of them. Read-only: changes nothing.

The sources:

    all.members@           (berkeleymoshav.org)
    members-and-explorers@ (berkeleymoshav.org)
    berkeley.moshav@       (urbanmoshav.org)
    berkeley.llc@          (urbanmoshav.org)
    the contact list       (the sheet, by its link in sheet_urls, or -c)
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

The contact list is read by its link, named contact_list in the repo's
git-ignored sheet_urls file (see README.md), since the sheet is shared as
"anyone with the link can view" and the repo is public; -c gives another
link or a downloaded CSV or TSV file instead. Its addresses are in every
column whose heading contains "email" or "e-mail" (a cell may hold
several); its names, if any, in a "Name" column or "First Name" and "Last
Name" columns; and each address's Status (Member, Explorer, ...), if it has
a "Status" column, is shown in the report. The Gather directory is read with the
Gather login in ~/.gather, like the other scripts; a member there may have
two addresses (Email and Google Email).

Addresses are compared, each shown with its name from the Gather directory
or else the contact list, so that one person's addresses are easy to spot.
Gmail's ignored dots and "+suffix" count as the same address. A source that
can't be read is reported and left out.

The Google sign-in is saved to ~/.google_member_token.json, apart from
admin@'s; delete it to sign in as someone else.

Usage:
    python compare_member_lists.py
    python compare_member_lists.py -c contacts.csv --no-gather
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

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from util.credentials import load_sheet_url
from util.gather_utils import GatherUser, fetch_sheet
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
    spelling first seen, and a name and a status (the contact list's
    Status) for an address where the source gives them. `error` says why it couldn't be read (and the rest is then empty);
    `notes` are worth reporting alongside its size."""
    label: str
    members: dict[str, str] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    statuses: dict[str, str] = field(default_factory=dict)
    # Each status, in the order it first appears in the source.
    status_order: list[str] = field(default_factory=list)
    error: str | None = None
    notes: list[str] = field(default_factory=list)

    def add(self, addresses: list[str], name: str = "", status: str = "") -> None:
        """Adds one person's addresses, with their name and status if known."""
        for a in addresses:
            key = normalize_email(a)
            self.members.setdefault(key, a)
            if name:
                self.names.setdefault(key, name)
            if status:
                self.statuses.setdefault(key, status)
        if status and status not in self.status_order:
            self.status_order.append(status)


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
    if creds and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            creds = None  # Expired or revoked: sign in again.
    if not creds or not creds.valid:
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


def _is_email_heading(heading: str) -> bool:
    return "email" in re.sub(r"[\s_-]", "", heading.lower())


def read_contacts(text: str) -> Source:
    """The contact list, from its CSV or TSV text: each row one person, with
    the addresses in every column whose heading contains "email" or
    "e-mail". The headings are the first row with such a heading, so rows
    above it (a title, say) are skipped."""
    result = Source(CONTACTS)
    rows = list(csv.reader(io.StringIO(text), delimiter="\t" if "\t" in text else ","))
    header_index = next((i for i, row in enumerate(rows)
                         if any(_is_email_heading(c) for c in row)), None)
    if header_index is None:
        result.error = "no column with \"email\" in its heading"
        return result
    headings = [c.strip() for c in rows[header_index]]
    email_columns = [h for h in headings if _is_email_heading(h)]
    lowered = {h.lower(): h for h in headings if h}
    result.notes.append("addresses from: " + ", ".join(email_columns))
    reader = (dict(zip(headings, raw)) for raw in rows[header_index + 1:])
    without = 0
    for row in reader:
        addresses = [a for h in email_columns for a in _ADDRESS.findall(row.get(h) or "")]
        if "name" in lowered:
            name = (row.get(lowered["name"]) or "").strip()
        else:
            name = " ".join((row.get(lowered[h]) or "").strip()
                            for h in ("first name", "last name") if h in lowered).strip()
        status = (row.get(lowered["status"]) or "").strip() if "status" in lowered else ""
        if addresses:
            result.add(addresses, name, status)
        elif name:
            without += 1
    if without:
        result.notes.append(f"{without} rows with a name but no address (left out)")
    return result


def load_contacts(where: str) -> Source:
    """The contact list from a link or a file (see fetch_sheet)."""
    try:
        text = fetch_sheet(where)
    except Exception as e:
        return Source(CONTACTS, error=str(e) or type(e).__name__)
    if text.lstrip().startswith("<"):
        return Source(CONTACTS, error="the link gave a web page, not the sheet: "
                                      "is it still shared as \"anyone with the link\"?")
    return read_contacts(text)


def gather_source(users: list[GatherUser], today: date) -> Source:
    """The adults in the Gather directory who haven't left."""
    result = Source(GATHER)
    without = 0
    for u in users:
        if u.child or _has_left(u.departure_date, today):
            continue
        addresses = [a for a in (u.email, u.google_email) if a]
        if addresses:
            result.add(addresses, u.full_name)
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

def comparison_rows(sources: dict[str, Source]) -> list[tuple[str, str, str, list[str]]]:
    """(name, address, status, a mark per COLUMNS) for every address missing from
    at least one readable source in COMPARED, sorted by status, in the order
    the statuses first appear in the contact list, then name, then address,
    with blank statuses and names last. The name is the Gather directory's for the
    address, or else the contact list's, or ""; the status is the contact
    list's Status for the address, or "". A source that couldn't be
    read, or wasn't given (not in `sources`), is marked NA."""
    present = {label: s for label, s in sources.items() if not s.error}
    readable = [label for label in COMPARED if label in present]
    spelling: dict[str, str] = {}
    for label in COLUMNS:
        if label in present:
            for key, a in present[label].members.items():
                spelling.setdefault(key, a)
    rows = []
    for key, address in spelling.items():
        if all(key in present[label].members for label in readable):
            continue
        name = next((present[label].names[key] for label in (GATHER, CONTACTS)
                     if label in present and key in present[label].names), "")
        status = present[CONTACTS].statuses.get(key, "") if CONTACTS in present else ""
        marks = [NA if label not in present
                 else CHECK if key in present[label].members else CROSS
                 for label in COLUMNS]
        rows.append((name, address, status, marks))
    order = present[CONTACTS].status_order if CONTACTS in present else []
    rank = {status: i for i, status in enumerate(order)}
    rows.sort(key=lambda r: (not r[2], rank.get(r[2], len(order)), r[2].lower(),
                             not r[0], r[0].lower(), r[1].lower()))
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
        lines.append("Every address is in all of: " + ", ".join(readable) + ".")
        return "\n".join(lines)
    lines.append(f"{len(rows)} addresses aren't in all of: {', '.join(readable)}.")
    lines.append("")
    headers = [HEADERS.get(label, label.split("@")[0]) for label in COLUMNS]
    address_width = max(len("Address"), *(len(a) for _, a, _, _ in rows))
    status_width = max(len("Status"), *(len(s) for _, _, s, _ in rows))
    lines.append("  ".join(["Address".ljust(address_width)] + headers
                           + ["Status".ljust(status_width), "Name"]))
    for name, address, status, marks in rows:
        cells = [m.center(len(h)) for m, h in zip(marks, headers)]
        lines.append("  ".join([address.ljust(address_width)] + cells
                               + [status.ljust(status_width), name]).rstrip())
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Show who isn't on all four whole-community email lists, the contact "
                    "list, and the Gather directory. Read-only.")
    parser.add_argument("-c", "--contacts", metavar="LINK_OR_FILE",
                        help="the contact list's link, or a CSV or TSV file downloaded "
                             "from it (default: contact_list in sheet_urls)")
    parser.add_argument("--no-gather", action="store_true",
                        help="leave out the Gather directory")
    parser.add_argument("--client-secrets", default=str(DEFAULT_CLIENT_SECRETS_PATH),
                        help="Google OAuth client file (default: client_secret.json)")
    args = parser.parse_args()

    sources: dict[str, Source] = {}
    contacts = args.contacts or load_sheet_url("contact_list")
    if contacts:
        sources[CONTACTS] = load_contacts(contacts)
    else:
        print("No sheet_urls file and no -c: leaving out the contact list.")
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
