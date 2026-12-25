# Group Meetings

Apps Script that looks after every group's Google calendar (the calendars
`update_groups.py` creates):

- **Every 5 minutes**, for each changed event on a group calendar:
  - an event the group calendar organizes gets the group's Zoom room (link in
    the location; link, meeting ID, passcode, and which Zoom user owns the
    room (its number, `1` for `circle-zoom-hosts@`, `2` for
    `berkeley@` (at urbanmoshav.org), or `3` for `community-zoom-hosts@`
    (the community calendars' rooms, and a few groups'), and its name in Zoom, so anyone looking at
    the all-events calendar can tell which meetings can't overlap) in the
    description, with a
    line linking the "BM Meetings FAQ" at the end, below them (and below
    the agenda line), unless the rest of the description links it; a
    "Zoom link to follow" line in the
    description is removed), and the group's Google Group and the "All
    Berkeley Moshav Events" calendar as guests. The group's members get an
    invitation; adding the room details or the all-events calendar sends no
    email. Events marked `[no zoom]`, or with another Zoom or Meet link typed
    in, keep their own link and get no FAQ line. An event whose location is
    a street address (a house number and a street, such as "1234 Example
    St", or a state and ZIP code, as Google Maps writes them) is in person:
    it gets no room, and loses the room details and FAQ line written
    before it had the address, unless it's marked `[zoom]` (a hybrid
    meeting). A place's name alone ("Common House") isn't an address.
  - and, if the group has a circle agenda doc (see `../circle_agendas/`),
    an "Agenda and minutes:" line linking it, just below the Zoom details
    (or at the end, for an event without them), unless the rest of the
    description links the doc; if the group's doc is replaced, the line is
    relinked to the new one rather than repeated. If the doc is trashed or
    deleted (and the group has no other), the link and its label are removed
    from the line, and the line too if nothing else is on it. The doc is found by the label the Python scripts
    give it in Drive, which names one of the group's addresses, and is
    linked only once it's been built (its first tab is "Circle Info"):
    `circle_agendas` keeps the docs' states where this project can't read
    them; the groups
    are reread hourly, so a group's new or removed doc reaches its upcoming
    events within the hour.
  - an event that's only a copy of someone's invitation (made on their own
    calendar, with the group calendar invited) can't be changed that way, so
    its organizer and `calendaring-alerts@` get one email
    asking them to create it on the group calendar instead.
- **Every 5 minutes**, each group's meetings get their **reminder email**,
  sent to the group's Google Group (replies go to the group), with the
  meeting's time, Zoom link and passcode (or other location), agenda doc
  link, and a link to the event:
  - by default, 24 hours before;
  - a group with a circle agenda doc sets its own time in the **Remind
    before meetings** row of About this circle (see `../circle_agendas/`): any
    length of time ("24 hours", "2 days", "90 minutes", "1h30m"), several
    separated by commas or "and" ("2 days, 1 hour"), or "none" for no
    reminders (an empty cell means the default). The row's value cell is
    reread hourly. Up to two weeks before;
  - one meeting can have its own, in its title or description:
    `[remind 2 hours]`, `[remind 1 day, 1 hour]`, or `[no reminder]`.
    This wins over the group's setting.

  A setting that can't be read is passed over (a tag for the group's
  setting, the group's setting for 24 hours), and the reminder says so. Only
  timed events the group calendar organizes get reminders, not all-day
  events or invitation copies. Each reminder is sent once, up to an hour
  late if runs were missed, and not at all if the meeting was created after
  its reminder was due (its invitation has just gone out). A meeting moved
  to another time gets its reminders again.
- **Limits on invitations.** Inviting a group or audience emails each of
  its members, and Google emails those who don't use Google Calendar once
  more for each changed or cancelled occurrence of a series. So:
  - a changed occurrence of a series never gets guests of its own: it has
    its series';
  - a series with more than 5 changed or cancelled occurrences
    (`MAX_EXCEPTIONS_TO_INVITE`) isn't invited. Its other changes are made,
    and `calendaring-alerts@` (and a community calendar's admin group) get
    an email, once a month per series, saying to delete it, choosing
    "Don't send", and create it again: the new one is invited once
    (`count_event_exceptions.py` lists such series);
  - one run sends invitations for at most 10 events
    (`MAX_INVITING_CHANGES_PER_RUN`). The rest of their changes are made,
    but their invitations are held, and `calendaring-alerts@` gets an email
    listing them. If that's expected (a new group, or a calendar's audience
    or "Also invite" addresses changed), run **`sendHeldInvites`** from the
    editor to send them; if not, find out why, and run
    **`forgetHeldInvites`** to drop them.

  See "Calendar changes and email" in the repo's `CLAUDE.md`.
