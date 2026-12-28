# Explorers Sync

Apps Script that keeps `explorers@` in step with the contact list
spreadsheet, hourly, as `admin@`:

- An address on a row whose Status is **Explorer** or **Waitlist** is
  added to `explorers@`.
- A member of `explorers@` whose address isn't on such a row is taken off:
  the sheet lists it only with one of the other expected statuses
  (**Renting**, **Member**, **Member & Consultant**), or doesn't list it at
  all (their row was deleted, or its address changed).
- So **someone added to the group by hand is taken off within the hour**:
  add them to the contact list instead.
- Left alone are the group's owners and managers, any group that's a member
  of it, and anyone on a row with a Status that isn't one of those five (or
  is blank). An address on an Explorer or Waitlist row and on another row
  is kept.

Addresses are matched as Gmail does (dots and a "+suffix" ignored), as in
`compare_member_lists.py`. People added or taken off aren't emailed: the
script uses Google's admin (Directory) API, which doesn't notify them, as
adding someone on the Groups website can. Check it with the smoke test below.

## When an explorer leaves

**Delete their row from the contact list**: they're taken off
`explorers@` within the hour. If their row stays, so do they: a blank
Status, or a new one ("Left", say), is only reported, once, and a row that
still says Explorer or Waitlist keeps them on the group.

This is why the sync takes off anyone the sheet doesn't list: so that
people who have left the project don't go on getting its email. That it
also takes off people added to the group by hand is an accepted cost.

## Reports

A report goes to `group-sync-alerts@` after a run that:

- added or removed anyone (with who), or failed to;
- found a row whose Status isn't one of the five (with its row number);
- would make more than 10 changes: then it makes none, and lists them. A
  sheet emptied or rearranged by mistake, say, could otherwise empty the
  group. If they're right, set the `MAX_CHANGES` Script Property higher,
  run `syncExplorers` once, and delete the property; or make them by hand;
- couldn't read the contact list, or found no addresses in it (then it changes nothing).

A report that changes nothing is sent once, and again only when it
changes, not every hour. Nothing is sent when the group is in step.

## Setup

**Everything runs as `admin@`.** Sign in as that account for every step.

### 1. Check the group

`explorers@`'s footer must not link a Drive folder: `groups_drive_sync`
makes such a group's members match the folder's, and would undo this
script's changes.

### 2. Deploy with clasp

```bash
npm install -g @google/clasp
clasp login                     # as admin@
cd explorers_sync
clasp create --type standalone --title "Explorers Sync"
git checkout -- appsscript.json # clasp create overwrites it with a bare default
clasp push -f
clasp open
```

### 3. The contact list's link

In the editor, under **Project Settings → Script Properties**, add
`CONTACT_LIST_URL`, set to the contact list's link (the `contact_list` line
of `sheet_urls`: an edit link or an export link, which is read as CSV
whatever format it names). It isn't kept in the
repo, which is public: the sheet is shared as "anyone with the link can
view".

### 4. Preview, then turn it on

1. Select **`previewSync`** and click **Run**, then approve the
   authorization prompt. It changes nothing: its log (under
   **Executions**) lists what it would add and remove, and any unexpected
   statuses.
2. If the first sync is more than 10 changes and they look right, set the
   `MAX_CHANGES` Script Property to a number above them.
3. Run **`syncExplorers`** once. Delete `MAX_CHANGES` if you set it.
4. Run **`installTrigger`**: it schedules `syncExplorers` hourly. Check it
   under **Triggers** (⏰).

### Permissions

When first run, the script asks to:

- **View and manage group subscriptions on your domain**
  (`admin.directory.group.member`): to list `explorers@`'s members, and
  add and remove them. It doesn't change any group's settings.
- **Connect to an external service** (`script.external_request`): to read
  the contact list by its link. Reading it that way needs no permission
  to Google Drive or Sheets.
- **Send email as you** (`script.send_mail`): the reports, to
  `group-sync-alerts@`.
- **Allow this application to run when you are not present**
  (`script.scriptapp`): the hourly trigger.

## Smoke test

1. Add a test address of yours to the contact list, with Status
   **Explorer**. Run `syncExplorers`: the address should be on
   `explorers@`, with no email to it about joining, and
   `group-sync-alerts@` should get the report.
2. Change its Status to **Member** and run `syncExplorers`: it should be
   taken off, again with no email to it.
3. Change its Status to something else ("Visitor") and run
   `syncExplorers`: the report should list the row. Run it again: no
   second report.
4. Change it back to **Explorer** and run `syncExplorers`, then delete the
   row and run it again: the address should be taken off.

## Updating later

```bash
clasp push
```

The trigger stays installed across pushes. When a change adds a permission
to `appsscript.json`, run `previewSync` in the editor after the push, and
allow it.

## Files

- `explorers_sync.gs` — reading the sheet and the group, making the
  changes, the reports, and the trigger.
- `explorers_rules.gs` — the rules, with no Apps Script services: reading
  the contact list, who to add and take off, and the report's wording
  (tested under Node by `tests/test_explorers_rules.py`).
- `appsscript.json` — the project's manifest: the Admin SDK Directory
  service and the permissions above.
