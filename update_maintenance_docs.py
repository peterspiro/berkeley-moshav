#!/usr/bin/env python3
"""
Writes the maintenance tracker's two Google Docs from their sources in
maintenance_tracker/pages/, with their links filled in:

    maintenance-tracker-start-here.md   "Maintenance tracker: start here",
                                        for the circle
    maintenance-tracker-members-page.md "Building maintenance", for members

The two Docs are in the same folder, the circle's folder in the Shared
Drive, which every member can open.

The pages' sources are in the repo, which is public, so their links, names,
and numbers aren't: each is a placeholder, such as [[status-page]], filled
in from the maintenance tracker's base:

    [[base]]          the base's own link
    [[coordinator]]   the first name ("Dana", from the Name "Dana S") of
                      the person ticked as Coordinator in People
    [[update-links]]  a list of the circle's members (Circle member ticked
                      in People), each name a link to that person's own
                      "Log an update" form: their Update form link, which
                      the maintenance_tracker Apps Script writes
    [[members-page]]  the members' Doc's link (on the start-here page)
    [[status-page]]   and every other key: the Value of the row in the
                      Links table whose Name makes that key, lowercased with
                      hyphens for spaces ("Status page"). A link to a
                      request on an interface page, as the Triage view and
                      Requests page rows hold, is made the page's own

The Links table is also where the maintenance_tracker Apps Script finds the
forms' and the status page's links, so each link is kept in one place.

This script replaces each Doc's whole contents with the result, so nothing
is ever edited in the Docs by hand: a change made there is lost the next
time this runs. The Docs keep their addresses and their sharing. It stops,
changing nothing, if a placeholder has no value, if People has no
coordinator, or more than one, or if no circle member has an Update form
link yet. Run it again when the circle's members change.

The Docs are found by their titles, wherever admin@ can see them, so no ID
is kept in the repo. Make the start-here Doc once, by hand, as an empty
Google Doc with its title in the circle's folder; the script makes the
members' Doc, if there isn't one, in the same folder.

Lines wrapped in the sources are joined before the Docs are written, so
each paragraph and list item is one paragraph in a Doc. Each Doc is then
set to pageless (continuous scroll, with no page breaks), which needs the
Google Docs API enabled as well as Drive.

It reads the test base, "Building Maintenance (test)", which holds the
demo data (see maintenance_demo.py), unless given --real, which reads
"Building Maintenance". Until the real base is set up, the Docs link to
the test base, and say so: text the sources wrap in {{trial: …}} (a notice
under the title that the links open a test copy, and a few words elsewhere)
is kept when the test base is read, and left out with --real.

Requires the Airtable token in airtable_credentials, and Google
credentials, as for the repo's other Google scripts (see README.md,
"Setup").

Usage:
    python update_maintenance_docs.py -n
    python update_maintenance_docs.py
    python update_maintenance_docs.py --real
"""

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PAGES = ROOT / "maintenance_tracker" / "pages"
START_HERE_SOURCE = PAGES / "maintenance-tracker-start-here.md"
START_HERE_TITLE = "Maintenance tracker: start here"
MEMBERS_SOURCE = PAGES / "maintenance-tracker-members-page.md"
MEMBERS_TITLE = "Building maintenance"
DOC_MIME = "application/vnd.google-apps.document"
UPLOAD_MIME = "text/markdown"
PLACEHOLDER = re.compile(r"\[\[([^\[\]]+)\]\]")
REQUEST_IN_LINK = re.compile(r"([?&])[^?&=#]+=rec[A-Za-z0-9]{14}(?![A-Za-z0-9])(&?)")
TRIAL = re.compile(r"\{\{trial:(.*?)\}\}", re.DOTALL)


def placeholders(text: str) -> list[str]:
    """The keys of the page's placeholders, in order of first use."""
    return list(dict.fromkeys(m.strip() for m in PLACEHOLDER.findall(text)))


def link_key(name: str) -> str:
    """A Links row's key, from its Name, as the Apps Script's linkKey makes
    it: "Request form" is "request-form"."""
    return re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")


