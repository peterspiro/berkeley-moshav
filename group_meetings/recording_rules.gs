/**
 * Group Meetings — the recording links' rules (no Apps Script services), so
 * they can be tested under Node (tests/test_recording_rules.py), with
 * event_rules.gs, whose helpers they use.
 *
 *   - reading a recording from Zoom's API, and whether it's finished;
 *   - deciding which sheet lists it: a group's, or the community one
 *     (categorizeRecording);
 *   - finding the calendar event it came from;
 *   - the "Recording:" line for an event's description, and a sheet's rows;
 *   - the email reporting what a run did with each recording;
 *   - the months a backfill steps through.
 */

// The destination of a community-wide meeting's recording.
const COMMUNITY = 'community';
// Titles holding one of these (in any case) are community-wide meetings.
const COMMUNITY_KEYWORDS = ['listening session', 'ask me anything', 'ask anything',
                            'member + explorer meeting', 'member meetings, with explorers'];
// Recordings whose title (the Zoom topic or its event's) holds one of these,
// in any case, are left out altogether.
const OMITTED_KEYWORDS = ['information session'];
// Recordings shorter than this (in minutes) are skipped: recording started
// and stopped by accident.
const MIN_RECORDING_MINUTES = 5;
const RECORDING_TEXT = 'Recording:';
// The "Recording:" lines at the top of an event's description (plain text
// or HTML, as Calendar's editor leaves them, with their line breaks).
const RECORDING_LINES_RE = new RegExp(
  String.raw`^(?:(?:\s|&nbsp;|<br\s*\/?>|<\/?(?:p|div|span|b|i|u)\b[^>]*>)*` +
  String.raw`Recording:(?:(?!\n|<br\s*\/?>|<\/(?:p|div)>).)*(?:<\/(?:p|div)>)?)+`, 'i');
// The private extended property holding, as JSON { recording ID: link },
// the recordings an event's lines are for (Zoom's share link for one
// recording isn't the same each time it's read, so it can't tell them).
const RECORDINGS_PROPERTY = 'zoomRecordings';
// A recording belongs to an event that starts at most this long after the
// recording does (people join early), and hasn't ended when it starts.
const EARLY_START_MS = 45 * 60 * 1000;
const COMMUNITY_SHEET_NAME = 'Community Meeting Recordings';
const RECORDINGS_TAB = 'Recordings';
const UNASSIGNED_TAB = 'Unassigned';
// Each tab's columns; the last, Zoom's ID for the recording, is hidden.
// Title is the calendar event's, if one was found, else the Zoom topic.
// The link plays without a passcode, so there's no Passcode column.
// When and Day hold the same date and time, shown as the date and time
// and as the day of the week, so the dates line up.
// The last three, hidden, say which calendar event (its organizer's
// calendar and its ID) has the recording's line, so it can be taken off
// or put back, and which recording the row is (Zoom's ID), so none is
// listed twice; the ID is always last.
const RECORDINGS_HEADINGS = ['When', 'Day', 'Title', 'Recording', 'Length', 'Event calendar',
                             'Event ID', 'Recording ID'];
const UNASSIGNED_HEADINGS = ['Group', 'When', 'Day', 'Title', 'Recording', 'Length', 'Zoom user',
                             'Why', 'Event calendar', 'Event ID', 'Recording ID'];
// The admin account's own sheet of the recordings of groups that haven't
// chosen to publish them (see publishedAddresses): Group is the group's
// address.
const HELD_SHEET_NAME = 'Held Meeting Recordings';
const HELD_TAB = 'Held';
const HELD_HEADINGS = ['Group', 'When', 'Day', 'Title', 'Recording', 'Length', 'Zoom user', 'Why',
                       'Event calendar', 'Event ID', 'Recording ID'];
