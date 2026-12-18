#!/usr/bin/env python3
"""
Syncs Google (Drive folders, Groups, calendars, Zoom rooms, and agenda
docs) with the current /groups list. (It doesn't touch the Circle
Structure, a Google Sheet that the circle_agendas Apps Script keeps up to
date with the groups' footers; see circle_agendas/structure.gs. Until that
replaced the Circle Structure wiki page, this script was
update_groups_in_google_and_hierarchy.py, and kept the page too.)

For every circle/working group in Gather (kind "circle" or "group"),
excluding hidden groups:

  0a. If the group has no associated Drive folder, searches for candidate
      folders using the usual name-matching rules and prompts to select one,
      create a new one, or skip. A new folder's name is standardized and
      given the type's suffix ("Circle"/"Working Group"/"Club") if missing,
      then created at the appropriate place in the Shared Drive (top-level
      for a circle or working group, under "Clubs" for club). Either way, the folder
      is linked to the group on /gdrive/config with Content manager access.
  0b. If the group now has a folder but no mailing list configured, searches
      existing Google Groups using the usual matching rules and prompts to
      select one or create a new one (using the usual create-group logic),
      then wires the result into Gather as the group's email list.
  0c. Enforces per-group Google Group settings on every associated group
      (newly created or pre-existing): "Conversation history" turned on,
      and content moderation open to all members (so any group member can
      moderate content, not just owners/managers). Also demotes any Google
      Group member still holding the MANAGER role back to a regular MEMBER
      (OWNERs untouched) — roles aren't used for anything, so membership is
      kept flat. Groups with Availability = Everybody are exempt from both
      the moderation setting and the role demotion: their
      whoCanModerateContent and members' roles are left untouched.
  0d. Gives every group (except Availability = Everybody groups) that has
      both a Drive item and a mailing list a Google calendar and a Zoom
      meeting room (see util/meeting_rooms.py). The ones linked in its
      footer are used if they still exist; otherwise calendars/rooms with
      matching names are offered to choose from (even if only one
      matches), or a new one is created. Each calendar is named after the
      group and, if it isn't shared with its Google Group at all, shared
      with it as "Make changes to events" (other access, such as a circle
      restricted by hand to "See all event details", is left alone);
      each room is titled "<Group> Meeting Room" (an admin group's,
      "<Calendar> Zoom Room") with the standard room settings. Also makes sure the all-events calendar exists, and is
      shared read-only, without an email, with the everybody groups (in a
      -g run, only if the group named is one).
  0e. Once every group's folder and mailing-list state is settled, ensures
      each associated Google Group's custom footer carries an up-to-date
      "Gather group"/Drive-item link block (this is what
      groups_drive_sync.gs reads to know which item to sync membership
      from — see util/google_group_footer.py). The Drive link is labeled
      "Google Docs folder" for a group linked to a folder, or "Shared
      Drive" for a group linked to a shared drive on /gdrive/config; the
      former syncs the folder's Content managers into the group, the latter
      the shared drive's Viewers. A group linked to more than one item
      follows the one its footer already links, or else its only shared
      drive (the others only give its members access); one linked to
      several with neither is a hard error. Any other footer content is
      preserved, and so are the block's "Google calendar" and "Zoom
      meeting" links; the block is only touched when Gather itself currently implies a (possibly different)
      pairing for that email. The block also carries the group's
      "Google calendar" and "Zoom meeting" links from step 0d.
  0f. Writes every Gather member's name, by email address (their Gather
      email and their Google Email), to "Circle agenda member names.json"
      in the signed-in account's My Drive, for the circle agenda docs'
      attendance lists and Presenter choices (see util/member_names.py and
      circle_agendas/circles.gs). In a -g run too.
  0g. With -a/--agenda-docs, gives every circle and working group (not
      everybody groups) with a Drive item and an email list an agenda doc,
      created empty in its Drive item and labelled for the circle_agendas
      Apps Script to build (see util/circle_agenda_docs.py). A group that
      has one keeps it.

A community-wide calendar's admin group (Gather type "Squad",
ADMIN_GROUP_KIND) is handled like a circle, except that its new folder
(under the top-level "Meeting Admin" folder) and Google Group are named
with "Admins" as the type suffix ("Community Meetings Admins"); its
calendar is named without it ("Community Meetings"), and its Zoom room
"<Calendar> Zoom Room", under the community-wide calendars' Zoom user
(COMMUNITY_ROOMS_USER); its footer also links the rooms' host key doc
(COMMUNITY_HOST_KEY_DOC_URL) and the admins' FAQ (ADMIN_FAQ_URL), and
names the calendar's audience, the
everybody group its events invite and its reminders go to ("Calendar
audience:", the one it names already or COMMUNITY_CALENDAR_AUDIENCE); the
email about its new calendar is the admins' version; and it gets no agenda
doc.

Hidden and deactivated/inactive groups are skipped entirely.

With -g/--group PREFIX, only the one group whose name starts with PREFIX,
or whose acronym it is ("clc" for Community Life Circle) (case-insensitive; it must match exactly one Gather group, which mustn't be
hidden or deactivated) is processed: steps 0a-0g run for just that group. To keep the run fast, only that group's detail
page and footer are read, and the Shared Drive folder tree is only walked
if it's actually needed (the group has no folder yet, or its linked folder
can only be resolved by name).

In dry-run mode (-n), folder/email-list gaps are only reported, never
prompted for. With -q/--quiet as well, it shows only what would change,
and warnings and errors (util/changes_only_output.py); the log file still
gets everything.

Every interactive prompt accepts 'q' (or 'quit') to stop immediately —
whatever's already been done (Drive folders linked, groups created,
footer links) is still saved.

Requires Google API access (Drive, Admin Directory, Groups Settings,
Calendar):
  1. In Google Cloud Console, create a Desktop OAuth 2.0 client and download
     the JSON as client_secret.json (or pass a different path via -c).
  2. Enable the Google Drive API, Admin SDK (Directory API), Groups
     Settings API, and Google Calendar API for the project.
  3. On first run the script prints an auth URL — paste it into a browser
     signed in as admin@ (the account that owns the group
     calendars; the script refuses to run as anyone else). The token is
     cached at ~/.google_setup_token.pkl for subsequent runs.
Also requires the Zoom app's credentials in zoom_credentials (see README.md).

Usage:
    python update_groups.py -e admin@example.com -p secret
    python update_groups.py -u https://example.gather.coop -n
    python update_groups.py -n -q
    python update_groups.py -g landscape
"""

import argparse
import contextlib
import functools
import re
import sys
from collections.abc import Callable
from pathlib import Path

from googleapiclient.discovery import build
from playwright.sync_api import sync_playwright

from util.calendar_announcement import ADMIN_FAQ_URL, announce_calendar
from util.calendar_event_moves import EventMover
from util.changes_only_output import changes_only_output
from util.credentials import load_credentials, load_zoom_credentials
from util.folder_matching import find_matching_folders
from util.gather_utils import (
    GATHER_BASE_URL,
    _fetch_group_detail,
    close_log,
    configure,
    fetch_all_gather_groups,
    fetch_all_gather_users,
    init_log,
    launch_browser,
    log,
    login,
    resolve_group_by_prefix,
    set_gather_group_email_list,
)
from util.gdrive_config import (
    ADMIN_GROUP_KIND,
    DEFAULT_DRIVE_ID,
    WORKING_GROUP_KIND,
    calendar_name_for_group,
    add_group_access_to_gdrive_item,
    ambiguous_links_message,
    choose_membership_links,
    create_drive_folder,
    create_gdrive_item,
    dump_gdrive_config_row_html,
    ensure_folder_name_available,
    folder_name_for_group_type,
    full_group_name,
    gdrive_item_url,
    get_drive_folder_by_id,
    list_shared_drives,
    load_gdrive_item_map,
    parent_folder_id_for_group_type,
    scrape_gdrive_config,
    walk_drive_folders,
)
from util.google_group_footer import (
    ITEM_TYPE_FOLDER,
    describe_footer_updates,
    fetch_footer_link,
    footer_updates,
    parse_footer_audience,
    parse_footer_calendar_id,
    parse_footer_no_zoom,
    parse_footer_zoom_url,
)
from util.google_group_utils import (
    CONVERSATION_HISTORY_SETTINGS,
    DEFAULT_CLIENT_SECRETS_PATH,
    DOMAIN,
    MODERATION_SETTINGS,
    also_invite_addresses,
    compute_group_settings_updates,
    ensure_group_exists,
    ensure_group_settings,
    get_credentials,
    get_group_by_email,
    group_display_name,
    group_email,
    is_in_domain,
    list_all_groups,
    list_group_members,
    set_member_role,
)
from util.circle_agenda_docs import AGENDA_KINDS, ensure_agenda_doc
from util.member_names import build_member_names, publish_member_names
from util.meeting_rooms import (
    COMMUNITY_CALENDAR_AUDIENCE,
    COMMUNITY_HOST_KEY_DOC_URL,
    LinkedResources,
    QuitRequested,
    check_calendar_owner,
    ensure_all_events_calendar,
    ensure_group_calendar,
    RoomLink,
    ensure_zoom_room,
    find_linked_resources,
    group_calendar_role,
    group_can_edit,
    list_owned_calendars,
)
from util.zoom_utils import (
    COMMUNITY_ROOM_TOPIC_SUFFIX,
    COMMUNITY_ROOM_USERS,
    ROOM_TOPIC_SUFFIX,
    ROOM_USERS,
    ZoomClient,
)
_LOG_FILE = Path("debug/update_groups_log.csv")
_SCREENSHOT_DIR = Path("debug/update_groups_screenshots")