def base_values(base_id: str, people: list[dict], links: list[dict]) -> dict[str, str]:
    """What the placeholders can be filled with, from the base: its link,
    its coordinator, the circle's members' own links to the update form,
    and each Links row that has a Value. Raises ValueError unless exactly
    one person (not moved out) is ticked as Coordinator, or if no circle
    member has an Update form link."""
    coordinators = [p["fields"] for p in people
                    if p["fields"].get("Coordinator") and not p["fields"].get("Moved out")]
    if len(coordinators) != 1:
        raise ValueError(f"Expected one person ticked as Coordinator in People; found {len(coordinators)}.")
    values = {}
    for row in links:
        key, value = link_key(row["fields"].get("Name")), str(row["fields"].get("Value") or "").strip()
        if key and value:
            values[key] = page_link(value)
    values["base"] = f"https://airtable.com/{base_id}"
    values["coordinator"] = (coordinators[0].get("Name") or "").split(" ")[0]
    values["update-links"], _ = update_links(people)
    if not values["update-links"]:
        raise ValueError("No one ticked as Circle member in People has an Update form link. The "
                         "maintenance_tracker Apps Script writes them (run writeFormLinks).")
    return values


def page_link(url: str) -> str:
    """An interface page's address, from that of a request on it, as the
    Apps Script's pageLink makes it: without the parameter naming the
    request. Anything else is returned as it is."""
    return REQUEST_IN_LINK.sub(lambda m: m.group(1) if m.group(2) else "", url)


def trial_text(text: str, real: bool) -> str:
    """The page with each {{trial:…}} replaced by the text inside it, or,
    for the real base, by nothing; a paragraph left empty goes too."""
    text = TRIAL.sub("" if real else lambda m: m.group(1), text)
    return re.sub(r"\n{3,}", "\n\n", text)


def update_links(people: list[dict]) -> tuple[str, list[str]]:
    """The circle's members' own links to the "Log an update" form, as a
    Markdown list in order of name ("- [Dana S](https://…)"), and the names
    of the circle's members who have no link yet. Leaves out anyone who's
    moved out."""
    circle = sorted((p["fields"] for p in people
                     if p["fields"].get("Circle member") and not p["fields"].get("Moved out")),
                    key=lambda f: str(f.get("Name") or "").casefold())
    items = [f"- [{f.get('Name')}]({f['Update form link'].strip()})"
             for f in circle if str(f.get("Update form link") or "").strip()]
    missing = [str(f.get("Name") or "") for f in circle if not str(f.get("Update form link") or "").strip()]
    return "\n".join(items), missing


def fill(text: str, links: dict[str, str]) -> str:
    """The page with each placeholder replaced by its value. Raises
    KeyError listing the placeholders that have none."""
    missing = [k for k in placeholders(text) if k not in links]
    if missing:
        raise KeyError(missing)
    return PLACEHOLDER.sub(lambda m: links[m.group(1).strip()], text)


def join_wrapped_lines(text: str) -> str:
    """The Markdown with each paragraph and list item on one line: a line is
    joined to the one before it unless either is blank, a heading, or a
    table row, or it starts a list item."""
    out = []
    for line in text.split("\n"):
        starts_block = (not line.strip() or line.startswith("#") or line.lstrip().startswith("|")
                        or re.match(r"\s*([-*+]|\d+\.)\s", line))
        before = out[-1] if out else ""
        if out and before.strip() and not before.startswith("#") and not before.lstrip().startswith("|") \
                and not starts_block:
            out[-1] = before.rstrip() + " " + line.strip()
        else:
            out.append(line)
    return "\n".join(out)


def pageless_request() -> dict:
    """The Docs API batchUpdate body that makes a Doc pageless."""
    return {"requests": [{"updateDocumentStyle": {
        "documentStyle": {"documentFormat": {"documentMode": "PAGELESS"}},
        "fields": "documentFormat"}}]}


def docs_query(title: str, folder: str | None = None) -> str:
    """The Drive query for the Google Docs titled `title`, in `folder` if
    it's given."""
    quoted = title.replace("\\", "\\\\").replace("'", "\\'")
    query = f"name = '{quoted}' and mimeType = '{DOC_MIME}' and trashed = false"
    return query + (f" and '{folder}' in parents" if folder else "")


def find_docs(drive, title: str, folder: str | None = None) -> list[dict]:
    """The Google Docs titled `title` that admin@ can see, in `folder` if
    it's given."""
    return drive.files().list(
        q=docs_query(title, folder),
        corpora="allDrives", includeItemsFromAllDrives=True, supportsAllDrives=True,
        fields="files(id, name, webViewLink, parents)").execute().get("files", [])


def render(source: Path, values: dict[str, str], real: bool) -> str:
    """A page's source, ready to upload: its trial text kept or left out,
    its placeholders filled, and its wrapped lines joined. Raises KeyError,
    as fill does."""
    return join_wrapped_lines(fill(trial_text(source.read_text(), real), values))


