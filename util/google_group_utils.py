"""
Shared Google API utilities for group management scripts.

Provides auth, naming helpers (mirroring groups_drive_sync.gs), and thin
wrappers around the Directory and Groups Settings APIs. The
folder-ID-to-group mapping itself lives in each group's own custom footer
(see util/google_group_footer.py), not in this module.
"""

import contextlib
import pickle
import re
import sys
import time
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow

from util.gather_utils import group_acronyms

DOMAIN = "berkeleymoshav.org"
WHO_CAN_POST_ANYONE_ON_WEB = "ANYONE_CAN_POST"

REQUIRED_GROUP_SETTINGS = {
    "whoCanPostMessage": "ANYONE_CAN_POST",       # Anyone on the web can post
    "whoCanViewGroup": "ALL_IN_DOMAIN_CAN_VIEW",  # Entire organization can view conversations
    "whoCanViewMembership": "ALL_IN_DOMAIN_CAN_VIEW",  # Entire organization can view members
    "allowExternalMembers": "true",               # Allow external members
}

# Settings enforced on every group a script touches (not just newly-created
# ones, unlike REQUIRED_GROUP_SETTINGS which is only applied at creation):
#   - "Conversation history" turned on (isArchived).
#   - Content moderation open to all members (whoCanModerateContent), so any
#     group member can moderate content rather than only owners/managers.
CONVERSATION_HISTORY_SETTINGS = {"isArchived": "true"}
MODERATION_SETTINGS = {"whoCanModerateContent": "ALL_MEMBERS"}
TOKEN_PATH = Path.home() / ".google_setup_token.pkl"
DEFAULT_CLIENT_SECRETS_PATH = Path(__file__).parent.parent / "client_secret.json"

SCOPES = [
    # Not drive.readonly: update_groups.py creates
    # new Drive folders (files().create()), which needs write access.
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/admin.directory.group",
    # Member-level writes (patching a member's role) need the .member scope
    # in addition to the group scope above.
    "https://www.googleapis.com/auth/admin.directory.group.member",
    "https://www.googleapis.com/auth/apps.groups.settings",
    # Group calendars (util/meeting_rooms.py): create, rename, share.
    "https://www.googleapis.com/auth/calendar",
    # Telling a group about its new calendar (util/calendar_announcement.py).
    "https://www.googleapis.com/auth/gmail.send",
]


# ── Auth ──────────────────────────────────────────────────────────────────────

class _AuthUrlFormatter:
    """Pass-through stdout wrapper that splits the OAuth URL onto its own line."""
    def __init__(self, stream):
        self._stream = stream

    def write(self, text):
        self._stream.write(re.sub(
            r"(Please visit this URL to authorize this application:) (https?://\S+)",
            r"\1\n\2",
            text,
        ))

    def flush(self):
        self._stream.flush()


def scopes_cover(granted: list[str], wanted: list[str]) -> bool:
    """Whether a sign-in granted `granted` can do what `wanted` allows: each
    wanted scope is granted, or is a ".readonly" one whose full scope is."""
    granted = set(granted)
    return all(s in granted or (s.endswith(".readonly") and s[:-len(".readonly")] in granted)
               for s in wanted)


def get_credentials(client_secrets_file: str, scopes: list[str] = SCOPES):
    """Return OAuth2 credentials, refreshing or re-running the flow as needed.

    `scopes` is SCOPES unless a script needs more (add_super_admin.py's
    ADMIN_SCOPES) or less (count_event_exceptions.py's read-only one); the
    saved sign-in keeps them, and serves the scripts that need fewer (see
    scopes_cover).

    If the cached token was issued for a narrower scope set than SCOPES
    currently requires (e.g. after adding a new API scope to this file),
    it's discarded and the auth flow re-run automatically rather than
    failing with a confusing 403 "insufficient authentication scopes".
    Likewise if Google has expired or revoked it.
    """
    creds = None
    if TOKEN_PATH.exists():
        with open(TOKEN_PATH, "rb") as f:
            creds = pickle.load(f)
        if creds and not scopes_cover(creds.scopes or [], scopes):
            creds = None
    if creds and creds.valid:
        return creds
    if creds and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            creds = None  # Expired or revoked: sign in again.
    if not creds or not creds.valid:
        print("Sign in to Google as admin@.")
        flow = InstalledAppFlow.from_client_secrets_file(client_secrets_file, scopes)
        with contextlib.redirect_stdout(_AuthUrlFormatter(sys.stdout)):
            creds = flow.run_local_server(port=0, open_browser=False)
    with open(TOKEN_PATH, "wb") as f:
        pickle.dump(creds, f)
    return creds


# ── Naming helpers (mirror groups_drive_sync.gs) ──────────────────────────────

def strip_parens(name: str) -> str:
    return re.sub(r" *\([^)]*\)", "", name).strip()

def normalize_ampersand(name: str) -> str:
    return re.sub(r"\s*&\s*", " and ", name)