configure(_LOG_FILE, _SCREENSHOT_DIR)

# Circles ("circle"), working groups (WORKING_GROUP_KIND), clubs, and
# community-wide calendars' admin groups (ADMIN_GROUP_KIND, "Squad" in
# Gather).
ELIGIBLE_KINDS = {"circle", WORKING_GROUP_KIND, "club", ADMIN_GROUP_KIND}

# Shown under a group's matching Zoom meetings when the events held in them
# weren't offered for moving, because the group's calendar already existed.
MOVE_EVENTS_HINT = ("(Those events weren't offered for moving onto the group's calendar, "
                    "since it already existed; run with -m/--move-events to move them.)")

# Gather "Availability" value for a group open to the whole community. For
# these groups we leave the Google Group's whoCanModerateContent setting and
# its members' roles alone (see enforce_group_settings/
# demote_managers_to_members), rather than forcing members-can-moderate and a
# flat membership as we do for the closed circles/working groups.
EVERYBODY_AVAILABILITY = "everybody"


def _is_everybody(info: dict) -> bool:
    return info.get("availability", "") == EVERYBODY_AVAILABILITY

QUIT_WORDS = ("q", "quit")


class QuitScript(Exception):
    """Raised when the user asks to quit at any interactive prompt.

    Caught in main(), which stops asking further questions but still saves
    whatever progress was already made (footer links, calendars)."""


def check_quit(answer: str) -> None:
    """Raise QuitScript if answer is a quit command. Call this on every
    raw input() result before doing anything else with it."""
    if answer.strip().lower() in QUIT_WORDS:
        raise QuitScript()


# ── Data gathering ─────────────────────────────────────────────────────────────

def _group_is_hidden(page, detail) -> bool:
    """True if the group is hidden — either via a "Hidden" availability
    value, or a boolean hidden checkbox on the edit page (whichever this
    Gather instance uses)."""
    if detail.availability.strip().lower() == "hidden":
        return True
    checkbox = page.locator('input[type="checkbox"][name*="[hidden]"]')
    return checkbox.count() > 0 and checkbox.first.is_checked()


_INACTIVE_NAME_RE = re.compile(r"\(\s*inactive\s*\)\s*$", re.IGNORECASE)


def _group_is_deactivated(page, detail) -> bool:
    """True if the group is deactivated/inactive.

    Confirmed signal: Gather appends "(Inactive)" to the group's own name
    (e.g. "HOA Setup" -> "HOA Setup (Inactive)") rather than exposing a
    separate status field. Also checks an availability value containing
    "deactivat"/"inactive", an unchecked "active" checkbox, or a checked
    "deactivated"/"archived" checkbox, in case this Gather instance uses
    one of those instead/as well.
    """
    if _INACTIVE_NAME_RE.search(detail.name.strip()):
        return True
    availability = detail.availability.strip().lower()
    if "deactivat" in availability or "inactive" in availability:
        return True
    active_checkbox = page.locator('input[type="checkbox"][name*="[active]"]')
    if active_checkbox.count() > 0 and not active_checkbox.first.is_checked():
        return True
    for name_fragment in ("[deactivated]", "[archived]"):
        checkbox = page.locator(f'input[type="checkbox"][name*="{name_fragment}"]')
        if checkbox.count() > 0 and checkbox.first.is_checked():
            return True
    return False


def gather_group_email(info: dict) -> str | None:
    """Return the Google Group email implied by a Gather group's mailing
    list, or None if there's no mailing list configured, or what's
    configured doesn't form a well-formed berkeleymoshav.org address.

    Uses the *actual* domain selected in Gather's mailing-list domain
    dropdown (list_domain) — not just an assumed DOMAIN — so a group whose
    list is genuinely configured on a different domain (e.g.
    "care-circle@some-other-domain.com") is caught rather than silently
    treated as "@berkeleymoshav.org" just because that's what we'd default
    to. Also catches the local part itself being malformed (e.g. someone
    pasted a full email into Gather's mailing-list "name" field, which
    should only ever hold the local part). Either way, logged as a warning
    rather than silently constructing/using a bogus or wrong-domain
    address against the Google APIs. If the domain dropdown couldn't be
    read at all (list_domain unknown), DOMAIN is assumed, same as before —
    there's nothing to flag a mismatch against.
    """
    list_name = info.get("list_name")
    if not list_name:
        return None
    list_domain = info.get("list_domain") or DOMAIN
    email = f"{list_name}@{list_domain}"
    if not is_in_domain(email):
        log("WARN", "gather_group_email", info.get("name", ""),
            f"mailing list is {email!r} — not a valid @{DOMAIN} address — skipping")
        return None
    return email


def build_email_by_group_id(
    group_info: dict[str, dict], checked: set[str] | None = None,
) -> dict[str, str]:
    """Return {group_id: email} for every well-formed, in-domain mailing
    list found in group_info.

    `checked` (if given) is a set of group_ids already evaluated (because
    they already had a mailing list at the time) earlier in this run —
    skipped here, and mutated in place to include every group_id newly
    evaluated. Pass the same set across multiple calls (e.g. once before
    ensure_email_lists() assigns new mailing lists, and again after) so a
    group already evaluated — successfully or not — isn't re-derived, and
    its gather_group_email() warning isn't logged twice, just because more
    than one pipeline stage needs the mapping. A group with no mailing
    list yet is never added to `checked`, so it's still picked up on a
    later call once ensure_email_lists() assigns it one.
    """
    if checked is None:
        checked = set()
    result = {}
    for gid, info in group_info.items():
        if gid in checked or not info.get("list_name"):
            continue
        checked.add(gid)
        email = gather_group_email(info)
        if email:
            result[gid] = email
    return result


def fetch_group_info(page, base_url: str) -> tuple[dict[str, dict], set[str], set[str]]:
    """Return ({group_id: {"name", "kind", "availability", "url", "list_name",
    "list_domain"}}, excluded_group_ids, deactivated_group_ids).

    Hidden and deactivated/inactive groups are reported separately (not
    included in info) so callers can skip them entirely.
    excluded_group_ids is the union of both (hidden and deactivated);
    deactivated_group_ids is the subset that's deactivated.
    """
    groups = fetch_all_gather_groups(page, base_url)
    log("INFO", "fetch_groups", f"{len(groups)} group(s) found")
    info: dict[str, dict] = {}
    excluded_ids: set[str] = set()
    deactivated_ids: set[str] = set()
    for group in groups:
        detail = _fetch_group_detail(page, base_url, group)
        is_deactivated = _group_is_deactivated(page, detail)
        if is_deactivated or _group_is_hidden(page, detail):
            excluded_ids.add(group.group_id)
            if is_deactivated:
                deactivated_ids.add(group.group_id)
            continue
        info[group.group_id] = _group_info_entry(group.group_id, detail)
    return info, excluded_ids, deactivated_ids


def fetch_single_group_info(page, base_url: str, prefix: str) -> dict[str, dict]:
    """Return {group_id: info} (same shape as fetch_group_info()) for just
    the one group whose name uniquely starts with `prefix` (or whose acronym
    it is), fetching only
    that group's detail page. Raises ValueError if the prefix matches zero
    or several groups, or the group is hidden or deactivated (a full run
    skips those too)."""
    group = resolve_group_by_prefix(fetch_all_gather_groups(page, base_url), prefix)
    detail = _fetch_group_detail(page, base_url, group)
    if _group_is_deactivated(page, detail):
        raise ValueError(f"Group '{detail.name}' (id={group.group_id}) is deactivated.")
    if _group_is_hidden(page, detail):
        raise ValueError(f"Group '{detail.name}' (id={group.group_id}) is hidden.")
    return {group.group_id: _group_info_entry(group.group_id, detail)}


