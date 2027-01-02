# The maintenance tracker's Airtable base

The Maintenance & Warranty Circle's tracker is an Airtable base, "Building
Maintenance". `../maintenance-tracker-plan.md` is its design, and
`../apps_script/README.md` describes the script that sends its emails.
This folder holds what the base is made from:

- **`schema.json`**: every table, field, and select option, and the views
  each table should have. `util/airtable_schema.py` describes the format.
- **`seed.json`**: starting rows: the building's 36 units and its common
  areas, for the Locations table; and a row for each of the tracker's
  links, for the Links table, with its Name and Notes. Each link's Value
  is filled in by hand in the base (see "The Links table"), and `seed`
  leaves it alone.

`maintenance_base.py`, in the repo root, makes a base match these files.
There are two bases: the real one, and "Building Maintenance (test)" for
trying changes, which is the one the script works on unless given `--real`.
`maintenance_demo.py` fills the test base with demo data, keeping its
Locations and People: tick the circle members and the coordinator in People
first.

`../pages/` holds **`maintenance-tracker-members-page.md`** and
**`maintenance-tracker-start-here.md`**: the text of the two pages that
hold the tracker's links, both Google Docs in the circle's Drive folder,
which every member can open. These copies are the sources:
`update_maintenance_docs.py`, in the repo root, writes the Docs from them.
The links aren't kept in the repo, since it's public: each placeholder is
a short key, filled from the test base, or with `--real` the real one
(`[[base]]`, its link; `[[coordinator]]`, from People; `[[update-links]]`,
each circle member's Update form link; `[[members-page]]`, the members'
Doc's link; the others, such as `[[status-page]]` and
`[[after-hours-number]]`, from the Links table, below), and each Doc's
whole contents are replaced. Don't edit the Docs by hand; change a source,
or the base, and run the script again: after a new coordinator is ticked,
or someone joins or leaves the circle, for instance. Written from the test
base, the Docs say they're a trial whose links open a test copy: the
sources' `{{trial: …}}` text, which `--real` leaves out. (The files hold
nothing but the page's text, with no comment at the top.)

- **The members' page** is a Google Doc titled "Building maintenance".
  The script makes it, in the start-here Doc's folder, the first time it
  runs. Link to it from Gather (a wiki page or a link in Gather's menu),
  by hand.
- **The circle's page** is a Google Doc titled "Maintenance tracker: start
  here". Make it once, by hand, as an empty Google Doc in the circle's
  folder: the script finds the folder by it.

This file has three parts: changing the base's structure; setting a base
up, with everything that has to be made by hand; and how the circle uses
it.

## Changing the base's structure

Change `schema.json`, not the base, so the two bases stay alike:

```bash
python maintenance_base.py diff
```

```bash
python maintenance_base.py apply
```

Try it on the test base, then repeat both with `--real`. To add a table,
field, or option, add it to the file. Airtable's API can't delete or rename
a table or field, change a field's type, or remove an option: do those by
hand in both bases, and change the file to match, so `diff` is clean again.

A field or option added in Airtable by hand shows in `diff` under "Notes"
until it's added to the file.

A formula is the exception both ways: the API can't change one, and `diff`
doesn't compare one. To change a formula, change it in the file and paste
the same formula into the field in each base.

## Setting up a base

The order matters: the `maintenance_tracker` script writes people's form
links from the Links table and the Circle member boxes, so both are filled
in before it runs, and the Docs list the links it wrote, so they come last.

1. In Airtable, signed in as the workspace's owner (`admin@`'s Airtable
   account), make the base, in a workspace of its own (see "A workspace for
   each base"): either duplicate one that's already set up (see
   "Duplicating a base"), or create an empty one with the base's name, and
   delete its starting "Table 1" once the script has made the others.
