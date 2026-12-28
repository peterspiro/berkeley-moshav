# Plan: `thread@`, email threads whose replies stay small

Built: see `email_threads/README.md`.

## Goal

A way for any member to start an email thread that reaches the whole
community, while the replies don't. The first message goes to everyone,
but replies go only to the person who started the thread and to the others
who have replied:

- A member emails `thread@` with a subject and message.
- The community gets the message, with a line saying that replies go only
  to the sender and to others who reply.
- Someone who replies for the first time gets one summary email of the
  replies so far, and then gets each later reply.
- Threads are kept apart even when two have the same subject.

There are several such aliases, each sending its first messages to its own
audience (see "Aliases"); `thread@`, for the community, is the main one.

Google Groups can't do this on their own, since a group can't hold back
replies from its members, so a new Apps Script project, **`email_threads`**,
sits in the middle.

---

## Decisions so far

- **Aliases:** `thread@` and the others under "Aliases", on `admin@`.
  Aliases and the account can be changed later (see "Changing the alias
  or the account").
- **Who can start a thread:** members of the alias's audience (see
  "Aliases").
- **Replies are passed on as they are**, from "<sender's name> via
  <alias>", with no note. (At first each ended with a note naming the
  sender's address and everyone in the thread, and how to leave; it was
  dropped as clutter.)
- **A newcomer gets one summary email** of the earlier replies, not each
  one separately.
- **Other addresses on the first message get every reply.** Addresses the
  initiator puts in To or Cc of the first message, besides `thread@`, are
  in the thread from the start, the same as the initiator (see "Other
  addresses on the first message").
- **Addresses on a later reply don't join.** Someone Cc'd on a reply gets
  it from the replier, and joins by replying to all on it, which reaches
  the thread's address. Adding them automatically would send them every
  reply without their having replied, against the first message's note,
  and wouldn't be what the others who replied expected.

---

## Aliases

Each alias sends a new thread's first message to its own audience:

| Alias | Audience | Who can start a thread |
|---|---|---|
| `thread@` | `all.members@`, the community | members of `all.members@` |
| `thread-everyone@` | `berkeley.moshav@` at urbanmoshav.org, a broader list outside the Workspace | members of `all.members@` (below) |
| `thread-testing@` | `testing@` | members of `testing@` |
| `thread-tech@` | `technology-circle@` (also called `tech-circle@`), for slightly broader testing | members of `technology-circle@` |

A thread's replies use its own alias's `+code` address
(`thread-tech+k7q3@`), and its first message is sent from that alias. The
list of aliases and their audiences is in Script Properties, so adding
one needs no change to the script: add the alias to `admin@` in the Admin
console, then add it to the list.

The audience of an alias outside the Workspace is written out in the
Script Property, so the script doesn't put it together from a domain the
way it does the others.

Only members of `all.members@` can start `thread-everyone@` threads. The
Admin SDK can't read another Workspace's groups; Apps Script's `GroupsApp`
might read the urbanmoshav.org list's members (`admin@` is one), but needs
the "View and manage your Google Groups" permission, which has no
read-only form, so it was left out. Everyone on the list still gets the
threads and can reply to them: replies aren't checked against any list.

Being a member doesn't by itself let `thread-everyone@` post: the list
checks the From address, and it doesn't know `thread-everyone@` is
`admin@`'s alias. So `thread-everyone@` must be allowed to post there,
for example by adding it as a member with no email delivery.

---

## How it works

### Starting a thread

The aliases are aliases of `admin@`, so their mail arrives in `admin@`'s
mailbox. A time-driven trigger (every minute, the shortest Apps Script
allows) looks for new mail to them. The examples here use `thread@`; the
others work the same way with their own audience. For a message that
isn't a reply to a thread, the script:

1. Checks that the sender may start a thread on that alias (see
   "Aliases"; Admin SDK). If not, it sends the message on to
   `admin-forwarding@` instead and goes no further.
2. Gives the thread a short code, such as `k7q3`, and records it in the
   thread Sheet (below).
3. Sends the message to the community from `thread@`, with:
   - **Reply-To: `thread+k7q3@`**. Gmail ignores what follows the `+` when
     delivering, so replies come back to the same mailbox with the thread's
     code in the address.
   - The community list, `all.members@`, in **Bcc**, and `thread+k7q3@` in
     To, so neither Reply nor Reply-all can reach the whole community.
   - `[thread]` at the start of the subject, so people can see that
     replies won't go to the whole list. (At first the code was in it
     too, `[thread k7q3]`, to keep two same-subject threads apart in mail
     programs that group by subject alone, and to find a reply's thread as
     a last resort; it was dropped as clutter. Gmail keeps threads apart by
     their In-Reply-To and References, which the script sets.)
   - A note at the top of the message, in its own text: "[This is a
     "thread" message: it went to the whole list, but replies go only to
     the sender and others who reply. To get the replies without posting,
     reply with just the word "follow".]"
     It's at the top, and says more than it needs to, while threads are
     new to people; the cost is that inbox previews show it instead of the
     message. Once they're familiar, it can go back to the very end, after
     anything the message quotes or forwards (`FIRST_NOTE_AT_TOP`), where
     it was, in a shorter form, until the community-wide aliases were
     about to be announced. (It was first above the message, and named the
     sender and the others in the thread from the start. Then it went after the
     sender's own text and before any quote, but a forwarded message
     counts as a quote in Gmail, so a forward with nothing typed above it
     got the note at the top.)