const HIDDEN_HEADINGS = ['Event calendar', 'Event ID', 'Recording ID'];
// In the Circle Structure sheet (circle_agendas/structure.gs): the column
// saying whether a group's recordings are published, and the one with the
// group's address, and the sheet's name.
const PUBLISH_HEADING = 'Publish recordings';
const STRUCTURE_ADDRESS_HEADING = 'Address';
const STRUCTURE_SHEET_NAME = 'Circle Structure (editing)';
// The Drive property circle_agendas labels the sheet with (value 'sheet').
const STRUCTURE_SHEET_PROPERTY = 'circleStructure';
const STRUCTURE_TAB_NAME = 'Groups';
const UNASSIGNED_WHY_COLUMN = UNASSIGNED_HEADINGS.indexOf('Why');
// How to use the Unassigned tab: shown when a Group cell is selected, and
// as the Group heading's note.
const UNASSIGNED_HELP =
  'To list this recording in a group\'s sheet, type the group\'s name or email address ' +
  'here, or "community" for the community sheet; it\'s moved there within the hour. ' +
  '(A group that doesn\'t publish its recordings has them held instead, out of sight.) ' +
  'To keep a recording that shouldn\'t be shared out of every sheet, delete its row.';

/**
 * Which sheet lists a recording: { dest, rule }, dest being a group's
 * address, COMMUNITY, or null (uncategorized, with rule saying why). The
 * first rule that decides:
 *   0. a choice made on the Unassigned tab (ctx.choices, by recording ID);
 *   1. 'room': held in a group's room (a community calendar's: COMMUNITY);
 *   2. 'guests': its event invites an audience (COMMUNITY), or else
 *      exactly one group (its address, an alias, or its calendar);
 *   3. 'recurring title': a title (the event's, then the Zoom topic) is
 *      the title of a recurring meeting on group or community calendars
 *      (ctx.recurringTitles, from recurringTitleIndex, or a function
 *      returning it, called only if needed); one on calendars leading to
 *      different sheets leaves it uncategorized;
 *   4. 'group name': a title holds a group's name (a community calendar's
 *      admin group's: its calendar's name) as whole words, a word's plural
 *      "s" not counting (see nameWords); the longest wins, and a tie
 *      between groups decides nothing;
 *   5. 'admin title': a title is the title of a recurring meeting on one
 *      of the admin account's own calendars, such as the shared community
 *      calendar (ctx.adminTitles, an index or a function returning one, as
 *      for ctx.recurringTitles): COMMUNITY. After the group-name rule, so
 *      a circle's old series kept there still goes to the circle;
 *   6. 'keyword': a title holds a COMMUNITY_KEYWORDS phrase.
 * ctx: { groups (as group_meetings.gs stores them), event (the recording's
 * calendar event, or null), recurringTitles, adminTitles, choices }.
 */
function categorizeRecording(rec, ctx) {
  const groups = ctx.groups || [];
  const destOf = g => (g.audience ? COMMUNITY : g.email);
  const chosen = (ctx.choices || {})[rec.id];
  if (chosen) return { dest: chosen, rule: 'chosen on the Unassigned tab' };

  const room = groups.find(g => g.zoomUrl && meetingIdFromUrl(g.zoomUrl) === rec.meetingId);
  if (room) return { dest: destOf(room), rule: 'room' };

  const event = ctx.event || null;
  if (event) {
    const guests = new Set((event.attendees || []).map(a => lower(a.email)));
    if (groups.some(g => g.audience && guests.has(lower(g.audience)))) {
      return { dest: COMMUNITY, rule: 'guests' };
    }
    const invited = new Set(groups
      .filter(g => [g.email, g.calendarId, ...(g.aliases || [])].some(a => a && guests.has(lower(a))))
      .map(destOf));
    if (invited.size === 1) return { dest: [...invited][0], rule: 'guests' };
  }

  const titles = [...new Set([event && event.summary, rec.topic].filter(Boolean))];
  const read = given => (typeof given === 'function' ? given() : given) || {};
  let index = null;
  for (const title of titles) {
    if (index === null) index = read(ctx.recurringTitles);
    const dests = index[normalizeTitle(title)];
    if (!dests) continue;
    if (dests.length === 1) return { dest: dests[0], rule: 'recurring title' };
    return { dest: null, rule: `"${title}" is the title of recurring meetings that go to ` +
                               'different sheets' };
  }

  for (const title of titles) {
    const words = ` ${nameWords(title)} `;
    let best = null, bestLength = 0, tie = false;
    for (const g of groups) {
      const name = nameWords(g.audience ? g.calendarName : g.name);
      if (!name || !words.includes(` ${name} `)) continue;
      if (name.length > bestLength) {
        best = destOf(g); bestLength = name.length; tie = false;
      } else if (name.length === bestLength && destOf(g) !== best) {
        tie = true;
      }
    }
    if (best && !tie) return { dest: best, rule: 'group name' };
  }

  let admin = null;
  for (const title of titles) {
    if (admin === null) admin = read(ctx.adminTitles);
    if (admin[normalizeTitle(title)]) return { dest: COMMUNITY, rule: 'admin title' };
  }

  for (const title of titles) {
    const text = normalizeTitle(title);
    if (COMMUNITY_KEYWORDS.some(k => text.includes(k))) return { dest: COMMUNITY, rule: 'keyword' };
  }
  return { dest: null, rule: 'no rule matched its title' };
}

