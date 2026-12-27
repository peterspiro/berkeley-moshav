# Plan: Circle agenda docs

A Google Doc for each circle holding its meetings' agendas, based loosely on
Sociocracy For All's "Session Circle Agenda" template (a starting point
only; the design is expected to diverge from it), with scripts doing the
arithmetic and the setting up. There's each circle's doc, built from a
blank doc by `circle_agendas/build_template.gs`; the web app
(`circle_agendas/web_app.gs`), whose links add the circle's next meeting
from its calendar, and, in each meeting, add an agenda item and update the
times (`circle_agendas/meetings.gs`, with `circle_agendas/circles.gs`
finding the circle); the time arithmetic in
`circle_agendas/agenda_rules.gs`; and the tests, run before any of it was
built, in `archive/circle_agendas/agenda_probe.gs`.

A new meeting is the first event on the circle's calendar after the day of
the newest meeting in the doc (or after now, if there's none), so no
meeting is added twice, and clicking again adds the one after.

Next: rolling out a doc for every circle and working group, and a guide
for facilitators and secretaries; see "Future work" for the rest.

## Docs are built from code

Each doc is built from a blank doc entirely by
`circle_agendas/build_template.gs`, not copied from a template doc and
edited, so it owes nothing to the doc it was modelled on. Every change to
the layout is a change to that file. Each new meeting is built by the
code as it is when the meeting is added, so changes to meetings reach
existing docs' next meetings; changes to the Circle Info and Backlog tabs
don't reach docs already built, and will take their own scripts (see
"Updating once circles have docs").

## What a circle's doc does