- **Every 5 minutes**, for each changed event on the other calendars
  `admin@` owns (its primary, which is the shared community
  calendar, and any others, but not the all-events calendar; the list is
  re-read hourly): an event the calendar organizes gets the all-events
  calendar as a guest, sending no email. It gets no Zoom room and isn't
  checked for overlaps, and invitation copies there (such as the
  invitations people send the community calendar) are left alone.
  A calendar whose description (in its settings in Google Calendar) says
  **`[not on all-events]`** is left alone altogether: for one that holds
  something other than events for everyone, such as the maintenance
  tracker's calendar of maintenance work. It's noticed within the hour.
  Events that were given the all-events calendar before the calendar was
  marked keep it; remove that guest by hand. Taking the marker out brings
  the calendar back, and its upcoming events are then all handled.
- **Every hour**, and after any change, it looks for meetings in the next 8
  weeks in Zoom rooms belonging to the same Zoom user (a Zoom user can run
  only one meeting at a time) that overlap, or that are less than 15 minutes
  apart (in case the first runs over), including meetings scheduled
  directly in Zoom by any user in the account. It emails the groups involved,
  once per conflict, listing their options: moving one meeting to another
  time (with a link to the all-events calendar for finding a free time),
  holding one on a personal or work Zoom account instead, and, unless both
  meetings are one group's or neither is a group's, asking the Technology
  Circle to move a group's Zoom room to another of our Zoom users (with
  `move_zoom_room.py`). The email has an HTML version, so it isn't broken into
  short lines. `calendaring-alerts@`
  (the Technology Circle) is copied, or, when one of the meetings was
  scheduled directly in Zoom, asked to agree too (or, when the other is the
  Technology Circle's own meeting, greeted once and asked to move one).

An event on a group calendar marked **`[no invite]`** (in its title or
description) doesn't get the group as a guest, nor a reminder unless it also
has a reminder tag. A group already invited stays invited.

An event marked **`[no agenda]`** (in its title or description), such as a
work party or a social, gets no "Agenda and minutes:" line, and loses one
already added; its reminder doesn't link the agenda for the meeting either
(it still says that the doc is where reminder times are set). "+ New
meeting" in the circle's agenda doc passes it over (see
`../circle_agendas/`). Tagging an event sends no email. An agenda tab
already added to the doc stays.

**Community calendars.** A community calendar's admin group (made by
`add_new_group.py -t a`) has a footer that also names the calendar's
audience (`Calendar audience: all.members@`). Its calendar
is handled like a group's, except that:
- its events invite the audience, not the admin group, and get no FAQ line;
- their reminders go to the audience ("Hi everyone"), with replies going to
  the admin group;
- in clash emails, its meetings are named by their calendar, the admin
  group is greeted ("Community Meetings admins"), and its room isn't
  offered for moving to another Zoom user (a group's room that clashes with
  it is). Its room is under
  `community-zoom-hosts@` (Zoom user 3), so it clashes
  only with meetings in that user's other rooms (other community calendars'
  and the few groups' moved there), or ones scheduled directly in Zoom
  under that user;
- an invitation copy's email speaks of the calendar, not a group.

A community calendar's events also invite the addresses on its footer's
`Also invite:` line, if any, which get the invitation (and updates) but
not reminders; `[no invite]` leaves them out too. When that line changes,
the calendar's upcoming events are rechecked within the hour, and get the
new addresses.

A community calendar made without a Zoom room (its footer says
`Zoom meeting: none`) has no room link, so its events get only the audience
and the all-events calendar as guests, and their reminders.

The calendar's name is the admin group's name without "Admins". The
audience must let `admin@` post, or reminders bounce.

Which calendar and room are a group's comes from the group's email footer,
read hourly, so new groups need no redeploy. When a group's room link changes
(say, after `reset_zoom_room.py`), or its room moves to the other Zoom user,
or that user is renamed in Zoom, its upcoming events are updated within the
hour.

