/**
 * Email Threads
 *
 * Lets a member start an email thread that reaches a whole list while its
 * replies don't: they go only to the person who started it, the others
 * its first message was addressed to, and those who've replied. Runs as
 * admin@, whose aliases (thread@ and the others in DEFAULT_ALIASES) the
 * messages are sent to.
 *
 * Every minute (processMail), for each new message to one of the aliases:
 *   1. A new thread: if its sender may start one on that alias (a member
 *      of one of its starters' groups), it gets a code, a row in the
 *      threads sheet, and is sent from the alias to the alias's audience
 *      (in Bcc), with Reply-To the alias's "+code" address, so replies come
 *      back here and not to the list. The others in its To and Cc, other
 *      than lists, are in the thread from the start. Otherwise it's sent on
 *      to admin-forwarding@, with the reason.
 *   2. A reply (found by the code in its address, or else by its
 *      In-Reply-To or References): sent on to everyone else in
 *      the thread who it wasn't already addressed to; someone replying for
 *      the first time joins the thread and is sent one email of the
 *      messages so far. A reply of just "stop" leaves the thread. A reply
 *      to a thread quiet for 90 days gets a note that it's closed.
 * Automatic replies and bounces, the script's own messages coming back
 * from a list, and posts to a list an alias is a member of, are left
 * alone. Each message handled is labelled "Threads" and taken out of the
 * inbox; other mail to admin@ isn't touched.
 *
 * A message to an alias that Gmail put in Spam is handled like any other if
 * it's from someone who may start a thread there and it passed DMARC, so its
 * From isn't forged. Otherwise it isn't passed on, but if it's a reply to a
 * thread (see reportSpam), admin-forwarding@ is told, once. When someone
 * marks one "Not spam", it's handled as if it had just arrived.
 *
 * The messages passed on keep their text, formatting, and attachments. A
 * thread's first message also gets a note saying where replies go, at its
 * top (see FIRST_NOTE_AT_TOP, and firstNote and rebuildEntity in
 * thread_rules.gs). The note goes inside the message's own text.
 *
 * Setup: see README.md in this folder.
 */

const DOMAIN = 'berkeleymoshav.org';
const URBAN_MOSHAV_DOMAIN = 'urbanmoshav.org';
// Messages that aren't passed on, and problems, go here.
const ADMIN_FORWARDING = `admin-forwarding@${DOMAIN}`;
// The aliases, each with its audience (who a new thread's first message
// goes to) and starters (groups in the Workspace whose members may start
// a thread on it; any one will do). A list outside the Workspace can be an
// audience, but not a starter: its members can't be read.
// A name without "@" is at DOMAIN. Replaced by the ALIASES Script Property,
// if set: the same list as JSON. An alias with "repliesOnly": true takes
// replies to its threads, but no new ones (for an alias being retired).
const DEFAULT_ALIASES = [
  { alias: 'thread', audience: 'all.members', starters: ['all.members'] },
  {
    alias: 'thread-everyone',
    audience: `berkeley.moshav@${URBAN_MOSHAV_DOMAIN}`,
    starters: ['all.members'],
  },
  { alias: 'thread-testing', audience: 'testing', starters: ['testing'] },
  { alias: 'thread-tech', audience: 'technology-circle', starters: ['technology-circle'] },
];
// Where a thread's first message has its note (see firstNote): at the top,
// while threads are new to people, or (false) at the very end.
const FIRST_NOTE_AT_TOP = true;
// The Gmail label put on each message handled.
const LABEL_NAME = 'Threads';
// The Gmail label put on each message in Spam the admins have been told of.
const SPAM_LABEL_NAME = 'Spam-notice-sent';
// The sheet's tabs.
const THREADS_TAB = 'Threads';
const MESSAGES_TAB = 'Messages';
const MESSAGE_COLUMNS = ['Code', 'Time', 'From', 'Text'];
// Script Properties.
const PROP_ALIASES = 'ALIASES';
const PROP_HISTORY_ID = 'historyId';
const PROP_SHEET_ID = 'sheetId';
// Stop taking new messages after this long in one run (Apps Script stops a
// run at 6 minutes).
const RUN_BUDGET_MS = 4 * 60 * 1000;
// A message's text in the sheet is cut to this many characters (a cell
// holds 50,000).
const MAX_TEXT = 45000;

