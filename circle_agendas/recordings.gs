/**
 * Recording lines
 *
 * Adds a "Recording:" line, linking a Zoom recording (and its passcode), to
 * each meeting's tab in a circle's agenda doc, from the circle's
 * "<Group> Meeting Recordings" sheet, which group_meetings fills (see
 * group_meetings/recordings.gs). It's done here, rather than there, since
 * this project already edits the agenda docs: group_meetings then needs no
 * access to edit Docs.
 *
 * Every hour (addRecordingLines), each built circle doc gets the lines for
 * the rows of the last RECORDING_LINE_DAYS days, so a meeting whose tab is
 * added a few days later still gets them; addAllRecordingLines, run by
 * hand, does it for every row, after group_meetings' backfill. A row's line
 * goes below the "Time" line of the tab titled with its date, unless the
 * tab already links it, or the doc has more than one tab with that title,
 * or the circle's calendar more than one meeting that day (the tab could be
 * either's).
 */

// Must match SHEET_PROPERTY and RECORDINGS_TAB in group_meetings.
const RECORDINGS_SHEET_PROPERTY = 'meetingRecordingsFor';
const RECORDINGS_SHEET_TAB = 'Recordings';
const RECORDING_LINE_TEXT = 'Recording:';
const RECORDING_LINE_DAYS = 14;
const RECORDING_LINES_EVERY_HOURS = 1;

// Run by hand (after group_meetings' backfillRecordings): adds every row's
// line, however old; rows already linked are skipped, so it can be run
// again.
function addAllRecordingLines() {
  addRecordingLinesSince(0);
}

// Every RECORDING_LINES_EVERY_HOURS (see installTriggers): adds the lines
// for the rows of the last RECORDING_LINE_DAYS days.
function addRecordingLines() {
  addRecordingLinesSince(Date.now() - RECORDING_LINE_DAYS * 24 * 3600 * 1000);
}

// Adds, to each built circle doc, the lines for the rows of its circle's
// recordings sheet from sinceMs on.
function addRecordingLinesSince(sinceMs) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(30 * 1000)) {
    console.warn('Another run is still going; skipping this one.');
    return;
  }
  try {
    let added = 0;
    for (const file of builtCircleDocs()) {
      try {
        added += addRecordingLinesTo(file, sinceMs);
      } catch (e) {
        console.error('Couldn\'t add recordings to ' + file.name + ': ' + e.message);
      }
    }
    if (added) console.log('Added ' + added + ' recording line(s).');
  } finally {
    lock.releaseLock();
  }
}

// Adds a built circle doc's lines (see addRecordingLinesSince); returns how
// many.
function addRecordingLinesTo(file, sinceMs) {
  const circle = circleOfDoc(file.id, (file.properties || {})[AGENDA_KEYS.group]);
  if (!circle) return 0;
  const rows = recordingRows(circle).filter(r => r.start >= sinceMs);
  if (!rows.length) return 0;
  const byDate = {};
  for (const r of rows) {
    const date = Utilities.formatDate(new Date(r.start), TIME_ZONE, 'yyyy-MM-dd');
    (byDate[date] = byDate[date] || []).push(r);
  }
  const doc = DocumentApp.openById(file.id);
  const tabs = allTabs(doc);
  let added = 0;
  for (const date of Object.keys(byDate)) {
    const matching = tabs.filter(t => t.getTitle().trim() === date);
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
  if (added) {
    doc.saveAndClose();
    console.log(file.name + ': added ' + added + ' recording line(s).');
  }
  return added;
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
  if (row.passcode) para.appendText(' (passcode ' + row.passcode + ')').setLinkUrl(null);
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

// The rows of a circle's recordings sheet ([{start (ms), url, passcode}],
// those with a link), found by its Drive property (the circle's address);
// [] if it has none yet.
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
    const [when, url, passcode] = [col('When'), col('Recording'), col('Passcode')];
    return rows
      .filter(r => r[when] instanceof Date && String(r[url]).startsWith('http'))
      .map(r => ({start: r[when].getTime(), url: String(r[url]), passcode: String(r[passcode] || '')}));
  }
  return [];
}
