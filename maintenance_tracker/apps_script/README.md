# Maintenance Tracker

Apps Script that does what happens to the Maintenance & Warranty Circle's
Airtable base ("Building Maintenance") without anyone doing it. It runs as
`admin@`. `../maintenance-tracker-plan.md` is the design;
`../base/README.md` describes the base.

- **Every 10 minutes**, or every 2 hours on Airtable's Free plan (see "The
  Airtable plan") (`processRequests`):
  - **A new request** is acknowledged. If its reporter typed their details
    and the email address is a member's (either of their addresses in
    People), Reporter is linked to them. If "In my unit" is ticked and no
    location was chosen, Location is set to the reporter's unit. The
    reporter is emailed that it arrived, with its number, what they said, the
    status page, and their own link to the form. If it's an emergency or
    urgent, the circle's list is emailed at once, with the reporter's phone
    number and what they said about access. If it isn't, the coordinator
    (whoever's ticked Coordinator in People) is emailed the same, with the
    Triage page's link; with nobody ticked, the circle's list is, so that
    nothing is missed. A request already triaged by the time the script
    sees it sends neither.
  - **A request given an assignee**, or a different one: the new assignee is
    emailed about it, with the Requests page's link, in one email if
    they've been given several since the last run. Assignee told, in Requests,
    notes who was told, so it's sent once. Nobody is emailed about a
    request that's Closed, Duplicate, or Declined; nor is the coordinator
    about one assigned to them, as they'll have taken it themselves; nor is the
    previous assignee.
  - **A request given a visit time** is scheduled: filling in Visit is all
    anyone has to do, and the script sets Status to Scheduled itself, if
    the request is open and the time is still to come. (A time left on a
    request that's since been moved back from Scheduled doesn't schedule
    it again; a new time does.)
  - **A request given a warranty** whose Responsibility is empty or
    Unknown is given the warranty's (Builder warranty or Manufacturer
    warranty, from Warranties, through the request's Warranty
    responsibility). A Responsibility someone chose is left alone. It's
    written along with the request's other changes, if it has any.
  - **A request whose Status changed**, or whose visit was moved: the change
    is added to Updates ("Status changed from Triaged to Scheduled…"); the
    status page's wording (Member-visible status) is set, or cleared for a
    request that's Duplicate or Declined; Closed on is filled in when it's
    closed; and the reporter is emailed when a visit is scheduled or moved
    (once Visit has a time), when the work is done ("is it fixed?"), and
    when it's closed, unless they were just asked whether it's fixed.
  - **An update marked "Tell the reporter"** is emailed to the request's
    reporter, once (on the Free plan, within 6 hours).
  - **An update that doesn't say who wrote it** is given its author, when
    it was made by someone signed in to Airtable (as on the Maintenance
    tracker interface): Airtable records the account in the update's
    Created by, and the script sets By to the person in People with that
    email address.
    An update from a form's link was made by no account, and is left as it
    is. (On the Free plan, within 6 hours.)