/**
 * Adds a message's own text (without the quoted part) to the Messages tab,
 * for the summary sent to someone joining its thread.
 */
function addMessageText(ctx, code, from, text) {
  const own = stripQuoted(text).slice(0, MAX_TEXT);
  Sheets.Spreadsheets.Values.append(
    { values: [[code, ctx.now.toISOString(), formatPerson(from), own]] }, ctx.sheetId,
    `${MESSAGES_TAB}!A1`, { valueInputOption: 'RAW', insertDataOption: 'INSERT_ROWS' });
}

/**
 * The aliases, from the ALIASES Script Property or DEFAULT_ALIASES, with
 * each address put together: { address, local, audience, starters,
 * repliesOnly }.
 */
function aliasList() {
  const json = PropertiesService.getScriptProperties().getProperty(PROP_ALIASES);
  const list = json ? JSON.parse(json) : DEFAULT_ALIASES;
  const full = name => (String(name).includes('@') ? name : `${name}@${DOMAIN}`).toLowerCase();
  return list.map(a => ({
    address: full(a.alias),
    local: full(a.alias).split('@')[0],
    audience: full(a.audience),
    starters: (a.starters || [a.audience]).map(full),
    repliesOnly: !!a.repliesOnly,
  }));
}

/**
 * The IDs of messages that arrived, or were taken out of Spam, since the
 * last run, from Gmail's history ({ ids, latest }, latest the history ID to
 * start from next time). On the first run, or if the history has expired,
 * the last 7 days' messages not yet labelled, those in Spam included.
 */
function candidateMessageIds() {
  const start = PropertiesService.getScriptProperties().getProperty(PROP_HISTORY_ID);
  const ids = new Set();
  if (start) {
    try {
      let latest = start;
      let token;
      do {
        const page = Gmail.Users.History.list('me', {
          startHistoryId: start, historyTypes: ['messageAdded', 'labelRemoved'],
          pageToken: token, maxResults: 500,
        });
        for (const record of page.history || []) {
          for (const added of record.messagesAdded || []) ids.add(added.message.id);
          for (const removed of record.labelsRemoved || []) {
            if ((removed.labelIds || []).includes('SPAM')) ids.add(removed.message.id);
          }
        }
        latest = page.historyId || latest;
        token = page.nextPageToken;
      } while (token);
      return { ids: oldestFirst([...ids]), latest };
    } catch (e) {
      console.warn(`Gmail history unavailable (${e.message}); looking at the last 7 days.`);
    }
  }
  const latest = Gmail.Users.getProfile('me').historyId;
  let token;
  do {
    const page = Gmail.Users.Messages.list('me', {
      q: `newer_than:7d -label:${LABEL_NAME} -in:sent -in:drafts -in:trash`,
      includeSpamTrash: true, pageToken: token, maxResults: 500,
    });
    for (const m of page.messages || []) ids.add(m.id);
    token = page.nextPageToken;
  } while (token);
  return { ids: oldestFirst([...ids]), latest };
}

/**
 * Whether email may start a thread on alias: a member of one of its
 * starters, read with the Admin SDK, nested groups included. A starter
 * outside the Workspace is passed over.
 */
function canStart(email, alias, ctx) {
  for (const group of alias.starters) {
    if (!group.endsWith(`@${DOMAIN}`)) {
      console.warn(`${group} is outside the Workspace, so can't be a starter; passed over.`);
      continue;
    }
    if (groupMembers(group, ctx).has(email)) return true;
  }
  return false;
}