### Replies

A reply comes to `thread+k7q3@`. The script finds the thread by the code
in the address. If the code is missing (someone wrote to `thread@` while
replying), it falls back to the reply's In-Reply-To and References
headers, matched against the Message-IDs the thread has sent; if neither
matches, the message counts as a new thread.

For a reply, the script:

1. If the sender isn't in the thread yet, adds them, and sends them one
   email with the earlier replies, oldest first.
2. Sends the reply to everyone else in the thread, with Reply-To
   `thread+k7q3@`, the same subject, and In-Reply-To and References set so
   it threads with the earlier messages in their mailboxes. It leaves out
   anyone the reply was already addressed to (in its To or Cc), who has it
   already.

Replies are sent through the Gmail advanced service as whole MIME
messages, since `GmailApp.sendEmail` can't set In-Reply-To or References.
Attachments are passed on.

### Other addresses on the first message

When the first message to `thread@` has other addresses in its To or Cc,
each of those people is put in the thread when it starts, as the initiator
is: they get every reply, and their own replies are passed on like anyone
else's. They already have the first message straight from the initiator,
so they aren't sent it again.

- **Group addresses are left out:** `all.members@` and any other Google
  Group in the Workspace (checked with the Admin SDK), every alias's
  audience (including the list outside the Workspace), and the aliases
  themselves and any other alias of `admin@`. Otherwise one Cc to a list would
  send every reply to the whole list.
- **Outside addresses are allowed.** Someone outside the community, such
  as a vendor the initiator Cc'd, gets the replies and can reply. Only
  starting a thread is limited to members.
- **Bcc can't be seen**, so an address the initiator puts in Bcc gets the
  first message but not the replies, unless they reply.
- When one of them replies to all on the first message, the reply goes to
  `thread@` without the code, and is matched by its In-Reply-To header.
  It also goes straight to the initiator and the others it was addressed
  to, so the script leaves them out when passing it on (see "Replies").

### Messages the script ignores

- **Automatic replies** (out-of-office and the like), told by their
  `Auto-Submitted`, `Precedence: bulk/junk/list`, or `X-Autoreply`
  headers, so that a vacation responder doesn't join someone to every
  thread.
- **Bounces**, from the mailer daemon.
- Mail from its own aliases, such as the audience's copy of a first
  message coming back to `admin@` as a member of that audience (it is a
  member of the urbanmoshav.org list). That copy is addressed to the
  thread's `+code` address only in its To header; its envelope recipient
  is `admin@`, so the compliance rule forwards it to the admins, who are
  on the list and so get it twice. A condition on the From header (not
  one of the aliases) in the rule would stop that.

### Messages Gmail marks as spam

A genuine first message once went to `admin@`'s Spam, and nobody knew. The
script now handles a message in Spam as usual if it's from someone who may
start a thread and it passed DMARC, which shows its From address isn't
forged. A Gmail filter that keeps mail to the aliases out of Spam would be
simpler, but the script goes by the From address, so spam forging a
member's address could then reach the whole community. Adding members to
`admin@`'s contacts, or to an approved senders list in the Admin console,
would mean keeping another list of them.

A reply to a thread from anyone else is reported to `admin-forwarding@`
instead, and passed on if an admin marks it "Not spam".

### Closing threads

A thread closes 90 days after its last message. (It was 30 days at first,
which seemed too short for questions that get useful late answers, such as
asking for a recommendation.) A reply to a closed thread
gets a short note back saying so, and suggesting a new thread. Someone
who replies `stop` alone leaves the thread and gets no more of its replies.

