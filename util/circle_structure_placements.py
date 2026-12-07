"""
Parents for groups in the Circle Structure, from the Python scripts.

The Circle Structure is a Google Sheet that the circle_agendas Apps Script
keeps (see circle_agendas/structure.gs): its rows are the groups, which it
finds from the Google Groups' footers, and only the Coordinating Circle
changes their parents there. A script here that knows a group's parent (a
new group's, from add_new_group.py; every group's, from the old wiki page,
from seed_circle_structure.py) writes it to PLACEMENTS_FILE, a JSON object
of Gather group ID -> its parent's Gather group ID, in the signed-in
account's (admin@'s) My Drive. The Apps Script gives each group there whose
Parent is still empty that parent (if the rules allow it), and notes it
as done in its own Script Properties, leaving the file as it is (it can't
change files it didn't make).
"""

import io
import json

from googleapiclient.http import MediaIoBaseUpload

from util.gather_utils import groups_matching_prefix, log
from util.gdrive_config import WORKING_GROUP_KIND

# Must match PLACEMENTS_FILE in circle_agendas/structure.gs.
PLACEMENTS_FILE = "Circle structure placements.json"

# The Gather group kinds in the Circle Structure, and which kinds each may be
# under: a circle only under a circle, a working group under either (as
# canBeUnder in circle_agendas/structure_rules.gs).
STRUCTURE_KINDS = {"circle", WORKING_GROUP_KIND}
PARENT_KINDS = {"circle": {"circle"}, WORKING_GROUP_KIND: {"circle", WORKING_GROUP_KIND}}


def resolve_parent(groups, prefix: str, child_kind: str, kind_of):
    """The one group that `prefix` names (as groups_matching_prefix() in
    util/gather_utils.py matches it) of those a group of child_kind may be
    under: a circle for a circle, a circle or working group for a working
    group. Groups of other kinds that match, such as clubs, are passed over.
    kind_of(group) gives a group's Gather kind; it's called only for the
    groups that match. Raises ValueError unless exactly one matches."""
    allowed = PARENT_KINDS.get(child_kind, set())
    what = "circle" if allowed == {"circle"} else "circle or working group"
    matches = groups_matching_prefix(groups, prefix)
    parents = [g for g in matches if kind_of(g) in allowed]
    if len(parents) == 1:
        return parents[0]
    if parents:
        names = ", ".join(repr(g.name) for g in parents)
        raise ValueError(f"{prefix!r} matches more than one {what}: {names}")
    if matches:
        names = ", ".join(repr(g.name) for g in matches)
        raise ValueError(f"{prefix!r} matches {names}, but no {what}, so none can be the parent")
    raise ValueError(f"No {what}'s name starts with {prefix!r}, or has it as its acronym.")


def _find_file(drive_service) -> str | None:
    query = f"name = '{PLACEMENTS_FILE}' and 'root' in parents and trashed = false"
    files = drive_service.files().list(q=query, fields="files(id)").execute().get("files", [])
    return files[0]["id"] if files else None


def read_placements(drive_service) -> dict[str, str]:
    """The placements waiting in PLACEMENTS_FILE ({} if there's none)."""
    file_id = _find_file(drive_service)
    if not file_id:
        return {}
    content = drive_service.files().get_media(fileId=file_id).execute()
    if isinstance(content, bytes):
        content = content.decode("utf-8")
    return json.loads(content or "{}")


def add_placements(drive_service, placements: dict[str, str], dry_run: bool) -> None:
    """Add placements (Gather group ID -> parent's Gather group ID) to
    PLACEMENTS_FILE, creating it if need be."""
    if not placements:
        return
    if dry_run:
        log("INFO", "placements",
            f"[DRY RUN] Would write {len(placements)} parent(s) to '{PLACEMENTS_FILE}'")
        return
    file_id = _find_file(drive_service)
    merged = {**(read_placements(drive_service) if file_id else {}), **placements}
    content = json.dumps(merged, indent=1, sort_keys=True)
    media = MediaIoBaseUpload(io.BytesIO(content.encode("utf-8")), mimetype="application/json")
    if file_id:
        drive_service.files().update(fileId=file_id, media_body=media).execute()
    else:
        drive_service.files().create(
            body={"name": PLACEMENTS_FILE, "mimeType": "application/json"},
            media_body=media, fields="id").execute()
    log("INFO", "placements", f"Wrote {len(placements)} parent(s) to '{PLACEMENTS_FILE}'")