/**
 * Logs each alias's setup, to check it before use: whether admin@ can send
 * as it, and how many members each of its starters has.
 */
function checkSetup() {
  const sendAs = new Set((Gmail.Users.Settings.SendAs.list('me').sendAs || [])
    .map(s => s.sendAsEmail.toLowerCase()));
  const ctx = { members: new Map() };
  for (const alias of aliasList()) {
    console.log(`${alias.address}${alias.repliesOnly ? ' (replies only)' : ''}: ` +
      `${sendAs.has(alias.address) ? 'can' : 'CAN\'T'} be sent from (Gmail's "Send mail as")`);
    console.log(`  audience: ${alias.audience}`);
    for (const group of alias.starters) {
      let note;
      try {
        note = group.endsWith(`@${DOMAIN}`) ? `${groupMembers(group, ctx).size} members`
          : 'outside the Workspace, so CAN\'T be a starter; passed over';
      } catch (e) {
        note = `members CAN'T be read (${e.message}); passed over`;
      }
      console.log(`  may start a thread: members of ${group}: ${note}`);
    }
  }
  const sheetId = PropertiesService.getScriptProperties().getProperty(PROP_SHEET_ID);
  console.log(sheetId ? `Threads sheet: ${sheetUrl(sheetId)}`
    : 'No threads sheet yet: run installTriggers.');
}

/**
 * Every member of a group in the Workspace (a Set of lower-case
 * addresses), with its nested groups' members, kept for the run.
 */
function groupMembers(address, ctx) {
  if (ctx.members.has(address)) return ctx.members.get(address);
  const found = new Set();
  const seen = new Set();
  const walk = group => {
    if (seen.has(group)) return;
    seen.add(group);
    let token;
    do {
      const page = AdminDirectory.Members.list(group, { maxResults: 200, pageToken: token });
      for (const member of page.members || []) {
        if (!member.email) continue;
        const email = member.email.toLowerCase();
        if (member.type === 'GROUP') walk(email);
        else found.add(email);
      }
      token = page.nextPageToken;
    } while (token);
  };
  walk(address);
  ctx.members.set(address, found);
  return found;
}

/**
 * Handles one message: leaves it alone if it isn't to an alias; otherwise
 * starts a thread or passes on a reply (or sends it to the admins), and
 * labels it. One in Spam that isn't from a verified member is at most
 * reported (see reportSpam).
 */
function handleMessage(id, ctx) {
  const meta = Gmail.Users.Messages.get('me', id, {
    format: 'metadata', metadataHeaders: [...DELIVERY_HEADERS, 'To', 'Cc'],
  });
  const labels = meta.labelIds || [];
  if (labels.includes(ctx.labelId) ||
      ['SENT', 'DRAFT', 'TRASH', 'CHAT'].some(l => labels.includes(l))) {
    return;
  }
  const metaHeaders = ((meta.payload || {}).headers || []).map(h => [h.name, h.value]);
  if (!aliasRecipient(metaHeaders, ctx.aliases)) return;

  const msg = readMessage(id);
  if (labels.includes('SPAM') && !isVerifiedMember(msg, ctx)) {
    reportSpam(msg, labels, ctx);
    return;
  }
  try {
    const read = senderAndThread(msg, ctx);
    if (!read) return;
    const { match, from, thread } = read;
    if (thread) {
      handleReply(msg, match.alias, thread, from, ctx);
    } else if (match.code) {
      sendToAdmins(msg, match.alias, `it was sent to ${match.alias.local}+${match.code}@, ` +
        'but no thread has that code.', ctx);
    } else {
      handleNewThread(msg, match.alias, from, ctx);
    }
  } catch (e) {
    console.error(`Message ${id}: ${e.stack || e}`);
    sendText({
      to: ADMIN_FORWARDING, from: { name: 'Email threads', email: ctx.me },
      subject: `Email threads couldn't handle a message: ${msg.subject}`,
      text: `A message to an email-thread alias couldn't be handled, and wasn't passed on.\n\n` +
        `From: ${msg.from}\nSubject: ${msg.subject}\nError: ${e.message}\n\n` +
        `It's in ${ctx.me}'s mail, labelled "${LABEL_NAME}".\n`,
    });
  } finally {
    markHandled(id, ctx);
  }
}