def to_slug(name: str) -> str:
    return re.sub(r"^-+|-+$", "", re.sub(
        r"[^a-z0-9]+", "-", normalize_ampersand(strip_parens(name)).lower()
    ))

def group_email(folder_name: str) -> str:
    return f"{to_slug(folder_name)}@{DOMAIN}"

# Type suffixes that truncate_local_part() drops from a group address's
# local part. Longest first, so e.g. "-working-group" is tried before any
# shorter suffix that might otherwise coincidentally match a substring of it.
SUFFIXES = ["-working-group", "-work-group", "-circle"]


def also_invite_addresses(values: list[str]) -> list[str]:
    """The addresses given to --also-invite (add_new_group.py and
    update_groups.py), each value one or more separated by commas or
    spaces: lowercase, each once, in order, a bare name getting @DOMAIN
    ("planning" -> "planning@DOMAIN"). "none" gives [], to
    remove them. Raises ValueError for one that isn't an address."""
    out: list[str] = []
    for value in values:
        for part in re.split(r"[,\s]+", value.strip()):
            part = part.lower()
            if not part:
                continue
            if part == "none":
                return []
            if "@" not in part:
                part = f"{part}@{DOMAIN}"
            local, _, domain = part.partition("@")
            if not local or "." not in domain or "@" in domain:
                raise ValueError(f"{part!r} isn't an email address")
            if part not in out:
                out.append(part)
    return out


def truncate_local_part(local: str) -> str | None:
    """Return local with a recognized suffix removed, or None if it
    doesn't end with one of SUFFIXES."""
    for suffix in SUFFIXES:
        if local.endswith(suffix):
            truncated = local[: -len(suffix)]
            return truncated or None
    return None

def is_in_domain(email: str, domain: str = DOMAIN) -> bool:
    """True if email is a well-formed address (exactly one '@') whose
    domain matches `domain`, case-insensitively."""
    parts = email.split("@")
    return len(parts) == 2 and parts[1].lower() == domain.lower()

_GMAIL_DOMAINS = {"gmail.com", "googlemail.com"}


def normalize_email(email: str) -> str:
    """Lowercase, and for Gmail addresses drop the dots and any "+suffix"
    in the local part (Gmail ignores both), so equivalent spellings of one
    address compare equal."""
    email = (email or "").strip().lower()
    local, sep, domain = email.partition("@")
    if not sep:
        return email
    if domain in _GMAIL_DOMAINS:
        local = local.split("+", 1)[0].replace(".", "")
        domain = "gmail.com"
    return f"{local}@{domain}"


def group_display_name(folder_name: str) -> str:
    return normalize_ampersand(strip_parens(folder_name))


# ── Group API helpers ─────────────────────────────────────────────────────────

def list_all_groups(dir_service) -> list[dict]:
    """Return [{'id', 'email', 'name'}, ...] for every Google Group in
    DOMAIN, paginating through all pages. Read-only."""
    groups = []
    page_token = None
    while True:
        resp = dir_service.groups().list(
            domain=DOMAIN,
            maxResults=200,
            pageToken=page_token,
            fields="nextPageToken,groups(id,email,name)",
        ).execute()
        groups.extend(resp.get("groups", []))
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return groups


def find_group(groups: list[dict], query: str) -> dict:
    """The one group whose address is query (with or without the domain),
    or else whose name or address starts with query, or whose name's acronym
    (as group_acronyms gives it) is query ("clc" for "Community Life
    Circle"). Case-insensitive.
    Raises ValueError if none or several match."""
    q = query.casefold()
    exact = [g for g in groups
             if g["email"].casefold() == q or g["email"].casefold().split("@")[0] == q]
    if len(exact) == 1:
        return exact[0]
    matches = [g for g in groups
               if g.get("name", "").casefold().startswith(q)
               or g["email"].casefold().startswith(q)
               or q in group_acronyms(g.get("name", ""))]
    if not matches:
        raise ValueError(f"no Google Group's name or address starts with {query!r}, "
                         "or has it as its acronym")
    if len(matches) > 1:
        names = ", ".join(f"{g.get('name')} <{g['email']}>" for g in matches)
        raise ValueError(f"{query!r} matches several Google Groups: {names}")
    return matches[0]


def group_exists(dir_service, gemail: str) -> bool:
    """Return True if gemail already exists as a Google Group. Read-only —
    safe to call from a dry run."""
    try:
        dir_service.groups().get(groupKey=gemail).execute()
        return True
    except Exception as err:
        if "404" in str(err) or "Resource Not Found" in str(err):
            return False
        raise


def get_group_by_email(dir_service, gemail: str) -> dict | None:
    """Return {'id', 'email', 'name'} for the Google Group at gemail, or
    None if no such group exists. Read-only."""
    try:
        resp = dir_service.groups().get(groupKey=gemail).execute()
    except Exception as err:
        if "404" in str(err) or "Resource Not Found" in str(err):
            return None
        raise
    return {"id": resp.get("id"), "email": resp.get("email"), "name": resp.get("name")}