def _group_info_entry(group_id: str, detail) -> dict:
    return {
        "name": detail.name,
        "kind": (detail.kind or "").strip().lower(),
        "availability": (detail.availability or "").strip().lower(),
        "url": f"/groups/{group_id}",
        "list_name": detail.list_name,
        "list_domain": detail.list_domain,
    }


def choose_config_entries(
    config_entries: list[dict], settings_service, email_by_group_id: dict[str, str],
    target_id: str | None,
) -> list[dict]:
    """Return config_entries with one entry per group: the Drive item its
    membership follows, for a group linked to several (see
    util.gdrive_config.choose_membership_links). The extra links of each
    group being worked on are logged. Raises ValueError if a group being worked on (every group,
    or with -g the one named) is linked to several items and none can be
    chosen; any other such group is left out, with a warning."""
    def footer_item_id(group_id: str) -> str | None:
        email = email_by_group_id.get(group_id)
        if not email:
            return None
        try:
            link = fetch_footer_link(settings_service, email)
        except Exception as e:
            log("WARN", "drive_links", email, f"couldn't read footer: {e}")
            return None
        return link[0] if link else None

    chosen, extras, ambiguous = choose_membership_links(config_entries, footer_item_id)
    for group_id, others in extras.items():
        if target_id is not None and group_id != target_id:
            continue
        main = next(e for e in chosen if e["group_id"] == group_id)
        log("INFO", "drive_links", main["group_name"],
            f"membership follows {main['folder_name']!r}; also linked to "
            + ", ".join(repr(e["folder_name"]) for e in others))
    blocking = {gid: es for gid, es in ambiguous.items()
                if target_id is None or gid == target_id}
    if blocking:
        raise ValueError(ambiguous_links_message(blocking))
    for group_id, entries in ambiguous.items():
        log("WARN", "drive_links", entries[0]["group_name"],
            "linked to several Drive items, none of them chosen; left out")
    return chosen


def fetch_documents_url_by_group_id(
    page, base_url: str, drive_id: str, config_entries: list[dict],
    get_drive_folders: Callable[[], list[dict]], get_shared_drives: Callable[[], list[dict]],
    settings_service, email_by_group_id: dict[str, str],
) -> tuple[dict[str, str], set[str], dict[str, str], dict[str, str]]:
    """Return ({group_id: documents_href}, linked_group_ids,
    {group_id: google_file_id}, {group_id: item_type}), given the
    already-scraped /gdrive/config entries. The Shared Drive folder tree and
    the domain's shared drives are fetched through get_drive_folders() /
    get_shared_drives() (cached in main() and reused across steps), and
    only called when some entry can't be resolved without a name match.

    item_type is ITEM_TYPE_FOLDER or ITEM_TYPE_SHARED_DRIVE, taken from the
    /gdrive/config section the item was linked under — it tells
    ensure_group_footers()/groups_drive_sync.gs whether a group's
    membership mirrors a folder's Content managers or a shared drive's
    Viewers.

    linked_group_ids is every group_id that currently has a Drive folder
    linked via /gdrive/config, whether or not its URL could be resolved —
    this lets the caller distinguish "folder unlinked entirely" (not in
    linked_group_ids, so any existing [Documents] link should be removed)
    from "still linked, but couldn't resolve this run" (in linked_group_ids
    but not in the returned dict, so an existing link should be left alone
    rather than destroyed over a transient resolution failure).

    /gdrive/config's Folders rows don't reliably expose the underlying
    Drive folder ID at all (confirmed: some rows render the folder name as
    a plain label with no link, no external_id field, and no working
    show/edit page for the item — only "add group" and "delete item"
    actions). So the Drive folder ID is resolved via, in order:
      1. A /gdrive/item/{id} link on the folder name, if the row happens
         to have one.
      2. gdrive_item_map.json — google_file_id -> item_id, populated
         whenever create_gdrive_item() links a new folder.
      3. The group's own custom footer (Google Groups Settings
         customFooterText), keyed by the group's own email address (via
         email_by_group_id) — populated by ensure_group_footers()/
         add_new_group.py.
      4. Matching by exact name: a folder-linked row against the
         already-walked Shared Drive folder tree, or a shared-drive-linked
         row against the domain's shared drives (get_shared_drives()) — a shared
         drive isn't in any drive's folder tree, so it has its own lookup.
    Items resolved by none of these are logged as unresolved.
    """
    linked_group_ids = {entry["group_id"] for entry in config_entries}

    item_id_to_google_file_id = {
        item_id: google_file_id
        for google_file_id, item_id in load_gdrive_item_map().items()
    }

    documents_url_by_group_id: dict[str, str] = {}
    google_file_id_by_group_id: dict[str, str] = {}
    item_type_by_group_id: dict[str, str] = {}
    unresolved: list[dict] = []
    for entry in config_entries:
        gid = entry["group_id"]
        email = email_by_group_id.get(gid)
        google_file_id = (
            entry["google_file_id"]
            or item_id_to_google_file_id.get(entry["item_id"])
        )
        if not google_file_id and email:
            try:
                link = fetch_footer_link(settings_service, email)
                google_file_id = link[0] if link else None
            except Exception as e:
                log("WARN", "documents_link", entry["folder_name"],
                    f"couldn't read footer for {email}: {e}")
        if google_file_id:
            documents_url_by_group_id[gid] = gdrive_item_url(google_file_id)
            google_file_id_by_group_id[gid] = google_file_id
            item_type_by_group_id[gid] = entry["item_type"]
        else:
            unresolved.append(entry)

    if unresolved:
        # A folder-linked row is matched by name against the walked drive
        # tree; a shared-drive-linked row against the domain's shared drives
        # (a shared drive isn't a descendant folder of any drive, so it
        # needs its own by-name lookup — otherwise a group linked to a
        # shared drive with no /gdrive/item link and no footer yet could
        # never resolve, and its footer would never get written).
        folders_by_name: dict[str, list[str]] = {}
        if any(e["item_type"] == ITEM_TYPE_FOLDER for e in unresolved):
            for f in get_drive_folders():
                folders_by_name.setdefault(f["name"], []).append(f["id"])
        drives_by_name: dict[str, list[str]] = {}
        if any(e["item_type"] != ITEM_TYPE_FOLDER for e in unresolved):
            for d in get_shared_drives():
                drives_by_name.setdefault(d["name"], []).append(d["id"])

        still_unresolved: list[dict] = []
        for entry in unresolved:
            is_folder = entry["item_type"] == ITEM_TYPE_FOLDER
            by_name = folders_by_name if is_folder else drives_by_name
            source = "Shared Drive folder tree" if is_folder else "domain shared drives"
            matches = by_name.get(entry["folder_name"], [])
            if len(matches) == 1:
                documents_url_by_group_id[entry["group_id"]] = gdrive_item_url(matches[0])
                google_file_id_by_group_id[entry["group_id"]] = matches[0]
                item_type_by_group_id[entry["group_id"]] = entry["item_type"]
            else:
                still_unresolved.append(entry)
                if len(matches) > 1:
                    log("WARN", "documents_link", entry["folder_name"],
                        f"{len(matches)} {source} share this name — ambiguous, skipping")
        unresolved = still_unresolved

    for entry in unresolved:
        kind_label = "folder" if entry["item_type"] == ITEM_TYPE_FOLDER else "shared drive"
        where = (f"Shared Drive {drive_id}" if entry["item_type"] == ITEM_TYPE_FOLDER
                 else "the domain's shared drives")
        dump_path = dump_gdrive_config_row_html(page, base_url, entry["folder_name"])
        dump_note = f"row HTML dumped to {dump_path}" if dump_path else \
            "row HTML dump also failed — no matching row found"
        log("WARN", "documents_link", entry["folder_name"],
            f"no known Drive ID for this {kind_label} (item_id={entry['item_id']!r}), and no "
            f"exact name match found in {where} ({dump_note})")

    return (
        documents_url_by_group_id, linked_group_ids,
        google_file_id_by_group_id, item_type_by_group_id,
    )


# ── Step 1: ensure every eligible group has a Drive folder ────────────────────