2. Give the token the Python scripts use access to the base (see the
   repo's README.md, "Airtable API").
3. Run `python maintenance_base.py apply`, then
   `python maintenance_base.py seed`, then
   `python sync_maintenance_people.py` (each with `--real` for the real
   base).
4. Make the changes to fields that the API can't ("Fields to change by
   hand").
5. Make the views ("Views") and the two forms ("Forms"). The request
   form's opening text says what to do in an emergency. Limit what each
   form's lists show, then open each form in a private browser window to
   check that no list shows anyone's email address or phone number ("What a
   form's link shows"). Do this before giving anyone a form's link, and on
   a duplicated base too.
6. Make the interfaces the circle wants ("Interfaces"), and the early
   alert, on the real base only ("The early alert").
7. Run `python maintenance_base.py diff` (with `--real` for the real
   base): it lists what's still to do of steps 4 and 5, except the forms,
   which the API can't see. Interfaces and automations aren't checked
   either.
8. In People, tick Circle member for each of the circle's members, and
   Coordinator for one person.
9. Fill in each link's Value in the Links table ("The Links table"), with
   this base's own forms, status page, and interface.
10. Point the `maintenance_tracker` script at the base, and run it (see
    `../apps_script/README.md`, "Deploying"). It starts afresh on a base
    it hasn't worked on, so nothing of the test base's carries over. Its
    `housekeeping` writes each person's form links to People.
11. Run `python update_maintenance_docs.py` (see above). With `--real`, it
    points the two Docs at the real base and takes out their trial notices,
    so leave that until the circle is ready for members to use it.

### A workspace for each base

Keep the test base and the real one in separate Airtable workspaces, both
owned by `admin@`'s Airtable account. The Free plan counts people who can
edit (5) and calls to the API (1,000 a month) by workspace, so each base
then has its own allowance, and its own people; `admin@` is one of the 5 in
each. Records (1,000) and attachments (1 GB) are counted by base, so
separate workspaces make no difference to those. Only the real base's
workspace need ever move to the Team plan, which is paid for by workspace.
A workspace's name can be anything: the scripts find a base by the base's
own name.

### Duplicating a base

Duplicating the test base, in Airtable, saves most of steps 4 to 6. When
it asks:

- Choose the workspace the copy goes in.
- **Turn off "Duplicate records".** Otherwise the copy has the test base's
  demo rows in every table: made-up maintenance plans, for one, would have
  the script create work and list it in the digest. Its Links table would
  also have the test base's links, which would send members' real reports
  to the test base's form.

Then give the copy the base's exact name ("Building Maintenance"), carry on
from step 2, and at steps 4 to 6 check what was copied instead of making
it:

- **Fields:** the single-record links, the primary fields, and Status's
  default.
- **Views and interfaces:** each view's filters, and each interface page's
  permissions.
- **Forms:** each question's conditions, label, and Required setting, and
  which fields each linked field's list shows ("What a form's link shows").
  It isn't known whether a copy keeps all of these. Publish the forms, and
  open them in a private window.
- **Automations:** a copy's are turned off. In a copy of the real base,
  leave the early alert off.
- **Links:** the copy's forms and status page need links of their own:
  make them, and put those in the Links table, never the test base's.

If the records were copied after all, delete every row but those in
Locations, People, and Links, and clear every Value in Links, before the
script is pointed at the copy.

### The Links table

The tracker's links are kept in the base, one row each in Links, since the
repo is public: `seed` adds each row's Name and Notes, which say what it's
for and where to find it, and its Value is filled in by hand. Each base
has its own, so the test base's script and page use the test base's
forms. The `maintenance_tracker` Apps Script reads the forms', status
page's, and Triage and Requests pages' links from it (within 6 hours of a change, as it
caches them, or at once after `forgetCached` is run), and `update_maintenance_docs.py` reads every row, naming each
by a key made from its Name, lowercased with hyphens for spaces ("Status
page" is `[[status-page]]`). A row with no Value is treated as missing:
the script leaves that link out of its emails, and the Docs' script stops.
Rename a row only together with the places that use its key.

The "Triage view" row holds the address of the interface's **Triage page**,
not the Requests table's Triage view, in spite of its name: the page is
where the coordinator works, and lets them change only what triage needs.
Copy the address from the published page, not the interface editor, **with
any request selected**, so that it ends with `=` and the request's ID
(`rec…`). The script puts the ID of the request an email is about in its
place, so each alert opens its own request; the digest's link leaves it
out, and opens the page. An address with no request in it works too, and
every email then opens the page. The "Requests page" row, for the email
telling someone they're a request's assignee, is the same for the interface's
Requests page. It doesn't matter which request it was copied from, or
whether that one is later closed or deleted. The start-here page links to
both pages too, with the request taken out. If a page is ever made again
and its links stop opening the right request, copy a new address. Once a
request is triaged it leaves the Triage page, so its alert's link may then
open the page without it.

### Fields to change by hand

**Primary fields.** Airtable shows a record by its primary field wherever
it's linked or picked, so a request should show as "R-3 Bath fan rattles",
not "3". The API can create a table only with a plain primary field, so
Requests and Claims are made with Number as theirs. In each, open the ID
field's menu and choose **Change primary field**. Do this before making the
views. Until triage gives a request a Title, its ID is its number and
location ("R-3 Unit 411").

**A new request's status.** A request arrives from the form with no Status,
since the form doesn't ask for one. In Requests, edit the Status field and
set its default to New. (Triage also shows requests whose Status is empty,
so that none can be missed if the default is ever lost.)

**Links that hold one record.** Airtable lets a link field hold several
records unless told otherwise. A request has one assignee, one location, and
one warranty (its deadline is worked out from it), and so on: `schema.json`
marks those links `single`. Airtable's API can't make a link single, so
`apply` makes them allowing several, and `diff` lists each one under "By
hand": open the field's settings and turn off "Allow linking to multiple
records".

**Who can be a request's assignee.** A request's assignee is a circle member, but
Assignee links to People, which has every adult. In Requests, edit the Assignee
field, turn on "Filter record selection by a condition", and set the
condition to Circle member is ticked. This applies everywhere Assignee is
picked, which is fine, as it's on neither form. Someone new to the circle
can't be picked until their Circle member box is ticked.

Airtable offers this only on the Team plan, and in a new workspace's
two-week trial of it. Its help pages say a filter keeps working after a
workspace moves to Free, but can't be changed there, so don't rename or
replace the Circle member field. On Free without it, as in the test base,
Assignee lists everyone, and the coordinator has to pick a circle member.
`diff` doesn't check this setting.

When a trial ends, check that Assignee can still be set, and open both forms
in a private window to check that each list still works. Don't set field
permissions during a trial: see "What a form's link shows" for the trouble
one may have caused.

**The script's own fields.** Acknowledged on, Status noted, and Assignee told in
Requests, and Told reporter on in Updates, are the script's notes of what it has
done. Hide them from the views people work in, and don't edit them.

### Views

The API can't create views. Each is named exactly as here, since `diff`
looks for them by name.

**Requests**

| View | Type | Set up as |
|---|---|---|
| Triage | Grid | Filter: Status is New, or Status is empty. Sort: Urgency (first option to last, so emergencies lead), then Submitted, oldest first. Fields in the order triage reads them, which the expanded record follows: Description, Photos, Urgency, Type, In my unit, Location, Room, Reporter, Reporter name, Reporter email, Reporter phone, May enter if I'm out, Access notes, then Title, System, Component, Responsibility, Warranty, Assignee, Status. In the grid itself, hide all but ID, Urgency, Location, Submitted, and, as the screen has room, Description, Photos, Type, System |
| Board | Kanban | Stacked by Status. Filter: Status isn't Closed, Duplicate, or Declined. Cards show Location, Assignee, Urgency |
| By assignee | Grid | Grouped by Assignee. Filter as Board |
| Patterns | Grid | Grouped by System, then Component. Show Location, Room, Submitted, Status. Sort by Location |
| Status page | Grid | Show only ID (the request's number and title; Airtable won't hide a primary field, so narrow the column until little more than the number shows), Title (written at triage; a column of its own so that people can sort by it), Location, System, Member-visible status, Submitted, Closed on. Filter: Status isn't Duplicate or Declined, and Closed on is empty or within the past month. Then **Share and sync** to make its link. No other field may be shown: it's public to anyone with the link |

**Claims**

| View | Type | Set up as |
|---|---|---|
| Waiting on builder | Grid | Filter: Status is Submitted, Acknowledged, or Scheduled. Sort: Submitted on, oldest first. Show Requests, Status, Claim deadline, Submitted on, Promised by |

**Organizations**

| View | Type | Set up as |
|---|---|---|
| By trade | Grid | Grouped by Trades. Show Company, Role, Contact name, Phone, After-hours phone, Our contact |

### Forms

Two forms, made in Airtable's form builder and published. The labels and
help text are set there; the fields keep their names. What each
linked field's list shows is set there too, and matters for privacy: unless
it's limited, a list of people can show their email addresses and phone
numbers to anyone with the form's link (see "What a form's link shows").

**The request form**, on Requests, titled "Report a building problem or ask
how something works". For members. Its questions, in this order:

| Field | Label on the form | Help text | Shown | Required | Its list shows |
|---|---|---|---|---|---|
| Reporter | Who's reporting? | Pick your name. Not in the list? Leave this empty and fill in your details below. | always | no | Only Name; only people whose Moved out isn't ticked |
| Reporter name | Your name | | when Reporter is empty | yes | |
| Reporter email | Your email | We'll send updates here. | when Reporter is empty | yes | |
| Reporter phone | Your phone | Optional. Helps us arrange access. | when Reporter is empty | no | |
| In my unit | It's in my unit | If it's somewhere else, leave this unticked and choose where below. | when Reporter isn't empty | no | |
| Location | Where is it? | A unit or a common area. | when In my unit isn't ticked | yes | Only Name |
| Room | Which room? | | when In my unit is ticked, or Location contains "Unit" | yes | |
| Type, System, Urgency, Description, Photos | | | always | Type and Description | |
| May enter if I'm out | May enter my unit even if I'm out | | always | no | |
| Access notes | What to know about entering | | always | no | |

A member picks themselves in "Who's reporting?"; someone who isn't in the
list leaves it empty and types their details, and the tracker's script
links Reporter for them if their email address is a member's after all.
Someone who isn't in the list has no unit on record, so isn't offered "It's
in my unit" and always chooses a location. The script sets a ticked
request's Location to the reporter's unit when the request arrives.

Leave out every other field, Title above all: the circle writes it at
triage, and it's what the status page shows. The form's opening text says
what it's for (the building and its equipment: repairs, defects, and how
to operate things), and should say what to do in an emergency instead of
filling it in: on Airtable's Free plan the circle's alert about an urgent
request can come 2 hours after it.

**The update form**, on Updates, titled "Log an update on a request". For
circle volunteers only: its Request field shows each open request's number
and title to anyone with the link. Its questions:

| Field | Label on the form | Help text | Shown | Required | Its list shows |
|---|---|---|---|---|---|
| Request | Which request? | | always | yes | Only ID; only requests whose Status isn't Closed, Duplicate, or Declined |
| Kind | What kind of update? | | always | yes | |
| Text | What happened? | | always | yes | |
| By | Who's logging this? | Pick your name. | always | no | Only Name; only people whose Moved out isn't ticked |
| By name | Your name, if it's not in the list | So the record shows who logged this. | when By is empty | yes | |
| When | When did it happen? | Leave blank if it just happened. | always | no | |
| Attachments | | | always | no | |
| Tell the reporter | Tell the reporter | Emails the text above to the person who reported it, word for word. | always | no | |

An update with "Tell the reporter" ticked is emailed to the request's
reporter by the script.

Requests and Updates each have a **Created by** field, which Airtable fills
in with the account that made the row, when it was made by someone signed
in (not through a form's link). An update added on the Maintenance tracker
interface needn't say who's logging it: the script sets By from Created by.

### What a form's link shows

A published form lets anyone with its link pick from the rows of each
table it links to, and Airtable warns of this when the form is published.
So in the form builder, each linked field is set to show only its table's
primary field: select the field, and in the sidebar's **Appearance**
section, cut its **Fields** list down to that one.

- The request form's Location field shows only Name ("Unit 411"), and
  offers every unit and common area: the units first, then the common
  areas, each in alphabetical order (sorted by Kind, then Name).
- The request form's Reporter field shows only Name, which
  `sync_maintenance_people.py` keeps as short as tells people apart ("Dana
  S"), and is filtered there to people whose Moved out isn't ticked. Anyone
  with the form's link can read that list; nothing else about a person is
  shown.
- The update form's Request field shows only ID, and is filtered there
  to requests whose Status isn't Closed, Duplicate, or Declined; its By
  field shows only Name, filtered like Reporter.

**Personal links.** A member's own link to the request form fills in
Reporter and Location for them: the form's link with, for example,
`?prefill_Reporter=Dana+S&prefill_Location=Unit+411` added, naming the
person's and the unit's rows by their primary fields. The tracker's script
writes each person's to Request form link in People. A circle
member's own link to the update form is the same idea, with
`?prefill_By=Dana+S` added, written to Update form link for each person
whose Circle member box is ticked. A link shows
nothing the plain form doesn't.

After publishing or changing a form, open it in a private browser window
and check what each linked field's list shows. It has to be a window
that isn't signed in to Airtable: members aren't, and a field can work
for whoever is signed in and be locked for everyone else, showing a
greyed-out "No records" box.

So in the form builder, select each field and check that its sidebar
doesn't say "This field is read-only for some users". On the Free plan a
field can say that with no padlock and no setting left to change it
(field permissions are a Team-plan setting; perhaps one was set during a
trial): Requests' Location did, and was replaced with a new field. To
replace a field, make a new one of the same type, copy its values
across, rename the old one and give the new one its name (the tracker's
script finds fields by name), point the formulas, rollups, views, forms,
and interfaces at the new one, and delete the old one. Deleting one side
of a link leaves the other side behind as a text field; delete that too.

Airtable's "Limit record selection to a view" isn't used for the forms'
fields: it's a setting of the field, not of the form, so it would limit
what the circle can pick in the base too.

### Interfaces

Circle members work in interfaces (Airtable's Interface Designer), not in
the base. An interface shows chosen fields, lets only some be edited, and
offers no way to delete a row. The safety comes from who is given what:
circle members are shared the interfaces only, and the base itself is
shared with the one or two people who maintain it. Anyone who can edit the
base can delete rows in its grids, whatever the interfaces allow.

Interfaces are made by hand; the API can't see them, so `diff` doesn't
check them. In every one, turn off deleting records, and turn off creating
them except where it says otherwise.

They're pages of one interface, "Maintenance tracker", each named as here, so the
circle has one thing to open; the circle's guide calls them by these names.

The menu of pages is easy to miss: on a computer it's only "Ma", in the
strip on the left, until it's pointed at. The page the interface opens to
has no place for a description that could say so, so show it to people when
sharing the interface with them. The "start here" page and the circle's guide
explain it too; if the interface is renamed, change the "Ma" and "M" there
and here.

**Triage**, for the coordinator. A record review layout: the queue on the
left, the selected request on the right.

- Queue: Requests whose Status is New or empty, sorted by Urgency (first
  option to last, so emergencies lead) and then by Submitted, oldest
  first, showing ID, Urgency, Location.
- The request, in this order:

| Field | Editable | Why |
|---|---|---|
| Description | no | The member's own words |
| Photos | no | |
| Submitted | no | |
| Reporter, Reporter name, Reporter email, Reporter phone | no | Who to ask |
| May enter if I'm out, Access notes | no | |
| In my unit | no | |
| Location | yes | To set it where the script couldn't, or correct it |
| Room | yes | |
| Type, Urgency | yes | To correct the member's choice. An urgent request's alert has already gone |
| Title | yes | The summary the status page shows: the thing and the fault, nothing personal |
| System | yes | |
| Component | yes | Once Assets has rows |
| Responsibility | yes | |
| Warranty | yes | Once Warranties has rows |
| Duplicate of | yes | With Status set to Duplicate |
| Assignee | yes | Circle members only, where the field is filtered (see "Fields to change by hand") |
| Status | yes | Last: changing it takes the request out of the queue |

  Leave out ID, Number, Member-visible status, Acknowledged
  on, Status noted, Assignee told, and the links other tables make (Updates, Claims, and
  so on).

**Requests**, for whoever a request is assigned to. A record review layout over
every request that isn't Closed, Duplicate, or Declined, grouped by Assignee,
with a filter for Status.

- Editable: Status, Visit, Vendor, Resolution, Assignee, Title, System,
  Component, Responsibility, Warranty. Claim deadline is shown, read-only.
  To schedule a visit, fill in Visit: the tracker's script then sets
  Status to Scheduled and tells the reporter.
- Read-only: everything the member entered, as in Triage, and Submitted.
- Its Updates, as a list within the page, newest first, where creating is
  turned on. Its form has Kind and Text (both required), When,
  Attachments, and Tell the reporter. Leave off Request (Airtable links
  an update made here to the request whose page it's on: make one to
  check), and By and By name (the script sets By from the account that
  made the row, but only when both are empty).
  An update that's been made is read-only, every field of it: updates
  are the record (and, for a warranty item, evidence), and one marked
  Tell the reporter has been emailed as written. A mistake is put right
  with another update, or, when the row itself has to change (it's on
  the wrong request, say), in the base, which keeps each row's revision
  history. This does on a computer what the "Log an update" form does on
  a phone.

**Closed requests**, read-only, for looking up how an old problem was fixed.
A record review layout over Requests whose Status is Closed, Duplicate, or
Declined: the ones the Requests page leaves out. Between them, the two pages
show every request.

- List: grouped by Status, then sorted by Closed on, newest first, and then
  by Submitted, newest first. It shows ID, Location, and Closed on. Turn on
  search, and filters for System and Location. Only a Closed request has a
  Closed on, which the script fills in when it next runs, so one closed in
  the last couple of hours may be at the end of its group.
- The request, in this order: Title, Status, Closed on, Resolution,
  Duplicate of, Description, Photos, Submitted, Reporter, Location, Room,
  Type, System, Component, Responsibility, Warranty, Claim deadline,
  Assignee, Vendor, Visit. Leave out the reporter's email and phone, May
  enter if I'm out, and Access notes: they were for getting the work done.
- Its Updates, as a list, newest first, showing When, Kind, By, Text, and
  Attachments.
- No field is editable. Creating is turned off, for Updates too, and so is
  **Link / unlink records** on every linked field.

A request closed by mistake is reopened in the base, by whoever looks after
the tracker: set its Status to whatever fits, and clear Closed on, since the
script fills that in only when it's empty and would otherwise keep the old
date when the request is closed again. It's then back on the Requests page.

**Claims**, for whoever deals with the builder. A record review layout over
Claims, grouped by Status, oldest Submitted on first. Creating is turned
on, and its form has five fields: Title, Requests, Warranty, Warrantor,
and Scope. Take out the others Airtable puts on the form (Status through
Response): they're filled in on the claim's page once the letter has gone
out and the builder answers, and a date entered while drafting would
start the digest's count of days unacknowledged once Status is Submitted.
A claim made without a Status counts as Drafting. On the form, Title and
Requests are required: the title is the letter's subject, and a claim
with no requests has no deadline and an empty letter. Warranty,
Warrantor, and Scope aren't: the form can't add a warranty or an
organization, so requiring one would stop a claim being started while its
row is missing, and the Draft shows what's been left out. (Warranty and
Warrantor can be made required once Warranties and Organizations are
complete.) Editable: every field but ID, Number, and the ones worked out
(Claim deadline, Request count, Request lines, Warrantor contact, Draft,
which are shown). Shown with each claim: its
Requests (to link and unlink), and its Updates, with creating turned on.
That form is the Requests page's, with Claim left off in place of
Request, and without Tell the reporter: a claim has no one reporter, and
for an update with no Request the script sends nothing but still fills in
Told reporter on. Here too, an update that's been made is read-only.

**Contacts**. A list of Organizations grouped by Trades, with creating
turned on and every field editable: the circle collects these over time.
The list shows Company, Role, Contact name, Phone, After-hours phone, and
Our contact (as the By trade view does): who to call, and who of us calls
them. A row's details add Trades, Email, Licence, Under contract until,
and Notes. The links other tables make (Claims, Warranties, and so on)
are left off, or shown read-only.

**Patterns**, read-only, for the monthly look for repeats. A dashboard
layout over Requests: three bar charts counting requests by System, by
Component, and by Location, and under them a list grouped by System, then
Component, showing Location, Room, Submitted, and Status, sorted by
Location (as the Patterns view is). Filter out requests whose Status is
Duplicate or Declined, so that a problem reported twice is counted once,
and keep closed ones: a repeat is a repeat after it's fixed.

**Warranties**, read-only, once Warranties has rows. A list of Warranties
grouped by Responsibility, showing Name, Warrantor, Systems, Scope, Held
by, Term (months), Clock starts, Building start date, Document, How to
claim, and Notes: what someone triaging a request or drafting a claim
needs to choose the warranty and to follow its terms. Creating is turned
off and no field is editable. Warranties are added and changed in the
base, by whoever looks after the tracker: every Claim deadline under a
warranty is worked out from its Term (months), Clock starts, and Building
start date, so a change to one moves them all.

**Maintenance work**, for whoever does a maintenance task or books the vendor
who does. A record review layout over Maintenance work, grouped by Status
(Due, Scheduled, Done, Skipped, as the field's options are ordered) and
sorted by Due, soonest first, so that what's to do next leads and what's
been done is kept below it as the record. The list's title is Plan name,
and it shows Due and Scheduled for. Plan name is a formula that repeats
the plan's Task as text: a list's title can be a text, number, date, or
formula field, not a link, and the table's own primary field is only its
number.

Creating is turned off: the tracker's script makes each plan's next
occurrence, a day or so after the last is marked Done or Skipped (see
`../apps_script/README.md`), and while one is still Due or Scheduled the
plan gets no other. So work that has to wait is moved, by changing its
Due, not skipped; Skipped is for an occurrence that won't happen at all,
and the next is then counted from the date the skipped one was due.

The occurrence, in this order:

| Field | Editable | Why |
|---|---|---|
| Plan | no | Opens the plan's details (see the linked fields, below): Task, Asset, Kind, Every (months), Done by, Vendor, Assignee, Required by, and Procedure, which say what the task is, who does it, and how |
| Due | yes | To move work that has to wait. The next occurrence is counted from this date |
| Scheduled for | yes | The time booked with the vendor or the volunteers |
| Status | yes | Scheduled once it has a time; Done or Skipped when it's over. Unlike a request, it isn't set by filling in the time |
| Done on, Done by | yes | Done by is typed: the vendor, or the volunteers' names |
| Notes | yes | What was found, or why it was skipped |
| Photos | yes | With Done on and Notes, the proof that the work was done, where a warranty requires it |
| Found | yes | The requests raised by what was seen. Report each through the request form, then link it here |

Leave out Number, and Plan name, which the title shows. Found is a linked
field like the others (see below): on to link and unlink, off to add
through a form, since a request made here would skip the form's questions
and the script's acknowledgment.

A plan is added or changed in the base, by whoever looks after the
tracker, as a warranty is: its Every (months) and First due set every
date after them. So are Assets.

No interface is needed for People (the sync keeps it), Locations (the seed
file does), or what members use (the request form and the status page).
Assets, Maintenance plans, and Guides get theirs when those tables come
into use.

For a linked field on an interface (Location, Component, Warranty,
Warrantor, Duplicate of, Assignee, Found, and the like), "editable" means turning on
**Link / unlink records** in its user actions, and leaving **Add records
through a form** off, so that nobody adds a location, person, warranty,
organization, or request from another row's page. (An organization is added
on the Contacts page, and a warranty in the base, where its term and clock
are set with care: every deadline under it depends on them.) Updates, on the Requests and Claims pages, is the reverse:
adding through a form on, linking and unlinking off.

A linked field has three more settings:

- **Show as**: **Field**, for every link that's picked, so that it sits
  among the row's other fields. **View** only for Updates on the Requests,
  Closed requests, and Claims pages, which is a list of rows.
- **Allow linking to multiple records**: as the field is in the base. On
  for Found, a claim's Requests, and an organization's Our contact; off
  for the rest, each of which holds one record there (see "Links that
  hold one record").
- **Click into record details**: on where the linked row is something to
  read, off where it isn't:

| Linked field | Click into details | Why |
|---|---|---|
| Plan | on | The task, who does it, and how |
| Found, a claim's Requests, Duplicate of | on | The request |
| Warranty | on | Its terms, and how to claim |
| Component | on | The asset: its model, where it is, its manual |
| Vendor, Warrantor | on | Who to call |
| Location | off | Nothing more to read |
| Reporter, Assignee, Accepted by, Our contact | off | A person's row holds their contact details and their own form links. What's needed of a reporter is on the request |

  The details a link opens are set up with it: make every field there
  read-only, and leave off the links that table has to others, so that
  opening a plan or a warranty from another row's page isn't a way to
  change it.

On Airtable's Free plan an interface can't be shared without the base, so
there it's a convenience, not a protection.

### The early alert

On Airtable's Free plan, the script's alert about an emergency or urgent
request can come up to 2 hours after it. An Airtable automation emails a
few people within a minute or so. It's the only automation the tracker
uses: the script still sends its own, fuller alert to the circle's list, so
there are two emails for each such request. Neither replaces phoning in an
emergency. It's made by hand, in the real base only. On the Team plan,
where the script looks every 10 minutes, it can be turned off.

In **Automations**, make one named "Early alert: emergency or urgent":

- **Trigger:** "When a record matches conditions", on Requests, with both
  of these true: Urgency is any of Emergency, Urgent (days); and
  Acknowledged on is empty (so that correcting the urgency of a request
  the script has handled doesn't set it off).
- **Action:** Airtable's own "Send email".
  - **To:** the addresses of the coordinator and others in the circle who
    have access to the base. On the Free plan it can email only people with
    access to the base, whose addresses Airtable has verified, so the
    circle's list won't do, though it may seem to during a Team trial.
  - **Subject:** "[Early alert]", then Urgency and ID.
  - **Message:** Description, Location, In my unit, Room, Reporter,
    Reporter name, Reporter phone, May enter if I'm out, and Access notes,
    each with a label, and a link to the request: the Triage row's Value in
    Links up to and including its last `=`, and then, with no space, the
    trigger record's Airtable record ID.

It goes out before the script has seen the request, so Location is empty
when "In my unit" was ticked, and Reporter phone is empty for someone who
picked their name: both are in People, and in the script's alert.

To test it, tell the people it emails, turn it on, and send an emergency
request through the form; then delete the request, and any rows the script
added to Updates for it. (The automation's own test button sends a real
email too.) Test it again when a Team trial ends. Change its addresses when
the coordinator or the circle changes, and have its failure notices go to
someone who'll read them. The Free plan allows a workspace 100 automation
runs a month; routine requests use none.

## Using the base

`../maintenance-tracker-guide.md` says the same for the circle's members,
without the setting up: keep the two in step.

### Triaging

The coordinator triages each new request (the script emails them about each
one): weekly, and the same day for
anything urgent (the script emails the circle's list about those, and the
early alert a few people sooner). On the
Triage interface, or in the Triage view with the request's row expanded
(click its expand icon, or press space; the arrows at the top step to the
next), read what the member said, then fill in:

- **Title**: the thing and the fault ("Bath fan rattles"), nothing personal.
  It's what the status page shows.
- **Location**, if it's empty or wrong; **System**; **Component**, once
  Assets has rows.
- For a warranty item, its **Warranty**: the tracker's script then fills
  in Responsibility from it, if that's empty or Unknown. Otherwise,
  **Responsibility** (HOA, Unit owner, or Unknown).
- **Assignee**: the one circle member who'll see it through. The script emails
  them about it.
- **Status**, last: Triaged, or Duplicate (with Duplicate of) or Declined.
  Changing it takes the request out of Triage.

### Working a request

From the Board or By assignee views, or the Requests interface. To schedule a
visit, fill in **Visit**: the script sets Status to Scheduled and emails
the reporter the time. When the work's done, set Status to "Done, to
confirm" (the script asks the reporter whether it's fixed), and then
Closed. Log each call and visit as an update, on the request's page or
with the update form; tick "Tell the reporter" to have the script email one
to the member. The script adds an update itself for every change of status.

### Warranty claims

A request becomes a claim in four steps, all in Airtable (the last two on
the Claims interface). Nothing waits for the tracker's script: the dates
and the letter are formulas, worked out as the rows are filled in.

1. **Warranties** has a row for each warranty: its Warrantor, whose
   warranty it is (Responsibility: Builder warranty or Manufacturer
   warranty), its Term (months), and when its clock starts. Clock starts says whether that's
   One date for the building (Building start date), Each unit's closing
   (the Closing date of the request's unit in Locations; a common area's is
   the building's date), or Unknown. While it's Unknown, the earlier of the
   two dates is used, so a deadline is never shown later than it is; when
   the answer is known, changing Clock starts moves every deadline.
2. **At triage**, a request that's the builder's or a manufacturer's to fix
   gets its Warranty (one). Its **Claim deadline** then shows: the
   warranty's start for that place, plus its term. Its Warranty
   responsibility shows the warranty's Responsibility, and the tracker's
   script copies it to the request's own Responsibility when that's empty
   or Unknown (never over a choice someone made).
3. **A claim** is a row in Claims, linked to its Requests (several, when
   it's one defect in several places: set Scope to Systemic), its Warranty,
   and its Warrantor. Its Claim deadline is the earliest of its requests'.
   Its **Draft** is the letter: a subject line, the warrantor's contact
   (from Organizations), each request's number, place, title, and the date
   it was first reported, and a request to confirm receipt. Read it, since
   it uses each request's Title as written at triage; then copy it into an
   email from the circle's address to the person the builder named, and
   attach the requests' photos.

   A claim's Warranty and Warrantor are chosen by hand, and nothing ties
   them to each other or to its requests. Its Warranty only names the
   warranty in the letter: the Claim deadline comes from each request's
   own Warranty. Its Warrantor is who the letter is addressed to, and
   needn't be the warranty's Warrantor in Warranties. So a claim can name
   one warranty while its requests carry another, or be addressed to an
   organization that isn't the warranty's warrantor. That is sometimes
   right (a manufacturer's warranty claimed through the builder, say),
   which is why neither is worked out from the other: a warranty can have
   several warrantors, and a systemic claim's requests can be under
   different warranties, so someone has to choose. It also means nothing
   catches a wrong choice, so check both when reading the Draft.
4. **Once sent**, set the claim's Status to Submitted, with Submitted on,
   Submitted how, and Sent to, and file the sent email in its Folder. As
   the builder answers: Acknowledged on, Response, Promised by, Work done
   on, and, when the circle accepts the work, Accepted by and Accepted on.

The weekly digest lists requests whose deadline is within 90 days (or
past) with no claim made, claims the builder hasn't acknowledged in 14
days, and claims past their promised date. A draft doesn't count as a claim
made.

Every four weeks while a request with no claim made has a deadline
within 120 days, the script also emails the circle the warranty report
(`sendWarrantyReport`, which can be run by hand at any time; see
`../apps_script/README.md`): every request under each warranty, open or
closed, that no claim has been made for, and the open repairs that have
no warranty chosen at all.

The letter's wording is the Draft field's formula in `schema.json`; it
should be reviewed by the circle's attorney before the first claim goes
out. To change it, change the file and paste the formula into the field in
each base.

### The weekly digest

On Sundays the script emails the circle's list what came in, what's
waiting for triage, an assignee, a visit time, or confirmation, what's gone
quiet, the warranty deadlines and claims above, what's repeating across
units, and the maintenance work that's overdue or coming up (see
`../apps_script/README.md`).

The status page's and forms' links, the base's ID, and the circle's
address aren't kept in this repo, which is public.