- **Every day**, at about 3 am, or every Sunday on the Free plan
  (`housekeeping`):
  - **Form links** (`writeFormLinks`): each person's own link to the request
    form, which fills in their name and unit, is written to Request form
    link in People, and rewritten when their name or unit changes. Someone
    who's moved out has none. Each person whose Circle member box is ticked
    also gets an Update form link, to the "Log an update" form with "Who's
    logging this?" filled in; the circle ticks those boxes, and
    `update_maintenance_docs.py` lists the links in the circle's "start here"
    Doc.
  - **Maintenance work** (`createMaintenanceWork`): each row in
    Maintenance plans is given its next occurrence in Maintenance work,
    with Status Due, when it has none waiting to be done. A plan with no
    occurrence yet gets its first, due on its First due. A plan whose
    occurrences are all Done or Skipped gets its next, due Every (months)
    after the last one was due, however early or late that one was done,
    so the plan keeps to its dates. A plan with no Every (months) happens
    once. While an occurrence is still Due or Scheduled the plan gets no
    other, so one that's added or moved by hand stands. Season isn't
    used. So marking an occurrence Done or Skipped is all anyone has to
    do; the next appears within a day (a week, on the Free plan).
  - **Backup** (`backup`): every table is saved as a JSON file in a folder
    named for the day, and each photo and attachment not yet copied is
    saved to an "Attachments" folder (Airtable's own links to them expire),
    up to 100 a run. This is the evidence file if a claim is disputed. It
    goes in a folder the script makes for itself, "Building Maintenance
    backup", in `admin@`'s My Drive (see "The backup folder").
  - **How full the base is**: having read every table for the backup, it
    emails the circle's list when the base's records, or its photos and
    attachments, pass 70%, 85%, and 95% of what the plan allows, once for
    each. When either is full, Airtable accepts no more, and the request
    form stops working for members.

- **Every Sunday**, with the housekeeping (`sendDigest`): the **weekly
  digest** is emailed to the circle's list. Each section is left out when
  it's empty, and nothing is sent when no request is open or new and no
  maintenance work is listed:
  - **New this week**: requests that arrived in the last 7 days.
  - **To triage**: requests still New, and how long they've waited.
  - **No assignee**: open, triaged requests with nobody assigned.
  - **Scheduled, but with no visit time**; and **Visit has passed**:
    still Scheduled 2 days after its visit.
  - **Done, and waiting to be confirmed**: for 7 days or more, so the
    circle can close them.
  - **Gone quiet**: triaged or waiting on someone, with no update or
    change of status for 14 days.
  - **Warranty deadline within 90 days, and no claim made**: open
    requests whose Claim deadline is near or past, soonest first. A claim
    that's only being drafted doesn't count as made.
  - **Claims the builder hasn't acknowledged in 14 days**, and **claims
    past the date the builder promised**.
  - **Repeats**: among repairs and defects of the last 180 days, the same
    component (or, where none is set, the same system and room) in 3 or
    more places; and plumbing, or roof and envelope, in 2 or more places
    in one stack of units. A sign of a defect to claim once, for the
    building; requests already under a claim whose Scope is Systemic
    are left out.
  - **Maintenance overdue**: work in Maintenance work, not Done or
    Skipped, whose Due date has passed and that has no time scheduled.
    **Maintenance scheduled, and the time has passed**: still Scheduled 2
    days after its Scheduled for. **Maintenance coming up in the next 30
    days**: due, or scheduled for a time, within 30 days; work scheduled
    for later than it was due is here, as it's in hand. Each line has the
    plan's Task, its Vendor and Assignee, and the date. The subject says how
    many are overdue.
  - Then how many requests are open, by status, and how full the base is.

  Run `sendDigest` by hand to send it now. The thresholds are constants at
  the top of `tracker_rules.gs`.

- **As a warranty's deadlines come near** (`sendWarrantyReport`): the
  **warranty report** is emailed to the circle's list, so that nothing is
  left unclaimed when a warranty runs out. It goes with the Sunday
  housekeeping, every four weeks, while some request under a warranty
  (open or closed, not Duplicate or Declined) has had no claim made and
  has a Claim deadline within 120 days; it stops when there's none, the
  digest still listing what's open and past its deadline. A warranty has
  no one end date: each request's deadline is its own, by its unit's
  closing where the warranty's clock runs that way. To have it at any
  other time, run `sendWarrantyReport` in the Apps Script editor: that
  costs five calls to Airtable, for the five tables it reads, and the
  next one by itself is then four weeks later. The 120 days and the four
  weeks are constants at the top of `tracker_rules.gs`. Requests that are Duplicate or Declined are left
  out. For each warranty, the one with the soonest deadline first:
  - **Open, and no claim made**: each request with its own Claim deadline
    (a unit's can differ from the building's) and how long is left,
    soonest first, and the claim being drafted for it, if there is one. A
    request whose warranty has no term or start date is marked as having
    no deadline.
  - **Open, with a claim made**: each request with its claims and their
    statuses.
  - **Closed with no claim made**, as a list of numbers: fixed without
    the warrantor having been given notice.

  Then **open repairs and defects with no warranty chosen**, unless their
  Responsibility is HOA or Unit owner: these have no deadline anywhere,
  so one that's really a warranty item could be missed. As in the digest,
  a claim that's Drafting, Denied, or Withdrawn doesn't count as made.

Emails go from `admin@`, named "Berkeley Moshav Maintenance", with replies
going to the circle's list. A member is emailed at the address Gather has
for them; someone who typed their details, at the address they typed.

Each record carries the script's own note of what's been done to it:
Acknowledged on, Status noted, and Assignee told in Requests, Told reporter on
in Updates.
Don't edit those. To have the script treat a request as new again, clear
its Acknowledged on. Assignee told is written just before the assignee is emailed,
and the others after their emails: so if an assignee's email fails to send, it
isn't tried again.

Claim deadlines and the claim letter aren't the script's work: they're
formulas in the base (see `../base/README.md`, "Warranty claims").

Not built yet: the maintenance calendar, and the check that the base's views are all there
(run `python maintenance_base.py diff` for that).

## Files

- `maintenance_tracker.gs`: the timers, and everything that calls Airtable,
  Gmail, and Drive.
- `tracker_rules.gs`: the rules and the emails' wording, as pure functions.
  `tests/test_maintenance_tracker.py` runs both files under Node, against
  stand-ins for Airtable, Gmail, and Drive.

## Script Properties

Set in the Apps Script editor, under Project Settings. None is in the repo,
which is public.

| Property | What it is |
|---|---|
| `AIRTABLE_TOKEN` | A personal access token for the base, with only the scopes `data.records:read` and `data.records:write`, made from `admin@`'s Airtable account (a token acts as the account that made it, and stops working if that account is removed) |
| `AIRTABLE_BASE_ID` | The base's ID: the part of its address in Airtable that starts with `app` |
| `AIRTABLE_PLAN` | `team` once the workspace is on Airtable's Team plan. Unset, or anything else, means the Free plan (see "The Airtable plan") |
| `CIRCLE_EMAIL` | The circle's email list: urgent requests go there, and replies to every email |
| `EMERGENCY_NOTE` | A line added to the end of each acknowledgment, saying what to do in an emergency. Optional |
| `SEND_ALL_MAIL_TO` | For trying it out: while it's set, every email goes to this address instead, with who it was for in the subject. Delete it to go live |

## Links

The forms', the status page's, and the Triage and Requests pages' links aren't Script
Properties: they're in the base's Links table (see `../base/README.md`,
"The Links table"), in the rows Request form, Update form, Status page,
Triage view, and Requests page, where the start-here page's script finds them too. Each
is optional: without the request form's, no form links are written;
without the status page's, emails leave it out. The script caches them
for up to 6 hours, as it does People and Locations: after changing a link,
or the coordinator, run `forgetCached` in the Apps Script editor to have the
next run notice at once.

The Triage and Requests pages' links are each the address of any one
request on the page, from which the script makes the address of the
request an email is about.

## What it's allowed to do

`appsscript.json` asks for as little as the script can run with:

| Permission | Why |
|---|---|
| Connect to an external service | To call Airtable. `urlFetchWhitelist` narrows it to Airtable's API and the host its attachments are downloaded from, so the script can't reach anywhere else |
| Send email as you | To send the emails. It can't read mail |
| See, edit, create, and delete only the specific Google Drive files you use with this app | For the backup: only files the script made |
| Allow this application to run when you are not present | For the timers `installTriggers` sets |

If the backup starts failing to copy attachments with an error about a
URL that isn't allowed, Airtable has moved them to another host: add it to
`urlFetchWhitelist`, as the address in the error up to and including the
first single `/`.

## The backup folder

The script asks for permission only for the Drive files it creates itself,
not for the rest of `admin@`'s Drive. So it can't be pointed at a folder a
person made: the first time `backup` runs, it makes "Building Maintenance
backup" at the top of `admin@`'s My Drive, and remembers it (in the Script
Property `backupFolderId`, which it sets itself).