/**
 * Starts a thread: checks the sender may, records it, and sends its first
 * message to the alias's audience.
 */
function handleNewThread(msg, alias, from, ctx) {
  if (alias.repliesOnly) {
    sendToAdmins(msg, alias, `${alias.address} now takes only replies to its earlier threads, ` +
      'not new ones.', ctx);
    return;
  }
  if (!canStart(from.email, alias, ctx)) {
    sendToAdmins(msg, alias, `${formatPerson(from)} wrote to ${alias.address} to start a ` +
      `thread, but isn't a member of ${alias.starters.join(' or ')}, so may not.`, ctx);
    return;
  }
  const code = newCode(new Set(ctx.threads.map(t => t.code)), Math.random);
  const threadAddress = `${alias.local}+${code}@${DOMAIN}`;
  const addressed = addressList(msg.headers, ['To', 'Cc']);
  const people = startingPeople(from, addressed, email => isExcludedAddress(email, ctx));
  const subject = taggedSubject(msg.subject);
  const original = headerValue(msg.headers, 'Message-ID');
  const sentId = passOnMessage(msg, {
    from, alias, to: threadAddress, bcc: [alias.audience], replyTo: threadAddress, subject,
    references: messageIdList(original), note: firstNote(),
    atTop: FIRST_NOTE_AT_TOP,
  }, ctx);
  const thread = {
    code, alias: alias.address, subject, started: ctx.now, initiator: from.email, people,
    messageIds: [...messageIdList(original), sentId], lastMessage: ctx.now, status: 'open',
  };
  ctx.threads.push(thread);
  saveThread(thread, ctx);
  addMessageText(ctx, code, from, msg.text);
  console.log(`Started ${code} on ${alias.address} for ${from.email}: ${subject}`);
}

/**
 * Passes on a reply to the rest of its thread; a newcomer joins it and is
 * sent the messages so far. Handles "stop" and "follow", and replies to
 * closed threads.
 */
function handleReply(msg, alias, thread, from, ctx) {
  const threadAddress = `${alias.local}+${thread.code}@${DOMAIN}`;
  const ownIds = thread.messageIds.filter(id => isOwnMessageId(id, DOMAIN));
  const inReplyTo = ownIds.length ? ownIds[ownIds.length - 1]
    : thread.messageIds[thread.messageIds.length - 1];
  const note = text => sendText({
    to: from.email, from: { name: alias.local, email: alias.address }, replyTo: threadAddress,
    subject: `Re: ${thread.subject}`, inReplyTo: headerValue(msg.headers, 'Message-ID'),
    text,
  });

  if (isClosed(thread, ctx.now)) {
    if (thread.status !== 'closed') {
      thread.status = 'closed';
      saveThread(thread, ctx);
    }
    note(closedNote(alias.address));
    return;
  }
  if (isStopReply(msg.text)) {
    thread.people = thread.people.filter(p => p.email !== from.email);
    saveThread(thread, ctx);
    note(stopNote());
    console.log(`${from.email} left ${thread.code}`);
    return;
  }
  if (isFollowReply(msg.text)) {
    // Not passed on; a newcomer joins and gets the summary, as with a reply.
    if (!hasPerson(thread.people, from.email)) {
      const summary = summaryFor(thread.code, ctx, true);
      thread.people.push(from);
      saveThread(thread, ctx);
      note(summary);
      console.log(`${from.email} is following ${thread.code}`);
    }
    return;
  }

  const joining = !hasPerson(thread.people, from.email);
  const summary = joining ? summaryFor(thread.code, ctx) : null;
  if (joining) thread.people.push(from);
  const addressed = new Set(addressList(msg.headers, ['To', 'Cc']).map(p => p.email));
  const recipients = thread.people.filter(p => p.email !== from.email && !addressed.has(p.email));
  const incomingId = headerValue(msg.headers, 'Message-ID');
  if (incomingId) thread.messageIds.push(...messageIdList(incomingId));
  if (recipients.length) {
    thread.messageIds.push(passOnMessage(msg, {
      from, alias, to: threadAddress, bcc: recipients.map(p => p.email), replyTo: threadAddress,
      subject: `Re: ${thread.subject}`, inReplyTo,
      references: referencesFor(thread.messageIds.filter(id => isOwnMessageId(id, DOMAIN) ||
        id === thread.messageIds[0])),
      note: '',
    }, ctx));
  }
  if (summary) note(summary);
  thread.lastMessage = ctx.now;
  saveThread(thread, ctx);
  addMessageText(ctx, thread.code, from, msg.text);
  console.log(`Reply in ${thread.code} from ${from.email}` +
    `${joining ? ' (joined)' : ''}, to ${recipients.length}`);
}

