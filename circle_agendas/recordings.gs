/**
 * Recording lines
 *
 * Keeps the "Recording:" lines, each linking a Zoom recording (which plays
 * without a passcode), in each meeting's tab of a circle's agenda doc in
 * step with the circle's "<Group> Meeting Recordings" sheet, which
 * group_meetings fills (see group_meetings/recordings.gs). It's done here,
 * rather than there, since this project already edits the agenda docs:
 * group_meetings then needs no access to edit Docs.
 *
 * A group has that sheet only while it publishes its recordings (its
 * Publish recordings is Yes in the Circle Structure sheet); otherwise
 * group_meetings holds them in a sheet of its own, and trashes the group's.
 * So a line whose recording isn't in the sheet (or that has no sheet) is
 * taken out, and the sheet's rows get their lines.
 *
 * Every hour (addRecordingLines), each built circle doc gets the lines for
 * the rows of the last RECORDING_LINE_DAYS days, so a meeting whose tab is
 * added a few days later still gets them; and a doc with lines (see
 * RECORDING_DOCS_KEY) loses those its sheet no longer has.
 * addAllRecordingLines, run by hand, does it for every row and every doc,
 * after group_meetings' backfill or syncPublishedRecordings. A row's line
 * goes below the "Time" line of the tab titled with its date, unless the
 * tab already links it, or the doc has more than one tab with that date,
 * or the circle's calendar more than one meeting that day (the tab could be
 * either's).
 */

// Must match SHEET_PROPERTY and RECORDINGS_TAB in group_meetings.
const RECORDINGS_SHEET_PROPERTY = 'meetingRecordingsFor';
const RECORDINGS_SHEET_TAB = 'Recordings';
const RECORDING_LINE_TEXT = 'Recording:';
const RECORDING_LINE_DAYS = 14;
const RECORDING_LINES_EVERY_HOURS = 1;
// A paragraph that's a recording's line, and its link.
const RECORDING_LINE_RE = /^\s*Recording:\s*(https?:\/\/\S*zoom\.us\/rec\/\S+)/i;
// Script Property: JSON [IDs of the docs that have recording lines], so the
// hourly run opens only those (and those it has lines to add to).
const RECORDING_DOCS_KEY = 'recordingLineDocs';

// Run by hand (after group_meetings' backfillRecordings or
// syncPublishedRecordings): brings every built doc's lines in step with
// its circle's sheet, however old the rows; lines already right are left
// alone, so it can be run again.
function addAllRecordingLines() {
  syncRecordingLinesSince(0);
}

// Every RECORDING_LINES_EVERY_HOURS (see installTriggers): adds the lines
// for the rows of the last RECORDING_LINE_DAYS days, and takes out, in the
// docs that have lines, those whose recordings aren't in the sheet.
function addRecordingLines() {
  syncRecordingLinesSince(Date.now() - RECORDING_LINE_DAYS * 24 * 3600 * 1000);
}

// Inserts a recording's line below a meeting tab's "Time" line (or at the
// top, if it has none).
function insertRecordingLine(body, row) {
  let index = 0;
  for (let i = 0; i < body.getNumChildren(); i++) {
    const el = body.getChild(i);
    if (el.getType() === DocumentApp.ElementType.PARAGRAPH &&
        /^\s*Time\b/.test(el.asParagraph().getText())) {
      index = i + 1;
      break;
    }
  }
  const para = body.insertParagraph(index, RECORDING_LINE_TEXT + ' ');
  para.appendText(row.url).setLinkUrl(row.url);
}

// How many timed meetings a calendar organizes on a day ('yyyy-MM-dd').
function meetingsOnCalendarDay(calendarId, date) {
  const start = Utilities.parseDate(date, TIME_ZONE, 'yyyy-MM-dd').getTime();
  const resp = Calendar.Events.list(calendarId, {
    singleEvents: true, maxResults: 50, timeMin: new Date(start).toISOString(),
    timeMax: new Date(start + 24 * 3600 * 1000).toISOString(),
  });
  return (resp.items || []).filter(e => e.status !== 'cancelled' && e.start && e.start.dateTime &&
    ((e.organizer || {}).email || '').toLowerCase() === calendarId.toLowerCase()).length;
}