The folder holds every table in full: members' contact details, photos
taken in their homes, and the circle's notes. Leave it where it is, shared
with nobody, or with the particular people who need it. Don't move it into
the community's Shared Drive, which every member can view. It can be
renamed, or moved within My Drive.

Each base has a backup folder of its own. Pointed at another base, as
when changing from the test base to the real one, the script makes a new
folder of the same name on its next backup, so rename the old one first
("Building Maintenance backup (test)", say) to tell them apart. To start
a base's backup afresh, delete its `backupFolderId:app…` property.

## Deploying

Once, signed in to `clasp` as `admin@`:

```bash
cd maintenance_tracker/apps_script
```

```bash
clasp create --type standalone --title "Maintenance Tracker"
```

That writes `.clasp.json`, naming the new project; commit it, as the other
projects' are. It also replaces `appsscript.json` with a blank one, which
lacks the permissions the script needs: put the repo's back with
`git restore appsscript.json`. Then, and after every change:

```bash
clasp push
```

When a change uses a new field or link, add it to the base first
(`python maintenance_base.py apply`, then `seed`, each with `--real` for
the real base): a script that can't find a field it writes to stops with an
error at that step on every run.

Then, the first time, in the Apps Script editor:

1. Set the Script Properties above. Start with the test base and
   `SEND_ALL_MAIL_TO` set to your own address.
2. Run `processRequests` by hand, and approve what it asks permission for.
   Each request in the base that hasn't been acknowledged gets its email
   (to you, while `SEND_ALL_MAIL_TO` is set).