/**
 * Run once, by hand, as admin@: makes the threads sheet and the label if
 * they're missing, starts reading mail from now, and installs the
 * every-minute trigger for processMail.
 */
function installTriggers() {
  const props = PropertiesService.getScriptProperties();
  if (!props.getProperty(PROP_SHEET_ID)) {
    // Made through the Sheets API, so the script can open it with access
    // only to files it made itself (drive.file).
    const tab = (title, columns) => ({
      properties: { title, gridProperties: { frozenRowCount: 1 } },
      data: [{ rowData: [{ values: columns.map(c => ({
        userEnteredValue: { stringValue: c }, userEnteredFormat: { textFormat: { bold: true } },
      })) }] }],
    });
    const book = Sheets.Spreadsheets.create({
      properties: { title: 'Email threads' },
      sheets: [tab(THREADS_TAB, THREAD_COLUMNS), tab(MESSAGES_TAB, MESSAGE_COLUMNS)],
    });
    props.setProperty(PROP_SHEET_ID, book.spreadsheetId);
    console.log(`Made the threads sheet: ${sheetUrl(book.spreadsheetId)}`);
  }
  if (!props.getProperty(PROP_HISTORY_ID)) {
    props.setProperty(PROP_HISTORY_ID, String(Gmail.Users.getProfile('me').historyId));
  }
  labelId(LABEL_NAME);
  for (const trigger of ScriptApp.getProjectTriggers()) {
    if (trigger.getHandlerFunction() === 'processMail') ScriptApp.deleteTrigger(trigger);
  }
  ScriptApp.newTrigger('processMail').timeBased().everyMinutes(1).create();
  console.log('Installed processMail, every minute.');
}

/**
 * Whether an address is one to leave out of a thread's people: an alias,
 * an audience or starters' group, admin@ itself, admin-forwarding@, or any
 * group in the Workspace.
 */
function isExcludedAddress(email, ctx) {
  if (ctx.excluded.has(email)) return ctx.excluded.get(email);
  let excluded = !!aliasMatch(email, ctx.aliases) || email === ctx.me ||
    email === ADMIN_FORWARDING ||
    ctx.aliases.some(a => a.audience === email || a.starters.includes(email));
  if (!excluded && email.endsWith(`@${DOMAIN}`)) {
    try {
      // Listing members works only for a group (and needs only the
      // membership scope).
      AdminDirectory.Members.list(email, { maxResults: 1 });
      excluded = true;
    } catch (e) {
      excluded = false;  // Not a group: a person.
    }
  }
  ctx.excluded.set(email, excluded);
  return excluded;
}

/**
 * Whether a message to an alias is surely from someone who may start a
 * thread on it: it passed DMARC, so its From isn't forged. Gmail putting it
 * in Spam then doesn't matter.
 */