/** How a recording was assigned, from categorizeRecording's rule, as the
 * report says it; a reason it couldn't be is given as it is. */
function describeRule(rule) {
  return {
    room: 'held in its Zoom room',
    guests: 'its calendar event invites it',
    'recurring title': "its title is a recurring meeting's",
    'group name': "its title holds the group's name",
    'admin title': "its title is a recurring meeting's on the admin account's calendar",
    keyword: `its title says ${COMMUNITY_KEYWORDS.map(k => `"${k}"`).join(' or ')}`,
  }[rule] || rule;
}

/** "1:05", the length of a meeting of this many minutes. */
function formatLength(minutes) {
  const m = Math.max(0, Math.round(minutes || 0));
  return `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`;
}

/** A Held tab's row (HELD_HEADINGS; see rowValues): the group's address,
 * and why it's held. */
function heldRow(rec, title, when, groupEmail, why, ref) {
  return rowFor(HELD_HEADINGS, Object.assign(rowValues(rec, title, when, ref),
                                             { Group: groupEmail, Why: why }));
}

/** The minutes in a Length cell's "h:mm" ("1:05" -> 65), or null if it
 * isn't one. */
function lengthMinutes(text) {
  const m = String(text === undefined || text === null ? '' : text).trim().match(/^(\d+):(\d\d)$/);
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
}

/**
 * The months from fromDate ('yyyy-mm-dd') to the month holding nowMs, as
 * [{ month: 'yyyy-mm', from, to }] with from and to the first and last
 * days ('yyyy-mm-dd'), as Zoom's recording list takes them (at most a
 * month at a time), oldest first. In UTC, as Zoom's dates are.
 */
function monthWindows(fromDate, nowMs) {
  const [y0, m0] = fromDate.split('-').map(Number);
  const now = new Date(nowMs);
  const out = [];
  for (let y = y0, m = m0; y < now.getUTCFullYear() ||
       (y === now.getUTCFullYear() && m <= now.getUTCMonth() + 1);) {
    const mm = String(m).padStart(2, '0');
    const last = new Date(Date.UTC(y, m, 0)).getUTCDate();
    out.push({ month: `${y}-${mm}`, from: `${y}-${mm}-01`, to: `${y}-${mm}-${last}` });
    if (++m > 12) { m = 1; y++; }
  }
  return out;
}

/** A title's words as group names are matched in it (see titleWords),
 * each without a plural "s" (not "ss", nor in words of three letters or
 * fewer), so "Meal Circle" matches the "Meals Circle". */
function nameWords(title) {
  return titleWords(title).split(' ')
    .map(w => (w.length > 3 && w.endsWith('s') && !w.endsWith('ss') ? w.slice(0, -1) : w))
    .join(' ');
}

/** A title as compared with recurring meetings': its text, in lower case,
 * with runs of spaces (non-breaking ones too) made one, and trimmed. */
function normalizeTitle(title) {
  return lower(plainText(title || '')).replace(/\s+/g, ' ').trim();
}

/**
 * The destination someone typed in an Unassigned row's Group column: a
 * group's name or address (or alias), a community calendar's name or its
 * admin group's, or "community"; null if it's none of those.
 */
