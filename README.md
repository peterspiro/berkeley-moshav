# berkeley-moshav

Administration scripts for the Berkeley Moshav community's online setup.

Their main job is keeping these things linked together and consistent:

- **[Gather groups](https://berkeley-moshav.gather.coop/groups)** (circles,
  working groups, clubs, and community calendars' admin groups, with their
  members and managers)
- **Google Drive** folders and shared drives in the community's
  [Shared Drive](https://drive.google.com/drive/folders/0AFqC2xo9aTgPUk9PVA),
  linked to Gather groups through Gather's
  [Google Drive settings](https://berkeley-moshav.gather.coop/gdrive/config)
- **[Google Groups](https://groups.google.com/all-groups)** in the
  `berkeleymoshav.org` Workspace, which serve as each Gather group's email list
- The **Circle Structure**, the tree of the circles and working groups: a
  Google Sheet where the Coordinating Circle
  (`coordinating-circle@`) changes a group's parent and
  nothing else, and a Google Doc, which anyone with the link can view, that
  shows the tree with links to each group's agenda doc, members, documents,
  and email list. The `circle_agendas` Apps Script fills in both from the
  Google Groups' footers, and writes each circle's place (its parents,
  sub-circles, and links to its parent) into its agenda doc. Both are in a
  "Circle Structure" folder at the top of the Shared Drive. (It replaced the
  [Circle Structure](https://berkeley-moshav.gather.coop/wiki/circle-structure)
  wiki page in Gather.)
- Each group's **Google calendar**, owned by `admin@` and
  shared with the group's Google Group so its members can add meetings, and
  its permanent **Zoom meeting room**, owned by the
  `circle-zoom-hosts@` Zoom user, or, for a few groups whose
  meetings would otherwise clash with others', by `berkeley@` or
  `community-zoom-hosts@` (see `move_zoom_room.py`). A room's link never
  changes, and meetings in it can run with no host present. There's also one "All Berkeley
  Moshav Events" calendar for every meeting, which everyone can view.
- **Community calendars**, for community-wide events (such as community
  meetings), each run by its own admin group (Gather's "Squad" type, named
  "<Calendar> Admins"): its calendar, its email list, its folder in the
  Shared Drive's "Meeting Admin" folder, and its own Zoom room
  ("<Calendar> Zoom Room"), owned by the
  `community-zoom-hosts@` Zoom user. Their events invite
  the whole community (`all.members@`).
  `community-calendar-admins-guide.md` is the guide for their admins, to
  make into a Google Doc (see "Setup").

Addresses are written short in this repo, as their name and an `@`
(`admin@` is the `admin` account at berkeleymoshav.org; `berkeley@` alone is
at urbanmoshav.org), and the code puts each together from its name and its
domain: the repo is public, and this keeps whole addresses from being
scraped from it.

Three Google Apps Script projects run inside Google Workspace alongside the
Python scripts:

- **`groups_drive_sync`** keeps each Google Group's membership in step with its
  Drive folder or shared drive, hourly, and emails a report of any changes.
- **`calendar_notifications`** looks after the shared community calendar: it
  emails a community group when one of its members adds an event, and removes
  invitations from anyone who isn't allowed to add events.
- **`group_meetings`** looks after the groups' calendars and the community
  calendars: it gives each group's meetings its Zoom room and invites the
  group (for a community calendar, the community) and the all-events
  calendar, emails each group (or the community) a reminder before its
  meetings, and emails
  warnings about meetings that would clash over a Zoom
  user, and about meetings set up as invitations from someone's own calendar.
  It also invites the all-events calendar to the events created on the admin
  account's other calendars, including the shared community calendar, but
  not those of a calendar whose description says `[not on all-events]`. And
  it puts links to Zoom's cloud recordings on their calendar events, in
  circles' agenda docs, and in a recordings sheet for each group and one
  for community-wide meetings.

A fourth, **`circle_agendas`**, will run the circle agenda docs (see
`circle-agendas-plan.md`): it builds each circle's agenda doc from a blank
doc, and runs the web app that the links in an agenda doc open (so far, to add
a meeting, add an agenda item, and update a meeting's times); a meeting's
"✉ Announce agenda" link opens an email to the circle's list in Gmail,
announcing that its agenda is ready. It also keeps the Circle Structure (see
above and `circle_agendas/structure.gs`).

The repo also holds the **maintenance tracker**, an Airtable base for the
Maintenance & Warranty Circle to track repair requests, warranty claims,
contacts, equipment, and maintenance schedules for the building.
Everything about it is in `maintenance_tracker/` (its `README.md` says
where each part is), except four scripts in the root. There's the base's
structure, kept as a file in `maintenance_tracker/base/` and applied by
`maintenance_base.py`; `sync_maintenance_people.py`, which copies the
members in from Gather; `maintenance_demo.py`, which fills the test base
with demo data for showing the tracker to the circle;
`update_maintenance_docs.py`, which writes the tracker's two Google Docs,
the members' "Building maintenance" and the circle's "start here", from
their sources in `maintenance_tracker/pages/`; and a fifth Apps Script project,
**`maintenance_tracker/apps_script`**, which acknowledges each new
request, emails the circle about urgent ones, tells reporters when their
request's status changes, and backs the base up to Drive. The views and
forms are made by hand (see `maintenance_tracker/base/README.md`), where
each request's warranty deadline and each claim's draft letter are worked
out by formulas; the maintenance calendar isn't built yet.

A sixth Apps Script project, **`email_threads`**, lets a member start an
email thread that reaches a whole list while its replies don't: a message
to `thread@` goes to `all.members@`, but replies to it go only to its
sender, the others it was addressed to, and those who've replied, and
someone replying for the first time is sent the messages so far.
`thread-everyone@`, `thread-testing@`, and `thread-tech@` do the same for
other lists. The aliases are `admin@`'s, and the
forwarding of `admin@`'s mail leaves them out (see "Admin accounts").

A seventh, **`explorers_sync`**, keeps `explorers@` in step with the
contact list spreadsheet, hourly: it adds the addresses on Explorer and
Waitlist rows, and takes off everyone else (those whose row has moved on to
another status, or who aren't in it), without emailing them.

The repo also keeps, in `archive/`, the one-off scripts that were used to
migrate the community into Gather (members, households, groups, photos) and
to set up the Google side, along with cleanup scripts from that migration.

Gather has no API for any of this, so most scripts drive its web UI with
[Playwright](https://playwright.dev/python/). Google is reached through its
APIs.

## How the group linking fits together

This section covers the linking of Gather groups, Drive, Google Groups,
calendars, and Zoom rooms; the calendar notifications script is separate.

```
Gather group members ──(Gather's Drive sync)──▶ folder Content managers / shared-drive Viewers
                                                   │
                                (groups_drive_sync.gs, hourly)
                                                   ▼
                                          Google Group (email list)
```

Each Google Group's custom footer carries an auto-managed block linking to its
Gather group and its Drive item, and, once the group has them, its Google
calendar and Zoom meeting room:

```
--- Auto-managed links ---
Technology Circle's:
Gather group: https://berkeley-moshav.gather.coop/groups/1093
Google Docs folder: https://drive.google.com/drive/folders/...
Google calendar: https://calendar.google.com/calendar/u/0?cid=...
Zoom meeting: https://us06web.zoom.us/j/...
Meeting ID 812 3456 7890, passcode 123456
```

A community calendar's admin group's footer also links the doc holding the
community rooms' host key (`COMMUNITY_HOST_KEY_DOC_URL` in
`util/meeting_rooms.py`) and the admins' FAQ, a tab of the BM Meetings FAQ
(`ADMIN_FAQ_URL` in `util/calendar_announcement.py`), and names the calendar's **audience**, the
everybody group its events invite and its reminders go to. The audience line
is how the `group_meetings` Apps Script, which can't see Gather's group
types, knows a community calendar from a group's:

```
Zoom host key: https://docs.google.com/document/d/.../edit
Admins' FAQ: https://docs.google.com/document/d/.../edit?tab=...
Calendar audience: all.members@
```

The host key doc can be opened by the Shared Drive's members (the
community), which is judged safe enough, but not by anyone with the link; the
link itself gives nothing away. It's not put in calendar events, which are
emailed to members' own accounts and may be forwarded.

A community calendar's footer can also have an `Also invite:` line, of more
addresses (of any domain, such as a mailing list outside the Workspace)
that every event on the calendar invites along with the audience, but
doesn't remind. `add_new_group.py -I` sets it, and `update_groups.py -g ...
-I` changes it (`-I none` removes it); `group_meetings` then rechecks the
calendar's upcoming events within the hour.

A community calendar made without a Zoom room (`add_new_group.py -z`, for
in-person events) has `Zoom meeting: none` in its footer instead of its
room's lines, and no host key line. Neither script then makes it a room, and
`group_meetings`, which finds no room link, adds no Zoom details to its
events. To give it a room later, delete that line and run
`update_groups.py -g` for it.

The meeting ID and passcode are for members who type them into Zoom instead
of clicking the link; since the link already lets anyone in, showing the
passcode exposes nothing more. Passcodes are six digits, to be easy to type
and read out.

The footer is the only record of which calendar and Zoom room belong to a
group; `update_groups.py` and `add_new_group.py`
create them and write the links. A new calendar is shared with the group's
Google Group as "Make changes to events", so membership of the Google Group
(kept in step with Drive above) decides who can use it. The scripts only set
that starting access: a circle can be restricted so only some members edit
(see "Letting only some members edit a group's calendar" below).

A group linked to a shared drive has a "Shared Drive:" line instead of
"Google Docs folder:". `groups_drive_sync.gs` reads that footer to know which
item's permissions to copy into the group, so a new group starts syncing as
soon as its footer is written, with no redeploy. A group can be linked to more than one
Drive item in Gather, such as the Full Community group, a Viewer of the
whole Shared Drive and a Contributor to one folder in it; its membership
follows only the one its footer links (for a new footer, its only shared
drive), and the others just give its members access. `update_groups.py`
stops if it can't tell which one that is, and `audit_group_memberships.py`
reports it. Rewriting the block keeps any
calendar and Zoom links already in it, along with anything written above it.

The footers are also where the `circle_agendas` Apps Script finds the groups
for the Circle Structure sheet: each circle and working group whose footer
links a Gather group and a Drive item gets a row, keyed by its Gather group
ID, so a rename keeps its place.

### Group types

The scripts tell what a group is from the option chosen in Gather's Group
Type selector. The community uses four of Gather's options, each for one of
its own kinds of group (circles and working groups are sociocracy's names);
a group of any other type is left alone. The suffix ends the group's full
name, and its Drive folder's, email list's, and calendar's names (an admin
group's calendar and Zoom room are named without it):

| Our name | Gather Group Type | Name suffix | Drive folder goes in |
|---|---|---|---|
| Circle | `circle` | "Circle" | top level of the Shared Drive |
| Working group | `group` (`WORKING_GROUP_KIND`) | "Working Group" | top level of the Shared Drive |
| Club | `club` | "Club" | the **Clubs** folder |
| Admin group (a community calendar's admins) | `squad` (`ADMIN_GROUP_KIND`) | "Admins" | the **Meeting Admin** folder |

These are `FOLDER_TYPE_SUFFIXES` and `PARENT_FOLDER_NAMES` in
`util/gdrive_config.py`. Only circles and working groups are in the Circle
Structure and get agenda docs. A group's Availability is separate from its
type: one open to everybody gets no calendar or Zoom room, whatever its type.

A circle may be named "Committee" instead of "Circle" ("Finance
Committee", `CIRCLE_NAME_ENDINGS`): it's still of type `circle`, and its
names are left as they are, without "Circle". `add_new_group.py` takes a
name ending in "Committee" for a circle's, and the `circle_agendas` Apps
Script reads a folder named so as a circle's. (Working groups were of
type `committee` until they were changed to `group`, so that "committee"
would mean only a circle's name.)

## Setup

Setting up has two parts: what each admin does to run the scripts on
their own computer, and what was done once for the whole community (the
Google, Zoom, and Airtable apps whose credentials every admin shares).
A new admin needs only the first.

### Each admin

1. Clone this repo, and in its folder make a Python environment and
   install what the scripts need:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   playwright install chromium
   ```
   Run `source venv/bin/activate` again in each new terminal before
   running a script.
2. Put your own Gather admin login in `~/.gather` (`chmod 600`):
   ```
   email = you@example.com
   password = secret
   ```
3. Sign in to Google as `admin@`, in a private browser window on this
   computer, and keep the window open for step 5. The scripts run
   as `admin@`, not as your own account: those that make calendars refuse
   to run as anyone else, because `admin@` owns the group calendars. When
   Google asks for 2-Step Verification after the password, click **Try
   another way** and enter a backup code. The `admin@` password and its
   backup codes are in one entry of the admins' **Berkeley Moshav**
   1Password vault (see "Admin accounts"). Take a code, and delete it
   from the list there, since a code works once. If none are left, make
   a new set in the Admin console (Users → `admin@` → Security → 2-Step
   Verification → Get backup verification codes), signed in as your own
   account in your usual browser, and replace the list in the entry with
   it: a new set cancels the old.
4. Download the community's shared credential files from the same vault,
   where each has an entry of its own, into the repo root (they're
   git-ignored), then `chmod 600` each:
   - `client_secret.json`, the Google app;
   - `zoom_credentials`, the Zoom app;
   - `airtable_credentials`, the Airtable token, only if you'll run the
     maintenance tracker's scripts (see "Airtable API" below);
   - `sheet_urls`, the links of the community's spreadsheets that scripts
     read, one `name = link` a line: `contact_list` (for
     `compare_member_lists.py`, and the archived `import_directory.py` and
     `import_photos.py`; `explorers_sync` keeps its own copy, in a Script
     Property), and, for the archived scripts that read them,
     `circles` (`import_groups.py`, `cleanup_wiki.py`) and `member_roster`
     (`sync_group_memberships_from_sheet.py`). The sheets are shared as
     "anyone with the link can view", so a link is as good as a password to
     them: it stays out of the repo, which is public. Each script's
     `--sheet-url` (`-c` in `compare_member_lists.py`) gives another link.

   Don't make new ones in their place: regenerating the Zoom app's
   secret or the Airtable token breaks every other admin's copy. ("Once,
   for the community" below says how each was made.)
5. Let the scripts use the `admin@` sign-in. Delete
   `~/.google_setup_token.pkl` if it's there, and run a script: it prints
   a sign-in link and waits. Open the link in the private window (the
   sign-in finishes at a page the script serves on this computer, so it
   must be the same one). You're already signed in, so Google doesn't
   ask for the password or a code again: choose `admin@`, and allow the
   access the scripts ask for. Then close the window.
6. The sign-in is saved to `~/.google_setup_token.pkl`, and later runs
   use it. It's an `admin@` sign-in that needs no password or 2-Step
   Verification, so never copy or send it. Delete it only to sign in again; a
   script that needs a scope the saved sign-in lacks asks you to sign in
   again itself. If it may have leaked, remove the scripts' app from
   `admin@`'s connected applications (Users → `admin@` → Security), and
   every admin signs in again.

Run scripts from the repo root, e.g. `python add_new_group.py ...` or
`python archive/data_import/parse_households.py ...`. Every script
supports `-h` for its options, and most support `-n`/`--dry-run`. Logs and
screenshots go to `debug/` (git-ignored).

### Once, for the community

These were done once, and are redone only to replace an app or token.
Their credential files are what each admin gets in step 4 above.

- **Google APIs**: the scripts' Google app is a Desktop OAuth 2.0 client
  in the Google Cloud project **Google-Gather Integration**, and its JSON
  is `client_secret.json`. The project also has the Drive, Admin SDK
  (Directory), Groups Settings, Google Calendar, Gmail, Google Docs, and
  Cloud Identity APIs enabled (Gmail sends the email telling a group about its new
  calendar; Docs makes the maintenance tracker's two Docs
  pageless; Cloud Identity lets `compare_member_lists.py` read groups as
  a member). To set it up again, create a project, enable those APIs,
  and create the client.

  Google asks two things of a script before it acts. Which app is
  asking: Google takes requests only from an app registered in a Cloud
  project, where the APIs it calls are enabled, and `client_secret.json`
  names it. And which account it acts as: the sign-in (each admin's step
  5), where an account allows the app to act as it, with that account's
  access and no more. The saved sign-in is the two together, so neither
  works alone: the file reaches nothing without a sign-in, and a sign-in
  needs the app to ask for it. The account is `admin@`, which owns the
  group calendars, except for `compare_member_lists.py`, which signs in as
  a member; the file never chooses it.

  The Apps Script projects don't use any of this: they're set to the
  "Default" Google Cloud project, a hidden one Google makes and manages
  for each, and ask for access in the Apps Script editor themselves.
- **Zoom API**: in the Zoom App Marketplace, create a **Server-to-Server
  OAuth** app (Develop → Build App), signed in as the account owner or as an
  admin whose role has View and Edit for "Server-to-Server OAuth app" (Role
  Settings → Advanced features) and for Users. Give it these scopes, then
  activate it:

  | Scope | Zoom's name for it | Used for |
  |---|---|---|
  | `meeting:read:meeting:admin` | View a meeting | Checking a group's room still exists, and reading its settings and link |
  | `meeting:write:meeting:admin` | Create a meeting for a user | Creating a group's room |
  | `meeting:update:meeting:admin` | Update a meeting | Fixing a room's topic or settings; new passcodes (`reset_zoom_room.py`) |
  | `meeting:read:list_meetings:admin` | View a user's meetings | Listing the account's meetings, to offer ones matching a group's name |
  | `meeting:delete:meeting:admin` | Delete a meeting | Deleting a meeting that matches a group's name, when you choose to |
  | `meeting:read:list_past_instances:admin` | View a past meeting's instances | Warning about rooms unused for 300 days, before Zoom deletes them at 365 |
  | `user:read:list_users:admin` | View users | Finding every Zoom user's scheduled meetings, to offer ones matching a group's name, and to check for overlaps (`group_meetings`) |
  | `cloud_recording:read:list_user_recordings:admin` | View a user's recordings | Finding new and older cloud recordings, to link them (`group_meetings`) |
  | `cloud_recording:read:list_recording_files:admin` | View a meeting's recordings | Reading a recording's share link and passcode (`group_meetings`) |

  If its creator's role is later reduced, Zoom removes those scopes, so
  transfer the app to another admin first. Its credentials go in a file
  named `zoom_credentials`:
  ```
  account_id = ...
  client_id = ...
  client_secret = ...
  ```
  Finally, in the Zoom web portal's account settings (under Security, the
  passcode requirements), allow passcodes made only of digits, and preferably
  require them so rooms made by hand match. The scripts give every room a
  six-digit passcode, which Zoom rejects if passcodes must contain letters.

- **Airtable API** (for `maintenance_base.py`,
  `sync_maintenance_people.py`, `maintenance_demo.py`, and
  `update_maintenance_docs.py` only): in Airtable's
  [Builder Hub](https://airtable.com/create/tokens), signed in as
  `admin@`'s Airtable account, which owns the workspace, create a
  personal access token with the scopes
  `data.records:read`, `data.records:write`, `schema.bases:read`, and
  `schema.bases:write`, and access to the maintenance bases it should
  reach. A token acts as the account that made it, with no more access
  than that account has, and stops working if that account loses access
  or is removed; so it's made from `admin@`'s account, not a member's
  own, and changes the scripts make show as `admin@`'s. To see which
  account a token acts as, Airtable's `whoami` endpoint
  (`https://api.airtable.com/v0/meta/whoami`) returns its user ID. It
  goes in a file named `airtable_credentials`:
  ```
  token = pat...
  ```
  There's a token for each use, all made from `admin@`'s account. The names
  are only labels, which can be changed without affecting the token:

  | Token | Bases | Scopes | Kept in |
  |---|---|---|---|
  | Admin scripts (test + real) | both | the four above | `airtable_credentials` |
  | Cloud sessions (test base only) | test | the four above | the cloud environment's network secrets |
  | Apps Script (real base) | real | `data.records:read` and `data.records:write` | the `maintenance_tracker` project's Script Properties |

  Choose each token's bases one by one, not a whole workspace. Never give
  the cloud sessions' token the real base, which holds members' details; if
  one token is both that and the admins', leave it to the cloud sessions and
  make a new one for the admins. Giving a token another base doesn't change
  its value, but **Regenerate** does, and breaks every copy.

  A Claude Code cloud session uses a token that reaches only the test base,
  saved on its environment as a network secret for `api.airtable.com`, not
  in a file; there, set `AIRTABLE_TOKEN=proxy-injected`, and the session's
  network puts the real token in. Base IDs aren't kept anywhere: the
  script finds a base by its name.

### Admin accounts

`admin@` is a shared account, the one the scripts and Apps Scripts run as,
and nobody reads its mail directly. Its mail, filtered (leaving out calendar
replies, for example), is forwarded to the `admin-forwarding@` Google Group,
whose members are the community's super admins. The forwarding is a
**Content compliance** rule in the Admin console (Apps → Google Workspace →
Gmail → Compliance), not a filter in `admin@`'s Gmail, so any super admin
can see and change it without signing in as `admin@`. It leaves out mail to
the thread aliases (`thread@` and the others: see `email_threads/README.md`),
whose messages `email_threads` handles.

The admins share credentials in a 1Password vault, **Berkeley Moshav**,
not with any one person or in email. One entry holds `admin@`'s password
and its current set of 2-Step Verification backup codes; others hold the
shared credential files each admin needs to run the scripts
(`client_secret.json`, `zoom_credentials`, `airtable_credentials`, and
`sheet_urls`).
When one of those is replaced, its entry is updated too.

The backup codes are how an admin signs in as `admin@` (step 3 of "Each
admin" under "Setup"), and the way back in if the phone or app `admin@`
uses for 2-Step Verification is lost. Google gives ten codes at a time, each working
once, and a new set, which any super admin can get in the Admin console
(Users → `admin@` → Security → 2-Step Verification), cancels the old.
So whoever uses a code deletes it from the entry; when only a few are
left, or they may have leaked, someone makes a new set and replaces the
list. Making a set without updating the entry leaves the other admins
holding codes that no longer work.

Each super admin also has an account of their own in the Workspace: a
**Cloud Identity Free** user (no Gmail mailbox, so no Workspace license),
which is a super admin and a member of `admin-forwarding@`. Since the
account has no mailbox, a rule in the Admin console (Apps → Google
Workspace → Gmail → **Default routing**) sends its mail to the person's own
address: a single-recipient rule matching the account's address that
changes the envelope recipient to theirs, for recognized and
non-recognized addresses alike. The admins' rules go at the top of the
list, above the catch-all rule for All recipients (which acts only on
non-recognized addresses), so each address's own rule comes first; Gmail
puts a new rule at the bottom, so after saving it, click **Reorder** on it
and enter 1 to move it to the top. (Entering the catch-all's position puts
it one below that, still under the catch-all.) Each account's recovery email is also the
person's own address, and its recovery phone their phone.

`add_super_admin.py` sets up such an account for a Gather member, except
for the routing rule, which it tells you how to add: Google has no API for
routing rules. It also asks you to check that `admin@` is still the
primary admin (Account → Account settings → Profile → Primary admin), and
to change it back if it isn't: once, the primary admin changed to the new
account about a minute after it was made a super admin. Google doesn't
document this, and has no API to read or set the primary admin, so the
script can't check it itself.
The new admin gets in like this:

1. The script prints the account's temporary password; give it to them
   yourself (in person, or by phone or text), not by email. It also opens
   a draft email to their own address saying how to sign in, without the
   password.
2. They sign in at admin.google.com with the new address and that
   password, in a private browser window so their own Google account isn't
   in the way, and choose a new password.
3. They set up 2-Step Verification, and are added to the **Berkeley
   Moshav** 1Password vault.
4. To run the scripts, they follow "Each admin" under "Setup", which
   signs them in to the scripts once as `admin@` (with a backup code for
   its 2-Step Verification).

A super admin can't reset a forgotten password by email unless super-admin
account recovery is turned on (Security → Account recovery), so if they
lose theirs, another super admin resets it (Users → the account → Reset
password) and gives them the new one the same way.

### Changing the host key

The group rooms under `circle-zoom-hosts@` share one host key: that
Zoom user's. (A room moved to another Zoom user takes that user's host key
instead; `move_zoom_room.py` reminds you to give it to the group's
facilitators.) It's given privately to each group's facilitators, so they can
claim host in their group's room. Change it only when it has leaked or a
facilitator who knows it shouldn't any more, since every facilitator in every
group then needs the new one. It's changed by hand, not by a script: sign in
to the Zoom web portal as `circle-zoom-hosts@`, open
**Profile**, and edit **Host Key** (6 to 10 digits; Zoom rejects easy ones like 123456).

The community calendars' rooms have their own host key, the
`community-zoom-hosts@` Zoom user's, changed the same way.
It's kept in the "Community Events Zoom Host Key" doc in the Shared Drive's
Meeting Admin folder, linked from every admin group's footer; after changing
the key, update the doc.

### Setting up community calendars

Before making the first community calendar's admin group:

1. Make a top-level folder named **Meeting Admin** in the Shared Drive (the
   scripts put admin groups' folders in it, and the `circle_agendas` Apps
   Script leaves groups whose folders are there out of the Circle Structure).
2. Check that Gather's "Squad" group type is `squad` in its group form
   (`ADMIN_GROUP_KIND` in `util/gdrive_config.py`); `add_new_group.py -t a -n`
   doesn't check it, but a real run fails to create the Gather group if it's
   wrong.
3. Check that the "Community Events Zoom Host Key" doc's General access is
   "Restricted", not "Anyone with the link": the Shared Drive's members (the
   community, admins included) can open it, and no one else should.
4. Make sure `all.members@` (the audience) lets
   `admin@` post, or the reminders it sends there bounce.
5. Push the `group_meetings` and `circle_agendas` Apps Scripts (`clasp push`
   in each folder).
6. The admins' guide, `community-calendar-admins-guide.md`, is also a
   [Google Doc](https://docs.google.com/document/d/1CO85_1BlMX_ONiSGp9g6B2svbi-ZGEa89YtMj8H6tkE/edit)
   linked from the emails to admins
   (`ADMIN_GUIDE_URL` in `util/calendar_announcement.py`). The repo's copy is
   the source: when it changes, update the doc to match. The doc gives each
   address whole, where the repo's copy gives only its name and `@`.

Then, for each calendar:

```bash
python add_new_group.py -N Community Meetings -t a -m Dana
```

#### Trying one out

To try a community calendar without emailing the whole community, make a
small Google Group to stand in for it (say `calendar-test@`, with a few
willing members, letting `admin@` post), and a test calendar whose audience
it is:

```bash
python add_new_group.py -N Calendar Test -t a -m Dana -A calendar-test
```

`add_new_group.py` stops if the audience isn't a Google Group, and warns if
it doesn't let everyone in the organization post (so `admin@`'s reminders
would bounce); it checks `all.members@` the same way for a real calendar.
Its events then invite, and remind, only `calendar-test@`. The rest of the
community isn't emailed, but test events do show on the All Berkeley Moshav
Events calendar, which everyone can view, so give them titles like "TEST" and
delete them afterwards. Clash emails go to the test admin list and
`calendaring-alerts@`; a test event that overlaps a real community-wide event
also emails that calendar's admins, so pick free times. Afterwards, delete the
test group (in Gather, its Google Group, folder, calendar, and Zoom room), or
change its footer's "Calendar audience:" line by hand to make it real.


### Letting only some members edit a group's calendar

Every member of a group can add and change events on its calendar to begin
with. If a circle wants only a few designated members to do that, change the
calendar's sharing by hand; the scripts leave it alone afterwards (they only
share a calendar with its group when it isn't shared with the group at all).

1. Sign in to Google Calendar as `admin@` and open the
   group calendar's **Settings and sharing**.
2. Under **Share with specific people or groups**, change the group's email
   list to **See all event details**.
3. Add each designated member with **Make changes to events**. They need a
   Google account (a personal Gmail address is fine).
4. Optionally, give the circle's admin **Make changes and manage sharing**, so
   they can change who edits without asking the Technology Circle.

Members who can't edit still get every meeting's invitation.
`update_groups.py` shows a restricted calendar in its
status line as "calendar (members can view, not edit)".

## Directories

| Directory | Used for |
|---|---|
| `.` (root) | The scripts used day to day to create and maintain groups, plus setup files and design notes |
| `groups_drive_sync/` | Apps Script project that syncs each Google Group's membership from its Drive item |
| `calendar_notifications/` | Apps Script project that announces and gatekeeps events on the shared community calendar |
| `group_meetings/` | Apps Script project that adds Zoom rooms and guests to group calendar events, warns about overlapping meetings, and links Zoom recordings |
| `circle_agendas/` | Apps Script project for the circle agenda docs (building them, and the web app their links run) and the Circle Structure sheet and doc |
| `email_threads/` | Apps Script project for `thread@` and the other thread aliases: email threads sent to a whole list whose replies go only to those taking part |
| `explorers_sync/` | Apps Script project that keeps `explorers@` in step with the contact list's Explorer and Waitlist rows |
| `maintenance_tracker/` | The maintenance tracker: its design, the circle's guide to using it, and the parts below |
| `maintenance_tracker/base/` | The tracker's Airtable base as files: its tables and fields, its starting rows, and the guide to setting a base up (the views, forms, and interfaces made by hand) and to using it |
| `maintenance_tracker/apps_script/` | Apps Script project that acknowledges and follows up maintenance requests in the Airtable base, and backs it up |
| `maintenance_tracker/pages/` | The sources of the tracker's two Google Docs, which hold its links: one for members and one for the circle |
| `util/` | Shared Python modules used by the scripts |
| `tests/` | Unit tests (`pytest`) |
| `archive/` | One-off scripts and plans that are no longer in use, kept for reference |
| `archive/data_import/` | Scripts that were used to populate Gather from the community's spreadsheets and website |
| `archive/google_setup/` | Scripts that were used to set up the Google Groups and Drive links for the existing groups |
| `archive/circle_agendas/` | The probes that were run to see what Apps Script can do to an agenda doc, before the docs were built |
| `archive/cleanup/` | Scripts that were used to undo earlier approaches (old wiki pages, Mailman lists, Drive group permissions) |
| `debug/` | Created at run time for logs and screenshots; not in git |

## Scripts

### Root: group creation and maintenance

- **`add_new_group.py`** creates a complete new group in one step: the Drive
  folder, the Google Group (optionally with a shorter address), the Gather
  group with its manager (`-m`: a prefix of their first name, last name, or
  email, or their first name and last initial, as in `-m alex g`), and the group's calendar and Zoom room; links them
  all together; unless it's a club or an admin group, has the group put under its parent
  (`-p`, a circle, or for a working group a circle or working group, given by a
  prefix of its name or its acronym, such as `-p clc`, which must name just
  one of those: other groups it matches, such as clubs, are passed over) in the
  Circle Structure, by writing the parent to "Circle structure
  placements.json" in `admin@`'s My Drive for the `circle_agendas` Apps
  Script, which adds the group to the sheet from its footer within the hour;
  for a circle or working group, creates its agenda doc (unless
  `--no-agenda-doc`), for the `circle_agendas` Apps Script to build; and opens a welcome email to the new list as a draft in
  your mail program. The type (`-t`) is otherwise taken from the name's
  ending (see "Group types"); a name ending in "Committee" makes a circle,
  named without "Circle". With `-t a` (`--type admin`), it makes a community
  calendar's admin group instead (Gather type "Squad";
  `-N Community Meetings -t a -m Dana`, or a name ending in "Admins"): its
  Gather group, folder (in the Shared Drive's "Meeting Admin" folder), and
  Google Group named "Community Meetings Admins"
  (`community-meetings-admins@`); its calendar "Community Meetings"; its
  room "Community Meetings Zoom Room", under `community-zoom-hosts@`; the
  host key doc's and the admins' FAQ's links and the calendar's audience,
  `all.members@`, in its footer (`-A`/`--audience` names another, for trying a calendar out); no parent
  and no agenda doc; and a welcome email telling the admins how
  community-wide events are scheduled. `-I`/`--also-invite` names more
  addresses its events invite (see "How the group linking fits together").
  `-z`/`--no-zoom` makes it with no
  Zoom room, for a calendar of in-person events (see "How the group linking
  fits together").
- **`update_groups.py`** brings every group (or one,
  with `-g`, given like `add_new_group.py`'s `-p`) into line: offers to find or create a missing Drive folder or
  email list, enforces the Google Group settings, gives each group a calendar
  and Zoom room, and writes the footer links. (It was
  `update_groups_in_google_and_hierarchy` while it also kept the Circle
  Structure wiki page; the `circle_agendas` Apps Script now keeps the Circle
  Structure, from the footers.) A community calendar's admin group (Gather
  type "Squad") is handled like `add_new_group.py -t a` makes it: a new
  folder for it goes in "Meeting Admin", and it and a new Google Group are
  named "<Calendar> Admins"; its calendar is named without "Admins", and
  its room "<Calendar> Zoom Room", under `community-zoom-hosts@` (only a
  no-fixed-time meeting of that user can be used); its footer gets the host
  key and admins' FAQ links and the audience line (`all.members@` unless it names another);
  one whose footer says `Zoom meeting: none` gets no room and no host key
  link (but still the FAQ link); with `-g`, `-I`/`--also-invite` replaces its footer's "Also invite"
  addresses (`-I none` removes them); the email about its new calendar is the admins' version
  (how to schedule community-wide events); and it gets no agenda doc. Its first run also creates the
  "All Berkeley Moshav Events" calendar, which it shares view-only with the
  everybody groups (with `-g`, only if `--share-all-events` is given, since
  finding them means reading every group from Gather). When it creates a group's calendar, it emails the
  group's list from `admin@` (replies going to `calendaring-alerts@`), once
  the footer links the calendar and Zoom room: a link for everyone to add
  the calendar, and steps for meeting organizers to move the group's
  meetings onto it. The email names the group by its full name
  ("Membership Circle", not "Membership"; a pod's name, like "Garden Pod",
  is left as it is). A dry run shows each email it would send.
  `--announce-calendar` sends it even when the calendar already existed
  (with `-g`, to one group; without, it asks before emailing every group).
  With `-g`, `-e`/`--email-draft` opens the email as a draft in your own
  mail program instead, for you to review and send from your own address;
  a draft is plain text, without the Reply-To or the calendar icon.
  A group's calendar is named after its Gather group; with `-g`,
  `-f`/`--full-calendar-name` names it by the group's full name instead, ending
  with its type ("Technology Circle", "Garden Working Group"), creating or
  renaming it so (a pod's name, like "Garden Pod", gets no type added).
  Later runs leave a calendar named that way as it is.
  Calendars are shared with groups without Google's
  "shared a calendar" email, which for a group goes to the group's address
  and has a button that does nothing for members; members add a calendar
  from the link in the group's footer.

  With `-n` (a dry run), `-q`/`--quiet` shows only what would change, and
  any warnings and errors, leaving out the progress lines and each group's
  "in place" status (the log file still gets everything); it ends with
  "Nothing would change." if nothing would. If the run asks a question
  (with `-m`, or about a group's matching Zoom meetings), what the
  question is about is shown just before it.

  With `-a`/`--agenda-docs` (with `-g`, for that group alone), it also gives
  every circle and working group (not everybody groups) that has a Drive item and an email list an agenda doc,
  "<Group> Agenda", created empty in its Drive item and labelled for the
  `circle_agendas` Apps Script to build within minutes; a group that has
  one keeps it. Each run (with `-g` too) writes every Gather member's
  short name
  (first name, with the last initial, without a period, if another member
  shares it), by
  their Gather email and their Google Email, to "Circle agenda member
  names.json" in `admin@`'s My Drive, so the circle agenda docs list
  members by name (see `circle_agendas/README.md`). When the file changes
  (or, in a dry run, would), it logs how many addresses are added, removed,
  and renamed, then each one.

  Calendars, Zoom meetings, and events match a group when their names are
  like the group's, or contain its acronym (for the "Development, Finance,
  & Legal Circle", "DF&L", "DFL", or "D.F.L."). When a group's footer links
  no calendar, it asks which of the matching calendars is the group's, or
  creates one. When it links no
  Zoom room, it lists every scheduled meeting in the Zoom account whose name
  matches the group's (any user's, of any kind, with its owner and schedule,
  and the matching calendar events held in it; if those events weren't
  offered for moving, because the group's calendar already existed, it says
  so and suggests `-m`/`--move-events`),
  then asks of each one in turn whether to use it as the room, ignore it, or
  delete it. Only a no-fixed-time meeting of `circle-zoom-hosts@`,
  `berkeley@` (the second Zoom user, at urbanmoshav.org), or
  `community-zoom-hosts@` can be used, since Zoom
  can't change a meeting's type; choosing a second one to use
  asks to confirm the switch, and what to do with the first. Nothing changes
  until the end, when it shows what it will do and, if it will delete any
  meeting (whose link then stops working), asks you to type `delete`. Unless
  a meeting is used, it creates a room. A dry run asks the same questions but
  changes nothing. `add_new_group.py` doesn't look for matches: a new
  group's calendar and room are made new (or, on a re-run with `-i`, are
  the ones its footer links), and it offers no events to move; run
  `update_groups.py -g ... -m` afterwards for that.

  When it creates a group's calendar, or for every group with
  `-m`/`--move-events`, it looks for the group's meetings on other calendars:
  every calendar on `admin@`'s calendar list (its own, including its primary
  calendar, and the ones it's subscribed to) except the group calendars, the
  all-events calendar, and Google's holiday and birthday calendars. It lists
  the events in the next 12 months whose titles match the group's name
  (each repeating series once, leaving out series that have ended, and
  naming the matching Zoom meeting an event is held in, if any), then asks
  of each whether to copy it to the group's calendar, delete it, both, or
  skip it. A copy keeps the title, description, location, times, and repeat
  rule, but not any Zoom or Meet link (so the group's room is
  added); occurrences of a series that were moved or changed become one-off
  events. For each of a copied event's guests who isn't in the group, it
  asks whether to invite them to the copy (they're emailed along with the
  group, once the copy gets the group's room), share the group's calendar
  with them (view only, with Google's email), both, or neither. A series'
  copy starts at its next occurrence (the list shows both
  the original's first date and the copy's), and ends when the original
  would. Copies are tagged with the original, so they aren't offered again.
  Deleting needs edit access to the event's calendar: an event organized
  there is cancelled for everyone, with Google's cancellation emails; an
  invitation is removed from that calendar only.

  For an event organized on a calendar `admin@` can edit, "both" is
  replaced by "move", which uses Google's own move: the group's calendar
  becomes the organizer, and the event keeps its ID, guests, and past
  occurrences, so nobody's invitation is cancelled. Its Zoom or Meet link
  and any rooms are then removed, from its changed occurrences too.
  Its guests who aren't in the group stay invited, and it asks only
  whether to share the group's calendar with each. Invitations can't be
  moved (Google moves only the organizer's event), so they're offered
  "both" as before. As with Zoom meetings,
  nothing changes until the summary, and deleting asks you to type
  `delete`. `add_new_group.py` does this when it creates the calendar.
  Calendars `admin@` can't see (other members' own calendars) aren't
  searched; to include one, share it with `admin@` and add it to
  `admin@`'s calendar list.
- **`reset_zoom_room.py`** gives a group's Zoom room a new passcode, and so a
  new link, both of which it writes into the group's footer, for when a link has
  leaked. `-g` names the group by its Google Group's address, or by a prefix
  of its name or address or its acronym (such as `-g clc`), which must match
  just one group.
- **`move_zoom_room.py`** moves a group's Zoom room to another Zoom user, to
  keep its meetings from clashing with others' (a Zoom user can run only one
  meeting at a time). It lists every Zoom user a group's room may be under
  (`ROOM_USERS` in `util/zoom_utils.py`: `circle-zoom-hosts@`, the default,
  `berkeley@`, and `community-zoom-hosts@`), the room's current one
  included, and under each, the conflicts the room's meetings would have
  there in the next 8 weeks: overlaps, or gaps of less than 15 minutes, with
  meetings in that user's other rooms or scheduled in Zoom under it, as
  `group_meetings` checks them. It also lists any conflicts between the
  room's own meetings, which no move fixes. Then it asks which user to move
  the room to (Enter, or the current user, changes nothing; `-u N` picks
  without asking, and `-n`/`--dry-run` only lists). It asks Zoom to schedule
  the room for the new user, which keeps its meeting ID and link; if Zoom
  refuses (it can, unless the users have scheduling privilege for each
  other) or the room hasn't moved, it prints how to move it in Zoom's web
  portal and waits while that's done. If the link changed anyway, it writes
  the new one into the footer. Then it reminds you that the group's
  facilitators need the new user's host key. Within the hour,
  `group_meetings` names the new Zoom user in the group's events. A
  community calendar's room can't be moved: it stays under
  `community-zoom-hosts@`. `-g` names the group as in `reset_zoom_room.py`.
- **`audit_group_memberships.py`** is a read-only report of where a group's
  Gather membership, Drive permissions, and Google Group membership disagree,
  plus setup problems and anyone else with access to its Drive item
  (for every group, or one given with `-g`, like `add_new_group.py`'s `-p`).
- **`compare_member_lists.py`** is a read-only report of every address
  that isn't in all of the community's whole-community sources: the four
  email lists (`all.members@`, `members-and-explorers@`, and
  `berkeley.moshav@` and `berkeley.llc@` at urbanmoshav.org), the contact
  list spreadsheet, and the Gather directory's adults who haven't left.
  `members-and-explorers@` is counted as the members of `all.members@` and
  `explorers@` together, which is what it's made of. It prints each
  source's size, then a ✓/✗ table of those addresses, with `explorers@` as
  a column of its own, each address's Status from the contact list
  (Member, Explorer, ...), and its name from Gather (or else the contact
  list), sorted by Status (in the order the statuses first appear in the
  sheet), then name. Gmail's
  ignored dots and "+suffix" count as the same address, and a list's member
  that is itself a group is replaced by its members. The contact list is
  read by its link, `contact_list` in `sheet_urls` (see "Each admin" under
  "Setup"); `-c` gives another link, or a CSV or TSV file downloaded from
  the sheet. Its addresses are in every column whose heading contains
  "email". Gather is read with the login in `~/.gather` (`--no-gather`
  leaves it out). The lists are read as a member of them (a personal Google
  account), not as `admin@`, which can't see the urbanmoshav.org groups,
  through the Cloud Identity Groups API, which shows a member a group's
  members if the group's "Who can view members" setting includes them; a
  source it can't read is reported and left out. The sign-in is saved to
  `~/.google_member_token.json`; delete it to sign in as someone else. It
  asks only for "See any Cloud Identity groups that you can access,
  including group members and their emails"
  (`cloud-identity.groups.readonly`), which can't change anything; the
  sheet is read by its link, with no Google permission. It needs the Cloud
  Identity API enabled in the Google Cloud project, and the project's
  OAuth consent screen open to accounts outside the Workspace (External,
  with the account added as a test user while the app is in Testing): an
  Internal app refuses a personal account's sign-in.
- **`count_event_exceptions.py`** is a read-only report of the changed and
  cancelled occurrences ("exceptions") of recurring events, for working out
  why guests who don't use Google Calendar get many emails about one
  series. Google shows a Google account a series as one event, and emails
  it once; anyone else gets one email for the series and one more for each
  exception, so inviting a Google Group to a series with 300 exceptions,
  or removing it, sends its non-Google members about 300 emails. For each
  series with exceptions from today on, on every calendar on the signed-in
  account's list (`-c` for those whose name or ID starts with a prefix;
  `-t` for series whose title contains some text), it shows how many there
  are, how many are cancelled, how far ahead they go, its repeat rule and
  number of guests, what differs in them from the series (time, title,
  description, location, guests, guests' responses, Zoom or Meet link),
  and the months they were last changed in, most exceptions first; `-v`
  lists each one, with whose responses differ, and for one that differs in
  none of those ("other"), the event fields that differ. Run
  it signed in as `admin@` for the group and community calendars. It asks
  only for "See and download any calendar you can access using your
  Google Calendar" (`calendar.readonly`), which can't change anything; the
  scripts' saved sign-in, which can also edit calendars, serves it, and if
  there's none, the sign-in it saves has only that, so the next other
  script asks you to sign in again.
- **`summarize_vtt.py`** puts videos' captions, and a summary of each, beside
  the videos in Drive. Given a Drive folder's link and a local folder of
  `.vtt` files downloaded from Drive's video player (`~/Downloads` if left
  out), it finds, for each one, the video it's named after anywhere under
  the Drive folder (Drive names the captions of `Tour.mp4`
  `Tour.mp4-en-asr.vtt`, and a browser saves characters like `?` as `_`,
  which it allows for; videos are `.mp4` or `.mov`), and adds the captions
  and `Tour.mp4.summary.txt` to that video's folder. If any `.vtt` file doesn't
  match exactly one video, it lists those files and stops before uploading
  anything; if a summary or upload fails, it stops there. Files already in
  Drive are left alone, so it can be run again (delete a summary to have it
  redone). `-n` shows the matches only; `-v` shows the files already done,
  and lists every video under the Drive folder if a file has no unique match. `-l` only lists the videos
  with no `.vtt` file beside them in Drive, with their links, to download
  their captions from. Gemini writes the summaries, from the
  captions' text, which is sent to Google's Gemini API: it needs an API key
  in the `GEMINI_API_KEY` environment variable, from
  [Google AI Studio](https://aistudio.google.com), billed separately from the
  Workspace. The new files are shared with whoever can see the folder. It
  asks only for "See and download all your Google Drive files"
  (`drive.readonly`), to find the videos, and "See, edit, create, and delete
  only the specific Google Drive files you use with this app"
  (`drive.file`), to add its own. It runs as your own Google account, not
  `admin@`: one that can add files to the videos' folders. The sign-in is
  saved to `~/.google_vtt_summaries_token.json`, apart from the `admin@` one; delete
  it to sign in as someone else. A personal account needs the OAuth consent
  screen set as for `compare_member_lists.py` (above); while the app is in
  Testing, Google ends the sign-in after a week, and the script asks again.
- **`add_group_wiki_page.py`** creates a wiki page for one group, given
  by a prefix of its name or its acronym.
- **`seed_circle_structure.py`** copies each group's parent from the old
  Circle Structure wiki page in Gather into the Circle Structure sheet, once,
  before `setupCircleStructure` makes the sheet (see
  `circle_agendas/README.md`): it writes the parents, by Gather group ID, to
  "Circle structure placements.json" in `admin@`'s My Drive, and the
  `circle_agendas` Apps Script gives them to the groups whose Parent is
  still empty, if the rules allow it, as soon as the groups have rows. Rows without a
  `[Members]` link, and the rows under them, are listed and skipped.
- **`change_group_email_alias.py`** gives a group's Google Group a new, usually
  shorter, address and moves the Gather group's email list over to it.
- **`add_super_admin.py`** makes a Gather member a super admin of the
  Workspace with an account of their own (see "Admin accounts" under
  "Setup"). It lists the adults in the directory (`-m` narrows the list to
  names containing it) and asks which one. Then it creates the account,
  named after their first name (`-a` picks another name), as a Cloud
  Identity Free user with a temporary password to change at the first
  sign-in, their own address (from Gather, or `-e`) as its recovery email,
  their Gather phone as its recovery phone, and their Gather ID; makes it a
  super admin; and adds it to `admin-forwarding@`. It prints the
  Default routing rule to add in the Admin console, and where to move it in
  the list, and waits while you add it; asks you to check that `admin@` is
  still the primary admin, and change it back if not, since making a super
  admin once changed it; and then prints the temporary password and opens a
  draft email to the member saying how to sign in. Run again for a member, it skips what's
  done, only updating an existing account's recovery email and phone; it
  stops if the address is someone else's.
- **`email_google_sign_in.py`** opens a draft email asking the members who
  have no Google account in Gather to sign in with one (or link one), with
  their addresses in Bcc. Gather's invitation doesn't say that a member who
  picks a password instead gets no access to the Shared Drive, and so isn't
  added to the email lists either; and only the member can link an account.
  It lists the adults in the directory who haven't left, have an email
  address outside the Workspace, and have no Google Email; `-m` keeps only
  names containing it and `-x` leaves them out (both can be repeated). Use
  `-x` for anyone who's only in the directory and can't sign in, whom
  the export doesn't tell apart. It sends nothing: the draft opens in your
  own mail program. `-n` prints the email and who it's for instead.
- **`maintenance_base.py`** keeps the maintenance tracker's Airtable base in
  step with `maintenance_tracker/base/schema.json`: `diff` shows what the base lacks,
  `apply` creates the missing tables and fields and adds missing options to
  select fields, and `seed` loads the starting rows in
  `maintenance_tracker/base/seed.json` (the building's 36 units and its
  common areas, and the names of the Links table's rows, whose values are
  filled in by hand). It never deletes or
  retypes anything, and lists what must be done by hand: the views,
  making a formula a table's primary field (so a request shows as "R-3
  Bath fan rattles" wherever it's linked), and making a link hold only one
  record, none of which Airtable's API can do, and anything in the base that disagrees with the file. The forms
  are made by hand too, but the API doesn't show them, so it can't check
  them. It works on the test base, "Building Maintenance
  (test)", unless given `--real`, which asks you to type the real base's
  name before changing it.
- **`sync_maintenance_people.py`** copies the adults in the Gather directory
  into the maintenance tracker's People table: name, email addresses,
  phone, and unit, as a link to its Locations row. A person's Name there
  is only first name and last initial ("Dana S"), or the full name where
  two adults would share that or a row left by someone who's gone already
  has it, since the request form shows the list to
  anyone with its link; Full name holds the rest. It matches people by
  Gather ID, adds and updates them, and marks as moved out anyone whose
  departure date has passed or who's gone from the directory; it deletes
  nobody, and leaves alone the fields the circle sets in Airtable and rows
  added there by hand. Like `maintenance_base.py`, it works on the test
  base unless given `--real`.
- **`maintenance_demo.py`** fills the maintenance tracker's test base with
  demo data, for showing the tracker to the circle. It deletes every row
  except in Locations, People, and Links, and writes a made-up, consistent set:
  requests at every stage, with the repeats the weekly digest looks for
  (one fan model in four units, leaks down one stack), their updates,
  warranty claims, warranties (each starting on `WARRANTY_START`),
  fictional organizations, assets, guides, and maintenance plans and work.
  The circle members are whoever is ticked as one in People (tick them
  first), the coordinator first: they own the requests, in turn, and write
  the updates. Reporters are people living in the units the requests are
  in, so no member's name is in the script. Dates are relative to the day
  it runs, but every request's Submitted is that day, since Airtable can't
  backdate it. Each request and update carries the `maintenance_tracker`
  Apps Script's own markers, so the script sends no email about them. It
  works only on the test base, and asks you to type its name first unless
  given `--yes`; `-n` shows what it would write.
- **`update_maintenance_docs.py`** writes the maintenance tracker's two
  Google Docs from their sources in `maintenance_tracker/pages/`: the
  members' "Building maintenance" (`maintenance-tracker-members-page.md`)
  and the circle's "Maintenance tracker: start here"
  (`maintenance-tracker-start-here.md`). Both are in the circle's folder,
  which every member can open. The repo is public, so each link in the
  sources is a placeholder, filled from the base: `[[base]]` with the
  base's link, `[[coordinator]]` with the first name of the person ticked
  as Coordinator in People, `[[update-links]]` with a list of the circle's
  members, each name a link to that person's own "Log an update" form
  (their Update form link in People), `[[members-page]]` with the members'
  Doc's link, and the others (`[[status-page]]`, `[[after-hours-number]]`)
  from the base's Links table, where the `maintenance_tracker` Apps Script
  finds the same links. It joins the sources' wrapped lines, replaces each
  Doc's whole contents, keeping its address and sharing, and sets it to
  pageless (continuous scroll). It finds the start-here Doc by its title,
  which is made by hand, and the members' Doc by its title in the same
  folder, creating it there if there isn't one. It stops if a placeholder
  has no value. `-n` shows what it would write. Like the other maintenance
  scripts, it reads the test base, which holds the demo data, unless given
  `--real`; until the real base is set up, the Docs link to the test base,
  and say so: text the sources wrap in `{{trial: …}}` (a notice under the
  title, and a few words elsewhere) is kept for the test base and left out
  with `--real`.
- **`setup.sh`** installs and starts a local Gather development instance, for
  trying scripts out safely before running them against the real site.

### Apps Script projects

All are deployed to Google with [`clasp`](https://github.com/google/clasp)
(`clasp push` from the project's directory).

- **`groups_drive_sync/groups_drive_sync.gs`** runs hourly. For every Google
  Group whose footer links a Drive item, it makes the group's members match
  the item's Content managers (folder) or Viewers (shared drive), and emails
  any membership changes to group-sync-alerts@. Its
  directory also holds `gdrive_item_map.json`, a cache of Drive IDs to
  Gather's linked-item IDs that the Python scripts use.
- **`calendar_notifications/calendar_notifications.gs`** watches the shared
  community calendar (`share@`): it emails a community
  group when one of its members adds an event, and removes invitations from
  anyone who isn't allowed to add events (events organized on calendars
  `admin@` owns or can edit, such as the group and community calendars, are
  always allowed), and only invitations sent to `admin@` or `share@`
  themselves: ones that reach `admin@` because it's in a list an event
  invites are left alone. It works on whole events, so a recurring invitation is
  removed or announced once, as a series: removing each occurrence
  separately, as it did until December 2026, made Google email non-Google
  guests once per occurrence (see its README). See
  `calendar_notifications/README.md` for deployment.
- **`group_meetings/group_meetings.gs`** runs every 5 minutes, as
  `admin@`, over every group calendar linked from a footer. It limits the
  invitations it sends: none for a changed occurrence of a series, none for
  a series with more than 5 changed occurrences (it emails
  `calendaring-alerts@` instead), and at most 10 events' a run (the rest
  are held until `sendHeldInvites` is run by hand; see its README).
  Each event the group calendar organizes gets the group's Zoom room (link,
  meeting ID, passcode, and the number and name of the Zoom user that owns
  the room) with a link to the "BM Meetings FAQ", in place of
  any "Zoom link to follow" line, and the group and the all-events calendar as guests, unless it's marked `[no zoom]`,
  has another meeting link typed in, or its location is a street address
  and it isn't marked `[zoom]` (then it gets only the guests, and loses a
  block written before it had the address).
  An event of a group with a circle agenda doc also gets a link to the doc,
  once the doc has been built (it has a "Circle Info" tab), removed again
  if the doc is trashed or deleted. An event marked
  `[no invite]` doesn't get the group as a guest, nor a reminder unless it
  has a reminder tag. One marked `[no agenda]` doesn't get the agenda doc's
  link, and "+ New meeting" in the doc (`circle_agendas/`) passes it over.
  A community calendar (one whose admin group's footer names an audience)
  is handled like a group's, except that its events invite the audience,
  not the admin group, and get no FAQ line; their reminders go to the
  audience, with replies to the admin group; and its clash emails go to
  the admin groups, naming the calendars. A community calendar's room isn't
  moved to another Zoom user (all community rooms are under
  `community-zoom-hosts@`, Zoom user 3, so they clash only with each other
  and with the few groups' rooms moved there), but when one clashes with a
  group's meeting, moving the group's room is offered.
  An event that's only a copy of someone's invitation gets its organizer an
  email asking them to create it on the group calendar instead. Each group
  gets a reminder email before each of its meetings: 24 hours before, unless
  its agenda doc's Remind before meetings row says another time (or "none"), or
  the event says `[remind 2 hours]` or `[no reminder]`. It also
  checks the next 8 weeks for meetings in rooms of the same Zoom user that
  overlap or are less than 15 minutes apart, including ones scheduled
  directly in Zoom, and emails the groups involved (and, for a meeting
  scheduled directly in Zoom, calendaring-alerts@, for the
  Technology Circle), listing their options: moving one meeting to another
  time (with a link to the all-events calendar for finding a free time),
  holding one on a personal or work Zoom account, and, where a group's room
  could help, having it moved to another of our Zoom users
  (`move_zoom_room.py`). On every other
  calendar `admin@` owns (its primary, which is the shared community calendar,
  and any others; re-read hourly), each event the calendar organizes gets the
  all-events calendar as a guest, with no email; invitation copies there are
  left alone. Its rules are
  in `group_meetings/event_rules.gs`, tested under Node. See
  `group_meetings/README.md` for deployment, including the Zoom credentials
  it reads from Script Properties.
- **`group_meetings/recordings.gs`**, in the same project, links Zoom's
  cloud recordings, hourly: each new recording gets a "Recording:" line
  (its share link) on the one calendar event it came from, and a
  row in a sheet: the group's "<Group> Meeting Recordings", in its Drive item, or
  "Community Meeting Recordings", in the Shared Drive's Meeting Admin
  folder, each made when first needed. Which sheet comes from the room it
  was held in, its event's guests, its title matching a recurring
  meeting's or holding a group's name, or "listening session" or "ask
  (me) anything", "member + explorer meeting", or "member meetings, with
  explorers" in its title
  (community-wide); recordings under 5 minutes, and information sessions,
  are skipped; one that matches none goes on
  the community sheet's Unassigned tab, and a group typed in its Group
  column moves it. Each run that processed a recording emails
  `calendaring-alerts@` a report of how each was assigned and what was
  linked. Events are changed sending no email to their guests. A group's
  recordings are published only while its Circle Structure row says Yes
  under Publish recordings; otherwise they're held in an admin-only "Held
  Meeting Recordings" sheet, with no event lines (clubs, which the Circle
  Structure doesn't list, always are), and a change of setting moves them
  either way. Run by hand, `backfillRecordings` does the same for older
  recordings, a month at a time, and `syncPublishedRecordings` brings
  every group in step with its setting. Its rules are in
  `group_meetings/recording_rules.gs`, tested under Node. It can create
  and edit only the files it made (the sheets), and only read others.

- **`circle_agendas/`** builds each circle's agenda doc (on a timer, and a
  preview by hand from the Apps Script editor), is the web app behind the links in an agenda
  doc, and keeps the Circle Structure. See `circle_agendas/README.md`. It
  can read Drive and edit any doc or spreadsheet, but can delete, move, or
  share only the files it made, so it keeps each agenda doc's state and
  layout version in its Script Properties rather than on the doc.
  - **`circle_agendas/recordings.gs`** keeps, hourly, the "Recording:"
    lines in each meeting's tab of a circle's agenda doc in step with the
    circle's recordings sheet that `group_meetings/recordings.gs` fills:
    adding its rows' lines, and taking out those it doesn't list (as for
    a group that stops publishing); `addAllRecordingLines`, run by hand,
    does it for every older row.
  - **`circle_agendas/web_app.gs`** is the web app, deployed to run as
    `admin@` for anyone with a Google account: a link in
    an agenda doc names an action, the doc, and a meeting, and the web app
    shows a page saying what it did. It acts only on built circle agenda
    docs (and the latest preview).
  - **`circle_agendas/meetings.gs`** holds those actions: adding the
    circle's next meeting from its calendar, in a tab of its own (titled
    with its date, and its start time for a day's second and later
    meetings; with its Zoom room, its
    members as an attendance checklist, a link to the previous meeting,
    and the previous meeting's action items, from its Action Items Recap
    and Follow-up column); updating a meeting's times
    (each item's start, the closing round's share of what's left, and the
    end, flagging durations it can't read), which also retitles its tab
    if its date was changed, lines up its lists, and rewrites the
    meeting's "✉ Announce agenda" link (a Gmail compose link, not a web app
    action, addressed to the circle's list, announcing the agenda, with a
    link to it and its Zoom room) from the meeting's date; and adding an
    agenda item just above the links, which sit above Action Items Recap,
    which updates the same things.
  - **`circle_agendas/circles.gs`** finds the circle a doc belongs to: the
    Google Group whose footer links the Drive folder (or shared drive) the
    doc is in. It reads the circle's calendar events, and its members'
    names (from the Gather directory's, which the Python scripts write to
    Drive, or else its Drive item's sharing).
  - **`circle_agendas/circle_docs.gs`** builds each circle's and working
    group's agenda doc, every 10 minutes: each doc the Python scripts
    created empty and labelled "new" is built, gets its group's name,
    calendar, email address, Drive folder, and place in the Circle
    Structure in About this circle, and is
    marked "built", with its layout version (in Script Properties, not on
    the doc). On the same timer, it
    applies any change to the Circle Structure (see `structure.gs`), and puts
    back the Parent Circle and Sub-Circles rows of each doc changed since
    if they no longer say what they should, and the "+ New meeting" link if
    it's been deleted or was copied from another circle's doc. Below
    About this circle's Zoom room row come a link to the circle's
    calendar and the Remind before meetings row, which says when the circle's
    meetings get reminders (`group_meetings` reads it); run by hand, it
    adds those rows to docs built before them. Each day, it brings the Roles
    table's Name dropdowns up to date with the circle's members (as adding
    a meeting also does) and colors red its Term ends dates that are past; on the 10-minute
    timer, it does that to each doc changed since.
  - **`circle_agendas/structure.gs`** keeps the Circle Structure:
    `setupCircleStructure`, run once, makes the sheet (shared with
    `coordinating-circle@`, who can edit only its Parent column, a dropdown
    of the groups each may be under) and the doc. Hourly, it brings the
    sheet's rows up to date with the Google Groups' footers (new groups,
    renames, links, types, groups that are gone, and the parents waiting in
    "Circle structure placements.json"), with a row for each circle and
    working group (everybody groups only if named as circles; no clubs, nor
    community calendars' admin groups, whose folders are in "Meeting Admin"),
    who holds each role in its agenda doc's Roles table, its guests
    (members of its Google Group who aren't in Full Community's), and when
    its meetings are, from its calendar's repeating meetings ("2nd & 4th Tue
    7–8:30 pm"). On each edit, and every 10
    minutes, it refuses a parent the rules don't allow (putting back the one
    from before, with a note on the cell saying why), updates the dropdowns
    and the Problems column, and rewrites the doc and the Parent Circle and
    Sub-Circles rows of the agenda docs whose place changed: its parent, and
    its sub-circles and working groups, each linked to its agenda doc. Each
    day it rewrites those rows in every doc where they've gone out of date.
  - **`circle_agendas/structure_rules.gs`** holds the Circle Structure's
    rules (a circle only under a circle, a working group under a circle or
    working group, no loops; a group's type from its Drive folder's name: "Circle" or "Committee" for a circle, or "Working Group", "Work Group", "Team", or "Pod" for a working group),
    the tree, what an agenda doc's rows say, and how the sheet words a
    group's meeting times, tested under Node.
  - **`circle_agendas/build_template.gs`** builds an agenda doc from a
    blank doc, entirely from code (so it depends on no other document):
    each circle's doc, and a preview, rebuilt in place, for trying changes.
  - **`circle_agendas/agenda_rules.gs`** holds the agenda's time arithmetic
    (each item's start, and the closing round's share of what's left) and
    the parsing of times and durations, tested under Node.
  - **`circle_agendas/doc_helpers.gs`** holds the helpers the others
    share.

- **`email_threads/`** runs the thread aliases (`thread@` and the
  others), as `admin@`. See `email_threads/README.md` for setup, the
  aliases and their audiences, and a smoke test.
  - **`email_threads/email_threads.gs`** runs every minute. Each new
    message to an alias that starts a thread, from someone who may (a
    member of the alias's list), is sent from the alias to the list in
    Bcc, with "[thread]" at the start of its subject and Reply-To the
    thread's own `+code` address; others get sent on to
    `admin-forwarding@`. Each reply is passed on, with its formatting and
    attachments, to the others in the thread (who started it, the others
    its first message was addressed to, and those who've replied); someone
    replying for the first time joins and is sent the messages so far;
    "follow" joins without being passed on, and "stop" leaves; a thread
    closes after 90 quiet days. A member's message is passed on even if
    Gmail put it in Spam, if its sender is verified; someone else's reply
    there is reported to `admin-forwarding@`, and passed on if it's marked
    "Not spam". Threads are kept in an "Email threads" sheet in `admin@`'s
    Drive, and the messages handled are labelled Threads in its Gmail.
  - **`email_threads/thread_rules.gs`** holds its rules (reading a
    message's headers and addresses, finding its thread, who gets a reply)
    and its wording, and builds the messages it sends, tested under Node.

- **`explorers_sync/`** keeps `explorers@` in step with the contact list
  spreadsheet, as `admin@`. See `explorers_sync/README.md` for setup, the
  reports, and a smoke test.
  - **`explorers_sync/explorers_sync.gs`** runs hourly. It reads the
    contact list by its link (the `CONTACT_LIST_URL` Script Property),
    adds to `explorers@` the addresses on Explorer and Waitlist rows, and
    takes off members whose address the sheet lists only as Renting,
    Member, or Member & Consultant, or doesn't list (so someone added by
    hand is taken off); the group's owners and managers, groups in it, and
    addresses with any other Status are left alone. It uses the Directory
    API, which doesn't email the people added or taken off. It emails
    `group-sync-alerts@` what it changed, any Status that isn't one of
    those five, and, instead of making them, more than 10 changes at once.
  - **`explorers_sync/explorers_rules.gs`** holds its rules (reading the
    sheet, who to add and take off) and its report's wording, tested under
    Node.

- **`maintenance_tracker/apps_script/`** looks after the maintenance
  tracker's Airtable base. See `maintenance_tracker/apps_script/README.md`
  for deployment and the Script Properties it reads.
  - **`maintenance_tracker/apps_script/maintenance_tracker.gs`** runs every 10 minutes
    and every day, as `admin@`. A new request gets its
    reporter linked (if they typed an email address that's a member's) and
    its location set to the reporter's unit (if they ticked "In my unit"),
    an email to the reporter saying it arrived, and, if it's an emergency
    or urgent, an email to the circle's list, or otherwise to the
    coordinator. A request given a visit
    time is set to Scheduled. Someone made a request's assignee is emailed
    about it. A request whose status
    changed gets a row in Updates, its wording on the status page, and an
    email to the reporter about a visit, about work that's done, or that
    it's closed. An update marked "Tell the reporter" is emailed to them.
    Daily, it writes each person's own prefilled link to the request form
    into People, gives each maintenance plan its next occurrence in
    Maintenance work once the last is done or skipped, saves every table
    and new attachment to Drive, and warns
    the circle when the base nears the records or storage its Airtable
    plan allows. On Airtable's Free plan, which rations calls to its API,
    it runs every 2 hours and weekly instead. On Sundays it emails the
    circle a digest: what came in, what's waiting for triage, an assignee, a
    visit time, or confirmation, what's gone quiet, warranty deadlines
    with no claim made, claims the builder is sitting on, what's
    repeating across units, and maintenance work that's overdue or coming
    up. Every four weeks while a warranty deadline is within 120
    days (or when run by hand), `sendWarrantyReport` emails the circle
    every request under each warranty and whether a claim has been made
    for it.
  - **`maintenance_tracker/apps_script/tracker_rules.gs`** holds its rules and the
    emails' wording, tested under Node.

### `util/`: shared modules

- **`gather_utils.py`**: Gather login, page scraping and form helpers, the
  directory CSV, logging
- **`gdrive_config.py`**: Gather's `/gdrive/config` page, Shared Drive folder
  lookup and creation, and folder naming
- **`google_group_utils.py`**: Google sign-in, group naming and addresses,
  matching addresses as Gmail does, and Directory and Groups Settings API helpers
- **`google_group_footer.py`**: reading and writing the auto-managed footer
  links
- **`hierarchy_wiki.py`**: reading the old Circle Structure wiki page (for
  `seed_circle_structure.py`), and writing it (for
  `archive/data_import/import_groups.py`)
- **`circle_structure_placements.py`**: the parents the Python scripts give
  groups in the Circle Structure sheet, written to "Circle structure
  placements.json" for the `circle_agendas` Apps Script, and which kinds of
  group can be under which
- **`wiki_utils.py`**: per-group wiki pages
- **`folder_matching.py`**: fuzzy matching of group names to folder and
  Google Group names (and, including acronyms, to calendars, Zoom meetings,
  and events)
- **`meeting_rooms.py`**: finding, choosing, or creating each group's
  calendar and Zoom room (and deleting matching meetings you don't want),
  and keeping them named, shared, and configured
- **`calendar_announcement.py`**: the email telling a group about its new
  calendar and Zoom room, the admins' version for a community calendar, and
  the text it shares with `add_new_group.py`'s welcome email to admins
- **`calendar_event_moves.py`**: finding a group's meetings on other
  calendars, and copying them to its calendar or deleting them
- **`changes_only_output.py`**: cutting a dry run's console output down to
  what would change, and warnings and errors (`update_groups.py -n -q`)
- **`zoom_utils.py`**: the Zoom API, the standard room settings, and which
  Zoom users own rooms
- **`zoom_conflicts.py`**: the meetings `group_meetings` checks for
  overlaps, and which would clash with a room's under each Zoom user (for
  `move_zoom_room.py`)
- **`credentials.py`**: reading `~/.gather`, `zoom_credentials`, the
  Airtable token, and the spreadsheet links in `sheet_urls`
- **`airtable.py`**: Airtable's API: a base's tables and fields, and its
  records, with notes on what the API can't do
- **`maintenance_people.py`**: the maintenance tracker's People rows from
  the Gather directory, and what's changed since the last sync
- **`airtable_schema.py`**: reading and checking `maintenance_tracker/base/schema.json`,
  and working out what a base lacks compared with it (tables, fields
  including formulas, lookups, and rollups, and select options)
- **`member_names.py`**: members' short names by email address, from the Gather
  directory, written to `admin@`'s Drive for the circle agenda docs
- **`super_admins.py`**: choosing the member for `add_super_admin.py`, and
  what their account is made with (recovery phone, temporary password, the
  routing rule's settings, the email to them)
- **`circle_agenda_docs.py`**: creating a circle's or working group's agenda
  doc, empty and labelled for the `circle_agendas` Apps Script to build

### `archive/`: no longer in use

#### `archive/data_import/`

- **`import_directory.py`** created households and members in Gather from a
  spreadsheet of community members. `--group-by-last-name` put people with the
  same last name in one household even if the spreadsheet's "Others in the
  Household" column didn't list them.
- **`parse_households.py`** grouped the members spreadsheet into households;
  it was used by `import_directory.py`, and could be run alone to check the
  grouping.
- **`import_groups.py`** created Gather groups from the circle spreadsheet and
  built the Circle Structure page from it.
- **`import_photos.py`** added profile photos to Gather members from the
  community website.
- **`sync_group_memberships_from_sheet.py`** set each member's Gather group
  memberships to match the circles listed for them in the member roster.

#### `archive/google_setup/`

- **`match_google_groups_to_drive_folders.py`** matched existing Google Groups
  to Shared Drive folders and renamed them to the standard naming scheme.
- **`init_google_groups_from_gather_gdrive_config.py`** created a Google Group
  for each folder linked in Gather, wrote its footer link, and set it as the
  Gather group's email list.
- **`find_drive_folders_for_groups_without_mailing_list.py`** searched the
  Shared Drive for folders matching groups that had no email list, and linked
  the ones you picked.

#### `archive/circle_agendas/`

- **`agenda_probe.gs`** held tests, run by hand before the circle agenda
  docs were built, of what Apps Script can do to an agenda doc, each on a
  copy of Sociocracy For All's template: copying agenda rows and whole
  meetings (from the same tab, another tab, or another doc), adding an
  attendance checklist, inserting person and date chips, and adding tabs.
  Each reported which smart chips and checked boxes survived. See
  `archive/circle_agendas/README.md`.

#### `archive/cleanup/`

- **`cleanup_wiki.py`** removed the wiki links an older version of the group
  import had added to group descriptions, and deleted the per-circle wiki pages
  it had created.
- **`delete_mailman_lists.py`** deleted the Gather-hosted (Mailman) email lists
  from every group, before the switch to Google Groups.
- **`remove_drive_group_permissions.py`** removed `@berkeleymoshav.org` group
  permissions from every folder in a Shared Drive. It used its own Google
  sign-in, saved to `~/.google_drive_token.json`.

## Design notes

- `calendar-notifications-plan.md`: design of the calendar notifications
  script
- `meeting-infrastructure-plan.md`: decisions behind the group calendars,
  community calendars, Zoom rooms, and `group_meetings`, and the meeting
  features not built yet (recording archive, and more)
- `community-calendar-admins-guide.md`: the guide for community calendars'
  admins (not a design note: it's to be made into a Google Doc)
- `circle-agendas-plan.md`: design of the circle agenda docs, and what
  the tests found
- `maintenance_tracker/maintenance-tracker-plan.md`: design of the
  Maintenance & Warranty Circle's Airtable-based tracker (repair requests,
  warranty claims, contacts, equipment, and maintenance schedules), and
  what's built so far
- `maintenance_tracker/maintenance-tracker-guide.md`: the guide to using the
  maintenance tracker, for the circle's members (not a design note). It
  describes the Maintenance tracker interface's Triage, Requests,
  Closed requests, and Claims pages; when a page is added or dropped, or a
  status, an email, or a digest section changes, update it
- `maintenance_tracker/pages/maintenance-tracker-members-page.md` and
  `maintenance_tracker/pages/maintenance-tracker-start-here.md`:
  the two pages of links to the maintenance tracker, for members and for
  the circle: Google Docs in the circle's Drive folder, written by
  `update_maintenance_docs.py`. The repo's copies are the sources, with
  the links left out
- `thread-alias-plan.md`: design of `thread@` and the other thread
  aliases (`email_threads/`), for email threads that go to a whole list
  but whose replies go only to those who reply
- `archive/gather-sandbox-plan.md` and `archive/gather-import-plan.md`: plans
  for the local Gather test instance and the member import

## Tests

```bash
python -m pytest
```

The tests of `group_meetings/event_rules.gs`,
`group_meetings/recording_rules.gs`, `circle_agendas/agenda_rules.gs`,
and the `calendar_notifications`, `maintenance_tracker/apps_script`,
`email_threads`, and `explorers_sync` projects run
them under Node, and
are skipped if `node` isn't installed. `tests/test_calendar_writes.py`
checks that every Calendar event write says whom Google emails about it
(`sendUpdates`; see "Calendar changes and email" in `CLAUDE.md`).