def prompt_folder_choice_for_group(
    available: list[dict], taken: list[dict], folder_owner: dict[str, str],
) -> tuple[str, dict | None]:
    """Prompt the user to pick a candidate folder, create a new one, enter
    an existing folder's ID directly, or skip. Returns (action, folder)
    where action is "select", "create", "id", or "skip" (folder is None
    unless action == "select")."""
    if taken:
        print("  Already linked to a different group (not selectable):")
        for f in taken:
            owner = folder_owner.get(f["name"], "?")
            print(f"    {' / '.join(f['path'])}   (linked to group {owner})")

    if available:
        print("  Candidate folders:")
        for i, f in enumerate(available, start=1):
            tag = "" if f["match_kind"] == "strict" else " [weak: shared term only]"
            print(f"    {i}. {' / '.join(f['path'])}{tag}")
        prompt = (f"  Select folder [1-{len(available)}], 'c' to create a new folder, "
                  f"'i' to enter an existing folder's ID, Enter to skip, or 'q' to quit: ")
    else:
        print("  No candidate folders found.")
        prompt = ("  'c' to create a new folder, 'i' to enter an existing folder's ID, "
                   "Enter to skip, or 'q' to quit: ")

    while True:
        choice = input(prompt).strip()
        check_quit(choice)
        if choice == "":
            return "skip", None
        if choice.lower() == "c":
            return "create", None
        if choice.lower() == "i":
            return "id", None
        if available and choice.isdigit() and 1 <= int(choice) <= len(available):
            return "select", available[int(choice) - 1]
        print("  Invalid choice.")


def create_folder_for_group(
    drive_service, drive_id: str, group_kind: str, group_name: str, dry_run: bool
) -> tuple[str, str] | None:
    """Interactively create a new Drive folder for a group of this kind.
    Defaults to the group's own name if the user enters nothing. Returns
    (folder_id, folder_name), or None if skipped/failed."""
    raw_name = input(f"  Enter the new folder's name [{group_name}]: ").strip()
    check_quit(raw_name)
    if not raw_name:
        raw_name = group_name

    try:
        folder_name = folder_name_for_group_type(raw_name, group_kind)
    except ValueError as e:
        print(f"  ERROR: {e}")
        return None

    try:
        parent_id = parent_folder_id_for_group_type(drive_service, drive_id, group_kind)
    except ValueError as e:
        print(f"  ERROR: {e}")
        return None

    try:
        ensure_folder_name_available(drive_service, drive_id, parent_id, folder_name)
    except ValueError as e:
        print(f"  ERROR: {e}")
        return None

    if dry_run:
        print(f"  [dry-run] would create folder '{folder_name}'")
        return None

    folder_id = create_drive_folder(drive_service, folder_name, parent_id)
    print(f"  Created folder '{folder_name}' ({folder_id})")
    return folder_id, folder_name


def prompt_folder_id_for_group(drive_service) -> tuple[str, str] | None:
    """Ask the user for an existing Drive folder's ID directly. Returns
    (folder_id, folder_name), or None if skipped/invalid."""
    folder_id = input("  Enter the existing Drive folder's ID: ").strip()
    check_quit(folder_id)
    if not folder_id:
        print("  No ID entered; skipping.")
        return None

    folder = get_drive_folder_by_id(drive_service, folder_id)
    if folder is None:
        print(f"  ERROR: no folder found with ID {folder_id!r} (or it isn't a folder)")
        return None

    return folder["id"], folder["name"]


def ensure_group_folders(
    page, base_url: str, drive_service, drive_id: str,
    group_info: dict[str, dict], linked_group_ids: set[str],
    documents_url_by_group_id: dict[str, str], google_file_id_by_group_id: dict[str, str],
    item_type_by_group_id: dict[str, str],
    get_drive_folders: Callable[[], list[dict]], folder_owner: dict[str, str],
    folder_name_by_group_id: dict[str, str], dry_run: bool,
) -> None:
    """For every eligible group with no Drive folder, interactively find,
    create, or skip one. If resolved, links it on /gdrive/config with
    Content manager access.

    Only ever creates/links plain folders (never shared drives), so anything
    resolved here is recorded as ITEM_TYPE_FOLDER. Groups already linked to
    a shared drive are in linked_group_ids and so aren't offered a folder.

    Mutates linked_group_ids, documents_url_by_group_id,
    google_file_id_by_group_id, item_type_by_group_id, folder_owner, and
    folder_name_by_group_id in place. Google Group footers aren't touched
    here — they're synced
    separately in ensure_group_footers(), once every group's folder *and*
    mailing list state is final, since a footer link needs both a folder
    and a group email to be meaningful.
    """
    missing = [
        (gid, info) for gid, info in group_info.items()
        if info["kind"] in ELIGIBLE_KINDS and gid not in linked_group_ids
    ]
    missing.sort(key=lambda item: item[1]["name"].casefold())

    for group_id, info in missing:
        group_name = info["name"]
        kind = info["kind"]
        print(f"\nGroup '{group_name}' has no associated Drive folder.")

        if dry_run:
            print(f"  [dry-run] would search for/prompt for a Drive folder for '{group_name}'")
            log("INFO", "would_ensure_folder", f"{group_name} (id={group_id})")
            # ensure_email_lists() only visits foldered groups, and a dry run
            # links no folder, so report the missing mailing list here — a
            # real run would prompt for it once the folder is set up.
            if not info.get("list_name"):
                print(f"  Group '{group_name}' also has no mailing list configured.")
                print(f"  [dry-run] would then search for/prompt for a matching Google Group "
                      f"for '{group_name}'")
                log("INFO", "would_ensure_email_list", f"{group_name} (id={group_id})")
            continue

        matches = find_matching_folders(group_name, get_drive_folders())
        available = [f for f in matches if folder_owner.get(f["name"]) in (None, group_id)]
        taken = [f for f in matches if f not in available]

        action, chosen = prompt_folder_choice_for_group(available, taken, folder_owner)

        if action == "skip":
            log("INFO", "skip_folder", f"{group_name} (id={group_id})")
            continue

        if action == "create":
            result = create_folder_for_group(drive_service, drive_id, kind, group_name, dry_run)
            if result is None:
                continue
            folder_id, folder_name = result
        elif action == "id":
            result = prompt_folder_id_for_group(drive_service)
            if result is None:
                continue
            folder_id, folder_name = result
        else:
            folder_id, folder_name = chosen["id"], chosen["name"]

        item_id, err = create_gdrive_item(page, base_url, folder_id, dry_run=dry_run)
        if err:
            print(f"  ERROR: folder already in /gdrive/config or failed to link — {err}")
            log("ERROR", "link_folder", f"{group_name}: {folder_name} — {err}")
            continue

        ok = add_group_access_to_gdrive_item(page, base_url, item_id, group_name, dry_run)
        if not ok:
            print(f"  ERROR: folder linked, but failed to add '{group_name}' as Content manager")
            log("ERROR", "add_group_access", f"{group_name}: {folder_name}")

        linked_group_ids.add(group_id)
        documents_url_by_group_id[group_id] = gdrive_item_url(folder_id)
        google_file_id_by_group_id[group_id] = folder_id
        item_type_by_group_id[group_id] = ITEM_TYPE_FOLDER
        folder_owner[folder_name] = group_id
        folder_name_by_group_id[group_id] = folder_name
        print(f"  Linked '{folder_name}' to '{group_name}'.")
        log("INFO", "ensure_folder", f"{group_name} (id={group_id}) -> '{folder_name}' ({folder_id})")


# ── Step 2: ensure every eligible (foldered) group has a mailing list ─────────

def prompt_group_choice_for_email_list(matches: list[dict]) -> tuple[str, dict | None]:
    """Prompt to select an existing Google Group, create a new one, enter
    an existing group's address directly, or skip. Returns (action, group)
    where action is "select", "create", "address", or "skip" (group is
    None unless action == "select")."""
    if matches:
        print("  Candidate existing Google Groups:")
        for i, g in enumerate(matches, start=1):
            tag = "" if g["match_kind"] == "strict" else " [weak: shared term only]"
            print(f"    {i}. {g['name']} <{g['email']}>{tag}")
        prompt = (f"  Select group [1-{len(matches)}], 'c' to create a new group, "
                  f"'a' to enter an existing group's address, Enter to skip, or 'q' to quit: ")
    else:
        print("  No candidate Google Groups found.")
        prompt = ("  'c' to create a new group, 'a' to enter an existing group's address, "
                   "Enter to skip, or 'q' to quit: ")

    while True:
        choice = input(prompt).strip()
        check_quit(choice)
        if choice == "":
            return "skip", None
        if choice.lower() == "c":
            return "create", None
        if choice.lower() == "a":
            return "address", None
        if matches and choice.isdigit() and 1 <= int(choice) <= len(matches):
            return "select", matches[int(choice) - 1]
        print("  Invalid choice.")