## Recording links

**Every hour**, each Zoom cloud recording of the last 7 days (in any Zoom
user's account) whose files have all finished processing, and that's at
least 5 minutes long (shorter ones are recording started by accident, or
too short to be worth listing, and are skipped), and isn't an information session (any whose Zoom topic or
event title says "information session" is left out), gets its share
link put where members look (for a group's meeting, only if the group
publishes its recordings: see "Publishing" below). (Zoom usually finishes within an
hour or two of a meeting ending, so a link appears an hour or so after
that.) Each is handled once:

- **Its calendar event**: a `Recording: <link>` line at the top of the
  description of the one occurrence it came from (the series' others are
  untouched), sending no email. The link plays without a passcode. The
  event keeps a hidden note of the recordings it links, so running again
  never adds a second line for the same recording (Zoom's share link isn't
  the same each time it's read), and the lines at the top are rewritten
  from that note, clearing any duplicates an earlier version added. The event is the one whose
  location or description links the recording's Zoom meeting, and which
  starts at most 45 minutes after the recording does and hadn't ended by
  then: on the group's calendar, for a recording in a group's room; else on
  the all-events calendar or another calendar `admin@` owns. Only an event
  one of the account's calendars organizes can be changed. The all-events
  calendar shows the line too.
- **A sheet**: a row (when, its day of the week, title, link, length,
  and, hidden, which event has its line, and Zoom's ID for the recording,
  so none is listed twice), in
  - the group's **"<Group> Meeting Recordings"**, made in its Drive item
    (from its footer) when it first has a recording, so it's shared like
    the rest of the group's files; or
  - **"Community Meeting Recordings"**, made in the Shared Drive's Meeting
    Admin folder, which gives `all.members@` view access, for community-wide
    meetings.

  The sheets are found by a Drive property, so they can be renamed or
  moved. The title is the calendar event's, if one was found, else the
  Zoom topic. There's no passcode column: the link plays without one. Each
  write fits every column to its text but Recording, which has a fixed
  width (long links are cut off at its edge).

  A sheet laid out before (with Passcode and Zoom topic columns, or
  without Day) is laid out afresh the next time a run writes to it, also leaving out recordings
  under 5 minutes. To do every sheet at once, run
  **`tidyRecordingSheets`** from the editor.

A circle's **agenda doc** gets the same line from its sheet, within the
hour, added by `circle_agendas` (see `../circle_agendas/recordings.gs`),
which already edits the agenda docs.

**Publishing.** A group's recordings are published (its sheet, its
events' lines, its agenda doc's lines) only while its row in the Circle
Structure sheet says **Yes** under **Publish recordings** (a dropdown the
Coordinating Circle can edit; empty means No; see
`../circle_agendas/README.md`). Otherwise they're **held**:
- listed in **"Held Meeting Recordings"**, a sheet in `admin@`'s own My
  Drive that no member can open, with the group's address;
- with no line on their calendar events, nor in their agenda docs;
- in the report as HELD, with their links (it goes only to
  `calendaring-alerts@`).

Groups the Circle Structure doesn't list (clubs and the like) are always
held. Community-wide meetings are always published. Held recordings stay
shareable in Zoom, so a link someone already copied keeps working.

When a group's setting changes, the next hourly run moves its rows (from
the held sheet into its own sheet, made then; or from its sheet into the
held sheet, trashing its sheet), and puts its events' lines back or takes
them off, sending no email; `circle_agendas` then does the same to its
agenda doc. The hourly run does this only once **`syncPublishedRecordings`**
has been run by hand: that first run brings every group in step at once,
taking back what was published before the column existed (every group
starts at No). Run **`syncPublishedRecordingsDryRun`** before it to see
what it would move, and from which events it would take lines. Rows from
before the hidden event columns had their events found again from Zoom.

**Permissions.** This project reads Drive and Docs, and can create and
edit only the files it made itself (`drive.file`): it makes the sheets with
the Drive API and writes them with the Sheets API, which `drive.file`
covers, rather than `SpreadsheetApp`, which would need every spreadsheet.
It has no access to edit agenda docs or anyone's other files.

