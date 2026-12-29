# Email Threads

Apps Script that lets a member start an email thread that reaches a whole
list while its replies don't. The design, and why, is in
`../thread-alias-plan.md`.

A member writes to one of the aliases below. The script sends the message
on to the alias's audience, with a note above it: "[This is a "thread"
message: it went to the whole list, but replies go only to the sender and
others who reply. To get the replies without posting, reply with just the
word "follow".]" Replies come back to the
script, which passes each on to the people in the thread: the person who
started it, the others the first message was addressed to, and everyone
who's replied. Someone who replies for the first time joins the thread,
and is sent one email with the messages so far.

| Alias | Audience | Who can start a thread |
|---|---|---|
| `thread@` | `all.members@` | members of `all.members@` |
| `thread-everyone@` | `berkeley.moshav@` (at urbanmoshav.org) | members of `all.members@` (the list's members can't be read; anyone on it can still reply) |
| `thread-testing@` | `testing@` | members of `testing@` |
| `thread-tech@` | `technology-circle@` (also called `tech-circle@`) | members of `technology-circle@` |

## How it works

**Every minute** (`processMail`), for each new message in `admin@`'s mail
that was sent to one of the aliases (in To, Cc, or Bcc):

- **A new thread**, if the sender may start one on that alias:
  - it gets a four-character code, such as `k7q3`, and a row in the
    threads sheet;
  - it's sent from the alias, as "Dana Smith via thread", to the
    alias's audience in Bcc, with To and Reply-To set to the thread's
    own address, `thread+k7q3@`, so neither Reply nor Reply-all reaches
    the list;
  - its subject starts with `[thread]`: `[thread] Ride to the airport?`,
    so people can see that replies won't go to the whole list;
  - the others in its To and Cc, other than lists (the aliases, the
    audiences, and any Google Group in the Workspace), are in the thread
    from the start.

  From someone who may not start one, it's sent on to
  `admin-forwarding@` instead, with the reason above it, and replies to
  the sender.
- **A reply** is matched to its thread by the code in the address it was
  sent to, or, if it was sent to the bare alias (by a Reply-all to the
  first message, for example), by its In-Reply-To and References headers.
  It's passed on, as it is (its text, formatting, and attachments, with
  no note added), to everyone in the thread except the sender and anyone
  it was already addressed to, from "<sender's name> via <alias>".

  The first message's note goes at the top of the message, inside its own
  text, while threads are new to people. To move it to the very end (after
  anything the message quotes or forwards, and before the list's footer),
  set `FIRST_NOTE_AT_TOP` in `email_threads.gs` to `false` and push. On a
  message sent to the admins instead, the note saying why always goes at
  the top.
- **The script's own emails** (the summary, and the notes about leaving
  or a closed thread) are sent with an HTML version as well as plain
  text, so mail programs flow their paragraphs to the window.
  - Someone not yet in the thread joins it, and is sent one email with the
    thread's messages so far (their text only, without what each quoted).
  - A reply of just `stop` takes its sender out of the thread; they're
    sent a note saying so, and that replying "follow" puts them back in
    (any other reply does too). The summary a newcomer gets says how to
    leave; the thread's messages don't.
  - A reply of just `follow` isn't passed on: its sender joins the thread
    and is sent the summary, as if they'd replied. From someone already in
    the thread, it does nothing.
  - `stop` and `follow` can be in capitals, quotation marks, or bold, and
    can have a signature after them. With anything else on their line, or
    more than a short signature's worth of text below, the reply is passed
    on like any other.
  - Someone the replier put in To or Cc doesn't join the thread: they get
    that reply from the replier, and join by replying to all on it.
  - A thread with no message for 90 days is closed. A reply to it isn't
    passed on, and its sender gets a note saying so.
  - A reply with a code that no thread has goes to `admin-forwarding@`.
- **Left alone**: automatic replies (out-of-office and the like), bounces,
  the script's own messages coming back from a list `admin@` is on, and
  anything a mailing list delivered (it has a List-Id header), such as a
  post to a list an alias is a member of. These are labelled like the
  others.

- **Marked as spam**: a message to an alias that Gmail put in Spam is
  handled like any other if it's from someone who may start a thread there
  and it passed DMARC (so its sender's address isn't forged). See "When a
  message is marked as spam".

Each message handled is labelled **Threads** in `admin@`'s Gmail and taken
out of its inbox. Mail to `admin@` that isn't to an alias isn't touched.
A message that couldn't be handled is reported to `admin-forwarding@`.

## When a message is marked as spam

Gmail sometimes puts a genuine message in `admin@`'s Spam. What the script
does with one sent to an alias:

| Message in Spam | What happens |
|---|---|
| From someone who may start a thread on the alias, and passed DMARC | Handled as usual, and taken out of Spam |
| A reply to a thread from anyone else, and passed DMARC | Stays in Spam; `admin-forwarding@` gets one email about it |
| Any other | Stays in Spam, with a line in the log (**Executions**) |

So a member's hacked account could send spam to the list, as it could by
writing to the list itself.

For one that stays in Spam, sign in to Gmail as `admin@`, find it there,
and read it:

- **Genuine:** click **Report not spam**. Within a minute or two it's
  handled as if it had just arrived, so its sender needn't send it again.
- **Spam, or already sent another way** (straight to the list, for
  example): delete it or leave it there. "Report not spam" would send it
  to everyone a second time.

This works for any message to an alias in Spam, however old. To take one
out of Spam *without* passing it on, give it the **Threads** label first,
while it's still in Spam.

A member's message doesn't pass DMARC if their own email domain has no
DMARC record; so if a member says a message never went out, look in Spam.

A message the admins have been told of is labelled **Spam-notice-sent**, so
they're told only once.

## Where things are kept

- **The threads sheet**, "Email threads", in `admin@`'s My Drive, made by
  `installTriggers`. Its **Threads** tab has a row per thread: its code,
  alias, subject, when it started, who started it, the people in it
  (one a line; edit them to add or take someone out), the Message-IDs it's
  sent and received (for matching replies), its last message, and whether
  it's open. Its **Messages** tab has each message's own text, for the
  summary sent to someone joining. Don't sort either tab.