def prompt_group_address_for_email_list(dir_service) -> dict | None:
    """Ask the user for an existing Google Group's email address directly.
    Returns the group dict ({'id', 'email', 'name'}), or None if
    skipped/invalid."""
    gemail = input("  Enter the existing Google Group's email address: ").strip()
    check_quit(gemail)
    if not gemail:
        print("  No address entered; skipping.")
        return None

    group = get_group_by_email(dir_service, gemail)
    if group is None:
        print(f"  ERROR: no Google Group found with address {gemail!r}")
        return None

    if not is_in_domain(group["email"]):
        print(f"  ERROR: {group['email']!r} is not a @{DOMAIN} address — "
              "Gather's mailing list field can only hold a local part, so a "
              "different-domain group can't be recorded correctly here.")
        return None

    return group


def ensure_email_lists(
    page, base_url: str, dir_service, settings_service,
    group_info: dict[str, dict], linked_group_ids: set[str],
    folder_name_by_group_id: dict[str, str], dry_run: bool,
) -> None:
    """For every eligible, foldered group with no mailing list configured,
    search existing Google Groups and prompt to select one or create a new
    one, then wire the result into Gather as the group's email list."""
    eligible = [
        (gid, info) for gid, info in group_info.items()
        if info["kind"] in ELIGIBLE_KINDS
        and gid in linked_group_ids
        and not info.get("list_name")
    ]
    eligible.sort(key=lambda item: item[1]["name"].casefold())
    if not eligible:
        return

    all_groups = None if dry_run else list_all_groups(dir_service)

    for group_id, info in eligible:
        group_name = info["name"]
        folder_name = folder_name_by_group_id.get(group_id)
        if not folder_name:
            log("WARN", "ensure_email_list", group_name, "no known folder name; skipping")
            continue

        print(f"\nGroup '{group_name}' has no mailing list configured.")

        if dry_run:
            print(f"  [dry-run] would search for/prompt for a matching Google Group for "
                  f"'{group_name}'")
            log("INFO", "would_ensure_email_list", f"{group_name} (id={group_id})")
            continue

        matches = find_matching_folders(group_name, all_groups)
        action, chosen = prompt_group_choice_for_email_list(matches)

        if action == "skip":
            log("INFO", "skip_email_list", f"{group_name} (id={group_id})")
            continue

        if action == "create":
            # An admin group's list ends in "Admins" even if its folder doesn't.
            list_name = (full_group_name(folder_name, info["kind"])
                         if info["kind"] == ADMIN_GROUP_KIND else folder_name)
            gemail = group_email(list_name)
            gdisplay = group_display_name(list_name)
            created = ensure_group_exists(dir_service, gemail, gdisplay)
            updates = ensure_group_settings(settings_service, gemail)
            log("INFO", "create_google_group",
                f"{gemail} {'created' if created else 'already existed'}; settings updates={updates}")
            email = gemail
        elif action == "address":
            group = prompt_group_address_for_email_list(dir_service)
            if group is None:
                continue
            email = group["email"]
        else:
            email = chosen["email"]

        list_local = email.split("@")[0]
        set_gather_group_email_list(page, base_url, group_id, list_local, DOMAIN, dry_run)
        info["list_name"] = list_local
        # Also record the domain just written: list_domain was read from
        # Gather's domain dropdown while no list existed, so it holds
        # whatever that dropdown defaulted to (not necessarily DOMAIN), which
        # would make gather_group_email() reject the new address and skip
        # this group's footer until the next run.
        info["list_domain"] = DOMAIN
        print(f"  Set mailing list for '{group_name}' to {email}")
        log("INFO", "ensure_email_list", f"{group_name} (id={group_id}) -> {email}")


# Group-settings enforced on every eligible group each run (in addition to
# REQUIRED_GROUP_SETTINGS, which is only applied when a group is first
# created): Conversation history on, and content moderation open to all
# members so any member can moderate content.
ENFORCED_GROUP_SETTINGS = {**CONVERSATION_HISTORY_SETTINGS, **MODERATION_SETTINGS}


def enforce_group_settings(
    settings_service, group_info: dict[str, dict], email_by_group_id: dict[str, str],
    dry_run: bool,
) -> None:
    """Apply ENFORCED_GROUP_SETTINGS (Conversation history + members-can-
    moderate-content) to every eligible group's Google Group — whether it
    was just created/matched this run or already had a mailing list from a
    previous run. Can't be folded into ensure_email_lists(): that function
    only ever visits groups with *no* mailing list configured yet, so a
    group that already has one would never be checked there.

    Groups with Availability = Everybody are an exception: their
    whoCanModerateContent setting is left untouched (only Conversation
    history is enforced), since members-can-moderate is meant for the closed
    circles/working groups, not community-wide lists.

    Takes the already-computed email_by_group_id (rather than deriving its
    own via gather_group_email()) so a group with no valid email isn't
    re-evaluated — and re-warned about — on top of the check already done
    when email_by_group_id was built.
    """
    eligible = [
        (gid, info, email_by_group_id[gid]) for gid, info in group_info.items()
        if info["kind"] in ELIGIBLE_KINDS and gid in email_by_group_id
    ]
    eligible.sort(key=lambda item: item[1]["name"].casefold())

    for group_id, info, email in eligible:
        group_name = info["name"]
        # Everybody groups keep their own whoCanModerateContent.
        settings = (
            CONVERSATION_HISTORY_SETTINGS if _is_everybody(info)
            else ENFORCED_GROUP_SETTINGS
        )

        if dry_run:
            updates = compute_group_settings_updates(settings_service, email, settings)
            if updates:
                print(f"[dry-run] '{group_name}' ({email}): would update settings {updates}")
                log("INFO", "would_update_group_settings", f"{group_name} ({email}): {updates}")
            continue

        updates = ensure_group_settings(settings_service, email, settings)
        if updates:
            print(f"Updated settings for '{group_name}' ({email}): {updates}")
            log("INFO", "group_settings", f"{group_name} ({email}): {updates}")


def demote_managers_to_members(
    dir_service, group_info: dict[str, dict], email_by_group_id: dict[str, str],
    dry_run: bool,
) -> None:
    """Set every eligible Google Group member currently holding the MANAGER
    role back to a regular MEMBER. OWNERs are left untouched (reserved for
    human admins); MEMBERs are already correct. This undoes any manager
    promotions (e.g. from the retired role-sync) and keeps membership flat —
    moderation is governed by the group's whoCanModerateContent setting, not
    by per-member roles.

    Groups with Availability = Everybody are skipped entirely — their
    members' roles are left exactly as they are.
    """
    eligible = [
        (gid, info, email_by_group_id[gid]) for gid, info in group_info.items()
        if info["kind"] in ELIGIBLE_KINDS and gid in email_by_group_id
        and not _is_everybody(info)
    ]
    eligible.sort(key=lambda item: item[1]["name"].casefold())

    for group_id, info, gemail in eligible:
        group_name = info["name"]
        for m in list_group_members(dir_service, gemail):
            if (m["role"] or "").upper() != "MANAGER":
                continue
            member_email = m["email"]
            if dry_run:
                print(f"[dry-run] '{group_name}' ({gemail}): would demote {member_email} MANAGER -> MEMBER")
                log("INFO", "would_demote_manager", f"{group_name}: {member_email}")
            else:
                set_member_role(dir_service, gemail, member_email, "MEMBER")
                print(f"  ~ role: '{group_name}' ({gemail}): {member_email} MANAGER -> MEMBER")
                log("INFO", "demote_manager", f"{group_name}: {member_email}")


# ── Step 2b: give each group a calendar and a Zoom room ───────────────────────