function overrideDestination(text, groups) {
  const t = normalizeTitle(text);
  if (!t) return null;
  if (t === COMMUNITY || t === 'community-wide') return COMMUNITY;
  for (const g of groups) {
    const names = [g.email, g.name, ...(g.aliases || []), g.calendarName].filter(Boolean);
    if (names.some(n => normalizeTitle(n) === t)) return g.audience ? COMMUNITY : g.email;
  }
  return null;
}

/**
 * The addresses of the groups whose recordings are published: those whose
 * Circle Structure sheet row (values: the sheet's rows, from the Sheets
 * API) says Yes (in any case) under PUBLISH_HEADING, by the address under
 * STRUCTURE_ADDRESS_HEADING; the heading row is found by those two
 * headings, wherever it is. [] if there's none.
 */
function publishedAddresses(values) {
  const rows = values || [];
  const head = rows.findIndex(r => (r || []).includes(PUBLISH_HEADING) &&
                                   (r || []).includes(STRUCTURE_ADDRESS_HEADING));
  if (head < 0) return [];
  const publish = rows[head].indexOf(PUBLISH_HEADING);
  const address = rows[head].indexOf(STRUCTURE_ADDRESS_HEADING);
  return rows.slice(head + 1)
    .filter(r => /^\s*y/i.test(String((r || [])[publish] || '')) && (r || [])[address])
    .map(r => lower(String(r[address]).trim()));
}

/**
 * The calendar event a recording came from, among events (Calendar API
 * events, from any calendars): a timed event linking its Zoom meeting, that
 * starts at most EARLY_START_MS after the recording does and hasn't ended
 * by then; the one starting closest to it. null if none.
 */
function recordingEvent(rec, events) {
  let best = null, bestGap = Infinity;
  for (const e of events || []) {
    if (e.status === 'cancelled' || !(e.start || {}).dateTime || !(e.end || {}).dateTime) continue;
    const start = Date.parse(e.start.dateTime), end = Date.parse(e.end.dateTime);
    if (rec.start < start - EARLY_START_MS || rec.start >= end) continue;
    if (!zoomIdsInEvent(e).includes(rec.meetingId)) continue;
    const gap = Math.abs(start - rec.start);
    if (gap < bestGap) { best = e; bestGap = gap; }
  }
  return best;
}

/**
 * A recording as Zoom's API gives it (an item of a user's recordings, with
 * its share link and passcode), hosted by the Zoom user host: { id (Zoom's
 * UUID for this session), meetingId, topic, start (ms), minutes, host, url,
 * passcode }. The link carries the passcode (Zoom's encoded form), when Zoom
 * gives one, so a click plays it without asking.
 */
function recordingFromZoom(m, host) {
  let url = m.share_url || '';
  const play = m.recording_play_passcode;
  if (url && play && !/[?&]pwd=/.test(url)) {
    url += (url.includes('?') ? '&' : '?') + 'pwd=' + encodeURIComponent(play);
  }
  return {
    id: m.uuid, meetingId: String(m.id), topic: m.topic || '',
    start: Date.parse(m.start_time), minutes: m.duration || 0, host: lower(host),
    url, passcode: m.password || '',
  };
}

/** "Recording: <link>" (the link plays without a passcode). */
function recordingLine(url) {
  return `${RECORDING_TEXT} ${url}`;
}

/** True if a recording with this title (its Zoom topic, or its event's)
 * is left out (see OMITTED_KEYWORDS). */
function recordingOmitted(title) {
  const text = normalizeTitle(title);
  return !!text && OMITTED_KEYWORDS.some(k => text.includes(k));
}

/**
 * True if every file of a recording (an item of Zoom's list) has finished
 * processing, so its link works; a file Zoom gives no status counts as
 * finished.
 */
function recordingReady(m) {
  const files = m.recording_files || [];
  return files.length > 0 && files.every(f => !f.status || lower(f.status) === 'completed');
}

/** A Recordings tab's row (RECORDINGS_HEADINGS; see rowValues). */
function recordingRow(rec, title, when, ref) {
  return rowFor(RECORDINGS_HEADINGS, rowValues(rec, title, when, ref));
}