Someone who replies `follow` alone joins the thread without their reply
being passed on: they get the summary ("You're following this thread.
…") and then every reply, so they can follow a thread without sending
everyone a "me too". The word is "follow", not "join", because "join" is
a likely real answer ("Anyone want to join us for dinner?") and would be
swallowed. The others in the thread aren't told who's following; the
threads sheet shows it.

Nor are they told when someone leaves. People can't see who's in a
thread anyway (followers and those Cc'd on the first message aren't
announced), a notice would make leaving awkward and might keep people
from replying `stop`, and it would add mail for everyone just as someone
asked for less. If people come to need to know who's in a thread, see
"Possible later".

---

## Where things are kept

- **Thread Sheet**, in `admin@`'s My Drive: one row per thread (code,
  subject, initiator, people in it, Message-IDs sent, last message time,
  open or closed), and, on a second tab, each message's own text (without
  what it quoted), so the summary email for a newcomer doesn't depend on
  one account's mailbox. (Planned as copies of each message in a Drive
  folder; the text alone is enough for the summary, which names no
  attachments.)
- **Script Properties:** the aliases, each with its audience and who can
  start a thread on it, aliases kept only so replies to their old threads
  still arrive, and where problems go (`admin-forwarding@`). Addresses
  are put together from their names and the domain, as in the other
  projects.

Anyone who signs in as `admin@` can read the threads. The email announcing
`thread@` to members should say so.

---

## Forwarding from `admin@`

`admin@`'s mail is sent on to `admin-forwarding@` by a **Content
compliance** rule in the Admin console (Apps → Google Workspace → Gmail →
Compliance), which leaves out some messages, such as calendar replies.
The rule acts as mail is delivered, before the script sees it, so unless
it's changed, the admins would get every new thread and every reply.
Before `thread@` is turned on:

- A condition in the rule leaves out mail to all the aliases, on the
  envelope recipient, which also covers Bcc: "Envelope recipient", "Not
  matches regex", `^thread(\-[a-z]+)?(\+[a-z0-9]+)?@` followed by the
  domain. It's in place and passed the tests below. A new alias named
  `thread-<word>@` needs no change to it.
- The rule is set to match when *all* of its conditions match, which a
  "not" condition needs: with "any", it would forward nearly everything.
- Test with real messages, sent from an outside account, to `thread@`, to
  `thread+test1@`, with the alias in Cc and in Bcc, and one to `admin@` as
  a control. Email Log Search (Admin console → Reporting) shows, for each
  message, whether the rule acted on it. If the envelope recipient turns
  out to be `admin@` for mail to the alias, match the To and Cc headers
  instead.
- The script itself sends `admin-forwarding@` what the admins should see:
  a message from someone who isn't a member, or anything it can't handle.

---

## Changing the alias or the account

- **Alias:** add the new alias to the account and to the aliases list,
  and keep the old one on the account, marked in the list as for replies
  only, until its threads have closed (90 days), so replies to them still
  arrive. A new name that doesn't start with `thread` also needs the
  compliance rule's regex changed.
- **Account:** move the alias (or aliases) to the new account in the
  Admin console and add them to its Gmail "Send mail as", give the new
  account the thread Sheet, change the
  compliance rule so it leaves out mail to the alias there instead (or
  whatever forwards that account's mail), and run the script's setup under
  the new account to make its triggers.

---

## Limits

- Messages take up to a minute or two to be passed on.
- A send to `all.members@` counts as one recipient against Gmail's daily
  sending limit; replies count once per person they go to, well within the
  limit for the expected use.
- Each audience must let its alias post, and its "default reply" setting
  must not replace the Reply-To; both to be checked before turning an
  alias on. `berkeley.moshav@`, outside the Workspace, is set up there,
  and needs `thread-everyone@` allowed as a sender (see "Aliases").

---

## Possible later

Not built; to add only if people turn out to need it.

### Asking who's in a thread

For when someone wants to know whether a reply will reach a particular
person ("will Sam see this?"), now that leaving isn't announced:

- Someone in a thread replies with a single word, and the script sends
  them, and only them, the people in it, by name and without addresses:
  "In this thread: Dana Smith (started it), Alex Green, Sam Lee." The
  reply isn't passed on or added to the thread's messages, and doesn't
  count as activity for closing the thread.
- The word should be one unlikely to be a real reply: "people", not
  "who" ("Someone's giving away a couch." "Who?"). It's recognised the
  way `stop` and `follow` are (`isOneWordReply`).
- From someone not in the thread, it's ignored, or gets a note that they
  aren't in it, so the list only goes to those already getting the
  replies.
- The summary says how to use it, next to `stop`; the first message's
  note stays as it is.
- Someone without a name in the thread's People is shown as "someone",
  rather than by address.
- Cost: followers, who joined without posting, become visible to the
  others in the thread. Say so in the summary a follower gets ("Others in
  the thread can see you're in it."), so that following stays a choice
  made knowing it.
- Tests: the list goes only to the asker, is passed on to nobody, shows
  names only; a longer reply starting with the word is passed on as
  usual.

---

## Built

`email_threads/` (see its `README.md` for setup and a smoke test), with
tests of its rules (`tests/test_email_threads_rules.py`) and of the whole
script against stand-ins for Google's services
(`tests/test_email_threads.py`).