def ensure_group_meeting_rooms(
    dir_service, settings_service, calendar_service, zoom: ZoomClient,
    group_info: dict[str, dict],
    google_file_id_by_group_id: dict[str, str], email_by_group_id: dict[str, str],
    get_linked: Callable[[], LinkedResources], dry_run: bool,
    calendar_id_by_group_id: dict[str, str], room_by_group_id: dict[str, RoomLink | None],
    move_events: bool = False, created_calendar_group_ids: list[str] | None = None,
    announce_calendars: bool = False, everybody_groups: dict[str, dict] | None = None,
    full_calendar_names: bool = False,
) -> None:
    """Make sure every eligible group has a Google calendar and a Zoom
    meeting room (see util/meeting_rooms.py), recording them in
    calendar_id_by_group_id / room_by_group_id (mutated in place) for
    ensure_group_footers() to write into the footers. A group whose footer
    says "Zoom meeting: none" (a community calendar made without a room)
    gets no room, and is recorded in room_by_group_id as None.

    Calendars are named after the Gather group, or with full_calendar_names
    by the group's full name ("Technology Circle" for the circle
    "Technology"; full_group_name()). Without it, a calendar already named
    by the full name keeps that name.

    When a group's calendar is created, and for every group with
    move_events, offer to move its meetings from other calendars onto it
    (util/calendar_event_moves.py). Groups whose calendars are created (or
    would be, in a dry run), or every group with announce_calendars, are
    appended to created_calendar_group_ids, to be told about their calendar
    once their footers are written (announce_new_calendars()).

    The all-events calendar is shared view-only with the everybody groups:
    those in group_info, or everybody_groups ({group_id: info}, as from
    fetch_group_info()) if given, so a single-group run can share it too.

    Only groups that will get a footer — ones with both a Drive item and a
    mailing list — are covered, since the footer is the only record of
    which calendar and room are the group's; a calendar made for a group
    without one would be orphaned. Availability = Everybody groups are
    skipped. A dry run creates and changes nothing, and records only the
    links already in footers.

    Calendars are shared with each Google Group's primary address (the
    group's Gather mailing list may use an alias of it), which is what
    Google records in the calendar's sharing settings.

    Prints one status line per group, including the ones skipped and why,
    so a quiet run is clearly a run with nothing to fix.

    Raises QuitRequested if the user quits at a prompt; whatever was
    recorded by then still gets written to the footers.
    """
    eligible = []
    for gid, info in sorted(group_info.items(), key=lambda item: item[1]["name"].casefold()):
        if info["kind"] not in ELIGIBLE_KINDS:
            continue
        if _is_everybody(info):
            print(f"'{info['name']}': no calendar or Zoom room (an everybody group)")
        elif not email_by_group_id.get(gid):
            print(f"'{info['name']}': no calendar or Zoom room yet (no email list)")
        elif not google_file_id_by_group_id.get(gid):
            print(f"'{info['name']}': no calendar or Zoom room yet (no Drive folder)")
        else:
            eligible.append((gid, info))

    owned_calendars = functools.cache(lambda: list_owned_calendars(calendar_service))
    zoom_meetings = functools.cache(zoom.list_account_meetings)
    mover = EventMover(calendar_service, lambda: set(get_linked().calendars), dry_run=dry_run,
                       zoom_meetings=zoom_meetings, dir_service=dir_service)

    # The everybody groups' primary addresses (a Gather list may use an alias).
    if everybody_groups is None:
        everybody_groups = {gid: info for gid, info in group_info.items() if _is_everybody(info)}
        everybody_list_emails = {gid: email_by_group_id.get(gid) for gid in everybody_groups}
    else:
        everybody_list_emails = build_email_by_group_id(everybody_groups)
    everybody_emails = []
    for gid in everybody_groups:
        if everybody_list_emails.get(gid):
            google_group = get_group_by_email(dir_service, everybody_list_emails[gid])
            if google_group:
                everybody_emails.append(google_group["email"].lower())
    ensure_all_events_calendar(
        calendar_service, owned_calendars=owned_calendars, dry_run=dry_run,
        reader_groups=everybody_emails,
    )

    for group_id, info in eligible:
        group_name = info["name"]
        email = email_by_group_id[group_id]
        footer = settings_service.groups().get(groupUniqueId=email).execute().get(
            "customFooterText")
        google_group = get_group_by_email(dir_service, email)
        if google_group is None:
            log("WARN", "meeting_rooms", f"{group_name}: Google Group {email} not found")
            continue
        email = google_group["email"]
        created = []
        full_name = full_group_name(group_name, info["kind"])
        is_admin_group = info["kind"] == ADMIN_GROUP_KIND
        # An admin group's calendar and room, and the events moved onto it,
        # go by the calendar's name ("Community Meetings"), not the group's.
        name = calendar_name_for_group(group_name, info["kind"]) if is_admin_group else group_name
        if is_admin_group:
            calendar_name, other_names = name, ()
        elif full_calendar_names:
            calendar_name, other_names = full_name, ()
        else:
            calendar_name, other_names = group_name, (full_name,)
        calendar_id = ensure_group_calendar(
            calendar_service, name, email, parse_footer_calendar_id(footer),
            owned_calendars=owned_calendars, linked=get_linked, dry_run=dry_run,
            on_create=lambda: created.append(True),
            calendar_name=calendar_name, other_names=other_names,
        )
        if calendar_id:
            calendar_id_by_group_id[group_id] = calendar_id
        if (created or announce_calendars) and created_calendar_group_ids is not None:
            created_calendar_group_ids.append(group_id)
        if created or move_events:
            mover.offer(name, calendar_id, email)
        # A footer saying "Zoom meeting: none" (a community calendar made
        # with add_new_group.py --no-zoom) means no room, recorded as None.
        no_zoom = parse_footer_no_zoom(footer)
        if no_zoom:
            room = room_by_group_id[group_id] = None
        else:
            room = ensure_zoom_room(
                zoom, name, parse_footer_zoom_url(footer), email,
                meetings=zoom_meetings, linked=get_linked, dry_run=dry_run,
                events_using=lambda meeting_id: mover.events_using_meeting(name, meeting_id),
                events_note=None if created or move_events else MOVE_EVENTS_HINT,
                room_users=COMMUNITY_ROOM_USERS if is_admin_group else ROOM_USERS,
                topic_suffix=(COMMUNITY_ROOM_TOPIC_SUFFIX if is_admin_group
                              else ROOM_TOPIC_SUFFIX),
            )
            if room:
                room_by_group_id[group_id] = room
        role = group_calendar_role(calendar_service, calendar_id, email) if calendar_id else None
        restricted = role is not None and not group_can_edit(role)
        print(f"'{group_name}': {_meeting_rooms_status(calendar_id, room, restricted, no_zoom)}")


def announce_new_calendars(
    gmail_service, group_info: dict[str, dict], email_by_group_id: dict[str, str],
    created_calendar_group_ids: list[str], calendar_id_by_group_id: dict[str, str],
    room_by_group_id: dict[str, RoomLink | None], dry_run: bool, draft: bool = False,
    audience_by_group_id: dict[str, str] | None = None,
) -> None:
    """Email each group whose calendar this run created about its calendar
    and Zoom room (util/calendar_announcement.py), at its list address, or
    with draft, open the email as a draft in the user's mail program.
    Only groups whose footer now links both are emailed, since the message
    points to the footer's links (the user may have quit before the room
    was made); a dry run says who would be. The email names the group by
    its full name ("Membership Circle" for the circle "Membership"). A
    community-wide calendar's admin group (one with an audience in
    audience_by_group_id, from ensure_group_footers()) gets the admins'
    version, naming the calendar."""
    audience_by_group_id = audience_by_group_id or {}
    for group_id in created_calendar_group_ids:
        if dry_run or (group_id in calendar_id_by_group_id and group_id in room_by_group_id):
            info = group_info[group_id]
            audience = audience_by_group_id.get(group_id)
            if info["kind"] == ADMIN_GROUP_KIND and not audience:
                audience = COMMUNITY_CALENDAR_AUDIENCE
            name = (calendar_name_for_group(info["name"], info["kind"])
                    if info["kind"] == ADMIN_GROUP_KIND
                    else full_group_name(info["name"], info["kind"]))
            # A room recorded as None: its footer says it has none.
            zoom = not (group_id in room_by_group_id and room_by_group_id[group_id] is None)
            announce_calendar(gmail_service, name,
                              email_by_group_id[group_id],
                              calendar_id_by_group_id.get(group_id), dry_run, draft, audience,
                              zoom)


def _meeting_rooms_status(
    calendar_id: str | None, room: RoomLink | None, restricted: bool = False,
    no_zoom: bool = False,
) -> str:
    """Status line text for a group after ensure_group_meeting_rooms(); a
    missing calendar or room only happens in a dry run that would create
    it. restricted marks a calendar whose group can't edit it (only some
    members were given edit access by hand); no_zoom, one whose footer says
    it has no Zoom room."""
    calendar = "calendar (members can view, not edit)" if restricted else "calendar"
    if no_zoom:
        return (f"{calendar} in place" if calendar_id else "calendar would be created") + \
            "; no Zoom room (its footer says none)"
    if calendar_id and room:
        return f"{calendar} and Zoom room in place"
    return "; ".join([
        f"{calendar} in place" if calendar_id else "calendar would be created",
        "Zoom room in place" if room else "Zoom room would be created",
    ])