Which sheet is the first of these that decides (`categorizeRecording` in
`recording_rules.gs`):

1. Held in a group's room: that group's. In a community calendar's room:
   the community sheet.
2. Its calendar event invites an audience (`all.members@`): the community
   sheet. Or it invites exactly one group (its email list, an alias, or its
   calendar): that group's.
3. Its title (the event's, then the Zoom topic), ignoring case and extra
   spaces, is the title of a recurring meeting on a group's calendar (that
   group's) or a community calendar (the community sheet). If it's on
   calendars leading to different sheets, the recording is uncategorized.
4. Its title holds a group's name as whole words (for a community
   calendar's admin group, the calendar's name: the community sheet),
   ignoring a plural "s" ("Meal Circle" matches the Meals Circle). The
   longest name wins; a tie decides nothing.
5. Its title is the title of a recurring meeting on one of `admin@`'s own
   calendars (the shared community calendar, where older meetings are):
   the community sheet. This comes after the group-name rule, so a
   circle's old series kept there still goes to the circle.
6. Its title holds "listening session", "ask me anything", "ask
   anything", "member + explorer meeting", or "member meetings, with
   explorers", in any case: the community sheet.

A recording none of these decide goes on the community sheet's
**Unassigned** tab. Type a group's name or address (or `community`) in its
row's **Group** column: the next hourly run moves the row to that sheet
(and so, within the hour, to the group's agenda doc, if it has one), and
remembers the choice, so the backfill puts it there too. A name it doesn't
recognize is noted in the row's Why column. The tab says how: selecting a
Group cell shows it, and so does the Group heading's note. Deleting a row
keeps its recording out of the sheets (it's only added again if the
backfill is rerun).

**Report.** Each run that processed at least one recording (found a new
one, or added a link or row for one, or moved one off the Unassigned tab)
emails `calendaring-alerts@` one report: for each recording, the sheet it
went to and why (held in its room, its event invites the group, its title
matches a recurring meeting's or holds the group's name, a keyword, or why
it's unassigned), and what happened to its calendar event (link added,
already linked, no event found, ...), with a link to the event, the
unassigned ones first, and links to the sheets.

**No emails to guests.** Every change to an event is made with the
Calendar API's `sendUpdates: none`, which sends no update to any guest,
whether a Google account or not, and whatever occurrence it is. (Moving a
series to another calendar in Google Calendar is different: that changes
its organizer, and Calendar sends the change to guests outside Google.)

**Backfill.** To handle older recordings as the hourly run does (their
events and sheets), run **`backfillRecordingsDryRun`** from the editor first:
it logs where each recording would go, whether it found its event, and a
count per sheet, changing nothing. Then run **`backfillRecordings`**. Each
steps month by month,
from January 2020 (`BACKFILL_FROM` in `recordings.gs`), through every Zoom
user's recordings, stopping after about 4½ minutes (Apps Script stops a
run at 6), or at a month Zoom won't list (it logs why); run it again until
it logs that it's done. Each run that processed anything emails the
report. Running it again adds nothing twice;
**`resetRecordingsBackfill`** makes the next run start from the beginning.
Then, to add the older rows' lines to the agenda docs, run
`addAllRecordingLines` in the `circle_agendas` project (its hourly run
looks back only 14 days).
A backfill run holds the lock the triggers use, so they skip while it
runs. Recordings made on personal or work Zoom accounts can't be reached.

**Zoom settings.** Recordings must be shareable: in the Zoom web portal's
account settings, under Recording, turn on cloud recording sharing, and
leave "only authenticated users can view" off (members mostly have no
account in ours). Recordings made before sharing was turned on may need it
turned on one by one (Recordings, then Share). A recording with no share
link is logged, and listed without one.

- `group_meetings.gs` — triggers, Calendar/Groups/Zoom calls, emails
- `event_rules.gs` — the rules themselves, with no Apps Script calls, tested
  under Node by `tests/test_group_meetings_rules.py`
- `recordings.gs` — the recording links: Zoom's recordings, the events
  and sheets they're added to, holding and publishing them, the report,
  and the backfill
- `recording_rules.gs` — the recording links' rules, with no Apps Script
  calls, tested under Node by `tests/test_recording_rules.py`
- `appsscript.json` — advanced services and OAuth scopes

## Deploy with clasp