/**
 * The email about a run's recordings: { to, subject, body }. items: [{
 * title, when, topic, host, url, rule (categorizeRecording's), sheet (its
 * name), sheetUrl, unassigned, held (its group hasn't chosen to publish:
 * group names it), moved (true: moved off the Unassigned tab; or a
 * sentence saying why it moved),
 * event (what happened to its calendar event, or null), eventUrl (the
 * event's link in Google Calendar, or null) }]. Agenda docs
 * get their lines from circle_agendas, which the email says.
 * opts: { alertEmail, backfill (true for a backfill run's) }. Unassigned
 * recordings come first, with how to assign them.
 */
function recordingsReport(items, opts) {
  const sorted = items.filter(i => i.unassigned)
    .concat(items.filter(i => i.held && !i.unassigned), items.filter(i => !i.unassigned && !i.held));
  const unassigned = items.filter(i => i.unassigned).length;
  const held = items.filter(i => i.held).length;
  const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
  const lines = sorted.map(i => {
    const out = [`- "${i.title}", ${i.when}`];
    if (i.unassigned) {
      out.push(`  UNASSIGNED: ${i.sheet} (${describeRule(i.rule)})`,
               `  Zoom topic: ${i.topic || '(none)'}; Zoom user: ${i.host}`);
    } else if (i.held) {
      out.push(`  HELD: ${i.sheet}, as ${i.group} hasn't chosen to publish its recordings ` +
               `(${i.moved ? i.moved : describeRule(i.rule)})`);
    } else {
      out.push(`  Sheet: ${i.sheet} (${i.moved === true ? 'moved off the Unassigned tab'
                                               : i.moved || describeRule(i.rule)})`);
    }
    if (i.event) out.push(`  Calendar event: ${i.event}`);
    if (i.eventUrl) out.push(`  Event: ${i.eventUrl}`);
    out.push(`  Recording: ${i.url || '(no share link: is sharing on in Zoom?)'}`);
    return out.join('\n');
  });
  const sheets = [];
  for (const i of sorted) {
    const name = i.sheet.replace(/ \(already listed\)$/, '').replace(/, .* tab$/, '');
    if (!sheets.some(s => s.name === name)) sheets.push({ name, url: i.sheetUrl });
  }
  const how = unassigned
    ? `\n\nTo list an unassigned recording in a group's sheet, type the group's name (or ` +
      `"community") in its Group column on the ${UNASSIGNED_TAB} tab; it's moved within the ` +
      'hour.'
    : '';
  return {
    to: opts.alertEmail,
    subject: `${opts.backfill ? 'Recordings backfill: ' : ''}${plural(items.length, 'Zoom recording')} ` +
      `linked` + (unassigned ? `, ${unassigned} unassigned` : '') + (held ? `, ${held} held` : ''),
    body:
      `Hi,\n\n` +
      `${opts.backfill ? 'This run of the recordings backfill' : 'This hour\'s run'} ` +
      `processed ${plural(items.length, 'recording')}:\n\n${lines.join('\n')}${how}` +
      (held ? `\n\nA held recording is in the admin account's ${HELD_SHEET_NAME} sheet, with no ` +
              `line on its event or in its agenda doc, until its group's ${PUBLISH_HEADING} is ` +
              `Yes in the Circle Structure sheet.` : '') + `\n\n` +
      `The sheets:\n${sheets.map(s => `- ${s.name}: ${s.url}`).join('\n')}\n\n` +
      `A circle's agenda doc gets the links in its sheet within the hour, in the tab of ` +
      `each meeting's date.\n\n` +
      `This message was sent automatically.\n`,
  };
}

/** The name of a group's recordings sheet. */
function recordingsSheetName(groupName) {
  return `${groupName} Meeting Recordings`;
}

/** True if a recording (an item of Zoom's list) is too short to list
 * (see MIN_RECORDING_MINUTES). */
function recordingTooShort(m) {
  return (m.duration || 0) < MIN_RECORDING_MINUTES;
}