function isVerifiedMember(msg, ctx) {
  const read = senderAndThread(msg, ctx);
  return !!read && passesDmarc(msg.headers) && canStart(read.from.email, read.match.alias, ctx);
}

/**
 * The ID of the label with this name, made if it's missing.
 */
function labelId(name) {
  const labels = Gmail.Users.Labels.list('me').labels || [];
  const found = labels.find(l => l.name === name);
  if (found) return found.id;
  return Gmail.Users.Labels.create({
    name, labelListVisibility: 'labelShow', messageListVisibility: 'show',
  }, 'me').id;
}

/**
 * Labels a message "Threads" and takes it out of the inbox, and of Spam.
 */
function markHandled(id, ctx) {
  Gmail.Users.Messages.modify({ addLabelIds: [ctx.labelId], removeLabelIds: ['INBOX', 'SPAM'] },
    'me', id);
}

/**
 * Message IDs, oldest first: Gmail's IDs are hexadecimal numbers that grow
 * with time.
 */
function oldestFirst(ids) {
  return ids.sort((a, b) => a.length - b.length || (a < b ? -1 : a > b ? 1 : 0));
}

/**
 * A part's bytes (Gmail's "full" format): its data, or its attachment,
 * fetched.
 */
function partData(messageId, part) {
  const body = part.body || {};
  let data = body.data;
  if (!data && body.attachmentId) {
    data = Gmail.Users.Messages.Attachments.get('me', messageId, body.attachmentId).data;
  }
  if (!data) return [];
  return typeof data === 'string' ? base64Decode(data) : Array.from(data);
}

/**
 * Sends a message on, with a note at the end of its text (at the top if
 * opts.atTop), from the alias with the sender's name; returns the
 * Message-ID it went with.
 * opts: { from, alias, to, bcc, replyTo, subject, inReplyTo, references,
 * note, atTop }.
 */
function passOnMessage(msg, opts, ctx) {
  const messageId = newMessageId(DOMAIN, Math.random, ctx.now);
  const headers = [
    ['From', formatAddress({ name: `${opts.from.name || opts.from.email} via ${opts.alias.local}`,
      email: opts.alias.address })],
    ['To', opts.to],
  ];
  if (opts.bcc && opts.bcc.length) headers.push(['Bcc', opts.bcc.join(',\r\n ')]);
  headers.push(['Reply-To', opts.replyTo], ['Subject', encodeSubject(opts.subject)],
    ['Message-ID', messageId]);
  if (opts.inReplyTo) headers.push(['In-Reply-To', opts.inReplyTo]);
  if (opts.references && opts.references.length) {
    headers.push(['References', opts.references.join('\r\n ')]);
  }
  const tag = Utilities.getUuid().replace(/-/g, '');
  let parts = 0;
  const boundary = () => `=_thread_${tag}_${parts++}`;
  const bytes = buildMessage({
    headers, note: opts.note, atTop: opts.atTop,
    entity: rebuildEntity(msg.payload, part => partData(msg.id, part), opts.note, boundary,
      opts.atTop),
    boundary: boundary(),
  });
  return sendBytes(bytes, messageId);
}

/**
 * Run every minute by a trigger (see installTriggers): handles the new
 * messages to the aliases, and closes threads that have gone quiet.
 */
function processMail() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return;
  try {
    const started = Date.now();
    const sheetId = PropertiesService.getScriptProperties().getProperty(PROP_SHEET_ID);
    const rows = sheetRows(sheetId, THREADS_TAB);
    const ctx = {
      now: new Date(),
      me: Session.getEffectiveUser().getEmail().toLowerCase(),
      aliases: aliasList(),
      labelId: labelId(LABEL_NAME),
      sheetId,
      threads: rows.map(threadFromRow),
      rowOf: new Map(rows.map((row, i) => [String(row[0]), i + 2])),
      nextRow: rows.length + 2,
      members: new Map(),
      excluded: new Map(),
    };
    for (const thread of ctx.threads) {
      if (thread.status === 'open' && isClosed(thread, ctx.now)) {
        thread.status = 'closed';
        saveThread(thread, ctx);
      }
    }
    const { ids, latest } = candidateMessageIds();
    let finished = true;
    for (const id of ids) {
      if (Date.now() - started > RUN_BUDGET_MS) {
        finished = false;
        break;
      }
      try {
        handleMessage(id, ctx);
      } catch (e) {
        console.error(`Message ${id}: ${e.stack || e}`);
      }
    }
    // Only move on once every message has been looked at; the next run
    // looks again, and passes over those already labelled.
    if (finished) PropertiesService.getScriptProperties().setProperty(PROP_HISTORY_ID, String(latest));
  } finally {
    lock.releaseLock();
  }
}