def main() -> None:
    from maintenance_base import REAL_BASE, TEST_BASE
    from util.airtable import Airtable, AirtableError
    from util.credentials import load_airtable_token
    from util.google_group_utils import DEFAULT_CLIENT_SECRETS_PATH

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-n", "--dry-run", action="store_true",
                        help="print what would be written, and change nothing")
    parser.add_argument("--real", action="store_true",
                        help=f"read {REAL_BASE!r} instead of {TEST_BASE!r}")
    args = parser.parse_args()

    airtable = Airtable(load_airtable_token())
    try:
        base = airtable.find_base(REAL_BASE if args.real else TEST_BASE)
        people = airtable.list_records(
            base, "People", ["Name", "Coordinator", "Circle member", "Moved out", "Update form link"])
        values = base_values(base, people, airtable.list_records(base, "Links"))
    except (AirtableError, ValueError) as e:
        sys.exit(f"Error: {e}")
    # Check both pages before writing either; the members' Doc's link isn't known until it's found.
    missing = []
    for source in (MEMBERS_SOURCE, START_HERE_SOURCE):
        try:
            render(source, values | {"members-page": ""}, args.real)
        except KeyError as e:
            missing += [k for k in e.args[0] if k not in missing]
    if missing:
        sys.exit("Error: these have no value: " + ", ".join(missing) +
                 ". Fill in each one's Value in the base's Links table, adding a row if it has none "
                 "(Name \"Status page\" for status-page).")
    members_page = render(MEMBERS_SOURCE, values, args.real)

    without_link = update_links(people)[1]
    if without_link:
        print("Left out, having no Update form link yet (the Apps Script's writeFormLinks writes them): "
              + ", ".join(without_link), file=sys.stderr)

    from googleapiclient.discovery import build
    from googleapiclient.http import MediaInMemoryUpload
    from util.google_group_utils import get_credentials

    credentials = get_credentials(str(DEFAULT_CLIENT_SECRETS_PATH))
    drive = build("drive", "v3", credentials=credentials)
    start_here = find_docs(drive, START_HERE_TITLE)
    if len(start_here) != 1:
        sys.exit(f"Error: expected one Google Doc titled {START_HERE_TITLE!r}; found {len(start_here)}. "
                 "Make it by hand, as an empty Google Doc in the circle's folder.")
    [start_here] = start_here
    # "Building maintenance" could be any Doc's title, so the members' Doc is looked for only beside it.
    members = find_docs(drive, MEMBERS_TITLE, start_here["parents"][0])
    if len(members) > 1:
        sys.exit(f"Error: expected at most one Google Doc titled {MEMBERS_TITLE!r} in the folder of "
                 f"{start_here['webViewLink']}; found {len(members)}.")
    imports = drive.about().get(fields="importFormats").execute().get("importFormats", {})
    if DOC_MIME not in imports.get(UPLOAD_MIME, []):
        sys.exit(f"Error: Google Drive doesn't convert {UPLOAD_MIME} into Google Docs.")

    if args.dry_run:
        where = (f"replace the contents of {members[0]['webViewLink']}" if members
                 else f"create {MEMBERS_TITLE!r} in the folder of {start_here['webViewLink']}")
        print(f"Would {where} with:\n\n{members_page}\n")
        link = members[0]["webViewLink"] if members else "(the new Doc's link)"
        print(f"Would replace the contents of {start_here['webViewLink']} with:\n")
        print(render(START_HERE_SOURCE, values | {"members-page": link}, args.real))
        return

    docs = build("docs", "v1", credentials=credentials)

    def upload(text):
        return MediaInMemoryUpload(text.encode(), mimetype=UPLOAD_MIME)

    def make_pageless(doc):
        docs.documents().batchUpdate(documentId=doc["id"], body=pageless_request()).execute()

    if members:
        [member_doc] = members
        drive.files().update(fileId=member_doc["id"], supportsAllDrives=True,
                             media_body=upload(members_page)).execute()
        print(f"Updated {member_doc['webViewLink']}")
    else:
        member_doc = drive.files().create(
            body={"name": MEMBERS_TITLE, "mimeType": DOC_MIME, "parents": start_here["parents"]},
            media_body=upload(members_page), supportsAllDrives=True, fields="id, webViewLink").execute()
        print(f"Created {member_doc['webViewLink']}")
    make_pageless(member_doc)

    start_page = render(START_HERE_SOURCE, values | {"members-page": member_doc["webViewLink"]}, args.real)
    drive.files().update(fileId=start_here["id"], supportsAllDrives=True,
                         media_body=upload(start_page)).execute()
    make_pageless(start_here)
    print(f"Updated {start_here['webViewLink']}")


if __name__ == "__main__":
    main()