# ── Step 3: keep each Google Group's footer link in sync with Gather ──────────

def ensure_group_footers(
    settings_service, base_url: str, group_info: dict[str, dict],
    google_file_id_by_group_id: dict[str, str], item_type_by_group_id: dict[str, str],
    email_by_group_id: dict[str, str], dry_run: bool,
    calendar_id_by_group_id: dict[str, str] | None = None,
    room_by_group_id: dict[str, RoomLink | None] | None = None,
    audience_by_group_id: dict[str, str] | None = None,
    also_invite_by_group_id: dict[str, list[str]] | None = None,
) -> None:
    """Keep each eligible Google Group's custom footer in sync with
    Gather's own state: for every eligible group that currently has both a
    linked Drive item (folder or shared drive) and a configured mailing
    list, that pairing implies one footer link block (see
    util/google_group_footer.py), added or updated to match — labeled as a
    folder or shared-drive link per item_type_by_group_id.
    groups_drive_sync.gs reads this footer to know which item, and which
    permission role, to sync a group's membership from.

    A footer is only ever added/updated here, never blanked out — a group
    Gather can't currently derive a pairing for is left alone, and any
    other footer content a human wrote is preserved regardless.

    calendar_id_by_group_id / room_by_group_id (from
    ensure_group_meeting_rooms()) give the calendar and Zoom links; a group
    missing from them keeps whatever calendar/Zoom link its footer has.

    A community-wide calendar's admin group's footer also links the host
    key doc (COMMUNITY_HOST_KEY_DOC_URL) and the admins' FAQ
    (ADMIN_FAQ_URL), and names the calendar's audience:
    the one it already names, or
    COMMUNITY_CALENDAR_AUDIENCE. Each admin group's is recorded in
    audience_by_group_id (mutated in place), for announce_new_calendars().
    Its "Also invite" addresses are kept, or replaced by those in
    also_invite_by_group_id ([] removing them).
    """
    calendar_id_by_group_id = calendar_id_by_group_id or {}
    room_by_group_id = room_by_group_id or {}
    if audience_by_group_id is None:
        audience_by_group_id = {}
    eligible = [
        (gid, info) for gid, info in group_info.items()
        if info["kind"] in ELIGIBLE_KINDS
        and email_by_group_id.get(gid)
        and google_file_id_by_group_id.get(gid)
    ]
    eligible.sort(key=lambda item: item[1]["name"].casefold())

    for group_id, info in eligible:
        group_name = info["name"]
        email = email_by_group_id[group_id]
        item_id = google_file_id_by_group_id[group_id]
        item_type = item_type_by_group_id.get(group_id, ITEM_TYPE_FOLDER)

        room = room_by_group_id.get(group_id)
        current = settings_service.groups().get(groupUniqueId=email).execute()
        audience = host_key_url = faq_url = None
        if info["kind"] == ADMIN_GROUP_KIND:
            faq_url = ADMIN_FAQ_URL or None
            audience = (parse_footer_audience(current.get("customFooterText"))
                        or COMMUNITY_CALENDAR_AUDIENCE)
            audience_by_group_id[group_id] = audience
            if not parse_footer_no_zoom(current.get("customFooterText")):
                host_key_url = COMMUNITY_HOST_KEY_DOC_URL
        updates = footer_updates(
            current, group_id, item_id, base_url, group_name, item_type,
            calendar_id_by_group_id.get(group_id),
            room.join_url if room else None, room.passcode if room else None,
            audience, host_key_url, None,
            (also_invite_by_group_id or {}).get(group_id), faq_url,
        )
        if not updates:
            continue
        change = describe_footer_updates(current.get("customFooterText"), updates)

        if dry_run:
            print(f"[dry-run] '{group_name}' ({email}): would update footer: {change}")
            log("INFO", "would_update_footer", f"{group_name} ({email}): {change}")
            continue

        settings_service.groups().update(groupUniqueId=email, body=updates).execute()
        print(f"  ~ footer: '{group_name}' ({email}): {change}")
        log("INFO", "update_footer", f"{group_name} ({email}): {change}")


# ── Main ──────────────────────────────────────────────────────────────────────

def ensure_agenda_docs(drive_service, group_info: dict[str, dict],
                       email_by_group_id: dict[str, str],
                       google_file_id_by_group_id: dict[str, str], dry_run: bool) -> None:
    """Give every circle and working group (not everybody groups) that has a
    Drive item and an email list an agenda doc, labelled for the
    circle_agendas Apps Script to build (see util/circle_agenda_docs.py)."""
    for group_id, info in group_info.items():
        email = email_by_group_id.get(group_id)
        item_id = google_file_id_by_group_id.get(group_id)
        if info["kind"] not in AGENDA_KINDS or _is_everybody(info) or not email or not item_id:
            continue
        try:
            ensure_agenda_doc(drive_service, email, info["name"], item_id, dry_run)
        except Exception as e:
            log("ERROR", "agenda_doc", f"{info['name']}: {e}")