/**
 * { normalized title: [destinations] } from entries [{ title, dest }], the
 * recurring meetings on group calendars (dest a group's address) and
 * community calendars (COMMUNITY). A title on calendars leading to more
 * than one sheet lists each.
 */
function recurringTitleIndex(entries) {
  const index = {};
  for (const { title, dest } of entries) {
    const key = normalizeTitle(title);
    if (!key) continue;
    if (!index[key]) index[key] = [];
    if (!index[key].includes(dest)) index[key].push(dest);
  }
  return index;
}

/**
 * A tab's rows, read under oldHeadings, rewritten under headings: each
 * column taken from the old one of the same heading ('' if there's none,
 * so Passcode and Zoom topic columns are dropped; Day, if the old layout
 * had none, from When), and rows whose Length is
 * under minMinutes left out. Returns { rows, dropped (how many were left
 * out) }.
 */
function relayOutRows(oldHeadings, rows, headings, minMinutes) {
  // A layout without Day takes it from When.
  const from = headings.map(h => (h === 'Day' && !oldHeadings.includes('Day')
    ? oldHeadings.indexOf('When') : oldHeadings.indexOf(h)));
  const length = oldHeadings.indexOf('Length');
  const out = [];
  let dropped = 0;
  for (const row of rows) {
    const minutes = length >= 0 ? lengthMinutes(row[length]) : null;
    if (minutes !== null && minutes < minMinutes) {
      dropped++;
      continue;
    }
    out.push(from.map(i => (i >= 0 && row[i] !== undefined ? row[i] : '')));
  }
  return { rows: out, dropped };
}

/** A row under headings, from values by heading ('' for any missing). */
function rowFor(headings, values) {
  return headings.map(h => (values[h] === undefined || values[h] === null ? '' : values[h]));
}

/** A recording's values by heading, for a row: When and Day (when, a
 * sheet's date serial number, see sheetSerial), Title (the event's, else
 * the Zoom topic), Recording, Length, Zoom user, Recording ID, and ref's
 * (the calendar event with its line: { calendarId, eventId }, or null)
 * Event calendar and Event ID. */
function rowValues(rec, title, when, ref) {
  return {
    When: when, Day: when, Title: title || rec.topic || '(untitled)', Recording: rec.url,
    Length: formatLength(rec.minutes), 'Zoom user': rec.host, 'Recording ID': rec.id,
    'Event calendar': ref ? ref.calendarId : '', 'Event ID': ref ? ref.eventId : '',
  };
}

/** A local date and time ('yyyy-MM-ddTHH:mm:ss', in the sheet's time
 * zone) as a sheet's serial number: days since 1899-12-30. */
function sheetSerial(localIso) {
  return Date.parse(localIso + 'Z') / (24 * 60 * 60 * 1000) + 25569;
}

/** A title's words, in lower case, separated by single spaces. */
function titleWords(title) {
  return lower(plainText(title || '')).replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
}

/** An Unassigned tab's row (UNASSIGNED_HEADINGS; see rowValues): an
 * empty Group, and why no rule placed it. */
function unassignedRow(rec, title, when, why, ref) {
  return rowFor(UNASSIGNED_HEADINGS, Object.assign(rowValues(rec, title, when, ref),
                                                   { Group: '', Why: why }));
}

/** A Zoom recording UUID as a path segment: one starting with "/" or
 * holding "//" is encoded twice, as Zoom requires. */
function uuidPath(uuid) {
  const once = encodeURIComponent(uuid);
  return uuid.startsWith('/') || uuid.includes('//') ? encodeURIComponent(once) : once;
}

/**
 * An event's description with its "Recording:" lines at the top (any
 * there before, such as duplicates an earlier version wrote, replaced) for
 * the links in urls, one line each, then a blank line, with the
 * description's kind of line break.
 */
function withRecordingLines(description, urls) {
  const text = (description || '').replace(RECORDING_LINES_RE, '').replace(LEADING_BREAKS_RE, '');
  const br = /<[a-z][^>]*>/i.test(text) ? '<br>' : '\n';
  const lines = urls.map(recordingLine).join(br);
  if (!lines) return text;
  return text ? `${lines}${br}${br}${text}` : lines;
}