**Everything runs as `admin@`**, which owns the group
calendars. Sign in as that account for every step.

```bash
npm install -g @google/clasp
clasp login                     # as admin@
cd group_meetings
clasp create --type standalone --title "Group Meetings"
git checkout -- appsscript.json # clasp create overwrites it with a bare default
clasp push -f
clasp open
```

### Zoom credentials

The script reads Zoom's meetings with the same Server-to-Server app as the
Python scripts. In the editor, open **Project Settings → Script Properties**
and add the three values from the repo's `zoom_credentials` file:

| Property | Value |
|---|---|
| `ZOOM_ACCOUNT_ID` | `account_id` |
| `ZOOM_CLIENT_ID` | `client_id` |
| `ZOOM_CLIENT_SECRET` | `client_secret` |

The Zoom app also needs the `user:read:list_users:admin` ("View users") scope
for this, to find every Zoom user's scheduled meetings, and, for the
recording links, `cloud_recording:read:list_user_recordings:admin` and
`cloud_recording:read:list_recording_files:admin` (see the main README.md).
Until it has those, the hourly run logs an error for the recordings and
carries on with everything else.

### One-time authorization and triggers

In the editor, select **`installTriggers`** and click **Run**, then approve
the authorization prompt. It reads the footers and Zoom's meetings, handles
every upcoming event once (so existing events get the room too), and installs
two triggers: `syncAll` every 5 minutes and `hourly` every hour. Check them
under **Triggers** (⏰).

### Updating later

```bash
clasp push
```

The triggers stay installed across pushes. When a change alters what events
get (it bumps `RULES_VERSION` in `group_meetings.gs`), the next run rechecks
every upcoming event once, sending no email. The first run that finds a
calendar (a new group's, or another calendar `admin@` owns) likewise handles
all of its upcoming events, so the community calendar's existing events get
the all-events calendar too.

When a change adds a permission to `appsscript.json` (reading Drive, for
the agenda docs' links, did, and so did reading the agenda docs, for their
Remind before meetings row, and so did the recording links, which create
and edit their own sheets, with `drive.file` and the Sheets API), run any function in the editor after the
push, such as `hourly`, and allow it: the triggers run with the
permissions allowed so far, and fail without the new one.

## Smoke test

1. On a test group's calendar (one whose footer has calendar and Zoom links),
   create an event. Within 5 minutes it should show the Zoom link as its
   location, the FAQ line and the Zoom details in its description, and the
   group and the all-events calendar as guests; the group's members should
   get an invitation.
2. Create an event on your own calendar and invite the test group's calendar:
   you and `calendaring-alerts@` should get one email about it.
3. As `admin@`, create an event on the community calendar (admin's primary):
   within 5 minutes it should have the all-events calendar as a guest, and
   nothing else should change.
4. Create two overlapping events on group calendars: `calendaring-alerts@` and
   both groups should get one overlap email. Then move one so they're 10
   minutes apart: one "too close together" email. At 15 minutes apart or
   more: no email.
5. On a test group's calendar, create an event starting in 24 hours and 10
   minutes. Within 15 minutes the group should get one reminder email. Put
   `[remind 2 hours]` in an event's description, or set the group's
   agenda doc's Remind before meetings row to "none" (then wait for `hourly`, or
   run it), to check those.

6. Record a short meeting in a test group's room, with its event on the
   group's calendar. An hour or so after it ends, the event should have a
   "Recording:" line, and the group's "Meeting Recordings" sheet a row;
   within another hour, the group's agenda doc too, if it has a tab for that
   day (added by `circle_agendas`).

Run **`syncAll`** or **`hourly`** from the editor to force a pass, and read
**Executions** for the log. A run that changed and sent nothing logs
nothing ("No logs are available for this execution").

To see why a reminder was or wasn't sent, run **`explainReminders`** from
the editor: for each group's meetings in the next 3 days, it logs the
setting it used (from the event's tag, the agenda doc, or the default),
when each reminder is due, and whether it's upcoming, due, sent, missed
(due over an hour ago), or skipped because the event was created after it
was due, plus the events passed over (all-day, or invitation copies) and
any tag or setting it couldn't read. It sends nothing. To look at one
group only, call it from another function, as
`explainReminders('tech')` (part of the group's address or name).