/**
 * A message's bytes, headers, subject, sender, and plain text.
 */
function readMessage(id) {
  const raw = Gmail.Users.Messages.get('me', id, { format: 'raw' }).raw;
  const bytes = typeof raw === 'string' ? base64Decode(raw) : Array.from(raw);
  const { headerEnd } = findHeaderEnd(bytes);
  const headers = parseHeaders(utf8Decode(bytes.slice(0, headerEnd)));
  const payload = Gmail.Users.Messages.get('me', id, { format: 'full' }).payload;
  return {
    id, headers, payload,
    subject: decodeWords(headerValue(headers, 'Subject') || ''),
    from: decodeWords(headerValue(headers, 'From') || ''),
    text: plainTextOf(payload),
  };
}

/**
 * Tells the admins, once, about a message in Spam that isn't from a
 * verified member (see isVerifiedMember) but may be genuine: a reply to a
 * thread that passed DMARC. Any other is left in Spam, with a line in the
 * log. The message itself isn't passed on; taking it out of Spam brings it
 * back to handleMessage (see candidateMessageIds).
 */
function reportSpam(msg, labels, ctx) {
  const spamLabelId = labelId(SPAM_LABEL_NAME);
  if (labels.includes(spamLabelId)) return;
  const read = senderAndThread(msg, ctx);
  if (!read) return;
  const { match, from, thread } = read;
  if (!passesDmarc(msg.headers)) {
    console.log(`Message ${msg.id}, in Spam: didn't pass DMARC, so not reported`);
    return;
  }
  if (!thread) {
    console.log(`Message ${msg.id}, in Spam: not from a member or in a thread, so not reported`);
    return;
  }
  sendText({
    to: ADMIN_FORWARDING, from: { name: 'Email threads', email: ctx.me },
    subject: `A reply to ${match.alias.local}@ was marked as spam`,
    text: spamNotice({
      from: formatPerson(from), email: from.email, subject: msg.subject,
      alias: match.alias.address, mailbox: ctx.me,
    }),
  });
  Gmail.Users.Messages.modify({ addLabelIds: [spamLabelId] }, 'me', msg.id);
  console.log(`Message ${msg.id}, in Spam: told the admins`);
}

/**
 * Writes a thread's row in the sheet, adding it if it's new.
 */
function saveThread(thread, ctx) {
  let row = ctx.rowOf.get(thread.code);
  if (!row) {
    row = ctx.nextRow++;
    ctx.rowOf.set(thread.code, row);
  }
  // RAW: kept as text, so nothing in it is read as a formula.
  Sheets.Spreadsheets.Values.update({ values: [threadToRow(thread)] }, ctx.sheetId,
    `${THREADS_TAB}!A${row}`, { valueInputOption: 'RAW' });
}

/**
 * Sends a message built as bytes; returns its Message-ID as Gmail kept it
 * (messageId, which it was given, unless Gmail replaced it).
 */
function sendBytes(bytes, messageId) {
  const sent = Gmail.Users.Messages.send({ raw: base64Encode(bytes, 0, true) }, 'me');
  try {
    const meta = Gmail.Users.Messages.get('me', sent.id,
      { format: 'metadata', metadataHeaders: ['Message-ID'] });
    const header = ((meta.payload || {}).headers || []).find(h => /^message-id$/i.test(h.name));
    return header ? header.value : messageId;
  } catch (e) {
    return messageId;
  }
}

