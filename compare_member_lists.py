#!/usr/bin/env python3
"""
Compares the members of the community's four whole-community email lists
and prints everyone who isn't on all of them. Read-only: changes nothing.

The four lists:

    all.members@         (berkeleymoshav.org)
    members-and-explorers@ (berkeleymoshav.org)
    berkeley.moshav@     (urbanmoshav.org)
    berkeley.llc@        (urbanmoshav.org)

members-and-explorers@ is made of all.members@ and explorers@, so it isn't
read itself: its members are taken to be everyone in either of those two.

It signs in as a member of the lists (a personal Google account), not as
admin@, which can't see the urbanmoshav.org groups, and reads them through
the Cloud Identity Groups API, which shows a non-admin the members of a
group whose "Who can view members" setting includes them. A list it can't
read is reported and left out of the comparison. A list's member that is
itself a group is replaced by that group's members, where they can be read.

Addresses are matched with Gmail's ignored dots and "+suffix" treated as
the same address (as in audit_group_memberships.py).

The sign-in is saved to ~/.google_member_token.json, apart from admin@'s;
delete it to sign in as someone else.

Usage:
    python compare_member_lists.py
"""

import argparse
import contextlib
import sys
from dataclasses import dataclass, field
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from util.google_group_utils import (
    DEFAULT_CLIENT_SECRETS_PATH,
    DOMAIN,
    _AuthUrlFormatter,
    normalize_email,
)
from util.zoom_utils import URBAN_MOSHAV_DOMAIN

TOKEN_PATH = Path.home() / ".google_member_token.json"

# Read-only: see the groups the account can see, and their members.
SCOPES = ["https://www.googleapis.com/auth/cloud-identity.groups.readonly"]

ALL_MEMBERS = f"all.members@{DOMAIN}"
EXPLORERS = f"explorers@{DOMAIN}"
MEMBERS_AND_EXPLORERS = f"members-and-explorers@{DOMAIN}"
BERKELEY_MOSHAV = f"berkeley.moshav@{URBAN_MOSHAV_DOMAIN}"
BERKELEY_LLC = f"berkeley.llc@{URBAN_MOSHAV_DOMAIN}"

# The groups read, and the lists compared (members-and-explorers@ is the
# union of all.members@ and explorers@, not read).
READ_GROUPS = [ALL_MEMBERS, EXPLORERS, BERKELEY_MOSHAV, BERKELEY_LLC]
COMPARED = [ALL_MEMBERS, MEMBERS_AND_EXPLORERS, BERKELEY_MOSHAV, BERKELEY_LLC]
COLUMNS = [ALL_MEMBERS, EXPLORERS, MEMBERS_AND_EXPLORERS, BERKELEY_MOSHAV, BERKELEY_LLC]

CHECK, CROSS, NA = "✓", "✗", "–"


@dataclass
class GroupMembers:
    """A group's members as read: addresses keyed by normalize_email, each
    with the spelling first seen. `error` says why it couldn't be read (and
    `members` is then empty); `notes` lists nested groups and what became of
    them."""
    email: str
    members: dict[str, str] = field(default_factory=dict)
    error: str | None = None
    notes: list[str] = field(default_factory=list)


# ── Sign-in ───────────────────────────────────────────────────────────────────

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
        print("Sign in as a member of the lists (not admin@).")
        flow = InstalledAppFlow.from_client_secrets_file(client_secrets_file, SCOPES)
        with contextlib.redirect_stdout(_AuthUrlFormatter(sys.stdout)):
            creds = flow.run_local_server(port=0, open_browser=False)
    TOKEN_PATH.write_text(creds.to_json())
    TOKEN_PATH.chmod(0o600)
    return creds


# ── Reading groups ────────────────────────────────────────────────────────────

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


def read_group(service, email: str, _seen: frozenset = frozenset()) -> GroupMembers:
    """The group's members, with any member that's a group replaced by its
    own members (read the same way) where they can be read."""
    result = GroupMembers(email)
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


# ── Comparison ────────────────────────────────────────────────────────────────

def union(*groups: GroupMembers, email: str) -> GroupMembers:
    """A list made of the given groups: unreadable if any of them is."""
    result = GroupMembers(email)
    errors = [f"{g.email}: {g.error}" for g in groups if g.error]
    if errors:
        result.error = "made of a list that can't be read (" + "; ".join(errors) + ")"
        return result
    for g in groups:
        for key, spelling in g.members.items():
            result.members.setdefault(key, spelling)
    return result


def comparison_rows(lists: dict[str, GroupMembers]) -> list[tuple[str, list[str]]]:
    """(address, a mark per COLUMNS) for everyone missing from at least one
    readable list in COMPARED, sorted by which lists they're on, then
    address. A list that couldn't be read is marked NA."""
    readable = [e for e in COMPARED if not lists[e].error]
    spelling: dict[str, str] = {}
    for e in COLUMNS:
        for key, s in lists[e].members.items():
            spelling.setdefault(key, s)
    rows = []
    for key in spelling:
        if all(key in lists[e].members for e in readable):
            continue
        marks = [NA if lists[e].error else CHECK if key in lists[e].members else CROSS
                 for e in COLUMNS]
        rows.append((spelling[key], marks))
    rows.sort(key=lambda r: ([m != CHECK for m in r[1]], r[0].lower()))
    return rows


def format_report(lists: dict[str, GroupMembers]) -> str:
    lines = []
    for e in COLUMNS:
        g = lists[e]
        if g.error:
            lines.append(f"{e}: can't be read ({g.error})")
        else:
            lines.append(f"{e}: {len(g.members)} members")
        lines.extend(f"    {note}" for note in g.notes)
    lines.append("")
    rows = comparison_rows(lists)
    readable = [e for e in COMPARED if not lists[e].error]
    if len(readable) < 2:
        lines.append("Fewer than two of the compared lists could be read; nothing to compare.")
        return "\n".join(lines)
    if not rows:
        lines.append("Everyone is on all of " + ", ".join(readable) + ".")
        return "\n".join(lines)
    lines.append(f"{len(rows)} addresses aren't on all of the compared lists "
                 f"({', '.join(COMPARED)}):")
    lines.append("")
    headers = [e.split("@")[0] for e in COLUMNS]
    width = max(len("Address"), *(len(a) for a, _ in rows))
    lines.append("  ".join(["Address".ljust(width)] + headers))
    for address, marks in rows:
        cells = [m.center(len(h)) for m, h in zip(marks, headers)]
        lines.append("  ".join([address.ljust(width)] + cells))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Show who isn't on all four whole-community email lists. Read-only.")
    parser.add_argument("--client-secrets", default=str(DEFAULT_CLIENT_SECRETS_PATH),
                        help="Google OAuth client file (default: client_secret.json)")
    args = parser.parse_args()

    creds = get_member_credentials(args.client_secrets)
    service = build("cloudidentity", "v1", credentials=creds, cache_discovery=False)
    lists = {e: read_group(service, e) for e in READ_GROUPS}
    lists[MEMBERS_AND_EXPLORERS] = union(lists[ALL_MEMBERS], lists[EXPLORERS],
                                         email=MEMBERS_AND_EXPLORERS)
    print(format_report(lists))


if __name__ == "__main__":
    main()