// The rows of a circle's recordings sheet ([{start (ms), url}],
// those with a link), found by its Drive property (the circle's address);
// [] if it has none (it hasn't any recordings, or doesn't publish them).
function recordingRows(circle) {
  const owners = [circle.email].concat(circle.aliases || []);
  for (const owner of owners) {
    const resp = Drive.Files.list({
      q: 'properties has { key=\'' + RECORDINGS_SHEET_PROPERTY + '\' and value=\'' + owner +
        '\' } and trashed = false',
      corpora: 'allDrives', includeItemsFromAllDrives: true, supportsAllDrives: true,
      fields: 'files(id)',
    });
    const file = (resp.files || [])[0];
    if (!file) continue;
    const sheet = SpreadsheetApp.openById(file.id).getSheetByName(RECORDINGS_SHEET_TAB);
    if (!sheet || sheet.getLastRow() < 2) return [];
    const [headings, ...rows] = sheet.getDataRange().getValues();
    const col = name => headings.indexOf(name);
    const [when, url] = [col('When'), col('Recording')];
    return rows
      .filter(r => r[when] instanceof Date && String(r[url]).startsWith('http'))
      .map(r => ({start: r[when].getTime(), url: String(r[url])}));
  }
  return [];
}

// Brings a built circle doc's lines in step with its circle's sheet (see
// the top of this file): takes out the lines whose recordings the sheet
// doesn't list, and adds the lines for its rows from sinceMs on. Opens the
// doc only if it has lines to add, or had lines (docs: the set of docs
// with lines, kept up to date here), or sinceMs is 0. Returns
// {added, removed}.
function syncRecordingLines(file, sinceMs, docs) {
  const none = {added: 0, removed: 0};
  const circle = circleOfDoc(file.id, (file.properties || {})[AGENDA_KEYS.group]);
  if (!circle) return none;
  const rows = recordingRows(circle);
  const listed = new Set(rows.map(r => r.url.split('?')[0]));
  const toAdd = rows.filter(r => r.start >= sinceMs);
  if (!toAdd.length && !docs.has(file.id) && sinceMs > 0) return none;

  const doc = DocumentApp.openById(file.id);
  const tabs = allTabs(doc);
  let removed = 0, added = 0;
  for (const tab of tabs) {
    const body = tab.asDocumentTab().getBody();
    for (let i = body.getNumChildren() - 1; i >= 0; i--) {
      const el = body.getChild(i);
      if (el.getType() !== DocumentApp.ElementType.PARAGRAPH) continue;
      const m = el.asParagraph().getText().match(RECORDING_LINE_RE);
      if (!m || listed.has(m[1].split('?')[0])) continue;
      // A body keeps at least one paragraph: the last is emptied instead.
      if (body.getNumChildren() > 1) el.removeFromParent();
      else el.asParagraph().setText('');
      removed++;
    }
  }

  const byDate = {};
  for (const r of toAdd) {
    const date = Utilities.formatDate(new Date(r.start), TIME_ZONE, 'yyyy-MM-dd');
    (byDate[date] = byDate[date] || []).push(r);
  }
  for (const date of Object.keys(byDate)) {
    const matching = tabs.filter(t => meetingTabDate(t.getTitle().trim()) === date);
    if (matching.length !== 1) continue;
    if (circle.calendarId && meetingsOnCalendarDay(circle.calendarId, date) > 1) {
      console.log(file.name + ': more than one meeting on ' + date + ', so its recordings ' +
        'aren\'t added to the tab.');
      continue;
    }
    const body = matching[0].asDocumentTab().getBody();
    for (const r of byDate[date]) {
      if (body.getText().includes(r.url.split('?')[0])) continue;
      insertRecordingLine(body, r);
      added++;
    }
  }

  const hasLines = tabs.some(t => t.asDocumentTab().getBody().getText().split('\n')
    .some(line => RECORDING_LINE_RE.test(line)));
  if (hasLines) docs.add(file.id);
  else docs.delete(file.id);
  if (added || removed) {
    doc.saveAndClose();
    console.log(file.name + ': added ' + added + ' and took out ' + removed +
      ' recording line(s).');
  }
  return {added, removed};
}

// Brings each built circle doc's lines in step with its circle's sheet
// (see syncRecordingLines), adding those of the rows from sinceMs on.
function syncRecordingLinesSince(sinceMs) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(30 * 1000)) {
    console.warn('Another run is still going; skipping this one.');
    return;
  }
  try {
    const props = PropertiesService.getScriptProperties();
    const docs = new Set(JSON.parse(props.getProperty(RECORDING_DOCS_KEY) || '[]'));
    let added = 0, removed = 0;
    for (const file of builtCircleDocs()) {
      try {
        const r = syncRecordingLines(file, sinceMs, docs);
        added += r.added;
        removed += r.removed;
      } catch (e) {
        console.error('Couldn\'t bring the recordings in ' + file.name + ' up to date: ' + e.message);
      }
    }
    props.setProperty(RECORDING_DOCS_KEY, JSON.stringify([...docs]));
    if (added || removed) {
      console.log('Added ' + added + ' and took out ' + removed + ' recording line(s).');
    }
  } finally {
    lock.releaseLock();
  }
}