3. Run `housekeeping` by hand, to check the form links and the backup (look for
   "Building Maintenance backup" in `admin@`'s My Drive).
4. Run `installTriggers` to start the timers, at the pace the plan allows.

While there's only a test base, its timers can be slowed to spare calls to
Airtable: see "Slowing the timers on the test base".

To move to the real base, once it's set up as far as step 9 of
`../base/README.md`, "Setting up a base" (its Links table filled in, and
its circle members ticked, or `housekeeping` can't write the form links):

1. Rename the test base's backup folder (see "The backup folder").
2. Make a token for the real base alone, "Apps Script (real base)" (see
   the repo's README.md, "Airtable API"). Change `AIRTABLE_TOKEN` and
   `AIRTABLE_BASE_ID` together, and check that
   `AIRTABLE_PLAN` is right for the real base's workspace. Nothing else has
   to be cleared: the script starts afresh on a base it hasn't worked on
   (see "The script's notes"), and the links come from that base's own
   Links table.
3. Run `processRequests` and then `housekeeping` by hand, as above, and
   check what they did.
4. **Run `installTriggers`**, even if there are timers already. They may
   have been slowed or deleted while there was only a test base, and then
   an emergency alert would come hours late, or not at all. It replaces
   whatever timers there are with ones at the plan's pace.
5. Look at the project's Triggers page (the clock icon): there should be
   two, `processRequests` (every 2 hours on the Free plan, every 10 minutes
   on Team) and `housekeeping`.
6. When the circle is ready for members to be emailed, delete
   `SEND_ALL_MAIL_TO`. Until then, every email goes to that address,
   urgent alerts included.

Keep the test base's token until the real base is working, in case the
script has to be pointed back. Don't do that once members are using the
real base: the script works on one base at a time, so their requests would
get no acknowledgments, and the circle no urgent alerts. To try changes to
the script then, deploy a second Apps Script project for the test base,
with that token; otherwise delete it, if nothing else uses it.

## The script's notes

Besides the properties above, the script keeps notes of its own as Script
Properties: when it last looked for requests and for updates
(`lastRun`, `lastUpdatesCheck`), when the digest and the warranty report
last went (`lastDigest`, `lastWarrantyReport`), how full a base it last
warned of (`usageWarned`), and its backup folder (`backupFolderId`). Each
is kept by base, named for the note and the base's ID
(`lastRun:app…`), and what it caches of People, Locations, and Links is
kept by base too. So pointed at another base, the script goes by nothing
it did to the last one, and pointed back, it carries on where it left
off. Leave them alone, except to start something afresh by deleting one.

Notes written before they were kept by base have plain names
(`lastRun`). They're taken to be about the base the script is working on
the first time it runs after that change (recorded in `firstBase`), and
each is replaced by its named-for-the-base copy as it's next written. So
after deploying that change, let the script run once, or run
`processRequests` by hand, before changing `AIRTABLE_BASE_ID`.

## The Airtable plan

Airtable's Free plan allows a workspace 1,000 calls to its API a month,
every base and script together, and a base 1,000 records and 1 GB of
attachments. The script keeps inside the first and warns of the others.
What it does on each plan (`PLANS` in `tracker_rules.gs`):

| | Free (`AIRTABLE_PLAN` unset) | Team (`AIRTABLE_PLAN` = `team`) |
|---|---|---|
| Looks for new requests and changes of status | every 2 hours | every 10 minutes |
| Looks for updates to pass on | every 6 hours | every 10 minutes |
| Form links, backup, and the check of how full the base is | Sundays | daily |
| The weekly digest | Sundays | Sundays |
| Warns the circle at 70%, 85%, 95% of | 1,000 records, 1 GB | 50,000 records, 20 GB |

On the Free plan, then, a reporter's acknowledgment and the circle's alert
about an urgent request can come up to 2 hours after the request. The
form's own page should say what to do in an emergency. An automation in
the real base alerts a few of the circle sooner (see `../base/README.md`,
"The early alert").

With nothing happening, the Free pace is about 530 calls a month (the
housekeeping reads each table once, for the form links, the backup, and
the digest together, and writes only when a maintenance plan's next
occurrence is due). Each new
request or change of status adds one or two, and the first of them in any
6 hours two more (People and Locations are then kept for 6 hours, so a
change made to them in Airtable, such as a new coordinator, can take that long to
be noticed). Telling someone they're a request's assignee adds one more.
`maintenance_base.py`, `sync_maintenance_people.py`, and anything done to
the test base, if it's in the same workspace, come out of the same 1,000.
Running a function by hand costs the same as the timer running it;
`processRequests` run by hand also looks for updates to pass on whether
or not they're due, so that an update can be sent at once.

A request uses more than one record: the script adds a row to Updates for
each change of status, so allow five to seven records a request.

### Slowing the timers on the test base

While nobody depends on the script, its timers needn't use up the
workspace's calls. On the project's Triggers page, edit
`processRequests` to run every 12 hours, and leave `housekeeping` weekly:
with nothing happening, that's about 175 calls a month. To try something
without waiting for the timer, run `processRequests` by hand.

`installTriggers` puts the timers back to the plan's pace. Run it before
anyone sends real requests (it's a step in moving to the real base, under
"Deploying"): until then, an emergency alert can come up to 12 hours late.

### Moving to the Team plan

**When the workspace moves to the Team plan**, set `AIRTABLE_PLAN` to
`team` and run `installTriggers` again.
