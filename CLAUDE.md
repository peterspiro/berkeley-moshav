# CLAUDE.md

Administration scripts for the Berkeley Moshav community: Gather groups,
their Google Drive folders, the Google Groups used as their email lists, and
the Circle Structure (a Google Sheet and Doc kept by an Apps Script), plus
three Apps Script projects. README.md
describes the layout and every script — read it first.

## Keep README.md up to date

When you add, remove, or rename a script, or significantly change what one
does (its purpose, its main steps, or its options), update README.md in the
same commit:

- the script's description under "Scripts",
- the "Directories" table, if you add a directory or change what one is for,
- the intro or "How the group linking fits together", if the change affects
  how the pieces fit together.

`tests/test_readme.py` fails if a script is missing from README.md or
README.md names a script that no longer exists. It can't tell whether a
description is still accurate, so check that yourself.

Scripts in `archive/` were one-offs that are no longer used, and are
described in the past tense; describe current scripts in the present tense.
Current scripts must not import from `archive/`; put shared code in `util/`.

## Keep real data out of the repo

The repo is public. Nothing in it, or in a commit message, should identify
a real person or give a scraper something to collect:

- **People.** No real member's, vendor's, or other person's name, email
  address, phone number, or unit. Make names up (Alex Green, Dana Smith),
  and don't copy rows from the roster sheet, Gather, or Airtable into
  tests, examples, or docs, even to reproduce a bug: make up a case with
  the same shape (an accent, a nickname, a hyphen). Give made-up people
  `example.org` or `.example` addresses and `555-01xx` phone numbers.
- **Organisational addresses.** Never write one out whole. In docs and
  comments write the name and `@` (`admin@`, `all.members@`; `berkeley@` is
  at urbanmoshav.org). In code, put it together from its name and `DOMAIN`
  (or `URBAN_MOSHAV_DOMAIN`): `f"admin@{DOMAIN}"`, `` `admin@${DOMAIN}` ``.
  In tests, use an `example.org` address, or import the constant where the
  code checks for it. `tests/test_no_whole_addresses.py` checks this. Text
  that's copied out for members (the admins' guide's Google Doc, a drafted
  email) gets its whole addresses when it's copied, not in the repo.
- **Secrets and IDs.** No credentials or tokens (see `.gitignore`), and no
  Airtable base, table, or token IDs: those are Script Properties or read
  at run time.

Check for these before committing, and in what comes in when merging or
pulling `main`: look through the diff for names, addresses, phone numbers,
and IDs, fix what you find, and tell the user.

## Apps Script files

In each `.gs` file outside `archive/`, keep the top-level functions in
alphabetical order (ignoring case), each with its comment just above it,
after the file's header comment and its constants: the Apps Script
editor's function menu lists functions in file order, and that's how the
functions to run by hand are found. Put a new function in its place, and
move one that's renamed. `tests/test_gs_function_order.py` checks this.

## Permissions

Ask Google for the narrowest permissions (OAuth scopes) that do the job,
in an Apps Script project's `appsscript.json` and in the Python scripts'
sign-in, both when writing something new and when changing it. Don't wait
to be asked whether they can be narrowed: check each scope against what
the code calls before committing.

- **Apps Script's built-in services often need broad scopes; their APIs
  (advanced services) work with narrow ones.** `GmailApp` needs full mail
  access, including permanent deletion; the Gmail API works with
  `gmail.modify`, `gmail.readonly`, or `gmail.send`. `SpreadsheetApp`,
  `DocumentApp`, and `DriveApp` need access to all of the account's files;
  the Sheets, Docs, and Drive APIs work with `drive.file` (only the files
  the script made, or was given) or `drive.readonly`. Prefer the API.
- **Read-only where the code only reads**, and the narrowest kind: for
  example `admin.directory.group.member.readonly` (memberships) rather
  than `admin.directory.group.readonly` (groups and their settings), if
  listing members is all that's needed.
- **List the scopes in `appsscript.json`** rather than leaving Apps Script
  to infer them from the code, and keep the list to what the code uses.