/**
 * Who a message to an alias is from and the thread it belongs to:
 * { match: { alias, code }, from, thread }, thread null if none is found;
 * or null for a message to leave alone (automatic, one of the script's own,
 * or a post to a list).
 */
function senderAndThread(msg, ctx) {
  const match = aliasRecipient(msg.headers, ctx.aliases);
  const from = addressList(msg.headers, ['From'])[0];
  if (!match || !from || isAutomatic(msg.headers)) return null;
  if (isOwnMessageId(headerValue(msg.headers, 'Message-ID'), DOMAIN) ||
      aliasMatch(from.email, ctx.aliases) || from.email === ctx.me ||
      isExcludedAddress(from.email, ctx)) {
    return null;  // One of its own messages, back from a list.
  }
  // Delivered by a mailing list, to an alias that's a member of it: a
  // post to the list, not a message to the alias. Threads are started
  // and replied to by writing to an alias directly.
  if (headerValue(msg.headers, 'List-Id')) return null;
  const found = {
    code: match.code,
    references: [...messageIdList(headerValue(msg.headers, 'In-Reply-To')),
      ...messageIdList(headerValue(msg.headers, 'References'))],
  };
  return { match, from, thread: threadForMessage(ctx.threads, found, match.alias.address) };
}

/**
 * Sends a short plain-text email. opts: { to, from: { name, email },
 * replyTo, subject, inReplyTo, text }.
 */
function sendText(opts) {
  const messageId = newMessageId(DOMAIN, Math.random, new Date());
  const headers = [['From', formatAddress(opts.from)], ['To', opts.to]];
  if (opts.replyTo) headers.push(['Reply-To', opts.replyTo]);
  headers.push(['Subject', encodeSubject(opts.subject)], ['Message-ID', messageId],
    ['Auto-Submitted', 'auto-generated']);
  if (opts.inReplyTo) headers.push(['In-Reply-To', opts.inReplyTo], ['References', opts.inReplyTo]);
  return sendBytes(buildMessage({
    headers, note: opts.text,
    boundary: `=_thread_${Utilities.getUuid().replace(/-/g, '')}`,
  }), messageId);
}

/**
 * Sends a message on to admin-forwarding@ instead of passing it on, with
 * the reason above it; replies go to its sender.
 */
function sendToAdmins(msg, alias, reason, ctx) {
  const from = addressList(msg.headers, ['From'])[0] || { name: '', email: ctx.me };
  passOnMessage(msg, {
    from, alias, to: ADMIN_FORWARDING, replyTo: from.email,
    subject: msg.subject, note: notPassedOnNote(reason), atTop: true,
  }, ctx);
  console.log(`Sent to the admins: ${reason}`);
}

/**
 * A tab's rows, without its header row (each as the Sheets API gives it,
 * without the empty cells at its end).
 */
function sheetRows(sheetId, tab) {
  const values = Sheets.Spreadsheets.Values.get(sheetId, `${tab}!A:Z`).values || [];
  return values.slice(1);
}

/**
 * The threads sheet's link.
 */
function sheetUrl(sheetId) {
  return `https://docs.google.com/spreadsheets/d/${sheetId}`;
}

/**
 * The summary for someone joining a thread: its messages so far, from the
 * Messages tab. following: whether they joined by replying "follow".
 */
function summaryFor(code, ctx, following) {
  const zone = Session.getScriptTimeZone();
  const entries = sheetRows(ctx.sheetId, MESSAGES_TAB)
    .filter(row => String(row[0]) === code)
    .map(row => ({
      from: String(row[2] || ''),
      date: Utilities.formatDate(new Date(row[1]), zone, 'EEE d MMM yyyy, h:mm a'),
      text: String(row[3] || ''),
    }));
  return summaryText(entries, following);
}