- **Tabs**: "Circle Info" ("+ New meeting" in a "Create a new meeting" section
  under the title; a "Previous agendas" section, for a link to the
  circle's previous agenda doc; About this circle: a link to its aims and domain
  document, parent and sub-circles (each linked to its Drive folder), Zoom
  room, email address, Drive folder, policies folder, and other key links,
  filled in when the doc is built (and, for a preview in a circle's
  folder, by `previewTemplate`, without parent and sub-circles); no lines
  between sections; and Roles: Leader,
  Feedback Link, Facilitator, and Secretary, each with its holder (a
  dropdown of the circle's members, and Vacant, kept up to date daily and
  when a meeting is added) and when its term ends (a
  date chip, red once it's past)); "Backlog" (built with the
  Docs API alone, since DocumentApp can't see a tab added in the same run:
  "Requested for prioritization", with Policy item requests and Task
  requests, and "Prioritized backlog", with Discussion underway,
  Prioritized for initial discussion, Assigned tasks, and Tasks to assign,
  each a list, as in the Technology Circle's own agenda doc);
  then one tab per meeting, newest first. A new doc has no meetings.
- **New meeting**: "+ New meeting" adds a meeting in a tab of its own,
  titled with its date, after the Circle Info and Backlog tabs. Its date, start time, and total duration come from
  the next event on the circle's calendar (the first that hasn't ended), and
  can then be edited; if the doc already has it, nothing is added. Its Place is the circle's Zoom room, its Minutes a link to
  the previous meeting's tab, and its Next meeting the following calendar
  event.
  The previous meeting's Action Items Recap, a bulleted list, and then the
  items in its Follow-up column become its Action Items Accountability's
  checklist (each item's text only, and an item in both only once). Adding
  it removes the links from the meetings that are over, which are not to
  be changed.
- **Layout**: each meeting's tab has its date; a line with its start time,
  length, and place; and its attendance; then the agenda table.
- **Columns**: Time (12-hour, without AM/PM, for room), Min (the
  duration), Description, Notes, and Follow-up (shaded light yellow 2, blended with the row's
  shade in the light cyan and grey rows; starting with a bullet from
  Administrative matters through the topics),
  each a fixed width; Description is 262 points, Notes 375, and Follow-up
  210, and in a pageless doc a table wider than the window scrolls
  sideways. (Meetings added before Follow-up was restored keep their four
  columns, and the links still work in them.)
- **Lists**: bulleted and numbered lists have a 0.08" left indent and a
  0.19" hanging indent.
- **Agenda**: Opening Round (5 minutes); Administrative matters (Announcements, Brief
  Reports, Next meeting date & time, Minutes of last meeting, and
  modifications and consent to the agenda, as a bulleted list; 5 minutes);
  Action Items Accountability; one 5-minute Topic (a Presenter dropdown,
  defaulting to "Presenter", of the attendees, then a bulleted list);
  Action Items Recap; Closing Round, whose duration is red when there's no
  time left. Notes start with a bulleted list, but for the opening round.
- **Tab titles**: a meeting's tab is titled with its date. Docs can't run
  a script when someone edits a date chip, so "↻ Update times" and
  "+ Add item" also retitle the tab when its date chip has been changed.
- **New agenda item**: a link in each meeting adds a topic after its last
  topic (before Action Items Recap), with a duration of 5 minutes.
- **Meeting length**: after "Duration (h:mm or h.hh)" in the line
  above the table, as 1.5 or 1:30.
- **Times**: every item's duration can be edited except the closing
  round's, which is the meeting's end minus the time the closing round
  starts. Each item's time, and the final "end" row, are calculated from the
  start time and the durations before it. Docs can't lock cells, so the
  calculated cells are shaded and overwritten whenever times are
  recalculated (when someone clicks a link, and possibly on a timer).
  A duration that can't be read as a number is flagged, not guessed.
- **Attendance**: a checklist of the circle's members, from its Google
  Group, by first name (with their last initial if another member of the
  community has the same first name), from the Gather directory (a file
  that `update_groups.py` writes to `admin@`'s
  Drive; Google often gives only the start of the address), closely
  spaced, in columns of up to four, beside the meeting's Facilitator and
  Secretary (dropdowns of the attendees, set to the Circle Info tab's
  Roles' holders, if they're chosen) and Guests. The closing round's Notes have a bulleted line for each of them,
  their name and a colon, for their feedback.
  Names start unchecked; checking one marks that member absent, and Docs
  strikes the name through (an instruction above the names says so; Docs
  strikes through only checked checklist items, or text formatted by hand).
  Below it, "Guests:", for their names.
- **Tabs**: Apps Script can't make a tab, and doesn't see one the Docs API
  made in the same run (`runNewTabProbe`), but does in a later run
  (`runNewTabProbeLater`). So adding a meeting takes two runs: the link's
  run adds the tab, and the page it returns runs the second, which builds
  the meeting in it. Each tab has its own dropdowns' choices. Docs' Find
  searches all tabs.
- **About this circle** is filled in when the doc is created: its email
  address and Drive folder from the group's footer, and its parent and
  sub-circles from the Circle Structure page. The Roles table has just the
  circle roles.
- The SoFA credit lines, and its page header and footer, are gone.

## How it works

One central Apps Script web app, running as `admin@` and
open to anyone with a Google account, rather than a script in each doc:
members need not approve an "unverified app" screen for each doc, members
with personal Gmail accounts can use it, and there's one copy of the code
to fix. The doc's links call the web app with the doc's ID (and the
meeting's, for a new item); each opens a tab that says when it's done.

Anyone who can open the doc, viewers included, can click its links: the
web app runs as admin, and Google tells it who's clicking only for
accounts in the berkeleymoshav.org domain, so it can't tell editors from
viewers. The links only add to a doc or recalculate its times, so version
history undoes anything unwanted. The web app acts only on docs labelled
as built circle agenda docs (and the latest preview), so a link edited to
name another doc admin can edit does nothing.

A meeting's ID is in its links' addresses (in their row, just above Action
Items Recap), which is how the web app finds its table wherever it is in
the doc.

A link names its doc by ID, so a doc copied by hand (File → Make a copy)
still points at the original; copies aren't supported, and the guide for
facilitators will say so. Google doesn't tell the web app which doc a link
was clicked in, so a link can't do without the ID. Instead, a circle doc's
"+ New meeting" link is repaired, within about 10 minutes, if it's deleted or
names another doc (`repairNewMeetingLink`).

The web app works out which circle a doc belongs to from the folder or
shared drive it's in, by finding the Google Group whose footer links that
item (as `groups_drive_sync` does), so a doc needs no other setup. A doc
outside any circle's Drive item gets a message saying so.

The time arithmetic and text parsing go in a separate file with no Apps
Script calls, tested under Node like `group_meetings/event_rules.gs`.

## Creating a circle's doc

Each circle and working group (not clubs or everybody groups) gets an
agenda doc, built from code rather than copied from a template doc
(a copy's links would still point at the original):

- `update_groups.py --agenda-docs` (opt-in) and `add_new_group.py`
  (unless `--no-agenda-doc`) create "<Group> Agenda",
  empty, in the group's Drive item, labelled with Drive file properties
  (hidden from users): the group's address, its parent's name in the
  Circle Structure (the Gather wiki page listing every circle, under its
  parent), and the state "new" (`util/circle_agenda_docs.py`). The label
  is also how a group's doc is found again, so none gets a second.
- The `circle_agendas` Apps Script's `buildNewCircleDocs`, on a timer
  every 10 minutes, builds each doc labelled "new", fills in About this
  circle (the group's name as the title, its email address, its Drive
  folder, and its parent), and relabels it "built", with the layout
  version it was built with (`circle_agendas/circle_docs.gs`). It builds
  only a doc that's still empty (one someone has written in is labelled
  "not empty" and left alone), and labels it "building" first, so a build
  that fails partway isn't repeated on top of itself. Nothing ever changes
  an existing doc's contents but the web app's links, update scripts, and
  the timed runs that keep up its Roles, structure rows, recording lines,
  and "+ New meeting" link.
- So no "Create doc" link is needed; making a copy of a doc by
  hand isn't supported (its links point at the original).
- Each group calendar event links its group's agenda doc ("Agenda and
  minutes:", added by the `group_meetings` Apps Script, which finds the
  doc by its label), rather than the group's footer.

## Updating once circles have docs

- **The web app's behaviour** (times, new items, new meetings) changes for
  every doc at once when a new version is deployed: always update the
  existing deployment, never make a new one, whose new address would break
  every link. The code must keep working with docs built by older
  layouts, at least for their newest meetings (the ones with links); each
  doc's layout version is in its label.
- **What a new meeting looks like** applies from each doc's next new
  meeting, since the web app builds meetings. Past meetings keep their
  layout, as a record.
- **The rest of a doc** (the Circle Info and Backlog tabs) changes in existing
  docs only by an update script: numbered changes, each a small function
  that edits a doc in place (keeping the circle's own content), applied to
  every built doc that hasn't had it (found by their labels), recording
  which it has had; tried on a copy first, then run on all. Each change
  there means changing both the build code and writing an update, so the
  Circle Info and Backlog tabs are best settled before circles use their docs.

## Future work

**Rollout**
- Run `update_groups.py -a` (first with `-n`) to
  give every circle and working group its doc. `add_new_group.py` now
  makes one by default; once the layout is settled, consider making
  `update_groups.py` do so too, rather than with `-a`.
- From then on, bump `LAYOUT_VERSION` (`circle_agendas/circle_docs.gs`)
  with every change to the Circle Info or Backlog tabs, so update scripts
  can tell which docs need it. Every doc built so far is version 1,
  whatever its layout: the layout changed many times before rollout, and
  docs built before then are best deleted and rebuilt rather than
  updated. Version 2 reordered About this circle
  (`reorderAboutInCircleDocs` changes version 1 docs over).
- A guide for facilitators and secretaries: adding a meeting, adding
  items, updating times, taking notes and follow-ups, and the roles
  table. It should say that anyone who can open the doc can use its
  links, and that a doc copied by hand still points at the original (its
  links change the original, not the copy).

**Update scripts** (see "Updating once circles have docs"; none written
yet; `fillAboutForCircleDocs`, `rewriteStructureRowsInCircleDocs`, and
`reorderAboutInCircleDocs` are the one-offs of the kind so far)
- Write each when a change to the Circle Info or Backlog tabs needs one,
  rather than a general one that brings any doc up to date.
- Keep the web app working with meetings made by older layouts, as it
  does now with four-column meetings (before Follow-up was restored).

**Things a doc doesn't yet follow after it's built**
- Its label's parent and sub-circle names are set only when the doc is
  created, so a change to the Circle Structure doesn't reach the label or
  About this circle; nor does renaming the group reach the doc's title.
  `ensure_agenda_doc` could refresh the label each run, and an update
  script the About rows.
- A group that's retired or deactivated keeps its doc, still labelled
  built (and so still acted on by the web app).
- Members' names come from "Circle agenda member names.json", rewritten
  only when `update_groups.py` runs, so a new
  member appears in attendance lists only after the next run.
- At most `MAX_SUB_CIRCLES` (12) sub-circles are labelled.

**Possible improvements**
- In `group_meetings`, look up the agenda docs in the 5-minute `syncAll`
  rather than `hourly` (it's a single Drive search), so a new doc reaches
  its circle's events within about 15 minutes rather than an hour.
- If viewers clicking the links becomes a problem: limit who can view
  the docs, or have the result page sign the person in with Google and
  check them against the doc's editors (see "How it works" for why the
  web app can't tell who's clicking).
- Where a circle's own standing agenda items would live is still to
  decide (see below).

**Narrowing the project's Drive access** (written; to deploy and test)

The project asked for every Docs document, every spreadsheet, and every
Drive file. Docs has to stay: `DocumentApp` needs every document, and the
agenda docs are made by the Python scripts, which the narrower
`drive.file` (only files this project made) doesn't cover. Spreadsheets
isn't worth dropping while Drive stays full, since full Drive lets the
Sheets API edit any spreadsheet anyway. Drive was the one to narrow: it
let the script delete, move, and share any file of any kind. With
`drive.readonly` plus `drive.file`, which `appsscript.json` now asks for,
it can still read Drive and edit every doc and spreadsheet, but not
delete, move, or share files it didn't make, or touch files of other
kinds.

What needed full Drive, and what replaced it:
- **The agenda docs' labels.** `circleAgendaState` and `circleAgendaLayout`
  were Drive properties on docs the Python scripts made, written by
  `buildCircleDoc`, `setAgendaState`, and the layout upgrades in
  `circle_docs.gs`. `setAgendaLabels` keeps them in Script Properties
  instead (`agendaLabels:<doc ID>`), and `agendaLabels` reads a doc's
  Drive labels with those in their place. No one-time copy is needed: a
  doc built before still says "built", and its layout version, in Drive,
  and that counts until the project writes its own. A doc built from now
  on keeps Python's "new" in Drive for good.
- **Finding built docs.** `labelledCircleDocs` lists every doc with any
  state in Drive (`AGENDA_DRIVE_STATES`) and keeps those whose labels say
  the state wanted; `builtCircleDocs`, `buildNewCircleDocs`,
  `checkChangedCircleDocs`, and `structure.gs` use it, and the web app
  (`isAgendaDoc`) checks `agendaLabels`. It pages through Drive's results
  (most of the searches it replaced read only the first 100). `group_meetings` can't read this
  project's properties, so `agendaDocsByAddress` lists every labelled doc,
  and `readAgendaDoc` links one only if its first tab is "Circle Info"
  (`builtAgendaTab`), which a doc gets when it's built: it already opened
  every agenda doc hourly for its Remind before meetings row, and
  `documents.readonly` covers this. So it doesn't link a doc that hasn't
  been built yet, or one someone wrote in before it was built ("not
  empty"). A doc whose build failed partway may still be linked, if it
  got its tabs. If a doc can't be read, a group keeps the doc it had.
  Two other ways were turned down: linking every labelled doc (unbuilt
  docs would be linked, with nothing to say they're blank), and a "built
  docs" file this project keeps for `group_meetings` to read (another
  thing to keep in step, and if it went missing or was edited by hand,
  every circle's events could lose their agenda links at once).
- **The test copies** (`tryReorderAboutOnCopy` and the two like it) use
  `trialCopy`: `Drive.Files.copy`, whose copy this project made, so
  `drive.file` covers unlabelling it.
- **The Circle Structure's files**: moving them into their folder and
  setting their sharing (`structure.gs`). This project made them, so
  `drive.file` covers it; `DriveApp.setSharing` became
  `Drive.Permissions.create`.
- **"Circle structure placements.json"**, which the Python scripts write
  and `applyPlacements` used to empty as it gave out each placement (this
  was missed at first). It now leaves the file alone and notes each
  placement done in Script Properties (`placementDone:<group ID>`), so it
  isn't given twice; one written again with another parent is given
  again. The file keeps every placement ever written; it's small.
- **Reading**: `DriveApp.getRootFolder`, `getFileById(...).isTrashed()`,
  `Drive.Files.get` and `list`, and `Drive.Permissions.list` need only
  `drive.readonly`.

To deploy (as `admin@`), `clasp push` both projects, run any function in
the `circle_agendas` editor to allow the new permissions, and deploy a new
version of the web app (on the existing deployment). Then test:
- **Build**: make a doc for a test group (`update_groups.py --agenda-docs
  -g`), and check that `buildNewCircleDocs` builds it once (its Script
  Property says "built", layout 5) and not again on its next run.
- **The web app**: its links, in a doc built before and one built after.
- **Layout upgrades**: a `try...OnCopy` function makes its copy and
  unlabels it. Whether `drive.file` lets the project copy a file it didn't
  make (with `drive.readonly` to read it) is the one thing here not
  confirmed from Google's documentation.
- **The Circle Structure**: `setupCircleStructure` runs again cleanly
  (keeping its files, and sharing them), and a placement written by
  `add_new_group.py` is given, and only once.
- **`group_meetings`**: after its hourly run, the built docs' events keep
  their links, and the new test doc's events get one once it's built.
- That the files the project made before keep counting as its own for
  `drive.file`. They should, as they were made by the same project; if the
  project is ever moved to another Google Cloud project, they won't.

## The probes

`archive/circle_agendas/agenda_probe.gs` tested, on a copy of Sociocracy
For All's template, whether
copying a row or a whole meeting keeps its dropdown and date chips and its
checked boxes, whether the Docs API can add an unchecked checklist, person
chips, and date chips, and how checked boxes look to the API. See
`archive/circle_agendas/README.md`.

Results (run 2026-10-31 on a copy of the SoFA-based doc):
- Copying a table row or a whole meeting table with Apps Script's
  `copy()` keeps its dropdown chips, date chips, and checked boxes. Apps
  Script itself sees dropdowns only as `UNSUPPORTED` elements; the Docs API
  sees them as `dropdown` and dates as `dateElement`.
- The Docs API can add an unchecked checklist (`BULLET_CHECKBOX`), a person
  chip (`insertPerson`), and a date chip (`insertDate`).
- Checking a checklist item strikes it through, person chips included, for
  every account. But the API can't tell a checked item from an unchecked one:
  checked boxes aren't readable, so a script can't see who was absent or which
  action items are done.
- Each meeting is one table: its date chip in the first row, "Time" and
  "Place" in the second, then the agenda rows, ending with "end". The
  meeting's total duration is in the admin block's Duration row (in hours).

`runTabProbe` (run 2026-11-01) found:
- The Docs API can add a tab (`addDocumentTab`), but DocumentApp, opened
  again in the same run, didn't see it, so the copy into the tab failed.
- A meeting copied from another doc kept its chips. But that doc was a copy
  of the same template, so its dropdowns had the same definition IDs as
  the doc they were copied into; whether chips survive a copy between
  unrelated docs is still unknown.
- A doc keeps its dropdowns' lists of choices in `dropdownDefinitions`, and
  each chip refers to one by ID.
- Pageless docs hide headers and footers, and show a "some features are
  hidden" notice while a doc has any.

Since then, the Docs API's reference (its discovery document, at
https://docs.googleapis.com/$discovery/rest?version=v1) shows it can create
dropdowns' lists of choices (`createDropdownDefinition`, with IDs of our
choosing) and the chips (`insertDropdown`), and set a doc to pageless
(`documentStyle.documentFormat.documentMode`). So nothing in the doc needs
copying from another doc: new meetings are built by code, in the circle
doc itself, with that doc's own dropdowns. Where a circle's own standing agenda items would live
is still to decide.