def list_group_aliases(dir_service, gemail: str) -> list[str]:
    """Return the group's current alias addresses. Read-only."""
    resp = dir_service.groups().aliases().list(groupKey=gemail).execute()
    return [a["alias"] for a in resp.get("aliases", [])]


def add_group_alias(dir_service, gemail: str, alias: str, max_wait: float = 60.0) -> bool:
    """Add alias as an alias address of the group at gemail. Return True
    if added, False if it was already an alias of this group.

    A group created moments earlier isn't always immediately available for
    alias operations — the Directory API can return a transient 403/404
    until it propagates — so 403/404 responses are retried with backoff
    for up to max_wait seconds before giving up.
    """
    deadline = time.monotonic() + max_wait
    delay = 2.0
    while True:
        try:
            if alias.lower() in {a.lower() for a in list_group_aliases(dir_service, gemail)}:
                return False
            dir_service.groups().aliases().insert(
                groupKey=gemail, body={"alias": alias}
            ).execute()
            return True
        except Exception as err:
            transient = "403" in str(err) or "404" in str(err) or "Not Authorized" in str(err)
            if transient and time.monotonic() < deadline:
                time.sleep(delay)
                delay = min(delay * 2, 15.0)
                continue
            raise


def list_group_members(dir_service, gemail: str) -> list[dict]:
    """Return [{'email', 'role', 'id'}, ...] for the group's members,
    paginating through all pages. Read-only — safe from a dry run.

    Members without an email (rare — e.g. a member added by id only) are
    skipped, since callers here reference members by email."""
    members: list[dict] = []
    page_token = None
    while True:
        resp = dir_service.members().list(
            groupKey=gemail,
            maxResults=200,
            pageToken=page_token,
            fields="nextPageToken,members(id,email,role)",
        ).execute()
        for m in resp.get("members", []):
            if m.get("email"):
                members.append({"email": m["email"], "role": m.get("role", ""), "id": m.get("id")})
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return members


def ensure_group_member(dir_service, gemail: str, member_email: str) -> bool:
    """Add member_email to the group as a regular MEMBER. Return True if
    added, False if they were already a member."""
    try:
        dir_service.members().insert(
            groupKey=gemail, body={"email": member_email, "role": "MEMBER"}
        ).execute()
        return True
    except Exception as err:
        if "409" in str(err) or "Member already exists" in str(err):
            return False
        raise


def set_member_role(dir_service, gemail: str, member_email: str, role: str) -> None:
    """Set member_email's role in the group to `role` (one of MEMBER,
    MANAGER, OWNER)."""
    dir_service.members().patch(
        groupKey=gemail, memberKey=member_email, body={"role": role}
    ).execute()


def ensure_group_exists(dir_service, gemail: str, display_name: str) -> bool:
    """Create the Google Group if it doesn't exist. Return True if created."""
    if group_exists(dir_service, gemail):
        return False
    dir_service.groups().insert(body={"email": gemail, "name": display_name}).execute()
    return True


def compute_group_settings_updates(settings_service, gemail: str, required: dict = None) -> dict:
    """Return {field: new_value} for settings that differ from `required`
    (default REQUIRED_GROUP_SETTINGS), without applying them. Read-only —
    safe to call from a dry run. Raises if the group doesn't exist."""
    if required is None:
        required = REQUIRED_GROUP_SETTINGS
    current = settings_service.groups().get(groupUniqueId=gemail).execute()
    return {k: v for k, v in required.items() if current.get(k) != v}


def ensure_group_settings(settings_service, gemail: str, required: dict = None,
                          max_wait: float = 120.0) -> dict:
    """Apply `required` settings (default REQUIRED_GROUP_SETTINGS) to the
    group. Return dict of {field: new_value} for changed fields.

    A group created moments earlier can take a while to reach the Groups
    Settings API, which until then answers 404 ("Unable to lookup group"),
    so a 404 is retried with backoff for up to max_wait seconds before
    giving up."""
    deadline = time.monotonic() + max_wait
    delay = 2.0
    while True:
        try:
            updates = compute_group_settings_updates(settings_service, gemail, required)
            if updates:
                settings_service.groups().update(groupUniqueId=gemail, body=updates).execute()
            return updates
        except Exception as err:
            if _http_status(err) == 404 and time.monotonic() < deadline:
                time.sleep(delay)
                delay = min(delay * 2, 15.0)
                continue
            raise


def _http_status(err: Exception) -> int | None:
    return getattr(getattr(err, "resp", None), "status", None)


def ensure_who_can_post_web(settings_service, gemail: str) -> bool:
    """Deprecated shim — use ensure_group_settings instead."""
    updates = ensure_group_settings(settings_service, gemail)
    return "whoCanPostMessage" in updates