- **Script Properties**: `sheetId` (the sheet), `historyId` (where in
  `admin@`'s mail the next run starts), and, optionally, `ALIASES`.

Anyone who signs in as `admin@` can read the threads, in its mail and in
the sheet. The email announcing the aliases to members should say so.

### Changing the aliases

The aliases are `DEFAULT_ALIASES` in `email_threads.gs`. To change them
without a push, set the Script Property `ALIASES` to the same list as JSON,
for example:

```json
[{"alias": "thread", "audience": "all.members", "starters": ["all.members"]},
 {"alias": "thread-tech", "audience": "technology-circle"}]
```

A name without `@` is at berkeleymoshav.org. `starters` defaults to the
audience; they must be groups in the Workspace, since the script can't
read the members of a list elsewhere, so an alias whose audience is
outside the Workspace (like `thread-everyone@`) needs its own. To retire an alias, keep it in the list with
`"repliesOnly": true` (and on `admin@`) until its threads have closed, 90
days after their last message: replies to them still work, and a new
thread sent to it goes to the admins. A new alias must also be added to
`admin@` and to its "Send mail as" (below); one not named `thread…@` also
needs the forwarding rule changed (below).

### Moving it to another account

Move the aliases to the new account in the Admin console and add them to
its "Send mail as"; set up the project under the new account as below; and
make sure nothing forwards the aliases' mail from that account.

The script can open only a sheet it made itself (its permission is
limited to those), so the new account's script can't use the old sheet,
even shared. Its `installTriggers` makes a new one: before the aliases
move, copy the old sheet's rows below the header rows of the new one's
Threads and Messages tabs, so the threads still open carry on.

## Setup

**Everything runs as `admin@`.** Sign in as that account for every step.

### 1. The aliases

In the Admin console, under **Directory → Users → `admin@` → User
information → Alternate email addresses (email aliases)**, add each alias.

Then, in `admin@`'s Gmail, under **Settings → Accounts → Send mail as →
Add another email address**, add each alias, with its name as the name,
and leave "Treat as an alias" ticked. Without this, Gmail sends the
script's messages from `admin@` instead.

### 2. The forwarding rule

`admin@`'s mail is forwarded to `admin-forwarding@` by a Content
compliance rule (Admin console → Apps → Google Workspace → Gmail →
Compliance). It must leave out mail to the aliases, or the admins get every
thread. The rule is set to match when **all** its conditions match, and
has this condition:

- **Advanced content match**, location **Envelope recipient**, **Not
  matches regex**: `^thread(\-[a-z]+)?(\+[a-z0-9]+)?@berkeleymoshav\.org$`
  (written out whole in the Admin console).

Check in **Reporting → Email Log Search** that a test message to an alias
isn't forwarded.

### 3. The audiences

Each audience must let its alias post (Google Group settings → **Who can
post**), and must leave a post's own Reply-To alone: under **Email
options**, the reply setting must be **Users decide** (in the Groups
Settings API, `replyTo` is `REPLY_TO_IGNORE`). Any other choice replaces
the Reply-To that sends replies to the thread's `+code` address: "Reply to
the group" would send every reply to the whole list, and "Reply to the
author" to the bare alias, where a reply is matched to its thread only by
its headers or subject. Check
`all.members@`, `testing@`, and `technology-circle@` in the Workspace. The
urbanmoshav.org list is set up there: someone who manages it must let
`thread-everyone@` post, and check its reply setting. If that's done by
making `thread-everyone@` a member, set its delivery to **No email**: the
script ignores posts a list delivers (by their List-Id header), but they'd
still fill `admin@`'s mail. Keep `admin@` a member too: that's what lets
`admin@`'s calendar invite the list and see its members.

### 4. Deploy with clasp

```bash
npm install -g @google/clasp
clasp login                     # as admin@
cd email_threads
clasp create --type standalone --title "Email Threads"
git checkout -- appsscript.json # clasp create overwrites it with a bare default
clasp push -f
clasp open
```

In the editor, select **`installTriggers`** and click **Run**, then approve
the authorization prompt. It makes the threads sheet (its link is in the
log) and the Threads label, starts reading `admin@`'s mail from now, and
installs `processMail`, every minute. Check it under **Triggers** (⏰).

Then run **`checkSetup`**. It logs, for each alias, whether `admin@` can
send as it, and how many members each group that may start threads on it
has.

### Permissions

When first run, the script asks to:

- **Read, compose, and send email** (`gmail.modify`): to read the mail to
  the aliases, send the threads' messages, and label what it's handled.
  Gmail has no narrower permission that does this; the script reads only
  mail sent to an alias, and doesn't delete mail.
- **View group subscriptions on your domain**
  (`admin.directory.group.member.readonly`): to check who may start a
  thread, and to tell a group's address from a person's.
- **See, edit, create, and delete only the specific Google Drive files you
  use with this app** (`drive.file`): the threads sheet, which it makes.
- Run when you're not present (triggers), and see your email address.

### Updating later

```bash
clasp push
```

The trigger stays installed across pushes. When a change adds a permission
to `appsscript.json`, run any function in the editor after the push, such
as `checkSetup`, and allow it.

If a run still fails with "You do not have permission to call …" for a
permission the project lists (Overview → Project OAuth Scopes), Google is
still using the earlier approval. As `admin@`, remove Email Threads' access
(myaccount.google.com → Security → Your connections to third-party apps &
services), reload the editor, run `checkSetup` and approve again, then run
`installTriggers` so the trigger uses the new approval too.

## Smoke test

Use `thread-testing@` (only `testing@`'s members get its threads), sending
from members' own accounts, not `admin@`:

1. From a member of `testing@`, write to `thread-testing@`, with another
   address of yours in Cc. Within a minute or two, `testing@` should get
   it with "[thread]" at the start of the subject and the note above it,
   and the sheet should have its row, with you and the Cc'd address in
   People. The original should be under the Threads label in `admin@`'s
   mail, out of its inbox.
2. From a third address, reply to it. The first two addresses should get
   the reply; the third should get the summary with the first message.
3. From the Cc'd address, reply to all on the original you sent: it goes
   to you and to `thread-testing@`. The third address should get it, and
   you shouldn't get it a second time.
4. From the third address, reply "stop": it should get a note, and leave
   People. Then reply "follow": it should get the summary, nobody else
   should get anything, and it should be back in People.
5. From an address not in `testing@`, write to `thread-testing@`:
   `admin-forwarding@` should get it, marked "Not passed on".
6. Turn on an out-of-office reply on one of the addresses and reply: the
   automatic reply shouldn't be passed on.

7. Under **Triggers**, delete `processMail`'s trigger. From a member of
   `testing@`, write to `thread-testing@`, mark the message as spam in
   `admin@`'s Gmail, and run `processMail` from the editor: `testing@`
   should get the message, and it should be out of Spam, under the Threads
   label. Then reply to it from an address not in `testing@`, and mark that
   as spam too before running `processMail`: `admin-forwarding@` should get
   a notice, and nobody the reply. Click **Report not spam** and run it
   again: the reply should be passed on. Then run `installTriggers` to put
   the trigger back.

Run **`processMail`** from the editor to force a pass, and read
**Executions** for the log.

## Files

- `email_threads.gs` — reading `admin@`'s new mail, the threads sheet,
  sending, and setup (`installTriggers`, `checkSetup`)
- `thread_rules.gs` — the rules, with no Apps Script calls: reading a
  message's headers and addresses, finding its thread, who gets a reply,
  the wording, and building a message to send; tested under Node by
  `tests/test_email_threads_rules.py`, and the whole script, against
  stand-ins for Google's services, by `tests/test_email_threads.py`
- `appsscript.json` — advanced services (Gmail, Admin SDK Directory,
  Sheets) and OAuth scopes (see "Permissions")
