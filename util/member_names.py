"""
Members' names, from the Gather directory, for the circle agenda docs.

The circle_agendas Apps Script lists a circle's members (its Google Group's
addresses) in each new meeting's attendance and closing round. Google
gives it names only for accounts that share them, and often just the part
of the address before the @, so it looks names up in MEMBER_NAMES_FILE, a
JSON object of email address -> short name in the signed-in account's
(admin@'s) My Drive, which update_groups.py writes
on each run. Both a member's Gather email and their Google Email (the
address Gather shares Drive items with) are listed.

A short name is the first name alone, or, if another member of the
community has the same first name, with the last name's initial ("Ada L",
with no period),
or, if that's shared too, the full name.
"""

import io
import json
from collections import Counter

from googleapiclient.http import MediaIoBaseUpload

from util.gather_utils import GatherUser, log

# Must match MEMBER_NAMES_FILE in circle_agendas/circles.gs.
MEMBER_NAMES_FILE = "Circle agenda member names.json"


def short_names(users: list[GatherUser]) -> dict[str, str]:
    """User ID -> short name (see the module docstring), for every user with
    a name. Every named user, children included, counts as someone a name
    must be told apart from."""
    named = [u for u in users if u.full_name]
    first = {u.user_id: (u.first_name or u.full_name.split()[0]) for u in named}
    with_initial = {u.user_id: (f"{first[u.user_id]} {u.last_name[0]}"
                                if u.last_name else first[u.user_id]) for u in named}
    first_counts = Counter(f.casefold() for f in first.values())
    initial_counts = Counter(n.casefold() for n in with_initial.values())
    result = {}
    for u in named:
        if first_counts[first[u.user_id].casefold()] == 1:
            result[u.user_id] = first[u.user_id]
        elif initial_counts[with_initial[u.user_id].casefold()] == 1:
            result[u.user_id] = with_initial[u.user_id]
        else:
            result[u.user_id] = u.full_name
    return result


def build_member_names(users: list[GatherUser]) -> dict[str, str]:
    """Email address (lowercase) -> short name, for every user with a name,
    under both their Gather email and their Google Email."""
    short = short_names(users)
    names: dict[str, str] = {}
    for user in users:
        if user.user_id not in short:
            continue
        for address in (user.email, user.google_email):
            if address:
                names[address.strip().lower()] = short[user.user_id]
    return dict(sorted(names.items()))


def member_name_changes(old: dict[str, str], new: dict[str, str]) -> tuple[
        dict[str, str], dict[str, str], dict[str, tuple[str, str]]]:
    """(added, removed, renamed) between two address -> short name maps:
    addresses only in new, with their names; only in old, with theirs; and
    in both with a different name, as (old name, new name)."""
    added = {a: n for a, n in new.items() if a not in old}
    removed = {a: n for a, n in old.items() if a not in new}
    renamed = {a: (old[a], n) for a, n in new.items() if a in old and old[a] != n}
    return added, removed, renamed


def _log_changes(old: dict[str, str] | None, names: dict[str, str], dry_run: bool) -> None:
    """Log what writing names changes: a summary line, then a line for each
    address added, removed, or renamed (not for a new file, all of whose
    names are new)."""
    would = "would_" if dry_run else ""
    head = (f"[DRY RUN] Would write {len(names)} member name(s) to '{MEMBER_NAMES_FILE}'"
            if dry_run else f"Wrote {len(names)} member name(s) to '{MEMBER_NAMES_FILE}'")
    if old is None:
        log("INFO", "member_names", f"{head} (a new file)")
        return
    added, removed, renamed = member_name_changes(old, names)
    counts = [f"{len(d)} {what}" for d, what in
              ((added, "added"), (removed, "removed"), (renamed, "renamed")) if d]
    log("INFO", "member_names",
        f"{head}: {', '.join(counts) if counts else 'no names changed, only its layout'}")
    for address, name in added.items():
        log("INFO", f"{would}add_member_name", f"{address}: {name}")
    for address, name in removed.items():
        log("INFO", f"{would}remove_member_name", f"{address}: {name}")
    for address, (before, after) in renamed.items():
        log("INFO", f"{would}rename_member_name", f"{address}: {before!r} -> {after!r}")


def publish_member_names(drive_service, names: dict[str, str], dry_run: bool) -> None:
    """Write names to MEMBER_NAMES_FILE in the signed-in account's My Drive,
    creating it if need be; leave it alone if it already says the same.
    Logs what changes (or in a dry run, would): the addresses added and
    removed, and the names changed."""
    content = json.dumps(names, indent=1, ensure_ascii=False, sort_keys=True)
    query = f"name = '{MEMBER_NAMES_FILE}' and 'root' in parents and trashed = false"
    existing = drive_service.files().list(q=query, fields="files(id)").execute().get("files", [])

    old = None
    if existing:
        file_id = existing[0]["id"]
        current = drive_service.files().get_media(fileId=file_id).execute()
        if isinstance(current, bytes):
            current = current.decode("utf-8")
        if current == content:
            log("INFO", "member_names", f"{len(names)} member name(s) already up to date")
            return
        try:
            old = json.loads(current)
        except ValueError:
            old = {}
        if not isinstance(old, dict):
            old = {}
    if dry_run:
        _log_changes(old, names, dry_run)
        return

    media = MediaIoBaseUpload(io.BytesIO(content.encode("utf-8")), mimetype="application/json")
    if existing:
        drive_service.files().update(fileId=existing[0]["id"], media_body=media).execute()
    else:
        drive_service.files().create(
            body={"name": MEMBER_NAMES_FILE, "mimeType": "application/json"},
            media_body=media, fields="id").execute()
    _log_changes(old, names, dry_run)