def main(base_url: str, email: str, password: str, dry_run: bool,
         credentials_path: str, drive_id: str, group_prefix: str | None = None,
         move_events: bool = False, announce_calendars: bool = False,
         share_all_events: bool = False, full_calendar_names: bool = False,
         draft_email: bool = False, agenda_docs: bool = False,
         also_invite: list[str] | None = None):
    base_url = base_url.rstrip("/")
    init_log()
    log("INFO", "start", f"base_url={base_url} dry_run={dry_run} group={group_prefix!r}")

    creds = get_credentials(credentials_path)
    drive_service = build("drive", "v3", credentials=creds)
    dir_service = build("admin", "directory_v1", credentials=creds)
    settings_service = build("groupssettings", "v1", credentials=creds)
    calendar_service = build("calendar", "v3", credentials=creds)
    gmail_service = build("gmail", "v1", credentials=creds)
    check_calendar_owner(calendar_service)
    zoom = ZoomClient(**load_zoom_credentials())

    with sync_playwright() as pw:
        browser = launch_browser(pw)
        page = browser.new_page()

        try:
            login(page, base_url, email, password)
        except RuntimeError as e:
            log("ERROR", "login", str(e))
            close_log()
            browser.close()
            sys.exit(1)

        # Members' names, for the circle agenda docs' attendance lists.
        publish_member_names(
            drive_service, build_member_names(fetch_all_gather_users(page, base_url)), dry_run)

        # Single-group mode (-g): target_id is that group, and group_info
        # holds only it. Otherwise target_id is None and every group is
        # processed. everybody_groups is set only to share the all-events
        # calendar from a single-group run (--share-all-events).
        everybody_groups = None
        if group_prefix:
            try:
                group_info = fetch_single_group_info(page, base_url, group_prefix)
            except ValueError as e:
                log("ERROR", "resolve_group", str(e))
                close_log()
                browser.close()
                sys.exit(f"Error: {e}")
            target_id = next(iter(group_info))
            target = group_info[target_id]
            print(f"Resolved '{group_prefix}' → '{target['name']}' (id={target_id})")
            if share_all_events:
                print("Reading every group, to find the everybody groups to share the "
                      "all-events calendar with…")
                everybody_groups = {gid: info for gid, info
                                    in fetch_group_info(page, base_url)[0].items()
                                    if _is_everybody(info)}
            if also_invite is not None and target["kind"] != ADMIN_GROUP_KIND:
                close_log()
                browser.close()
                sys.exit(f"Error: --also-invite only applies to a community calendar's admin "
                         f"group, and '{target['name']}' is of kind {target['kind']!r}.")
            if target["kind"] not in ELIGIBLE_KINDS:
                log("WARN", "resolve_group",
                    f"'{target['name']}' is of kind {target['kind']!r}, not one of "
                    f"{sorted(ELIGIBLE_KINDS)} — its Google setup will be left alone")
        else:
            group_info = fetch_group_info(page, base_url)[0]
            target_id = None

        # Fetched on first use only — a single-group run often needs neither.
        @functools.cache
        def get_drive_folders() -> list[dict]:
            log("INFO", "walk_drive", f"Walking folder tree of Shared Drive {drive_id}…")
            folders = walk_drive_folders(drive_service, drive_id)
            log("INFO", "walk_drive", f"{len(folders)} folder(s) found")
            return folders

        @functools.cache
        def get_shared_drives() -> list[dict]:
            drives = list_shared_drives(drive_service)
            log("INFO", "list_shared_drives", f"{len(drives)} shared drive(s) found")
            return drives

        checked_email_ids: set[str] = set()
        email_by_group_id = build_email_by_group_id(group_info, checked_email_ids)

        all_config_entries = scrape_gdrive_config(page, base_url)
        # Every linked item counts as taken, extra links included.
        folder_owner = {e["folder_name"]: e["group_id"] for e in all_config_entries}
        config_entries = choose_config_entries(
            all_config_entries, settings_service, email_by_group_id, target_id)
        folder_name_by_group_id = {e["group_id"]: e["folder_name"] for e in config_entries}

        (documents_url_by_group_id, linked_group_ids,
         google_file_id_by_group_id, item_type_by_group_id) = (
            fetch_documents_url_by_group_id(
                page, base_url, drive_id,
                [e for e in config_entries if target_id is None or e["group_id"] == target_id],
                get_drive_folders, get_shared_drives, settings_service, email_by_group_id,
            )
        )

        quit_requested = False

        # Step 1: ensure every eligible group has a Drive folder.
        try:
            ensure_group_folders(
                page, base_url, drive_service, drive_id, group_info, linked_group_ids,
                documents_url_by_group_id, google_file_id_by_group_id, item_type_by_group_id,
                get_drive_folders, folder_owner, folder_name_by_group_id, dry_run,
            )
        except QuitScript:
            quit_requested = True
            print("\nQuit requested — skipping remaining steps and saving progress so far.")
            log("INFO", "quit", "User quit during the Drive folder step")

        # Step 2: ensure every eligible, now-foldered group has a mailing list.
        if not quit_requested:
            try:
                ensure_email_lists(
                    page, base_url, dir_service, settings_service, group_info, linked_group_ids,
                    folder_name_by_group_id, dry_run,
                )
            except QuitScript:
                quit_requested = True
                print("\nQuit requested — skipping remaining steps and saving progress so far.")
                log("INFO", "quit", "User quit during the mailing list step")

        # Pick up any mailing lists newly assigned by ensure_email_lists() above
        # (checked_email_ids keeps this from re-deriving/re-warning about groups
        # already evaluated before Step 1).
        email_by_group_id.update(build_email_by_group_id(group_info, checked_email_ids))

        # Enforce per-group settings (Conversation history on, content
        # moderation open to all members) on every eligible group's Google
        # Group, whether it was just newly associated above or already had one.
        enforce_group_settings(settings_service, group_info, email_by_group_id, dry_run)

        # Demote any lingering MANAGER members back to regular MEMBER — roles
        # aren't used for anything (moderation is governed by the group
        # setting above), so membership is kept flat.
        demote_managers_to_members(dir_service, group_info, email_by_group_id, dry_run)

        # Step 2b: give each group a calendar and a Zoom room.
        calendar_id_by_group_id: dict[str, str] = {}
        room_by_group_id: dict[str, RoomLink | None] = {}
        created_calendar_group_ids: list[str] = []
        if not quit_requested:
            get_linked = functools.cache(
                lambda: find_linked_resources(dir_service, settings_service))
            try:
                ensure_group_meeting_rooms(
                    dir_service, settings_service, calendar_service, zoom, group_info,
                    google_file_id_by_group_id, email_by_group_id, get_linked, dry_run,
                    calendar_id_by_group_id, room_by_group_id, move_events,
                    created_calendar_group_ids, announce_calendars, everybody_groups,
                    full_calendar_names,
                )
            except QuitRequested:
                quit_requested = True
                print("\nQuit requested — skipping remaining steps and saving progress so far.")
                log("INFO", "quit", "User quit during the calendar/Zoom room step")

        # Step 3: keep each Google Group's footer links in sync with Gather.
        audience_by_group_id: dict[str, str] = {}
        ensure_group_footers(
            settings_service, base_url, group_info, google_file_id_by_group_id,
            item_type_by_group_id, email_by_group_id, dry_run,
            calendar_id_by_group_id, room_by_group_id, audience_by_group_id,
            {target_id: also_invite} if also_invite is not None else None,
        )

        # Step 3b: tell groups about their new calendars, now that their
        # footers link them.
        announce_new_calendars(gmail_service, group_info, email_by_group_id,
                               created_calendar_group_ids, calendar_id_by_group_id,
                               room_by_group_id, dry_run, draft_email, audience_by_group_id)

        if not quit_requested and agenda_docs:
            ensure_agenda_docs(drive_service, group_info, email_by_group_id,
                               google_file_id_by_group_id, dry_run)

        browser.close()

    close_log()


def cli():
    parser = argparse.ArgumentParser(
        description="Sync Google Drive folders, Groups, calendars, Zoom rooms, and agenda "
                    "docs with the current /groups list",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        add_help=False,
    )
    optional = parser.add_argument_group("optional arguments")
    one_group = parser.add_argument_group("options for one group (with -g)")
    optional.add_argument("-h", "--help", action="help", help="Show this help message and exit")
    optional.add_argument(
        "-n", "--dry-run", action="store_true",
        help="Log what would change without changing anything",
    )
    optional.add_argument(
        "-q", "--quiet", action="store_true",
        help="With -n, show only what would change, and any warnings and errors (the "
             "log file still gets everything)",
    )
    optional.add_argument(
        "-g", "--group", metavar="PREFIX",
        help="Process only the Gather group whose name starts with this prefix, "
             "or whose acronym it is ('clc' for Community Life Circle; "
             "case-insensitive; must match exactly one group)",
    )
    optional.add_argument(
        "-m", "--move-events", action="store_true",
        help="For each group, offer to copy its meetings from other calendars to its own "
             "calendar and delete them there (always offered for a newly created calendar)",
    )
    optional.add_argument(
        "--announce-calendar", action="store_true",
        help="Email each group's list about its calendar and Zoom room even if the calendar "
             "already existed (always sent for a newly created calendar). With -g, just "
             "that group's; without it, asks first, since that emails every group",
    )
    optional.add_argument(
        "-a", "--agenda-docs", action="store_true",
        help="Give each circle and working group without one an agenda doc, for the "
             "circle_agendas Apps Script to build (with -g, just that group)",
    )
    one_group.add_argument(
        "--share-all-events", action="store_true",
        help="Also share the all-events calendar with the everybody groups, as a "
             "full run does (reads every group from Gather to find them)",
    )
    one_group.add_argument(
        "-e", "--email-draft", action="store_true",
        help="Open the email about the group's calendar and Zoom room as a draft in "
             "your mail program, for you to review and send, instead of sending it from "
             "admin@ (it's plain text, with no Reply-To)",
    )
    one_group.add_argument(
        "-f", "--full-calendar-name", action="store_true",
        help="Name the group's calendar by its full name, ending with its type "
             "(\"Technology Circle\", \"Garden Working Group\"), creating or renaming it "
             "so; later runs leave that name as it is",
    )
    one_group.add_argument(
        "-I", "--also-invite", metavar="ADDRESSES", action="append", default=None,
        help="For a community calendar's admin group: replace the more addresses "
             f"(any domain; just the name for @{DOMAIN}) that every event on its "
             "calendar invites along with its audience, but doesn't remind; separate "
             "several with commas, or give the option again; 'none' removes them. Its "
             "upcoming events are rechecked within the hour",
    )
    args = parser.parse_args()

    also_invite = None
    if args.also_invite:
        if not args.group:
            parser.error("--also-invite needs -g")
        try:
            also_invite = also_invite_addresses(args.also_invite)
        except ValueError as e:
            parser.error(f"--also-invite: {e}")
    if args.full_calendar_name and not args.group:
        parser.error("--full-calendar-name needs -g")
    if args.email_draft and not args.group:
        parser.error("--email-draft needs -g")
    if args.quiet and not args.dry_run:
        parser.error("--quiet needs -n")

    if args.announce_calendar and not args.group and not args.dry_run:
        answer = input("--announce-calendar without -g emails every group's list. "
                       "Continue? [y/N]: ").strip().lower()
        if answer not in ("y", "yes"):
            sys.exit("Stopped; nothing was changed.")

    if not DEFAULT_CLIENT_SECRETS_PATH.exists():
        sys.exit(
            f"Error: credentials file not found: {DEFAULT_CLIENT_SECRETS_PATH}\n"
            "Download a Desktop OAuth 2.0 client JSON from Google Cloud Console."
        )

    email, password = load_credentials()
    with changes_only_output() if args.quiet else contextlib.nullcontext():
        main(GATHER_BASE_URL, email, password, args.dry_run, str(DEFAULT_CLIENT_SECRETS_PATH),
             DEFAULT_DRIVE_ID, args.group, args.move_events, args.announce_calendar,
             args.share_all_events, args.full_calendar_name, args.email_draft,
             args.agenda_docs, also_invite)


if __name__ == "__main__":
    cli()