- **A broad scope for a minor feature is a choice for the user.** When the
  only way to do something needs a permission much wider than the rest,
  say so and ask before adding it, with what would be lost without it.
- **Say what each permission is for**, in the project's README, in the
  words Google's consent screen uses, so whoever approves it knows why.
- A narrower scope can cost something later (with `drive.file`, another
  account's script can't open the file); write that down too.

## Calendar changes and email

A change to a calendar event can email every guest, and a list guest
reaches the whole community. One recurring event once emailed each guest
hundreds of times (see `calendar_notifications/README.md`). Before writing
or changing code that changes events, work out who it emails and how many
times, tell the user, and follow these rules:

- **Whole events, not occurrences.** Read events to change with
  `singleEvents: false` (each series once, plus its changed occurrences).
  Don't patch, delete, move, decline, or respond to occurrences of a series
  one by one, in a loop or in bulk: each becomes a changed occurrence
  ("exception") of the organizer's series, even if nothing visible differs.
  Change one occurrence only when that occurrence is what's meant (one
  meeting moved or cancelled). Reading occurrences (`singleEvents: true`)
  to check or report is fine.
- **Exceptions multiply emails.** Google emails guests who don't use
  Google Calendar, and lists outside the Workspace (`berkeley.moshav@` is
  at urbanmoshav.org), once for the series and once for each exception
  whenever the series' guests change. Before code adds or removes guests
  of a series, or sends updates about one, check how many exceptions it
  has (`count_event_exceptions.py` shows how), and have it skip and report
  a series with more than a handful rather than send.
- **Say who's emailed on every write.** Every Calendar write (insert,
  patch, update, delete or remove, move, import) passes `sendUpdates`;
  `tests/test_calendar_writes.py` checks this. Use `'none'` unless the
  point of the write is to tell guests (a newly invited guest). `'none'`
  doesn't stop everything: Google still sends "synced" updates to guests
  outside Google and to outside lists, once per series for a deletion.
- **Only the account's own events.** A script acting on a calendar acts on
  events that calendar organizes, or that were sent to it directly, not on
  copies that arrived because the account is in a list an event invites
  (`admin@` is in `berkeley.moshav@`).
- **Bound what one run can send.** A new or changed script that sends
  updates should have a dry run that shows what would be emailed, and a
  run that would email about many events, or about a series with many
  exceptions, should stop and ask rather than send.
- **Test the emails.** Tests of code that writes events check which
  events it writes, how many times (once per series), and with which
  `sendUpdates`, as `tests/test_calendar_notifications.py` does.
- **Advice to the user too.** When telling the user how to change events
  by hand, say to act on whole series, choose "Don't send" when Google
  asks, and not to use out of office with automatic declining on
  `admin@`'s calendar.

## Gather wiki pages

In a file that becomes a Gather wiki page:

- Put each paragraph and list item on one line: Gather's Markdown keeps
  line breaks (GitHub's doesn't).
- Leave out the page's title: Gather's wiki editor has its own field for it.
- Put text to fill in on the page in single brackets (`[phone number]`):
  Gather makes double brackets a link to a new wiki page.

## Tests

Run `python -m pytest` before committing; all tests should pass.

## Branches

Don't use the branch name a session is assigned. Before a session's first
commit, create a new branch from the latest `main` with a short name that
says what the work is, such as `claude/fix-drive-folder-sharing` or
`claude/readme-circle-structure`. Make the session's commits on that
branch and push them to it.

Stay on that branch for the whole session, even when the work moves on to
something new. Switch to another branch only when the user asks for it, or
when the user asks for a pull request and it has been merged into `main`.
Then create the new branch from the latest `main`, named for the work
you're about to commit, and carry over any commits that weren't merged.

Never push to `main` or to a branch you didn't create.

Merge a pull request with a merge commit (`merge_method=merge`), so that
`main` keeps each of its commits: don't squash or rebase it
(GitHub deletes the branch once it's merged).
