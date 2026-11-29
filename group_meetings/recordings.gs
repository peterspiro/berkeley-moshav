/**
 * Recording links
 *
 * Puts links to Zoom's cloud recordings where members look (see "Recording
 * links" in ../meeting-infrastructure-plan.md; the rules, with no Apps
 * Script calls, are in recording_rules.gs).
 *
 * Every hour (syncRecordings, from hourly), each recording of the last
 * RECORDINGS_LOOKBACK_DAYS days that has finished processing, and hasn't
 * been handled, gets:
 *   1. a "Recording:" line in the description of the calendar event it
 *      came from (the one occurrence of a series), if the event's calendar
 *      is one this account owns; sendUpdates 'none' sends no guest an email;
 *   2. a row in its sheet (see categorizeRecording): the group's
 *      "<Group> Meeting Recordings" in the group's Drive item, or
 *      "Community Meeting Recordings" in the Shared Drive's Meeting Admin
 *      folder, each made when first needed; one that can't be categorized
 *      goes on the community sheet's Unassigned tab.
 * Then a group typed in an Unassigned row's Group column moves that row to
 * the group's sheet, and the choice is kept for later runs.
 *
 * A group's recordings are published (in its sheet, on its events, and so
 * in its agenda doc) only if its row in the Circle Structure sheet says Yes
 * under Publish recordings (see readPublished); otherwise they're held: in
 * the admin account's own Held Meeting Recordings sheet, with no line on
 * their events. Groups not in the Circle Structure (clubs) are always
 * held; community-wide meetings are always published. When a group's
 * setting changes, the hourly run moves its rows and lines (see
 * syncPublishing), once syncPublishedRecordings has been run by hand. If the run
 * processed any recording, ALERT_EMAIL gets a report of how each was
 * assigned and what was linked (see recordingsReport).
 *
 * The agenda docs' "Recording:" lines are added by circle_agendas, from the
 * groups' sheets (see circle_agendas/recordings.gs), so this project needs
 * no access to edit Docs. The sheets are made and written with the Drive
 * and Sheets APIs, which the drive.file scope covers for files this project
 * made, so it needs no access to anyone's other spreadsheets either.
 *
 * backfillRecordings, run by hand, does the same for every older
 * recording (from BACKFILL_FROM), a month at a time, carrying on where it
 * stopped when run again, with a report per run;
 * backfillRecordingsDryRun only logs where each would go.
 */

// The community's Shared Drive (DEFAULT_DRIVE_ID in util/gdrive_config.py)
// and its folder of community calendars' admin groups' folders, where the
// community sheet goes (MEETING_ADMIN_FOLDER_NAME there).
const SHARED_DRIVE_ID = '0AFqC2xo9aTgPUk9PVA';
const MEETING_ADMIN_FOLDER_NAME = 'Meeting Admin';
// The Drive property a recordings sheet is found by: the group's address,
// or COMMUNITY.
const SHEET_PROPERTY = 'meetingRecordingsFor';
const SPREADSHEET_MIME = 'application/vnd.google-apps.spreadsheet';
// The Recording column's width; the others fit their text.
const RECORDING_COLUMN_PIXELS = 280;
// The rows of a sheet's Unassigned tab are kept under this key, and the
// held sheet's (HELD_SHEET_NAME) under HELD, which is also its Drive
// property's value.
const UNASSIGNED = ':unassigned';
const HELD = ':held';
const RECORDINGS_LOOKBACK_DAYS = 7;
// Longer than the lookback, so no recording is handled twice.
const RECORDINGS_SEEN_DAYS = 30;
// The first month the backfill lists.
const BACKFILL_FROM = '2020-01-01';
// A backfill run stops after this long, before Apps Script's 6 minutes.
const BACKFILL_RUN_MS = 4.5 * 60 * 1000;
const PROP_RECORDINGS_SEEN = 'recordingsSeen';     // JSON { recording ID: forgetAfterMs }
const PROP_RECORDING_CHOICES = 'recordingChoices'; // JSON { recording ID: destination }
const PROP_BACKFILL = 'recordingsBackfill';        // JSON { month, user, listed, unassigned, done }
const PROP_BACKFILL_DRY_RUN = 'recordingsBackfillDryRun';
const PROP_PUBLISHED = 'recordingsPublished';      // JSON [addresses], as last read
// The addresses publishing was last made to match (see syncPublishing):
// unset until syncPublishedRecordings is first run by hand.
const PROP_PUBLISHING_APPLIED = 'recordingsPublishingApplied';

/**
 * Add a recording's line to its calendar event, if the event's organizer
 * is a calendar this account owns. The organizer's copy's private property
 * RECORDINGS_PROPERTY says which recordings it links, so a recording is
 * linked once however often it's handled, and the lines at the top of the
 * description are written afresh from it (see withRecordingLines), which
 * also clears duplicates an earlier version wrote. sendUpdates 'none'
 * sends no email to any guest, Google or not, past occurrence or not.
 * Returns what happened, for the report.
 */
function addRecordingToEvent(event, rec, ctx) {
  const organizer = (event.organizer || {}).email || '';
  if (!ctx.ownedCalendarIds.has(lower(organizer))) {
    return `organized by ${organizer || 'someone else'}, so not changed`;
  }
  const current = Calendar.Events.get(organizer, event.id);
  const own = (current.extendedProperties || {}).private || {};
  let linked = {};
  try {
    linked = JSON.parse(own[RECORDINGS_PROPERTY] || '{}') || {};
  } catch (err) {
    linked = {};
  }
  if (linked[rec.id]) return 'already linked';
  linked[rec.id] = rec.url;
  // A property's value holds at most 1024 characters: keep the newest.
  let ids = Object.keys(linked);
  while (ids.length > 1 && JSON.stringify(linked).length > 1000) delete linked[ids.shift()];
  const description = withRecordingLines(current.description, Object.values(linked));
  Calendar.Events.patch({
    description,
    extendedProperties: { private: Object.assign({}, own,
                                                 { [RECORDINGS_PROPERTY]: JSON.stringify(linked) }) },
  }, organizer, event.id, { sendUpdates: 'none' });
  console.log(`"${event.summary}": added its recording's link.`);
  return 'link added';
}

/** The recurring meetings' titles on the account's own other calendars
 * (its primary, the shared community calendar, and any others: see
 * refreshOtherCalendars), each leading to COMMUNITY (see
 * categorizeRecording's 'admin title'); read once a run, when first
 * needed. */
function adminTitlesFor(ctx) {
  if (ctx.adminTitles) return ctx.adminTitles;
  const entries = [];
  for (const id of ctx.otherCalendarIds) {
    for (const title of recurringTitlesOn(id)) entries.push({ title, dest: COMMUNITY });
  }
  ctx.adminTitles = recurringTitleIndex(entries);
  return ctx.adminTitles;
}

/**
 * Move each Unassigned row whose Group column names a group (or
 * "community") to that sheet (or, for a group that hasn't chosen to
 * publish, to the held sheet, taking its line off its event), keeping the choice (so the backfill lists
 * the recording there too), and adding it to the report; a row naming no
 * group is told so in its Why column. (Its calendar event got its line when
 * it was first handled; circle_agendas adds it to the group's agenda doc.)
 */
function applyUnassignedChoices(ctx) {
  if (!findRecordingsBook(COMMUNITY)) return;
  const book = recordingsTab(UNASSIGNED, ctx).book;  // laid out afresh if need be
  const sheetId = book.tabs[UNASSIGNED_TAB];
  const n = UNASSIGNED_HEADINGS.length;
  const at = heading => UNASSIGNED_HEADINGS.indexOf(heading);
  const values = readTab(book.id, UNASSIGNED_TAB, n);
  const moved = [];
  values.forEach((row, i) => {
    const typed = String(row[0] || '').trim();
    if (!typed) return;
    const id = String(row[n - 1]);
    const dest = overrideDestination(typed, ctx.groups);
    const group = dest ? ctx.byEmail.get(dest) : null;
    // To a group that hasn't chosen to publish: held, and off its event.
    const held = !!group && !ctx.published.has(group.email);
    let tab = null, why = null;
    if (!dest) {
      why = `"${typed}" isn't a group's name or address, or "community"`;
    } else {
      try {
        tab = recordingsTab(held ? HELD : dest, ctx);
      } catch (err) {
        why = `Couldn't use the sheet for "${typed}": ${err.message}`;
      }
    }
    if (!tab) {
      if (row[UNASSIGNED_WHY_COLUMN] !== why) {
        const cell = `'${UNASSIGNED_TAB}'!${columnLetter(UNASSIGNED_WHY_COLUMN)}${i + 2}`;
        Sheets.Spreadsheets.Values.update({ values: [[why]] }, book.id, cell,
                                          { valueInputOption: 'RAW' });
      }
      return;
    }
    const values = {};
    UNASSIGNED_HEADINGS.forEach((h, j) => { values[h] = row[j]; });
    const key = held ? HELD : dest;
    if (!tab.ids.has(id)) {
      tab.ids.add(id);
      (ctx.rows[key] = ctx.rows[key] || []).push(rowFor(tab.headings, Object.assign({}, values,
        { Group: dest, Why: 'chosen on the Unassigned tab' })));
    }
    let event = null;
    if (held) {
      const ref = rowEventRef(values, ctx);
      event = ref ? removeRecordingFromEvent(ref, id, ctx) : 'no event found';
    }
    ctx.choices[id] = dest;
    moved.push(i + 1);  // its row's index, counting the headings' as 0
    ctx.report.push({
      title: String(values.Title), topic: '', host: String(values['Zoom user']),
      url: String(values.Recording),
      when: typeof values.When === 'number' ? formatSerial(values.When) : String(values.When),
      rule: 'chosen on the Unassigned tab', moved: true, unassigned: false, held,
      group: group ? group.name : null,
      sheet: held ? HELD_SHEET_NAME : group ? recordingsSheetName(group.name) : COMMUNITY_SHEET_NAME,
      sheetUrl: tab.book.url, event,
    });
  });
  if (!moved.length) return;
  flushRecordingRows(ctx);
  setJson(PROP_RECORDING_CHOICES, ctx.choices);
  Sheets.Spreadsheets.batchUpdate({ requests: moved.sort((a, b) => b - a).map(r => ({
    deleteDimension: { range: { sheetId, dimension: 'ROWS', startIndex: r, endIndex: r + 1 } },
  })) }, book.id);
  console.log(`Moved ${moved.length} recording(s) off the ${UNASSIGNED_TAB} tab.`);
}

/** Run by hand: list older recordings in the sheets (see runBackfill). */
function backfillRecordings() {
  runBackfill(false);
}

/** Run by hand: log where each older recording would be listed, changing
 * nothing (see runBackfill). */
function backfillRecordingsDryRun() {
  runBackfill(true);
}

/** Requests giving a tab's columns their formats, below the headings
 * (and, on the Unassigned tab, how to fill in Group: see UNASSIGNED_HELP):
 * plain (not bold) text, When as a date and time, Day as its weekday, and
 * lengths and IDs as text (so "1:05" stays as written); and their widths:
 * each shown column fit to its text but Recording, a fixed width with
 * long links cut off at its edge. Made again after rows are added, which
 * may be past the formatted ones, or longer. */
function columnFormatRequests(sheetId, headings) {
  const range = heading => ({ sheetId, startRowIndex: 1, startColumnIndex: headings.indexOf(heading),
                              endColumnIndex: headings.indexOf(heading) + 1 });
  const format = (heading, numberFormat) => ({ repeatCell: {
    range: range(heading), cell: { userEnteredFormat: { numberFormat } },
    fields: 'userEnteredFormat.numberFormat',
  } });
  const columns = i => ({ sheetId, dimension: 'COLUMNS', startIndex: i, endIndex: i + 1 });
  const link = headings.indexOf('Recording');
  const fitted = headings.map((h, i) => i)
    .filter(i => i !== link && !HIDDEN_HEADINGS.includes(headings[i]));
  const unassigned = headings.join('|') === UNASSIGNED_HEADINGS.join('|');
  const group = headings.indexOf('Group');
  return [
    // On the Unassigned tab, how to fill in Group: a note on its heading,
    // and a message on its cells (any text is still taken).
    ...(unassigned ? [
      { repeatCell: { range: { sheetId, startRowIndex: 0, endRowIndex: 1,
                               startColumnIndex: group, endColumnIndex: group + 1 },
                      cell: { note: UNASSIGNED_HELP }, fields: 'note' } },
      { setDataValidation: { range: { sheetId, startRowIndex: 1, startColumnIndex: group,
                                      endColumnIndex: group + 1 },
                             rule: { condition: { type: 'CUSTOM_FORMULA',
                                                  values: [{ userEnteredValue: '=TRUE' }] },
                                     inputMessage: UNASSIGNED_HELP, strict: false } } },
    ] : []),
    // Rows appended below the headings take their formatting: not bold.
    { repeatCell: { range: { sheetId, startRowIndex: 1 },
                    cell: { userEnteredFormat: { textFormat: { bold: false } } },
                    fields: 'userEnteredFormat.textFormat.bold' } },
    format('When', { type: 'DATE_TIME', pattern: 'yyyy-mm-dd h:mm am/pm' }),
    format('Day', { type: 'DATE', pattern: 'ddd' }),
    ...['Length', 'Recording ID'].map(h => format(h, { type: 'TEXT' })),
    { repeatCell: { range: range('Recording'), cell: { userEnteredFormat: { wrapStrategy: 'CLIP' } },
                    fields: 'userEnteredFormat.wrapStrategy' } },
    ...fitted.map(i => ({ autoResizeDimensions: { dimensions: columns(i) } })),
    { updateDimensionProperties: { range: columns(link),
                                   properties: { pixelSize: RECORDING_COLUMN_PIXELS },
                                   fields: 'pixelSize' } },
  ];
}

/** A1 notation's letter for a 0-based column (up to Z). */
function columnLetter(index) {
  return String.fromCharCode(65 + index);
}

/** A new recordings sheet, laid out, for a group (by address), COMMUNITY,
 * or HELD (in the account's own My Drive, which no member can open):
 * { id, url, tabs } (see openRecordingsBook). */
function createRecordingsBook(owner, ctx) {
  const held = owner === HELD;
  const group = owner === COMMUNITY || held ? null : ctx.byEmail.get(owner);
  if (owner !== COMMUNITY && !held && !group) throw new Error(`${owner} isn't a group with a calendar`);
  const parent = held ? null : group ? group.driveId : meetingAdminFolderId();
  if (!parent && !held) {
    throw new Error(group ? `${group.name} has no Drive folder in its footer`
      : `the Shared Drive has no "${MEETING_ADMIN_FOLDER_NAME}" folder`);
  }
  const name = held ? HELD_SHEET_NAME : group ? recordingsSheetName(group.name) : COMMUNITY_SHEET_NAME;
  const file = Drive.Files.create(
    Object.assign({ name, mimeType: SPREADSHEET_MIME, properties: { [SHEET_PROPERTY]: owner } },
                  parent ? { parents: [parent] } : {}),
    null, { supportsAllDrives: true, fields: 'id' });
  const first = Sheets.Spreadsheets.get(file.id, { fields: 'sheets.properties.sheetId' })
    .sheets[0].properties.sheetId;
  const requests = [
    { updateSpreadsheetProperties: { properties: { timeZone: TIME_ZONE }, fields: 'timeZone' } },
    { updateSheetProperties: { properties: { sheetId: first, title: held ? HELD_TAB : RECORDINGS_TAB },
                               fields: 'title' } },
  ];
  if (owner === COMMUNITY) requests.push({ addSheet: { properties: { title: UNASSIGNED_TAB } } });
  Sheets.Spreadsheets.batchUpdate({ requests }, file.id);
  const book = openRecordingsBook(file.id);
  if (held) {
    layOutRecordingsTab(book, HELD_TAB, HELD_HEADINGS);
  } else {
    layOutRecordingsTab(book, RECORDINGS_TAB, RECORDINGS_HEADINGS);
    if (owner === COMMUNITY) layOutRecordingsTab(book, UNASSIGNED_TAB, UNASSIGNED_HEADINGS);
  }
  console.log(`Created the sheet "${name}".`);
  return book;
}

/** A row (values by heading) as a line for a dry run's log. */
function describeRow(values) {
  const when = typeof values.When === 'number' ? formatSerial(values.When) : String(values.When || '');
  return `${when} "${values.Title || '(untitled)'}"` +
    (values['Event ID'] ? '' : ' (its event is found again from Zoom)');
}

/** Which calendar event a row's recording line is on, for its hidden
 * columns: { calendarId (its organizer's), eventId }, or null if there's
 * no event, or it's on a calendar this account doesn't own. */
function eventRef(event, ctx) {
  const organizer = event && ((event.organizer || {}).email || '');
  if (!organizer || !ctx.ownedCalendarIds.has(lower(organizer))) return null;
  return { calendarId: organizer, eventId: event.id };
}

/**
 * The calendar event a recording came from (see recordingEvent): for a
 * group's room, on the group's calendar; otherwise (or if it isn't there,
 * as for a meeting from before the group had a calendar) on the all-events
 * calendar (which every managed calendar's events invite) or another
 * calendar this account owns (where older meetings are). null if none.
 */
function findRecordingEvent(rec, ctx) {
  const room = ctx.groups.find(g => g.zoomUrl && meetingIdFromUrl(g.zoomUrl) === rec.meetingId);
  const search = calendars => {
    const events = [];
    for (const id of calendars) {
      try {
        const resp = Calendar.Events.list(id, {
          singleEvents: true, maxResults: 250,
          timeMin: new Date(rec.start).toISOString(),
          timeMax: new Date(rec.start + EARLY_START_MS + 1000).toISOString(),
        });
        events.push(...(resp.items || []));
      } catch (err) {
        console.error(`Couldn't read calendar ${id}, to find "${rec.topic}": ${err}`);
      }
    }
    return recordingEvent(rec, events);
  };
  return (room && search([room.calendarId])) ||
    search([ALL_EVENTS_CALENDAR_ID, ...ctx.otherCalendarIds]);
}

/** The recordings sheet for a group (by address) or COMMUNITY, as { id },
 * or null. */
function findRecordingsBook(owner) {
  const resp = Drive.Files.list({
    q: `properties has { key='${SHEET_PROPERTY}' and value='${owner}' } and ` +
       `mimeType = '${SPREADSHEET_MIME}' and trashed = false`,
    corpora: 'allDrives', includeItemsFromAllDrives: true, supportsAllDrives: true,
    fields: 'files(id)',
  });
  const file = (resp.files || [])[0];
  return file ? { id: file.id } : null;
}

/** Write the rows waiting in ctx.rows to their sheets, newest first. */
function flushRecordingRows(ctx) {
  for (const key of Object.keys(ctx.rows)) {
    const rows = ctx.rows[key];
    if (!rows.length) continue;
    const tab = recordingsTab(key, ctx);
    Sheets.Spreadsheets.Values.append({ values: rows }, tab.book.id, `'${tab.name}'!A1`,
                                      { valueInputOption: 'RAW', insertDataOption: 'INSERT_ROWS' });
    const sheetId = tab.book.tabs[tab.name];
    Sheets.Spreadsheets.batchUpdate({ requests: [
      { sortRange: { range: { sheetId, startRowIndex: 1 },
                     sortSpecs: [{ dimensionIndex: tab.headings.indexOf('When'),
                                   sortOrder: 'DESCENDING' }] } },
      ...columnFormatRequests(sheetId, tab.headings),
    ] }, tab.book.id);
    ctx.rows[key] = [];
  }
}

/** A sheet's date and time (its serial number: days since 1899-12-30, in
 * the sheet's time zone, TIME_ZONE) as "Sat Oct 31, 7:05 PM". */
function formatSerial(serial) {
  return Utilities.formatDate(new Date(Math.round((serial - 25569) * DAY_MS)), 'UTC',
                              'EEE MMM d, h:mm a');
}

/**
 * A group that hasn't chosen to publish (see syncPublishing): its sheet's
 * rows move to the held sheet, their recordings' lines come off their
 * calendar events (sending no email), and its sheet goes to the trash
 * (circle_agendas then takes the lines out of its agenda doc). With
 * opts.dryRun, only logs what it would do.
 */
function holdGroupRecordings(g, ctx, opts) {
  const found = findRecordingsBook(g.email);
  if (!found) return;
  const book = openRecordingsBook(found.id);
  const rows = book.tabs[RECORDINGS_TAB] === undefined ? []
    : readRowsByHeading(book.id, RECORDINGS_TAB).rows;
  const why = `${g.name} hasn't chosen to publish its recordings`;
  if (opts.dryRun) {
    console.log(`${g.name}: would hold ${rows.length} recording(s), taking their lines off their ` +
                `events, and trash its sheet (${book.url}):`);
    for (const { values } of rows) console.log(`  ${describeRow(values)}`);
    return;
  }
  const held = recordingsTab(HELD, ctx);
  for (const { values } of rows) {
    const id = String(values['Recording ID'] || '');
    if (!id) continue;
    const ref = rowEventRef(values, ctx);
    const event = ref ? removeRecordingFromEvent(ref, id, ctx) : 'no event found';
    if (!held.ids.has(id)) {
      held.ids.add(id);
      (ctx.rows[HELD] = ctx.rows[HELD] || []).push(rowFor(HELD_HEADINGS, Object.assign({}, values, {
        Group: g.email, Day: values.Day || values.When, Why: values.Why || why,
        'Event calendar': ref ? ref.calendarId : '', 'Event ID': ref ? ref.eventId : '',
      })));
    }
    ctx.report.push(rowReportItem(values, {
      held: true, group: g.name, moved: `moved from ${recordingsSheetName(g.name)}`,
      sheet: HELD_SHEET_NAME, sheetUrl: held.book.url, event,
    }));
  }
  flushRecordingRows(ctx);
  Drive.Files.update({ trashed: true }, book.id, null, { supportsAllDrives: true });
  delete ctx.sheets[g.email];
  console.log(`${g.name}: held ${rows.length} recording(s), and trashed its sheet.`);
}

/** 'yyyy-MM-dd' in UTC, as Zoom's recording list takes dates. */
function isoDay(ms) {
  return Utilities.formatDate(new Date(ms), 'UTC', 'yyyy-MM-dd');
}

/** Headings, bold and frozen; the column formats and widths (see
 * columnFormatRequests); the event and ID columns (HIDDEN_HEADINGS)
 * hidden. */
function layOutRecordingsTab(book, name, headings) {
  const sheetId = book.tabs[name];
  Sheets.Spreadsheets.Values.update({ values: [headings] }, book.id, `'${name}'!A1`,
                                    { valueInputOption: 'RAW' });
  Sheets.Spreadsheets.batchUpdate({ requests: [
    { updateSheetProperties: { properties: { sheetId, gridProperties: { frozenRowCount: 1 } },
                               fields: 'gridProperties.frozenRowCount' } },
    { repeatCell: { range: { sheetId, startRowIndex: 0, endRowIndex: 1 },
                    cell: { userEnteredFormat: { textFormat: { bold: true } } },
                    fields: 'userEnteredFormat.textFormat.bold' } },
    // All shown, then HIDDEN_HEADINGS' hidden: a tab laid out before may
    // have had them elsewhere.
    { updateDimensionProperties: {
      range: { sheetId, dimension: 'COLUMNS', startIndex: 0 },
      properties: { hiddenByUser: false }, fields: 'hiddenByUser' } },
    ...headings.map((h, i) => i).filter(i => HIDDEN_HEADINGS.includes(headings[i])).map(i => ({
      updateDimensionProperties: {
        range: { sheetId, dimension: 'COLUMNS', startIndex: i, endIndex: i + 1 },
        properties: { hiddenByUser: true }, fields: 'hiddenByUser' } })),
    ...columnFormatRequests(sheetId, headings),
  ] }, book.id);
}

/**
 * Queue a recording's row for its sheet (where.dest's, the Unassigned
 * tab's, or, with opts.held, the held sheet's), unless the sheet lists it
 * already; opts.ref (see eventRef) is kept in its hidden columns. A group whose sheet can't be
 * made has its recording put on the Unassigned tab instead, saying why.
 * Returns { key, rule, added, sheet (its name, for the report), sheetUrl }.
 */
function listRecording(rec, title, where, ctx, opts) {
  const { held = false, ref = null } = opts || {};
  const key = held ? HELD : where.dest || UNASSIGNED;
  let tab;
  try {
    tab = recordingsTab(key, ctx);
  } catch (err) {
    if (key === UNASSIGNED || key === HELD) throw err;
    console.error(`Couldn't use ${key}'s recordings sheet: ${err.message}`);
    return listRecording(rec, title,
                         { dest: null, rule: `couldn't use ${key}'s sheet: ${err.message}` }, ctx,
                         { ref });
  }
  const group = ctx.byEmail.get(key);
  const result = {
    key, rule: where.rule, added: !tab.ids.has(rec.id), sheetUrl: tab.book.url,
    sheet: key === UNASSIGNED ? `${COMMUNITY_SHEET_NAME}, ${UNASSIGNED_TAB} tab`
      : key === HELD ? HELD_SHEET_NAME
      : group ? recordingsSheetName(group.name) : COMMUNITY_SHEET_NAME,
  };
  if (!result.added) return result;
  tab.ids.add(rec.id);
  const when = sheetSerial(Utilities.formatDate(new Date(rec.start), TIME_ZONE,
                                                "yyyy-MM-dd'T'HH:mm:ss"));
  (ctx.rows[key] = ctx.rows[key] || []).push(
    key === UNASSIGNED ? unassignedRow(rec, title, when, where.rule, ref)
      : key === HELD ? heldRow(rec, title, when, where.dest, where.rule, ref)
      : recordingRow(rec, title, when, ref));
  return result;
}

/** The ID of the Shared Drive's Meeting Admin folder, or null. */
function meetingAdminFolderId() {
  const resp = Drive.Files.list({
    q: `'${SHARED_DRIVE_ID}' in parents and name = '${MEETING_ADMIN_FOLDER_NAME}' and ` +
       "mimeType = 'application/vnd.google-apps.folder' and trashed = false",
    corpora: 'drive', driveId: SHARED_DRIVE_ID, includeItemsFromAllDrives: true,
    supportsAllDrives: true, fields: 'files(id)',
  });
  const file = (resp.files || [])[0];
  return file ? file.id : null;
}

/** What one run's recordings share: the groups, which calendars this
 * account owns, the choices made on the Unassigned tab, and the sheets and
 * rows so far. */
function newRecordingsContext(groups) {
  const other = loadOtherCalendars(groups).map(c => c.id);
  return {
    groups,
    byEmail: new Map(groups.map(g => [g.email, g])),
    otherCalendarIds: other,
    ownedCalendarIds: new Set(groups.map(g => lower(g.calendarId)).concat(other.map(lower))),
    choices: getJson(PROP_RECORDING_CHOICES, {}),
    published: new Set(readPublished()),  // groups whose recordings are published
    titles: null,     // see recurringTitlesFor
    adminTitles: null, // see adminTitlesFor
    sheets: {},       // destination, UNASSIGNED, or HELD -> { book, name, headings, ids }
    rows: {},         // the same -> rows waiting to be written
    report: [],       // what this run did, for the email (see recordingsReport)
    counts: {},       // a dry run's: destination's name -> recordings
  };
}

/** A recordings sheet's ID, address, and tabs ({ name: sheetId }). */
function openRecordingsBook(id) {
  const book = Sheets.Spreadsheets.get(id, { fields: 'spreadsheetUrl,sheets.properties' });
  const tabs = {};
  for (const sh of book.sheets || []) tabs[sh.properties.title] = sh.properties.sheetId;
  return { id, url: book.spreadsheetUrl, tabs };
}

/**
 * Handle one recording (an item of a Zoom user's recordings, hosted by
 * host): find its event, decide its sheet, add its line to the event, and
 * queue its row; a recording of a group that hasn't chosen to publish
 * (see readPublished) is held instead: its row goes to the held sheet, and
 * its event gets no line. Returns the recording's item for the report (see
 * recordingsReport), or null if nothing changed (it was handled before, or
 * is left out: too short, see recordingTooShort, or an omitted kind of
 * meeting, see recordingOmitted).
 * With opts.dryRun, only logs where it would go, and returns null.
 */
function processRecording(m, host, ctx, opts) {
  const skip = why => {
    if (opts.dryRun) ctx.counts[why] = (ctx.counts[why] || 0) + 1;
    return null;
  };
  if (recordingTooShort(m)) return skip(`skipped (under ${MIN_RECORDING_MINUTES} minutes)`);
  const omitted = 'omitted (its title says ' + OMITTED_KEYWORDS.map(k => `"${k}"`).join(' or ') + ')';
  if (recordingOmitted(m.topic)) return skip(omitted);
  const rec = recordingFromZoom(opts.dryRun ? m : recordingDetails(m), host);
  const event = findRecordingEvent(rec, ctx);
  if (event && recordingOmitted(event.summary)) return skip(omitted);
  const where = categorizeRecording(rec, {
    groups: ctx.groups, event, choices: ctx.choices,
    recurringTitles: () => recurringTitlesFor(ctx),
    adminTitles: () => adminTitlesFor(ctx),
  });
  const title = (event && event.summary) || rec.topic || '(untitled)';
  const when = formatRange(rec.start, rec.start + rec.minutes * 60 * 1000);
  const group = where.dest && where.dest !== COMMUNITY ? ctx.byEmail.get(where.dest) : null;
  // A group that hasn't chosen to publish has its recordings held.
  const held = !!group && !ctx.published.has(group.email);
  if (opts.dryRun) {
    const name = where.dest === COMMUNITY ? COMMUNITY_SHEET_NAME
      : held ? `${HELD_SHEET_NAME} (${group.name})`
      : group ? recordingsSheetName(group.name) : UNASSIGNED_TAB;
    ctx.counts[name] = (ctx.counts[name] || 0) + 1;
    console.log(`${when} "${title}" (${rec.host}) -> ${name} (${describeRule(where.rule)}); ` +
                (event ? 'event found' : 'no event found'));
    return null;
  }

  if (!rec.url) {
    console.warn(`The recording of "${title}" (${when}) has no share link; is cloud recording ` +
                 'sharing on in Zoom?');
  }
  const ref = eventRef(event, ctx);
  const eventResult = !event ? 'no event found' : held ? 'not linked, as it\'s held'
    : !rec.url ? 'no share link' : addRecordingToEvent(event, rec, ctx);
  const listed = listRecording(rec, title, where, ctx, { held, ref });
  if (!listed.added && eventResult !== 'link added') return null;
  return {
    title, when, topic: rec.topic, host: rec.host, url: rec.url, rule: listed.rule,
    sheet: listed.sheet + (listed.added ? '' : ' (already listed)'), sheetUrl: listed.sheetUrl,
    unassigned: listed.key === UNASSIGNED, held: listed.key === HELD,
    group: group ? group.name : null, event: eventResult,
    eventUrl: (event && event.htmlLink) || null,
  };
}

/**
 * A group that has chosen to publish (see syncPublishing): its rows move
 * from the held sheet to its own sheet (made if need be), and their
 * recordings' lines go on their calendar events (circle_agendas then adds
 * them to its agenda doc). With opts.dryRun, only logs what it would do.
 */
function publishHeldRecordings(g, ctx, opts) {
  flushRecordingRows(ctx);  // so the held sheet's rows are where they'll be read
  const found = findRecordingsBook(HELD);
  if (!found) return;
  const book = openRecordingsBook(found.id);
  if (book.tabs[HELD_TAB] === undefined) return;
  const mine = readRowsByHeading(book.id, HELD_TAB).rows
    .filter(r => lower(String(r.values.Group || '').trim()) === g.email);
  if (!mine.length) return;
  if (opts.dryRun) {
    console.log(`${g.name}: would publish ${mine.length} held recording(s), in its sheet and on ` +
                'their events:');
    for (const { values } of mine) console.log(`  ${describeRow(values)}`);
    return;
  }
  const tab = recordingsTab(g.email, ctx);
  for (const { values } of mine) {
    const id = String(values['Recording ID'] || '');
    if (!id) continue;
    const linked = relinkRecording(values, ctx);
    if (!tab.ids.has(id)) {
      tab.ids.add(id);
      (ctx.rows[g.email] = ctx.rows[g.email] || []).push(rowFor(RECORDINGS_HEADINGS,
        Object.assign({}, values, {
          'Event calendar': linked.ref ? linked.ref.calendarId : '',
          'Event ID': linked.ref ? linked.ref.eventId : '',
        })));
    }
    ctx.report.push(rowReportItem(values, {
      moved: 'moved from the held sheet, as it now publishes its recordings',
      sheet: recordingsSheetName(g.name), sheetUrl: tab.book.url,
      event: linked.event, eventUrl: linked.eventUrl,
    }));
  }
  flushRecordingRows(ctx);
  const sheetId = book.tabs[HELD_TAB];
  Sheets.Spreadsheets.batchUpdate({ requests: mine.map(r => r.index).sort((a, b) => b - a)
    .map(r => ({ deleteDimension: { range: { sheetId, dimension: 'ROWS', startIndex: r,
                                             endIndex: r + 1 } } })) }, book.id);
  delete ctx.sheets[HELD];  // its IDs are out of date
  console.log(`${g.name}: published ${mine.length} held recording(s).`);
}

/**
 * The addresses of the groups whose recordings are published, from the
 * Circle Structure sheet's Publish recordings column (see
 * publishedAddresses), kept for when the sheet can't be read; if it never
 * could be, none. The sheet is found by the Drive label circle_agendas
 * gives it (STRUCTURE_SHEET_PROPERTY), or else by its name.
 */
function readPublished() {
  try {
    // By the label circle_agendas gives it, wherever it is; else by its name.
    const find = q => (Drive.Files.list({
      q: `${q} and mimeType = '${SPREADSHEET_MIME}' and trashed = false`,
      corpora: 'allDrives', includeItemsFromAllDrives: true, supportsAllDrives: true,
      fields: 'files(id)',
    }).files || [])[0];
    const file = find(`properties has { key='${STRUCTURE_SHEET_PROPERTY}' and value='sheet' }`) ||
      find(`name = '${STRUCTURE_SHEET_NAME}'`);
    if (!file) {
      throw new Error(`no Circle Structure sheet found (labelled by circle_agendas, or named ` +
                      `"${STRUCTURE_SHEET_NAME}")`);
    }
    const values = Sheets.Spreadsheets.Values.get(file.id, `'${STRUCTURE_TAB_NAME}'!A1:Z`).values;
    const published = publishedAddresses(values);
    setJson(PROP_PUBLISHED, published);
    return published;
  } catch (err) {
    console.error(`Couldn't read which groups publish their recordings (${err}); using what ` +
                  'was read before.');
    return getJson(PROP_PUBLISHED, []);
  }
}

/** A tab's rows, whatever its layout: { headings, rows: [{ index (its
 * row's, counting the headings' as 0), values (by heading) }] }. */
function readRowsByHeading(bookId, name) {
  const values = Sheets.Spreadsheets.Values.get(bookId, `'${name}'`, {
    valueRenderOption: 'UNFORMATTED_VALUE', dateTimeRenderOption: 'SERIAL_NUMBER',
  }).values || [];
  const [headings = [], ...rows] = values;
  return {
    headings,
    rows: rows.map((r, i) => {
      const byHeading = {};
      headings.forEach((h, j) => { byHeading[h] = r[j] === undefined ? '' : r[j]; });
      return { index: i + 1, values: byHeading };
    }),
  };
}

/** A tab's rows below its headings, width columns wide (dates as serial
 * numbers), as the Sheets API reads them; [] if it has none. */
function readTab(bookId, name, width) {
  const range = `'${name}'!A2:${columnLetter(width - 1)}`;
  const resp = Sheets.Spreadsheets.Values.get(bookId, range, {
    valueRenderOption: 'UNFORMATTED_VALUE', dateTimeRenderOption: 'SERIAL_NUMBER',
  });
  return (resp.values || []).map(r => r.concat(Array(Math.max(0, width - r.length)).fill('')));
}

/** A recording with its share link and passcode, from Zoom's details of
 * that session's recording. */
function recordingDetails(m) {
  const d = zoomGet(`/meetings/${uuidPath(m.uuid)}/recordings`) || {};
  return Object.assign({}, m, {
    share_url: d.share_url || m.share_url,
    password: d.password !== undefined ? d.password : m.password,
    recording_play_passcode: d.recording_play_passcode || m.recording_play_passcode,
  });
}

/**
 * The tab rows go to, for a destination (a group's address, or COMMUNITY),
 * UNASSIGNED, or HELD: { book, name, headings, ids (the recording IDs it lists) },
 * making the sheet (and tab) if there's none, and laying out afresh one
 * whose headings are an earlier layout's (see tidyRecordingsTab).
 */
function recordingsTab(key, ctx) {
  if (ctx.sheets[key]) return ctx.sheets[key];
  const { owner, name, headings } = tabSpec(key);
  const found = findRecordingsBook(owner);
  const book = found ? openRecordingsBook(found.id) : createRecordingsBook(owner, ctx);
  if (book.tabs[name] === undefined) {
    const reply = Sheets.Spreadsheets.batchUpdate(
      { requests: [{ addSheet: { properties: { title: name } } }] }, book.id);
    book.tabs[name] = reply.replies[0].addSheet.properties.sheetId;
    layOutRecordingsTab(book, name, headings);
  } else {
    const first = (Sheets.Spreadsheets.Values.get(book.id, `'${name}'!1:1`).values || [[]])[0];
    if (first.join('|') !== headings.join('|')) tidyRecordingsTab(book, name, headings);
  }
  const ids = new Set(readTab(book.id, name, headings.length)
    .map(r => String(r[headings.length - 1])).filter(Boolean));
  ctx.sheets[key] = { book, name, headings, ids };
  return ctx.sheets[key];
}

/** The recurring meetings' titles on the group and community calendars
 * (see recurringTitleIndex), read once a run, when first needed. */
function recurringTitlesFor(ctx) {
  if (ctx.titles) return ctx.titles;
  const entries = [];
  for (const g of ctx.groups) {
    const dest = g.audience ? COMMUNITY : g.email;
    for (const title of recurringTitlesOn(g.calendarId)) entries.push({ title, dest });
  }
  ctx.titles = recurringTitleIndex(entries);
  return ctx.titles;
}

/** The titles of the recurring meetings on a calendar ([] if it can't be
 * read, logging why). */
function recurringTitlesOn(calendarId) {
  const titles = [];
  let pageToken;
  try {
    do {
      const resp = Calendar.Events.list(calendarId, {
        singleEvents: false, maxResults: 2500, pageToken,
        fields: 'nextPageToken,items(summary,recurrence,status)',
      });
      for (const e of resp.items || []) {
        if (e.recurrence && e.status !== 'cancelled' && e.summary) titles.push(e.summary);
      }
      pageToken = resp.nextPageToken;
    } while (pageToken);
  } catch (err) {
    console.error(`Couldn't read ${calendarId}'s recurring meetings: ${err}`);
  }
  return titles;
}

/** Put a listed recording's line back on its calendar event (see
 * addRecordingToEvent), for a row (values by heading): { event (what
 * happened), ref (see eventRef), eventUrl }. */
function relinkRecording(values, ctx) {
  const ref = rowEventRef(values, ctx);
  if (!ref) return { event: 'no event found', ref: null, eventUrl: null };
  const event = Calendar.Events.get(ref.calendarId, ref.eventId);
  const result = values.Recording
    ? addRecordingToEvent(event, { id: String(values['Recording ID']), url: String(values.Recording) }, ctx)
    : 'no share link';
  return { event: result, ref, eventUrl: event.htmlLink || null };
}

/**
 * Take a recording's line off its calendar event (ref: see eventRef), if
 * its organizer is a calendar this account owns, sending no email: the
 * recording is dropped from the event's RECORDINGS_PROPERTY, and the lines
 * at the top of its description written afresh from what's left (see
 * withRecordingLines). An event without that property (its lines written
 * before it was kept) loses all its "Recording:" lines. Returns what
 * happened, for the report.
 */
function removeRecordingFromEvent(ref, recId, ctx) {
  if (!ref || !ref.eventId) return 'no event found';
  if (!ctx.ownedCalendarIds.has(lower(ref.calendarId))) {
    return `organized by ${ref.calendarId}, so not changed`;
  }
  const current = Calendar.Events.get(ref.calendarId, ref.eventId);
  const own = (current.extendedProperties || {}).private || {};
  let linked = {};
  try {
    linked = JSON.parse(own[RECORDINGS_PROPERTY] || '{}') || {};
  } catch (err) {
    linked = {};
  }
  const known = Object.keys(linked).length > 0;
  if (known && !linked[recId]) return 'not linked';
  delete linked[recId];
  const description = withRecordingLines(current.description, Object.values(linked));
  if (!known && description === (current.description || '')) return 'not linked';
  Calendar.Events.patch({
    description,
    extendedProperties: { private: Object.assign({}, own,
                                                 { [RECORDINGS_PROPERTY]: JSON.stringify(linked) }) },
  }, ref.calendarId, ref.eventId, { sendUpdates: 'none' });
  console.log(`"${current.summary}": took its recording's link off.`);
  return 'link taken off';
}

/** Run by hand: forget how far the backfill (and its dry run) got, so the
 * next run starts again from BACKFILL_FROM. Recordings already listed
 * aren't listed again. */
function resetRecordingsBackfill() {
  setJson(PROP_BACKFILL, null);
  setJson(PROP_BACKFILL_DRY_RUN, null);
  console.log(`The recordings backfill will start again from ${BACKFILL_FROM}.`);
}

/** The calendar event a listed recording's line is on (see eventRef): from
 * its row's hidden columns (values by heading), or else (a row written
 * before they were kept) found again from Zoom's details of the
 * recording; null if none. */
function rowEventRef(values, ctx) {
  if (values['Event ID']) {
    return { calendarId: String(values['Event calendar']), eventId: String(values['Event ID']) };
  }
  const id = String(values['Recording ID'] || '');
  if (!id) return null;
  try {
    const d = zoomGet(`/meetings/${uuidPath(id)}/recordings`);
    if (!d) return null;
    const rec = recordingFromZoom(Object.assign({ uuid: id }, d), d.host_email || '');
    return eventRef(findRecordingEvent(rec, ctx), ctx);
  } catch (err) {
    console.error(`Couldn't find the event of recording ${id}: ${err}`);
    return null;
  }
}

/** A report item (see recordingsReport) for a listed recording's row
 * (values by heading), with more. */
function rowReportItem(values, more) {
  return Object.assign({
    title: String(values.Title || '(untitled)'), topic: '', host: String(values['Zoom user'] || ''),
    url: String(values.Recording || ''),
    when: typeof values.When === 'number' ? formatSerial(values.When) : String(values.When || ''),
    rule: '', unassigned: false, held: false, event: null, eventUrl: null,
  }, more);
}

/**
 * The backfill: steps through each month from BACKFILL_FROM, and each Zoom
 * user, handling the user's recordings (Zoom gives at most a month at a
 * time) as the hourly run does (see processRecording); saves its place
 * after each; stops after BACKFILL_RUN_MS, or at a list Zoom won't give, to be
 * run again. At the end of a run that changed anything, ALERT_EMAIL gets
 * the report (see sendRecordingsReport). With dryRun, only logs where each
 * would go (with its own place).
 */
function runBackfill(dryRun) {
  withLock(() => {
    const started = Date.now();
    const key = dryRun ? PROP_BACKFILL_DRY_RUN : PROP_BACKFILL;
    const progress = getJson(key, null) || { month: 0, user: 0, processed: 0, unassigned: 0 };
    if (progress.done) {
      console.log(`The ${dryRun ? 'dry run' : 'backfill'} is done; run resetRecordingsBackfill ` +
                  'to start it again.');
      return;
    }
    const ctx = newRecordingsContext(loadGroups());
    const months = monthWindows(BACKFILL_FROM, started);
    const users = zoomList('/users', 'users')
      .sort((a, b) => lower(a.email).localeCompare(lower(b.email)));
    let stopped = false;
    while (progress.month < months.length && !stopped) {
      const w = months[progress.month];
      while (progress.user < users.length) {
        if (Date.now() - started > BACKFILL_RUN_MS) {
          stopped = true;
          break;
        }
        const user = users[progress.user];
        let list;
        try {
          list = zoomList(`/users/${encodeURIComponent(user.id)}/recordings?from=${w.from}` +
                          `&to=${w.to}`, 'meetings');
        } catch (err) {
          // Stop here rather than skip them; the next run tries again.
          console.error(`Couldn't list ${user.email}'s recordings for ${w.month}: ${err}`);
          stopped = true;
          break;
        }
        const items = [];
        for (const m of list) {
          if (!recordingReady(m)) continue;
          try {
            const item = processRecording(m, user.email, ctx, { backfill: true, dryRun });
            if (item) items.push(item);
          } catch (err) {
            console.error(`Couldn't handle the recording of "${m.topic}" (${m.start_time}): ${err}`);
          }
        }
        if (!dryRun) {
          flushRecordingRows(ctx);
          ctx.report.push(...items);
          progress.processed += items.length;
          progress.unassigned += items.filter(i => i.unassigned).length;
        }
        progress.user++;
        setJson(key, progress);
      }
      if (!stopped) {
        progress.user = 0;
        progress.month++;
        setJson(key, progress);
      }
    }
    if (!stopped) progress.done = true;
    setJson(key, progress);

    if (dryRun) {
      const counts = Object.keys(ctx.counts).sort()
        .map(name => `  ${name}: ${ctx.counts[name]}`).join('\n');
      console.log(`This run's recordings, by sheet:\n${counts || '  none'}`);
    } else {
      sendRecordingsReport(ctx, true);
    }
    const where = progress.month < months.length ? months[progress.month].month : 'the end';
    console.log(stopped
      ? `Stopped at ${where}; run ${dryRun ? 'backfillRecordingsDryRun' : 'backfillRecordings'} ` +
        'again to carry on.'
      : `The ${dryRun ? 'dry run' : 'backfill'} is done.` +
        (dryRun ? '' : ` ${progress.processed} recording(s) processed, ${progress.unassigned} ` +
                       `of them on the ${UNASSIGNED_TAB} tab.`));
  });
}

/** Email ALERT_EMAIL the run's report (see recordingsReport), if it
 * processed any recording. */
function sendRecordingsReport(ctx, backfill) {
  if (!ctx.report.length) return;
  const message = recordingsReport(ctx.report, { alertEmail: ALERT_EMAIL, backfill });
  MailApp.sendEmail({ to: message.to, subject: message.subject, body: message.body,
                      htmlBody: textToHtml(message.body) });
  console.log(`Emailed the report on ${ctx.report.length} recording(s).`);
}

/**
 * Run by hand: makes what's published match the Circle Structure sheet's
 * Publish recordings column for every group (see syncPublishing),
 * emailing the report. The first run takes back what was published before
 * the column was read (every group starts unpublished); from then on, the
 * hourly run does it for each group whose setting changes. Run
 * syncPublishedRecordingsDryRun first to see what it would do.
 */
function syncPublishedRecordings() {
  withLock(() => {
    const ctx = newRecordingsContext(loadGroups());
    syncPublishing(ctx, { full: true });
    sendRecordingsReport(ctx, false);
  });
}

/** Run by hand: logs what syncPublishedRecordings would do, changing
 * nothing. */
function syncPublishedRecordingsDryRun() {
  withLock(() => {
    const ctx = newRecordingsContext(loadGroups());
    console.log(`Publishing: ${[...ctx.published].join(', ') || 'no group'}.`);
    syncPublishing(ctx, { full: true, dryRun: true });
  });
}

/**
 * Makes what's published match each group's Publish recordings setting
 * (ctx.published, from readPublished): a group publishing has its held
 * rows moved to its sheet (publishHeldRecordings); one not publishing has
 * its sheet's rows moved to the held sheet (holdGroupRecordings).
 * Community-wide calendars' admin groups are always published. With
 * opts.full, every group is checked (syncPublishedRecordings); otherwise
 * (hourly) only those whose setting changed since the last time, and
 * nothing at all until syncPublishedRecordings has been run once. A group
 * that fails is tried again next time. opts.dryRun only logs.
 */
function syncPublishing(ctx, opts) {
  const applied = getJson(PROP_PUBLISHING_APPLIED, null);
  if (!applied && !opts.full) return;
  const was = new Set(applied || []);
  const next = new Set(ctx.published);
  for (const g of ctx.groups) {
    if (g.audience) continue;
    const is = ctx.published.has(g.email);
    if (!opts.full && was.has(g.email) === is) continue;
    try {
      if (is) publishHeldRecordings(g, ctx, opts);
      else holdGroupRecordings(g, ctx, opts);
    } catch (err) {
      console.error(`Couldn't ${is ? 'publish' : 'hold'} ${g.name}'s recordings: ${err}`);
      if (was.has(g.email)) next.add(g.email);
      else next.delete(g.email);
    }
  }
  if (!opts.dryRun) setJson(PROP_PUBLISHING_APPLIED, [...next]);
}

/**
 * Every hour (from hourly): bring up to date what's published for each
 * group whose Publish recordings setting changed (see syncPublishing);
 * handle each finished recording of the last
 * RECORDINGS_LOOKBACK_DAYS days not handled yet (see processRecording);
 * move the Unassigned rows given a group; then, if any recording was
 * processed (or moved), email
 * ALERT_EMAIL the report. A recording that fails is tried again next hour.
 */
function syncRecordings(groups) {
  const ctx = newRecordingsContext(groups);
  try {
    syncPublishing(ctx, {});
  } catch (err) {
    console.error(`Couldn't bring the published recordings up to date: ${err}`);
  }
  const now = Date.now();
  const seen = getJson(PROP_RECORDINGS_SEEN, {});
  for (const id of Object.keys(seen)) if (seen[id] < now) delete seen[id];
  const from = isoDay(now - RECORDINGS_LOOKBACK_DAYS * DAY_MS);
  const to = isoDay(now + DAY_MS);
  for (const user of zoomList('/users', 'users')) {
    for (const m of userRecordings(user, from, to)) {
      if (seen[m.uuid] || !recordingReady(m)) continue;
      try {
        const item = processRecording(m, user.email, ctx, {});
        flushRecordingRows(ctx);
        if (item) ctx.report.push(item);
        seen[m.uuid] = now + RECORDINGS_SEEN_DAYS * DAY_MS;
      } catch (err) {
        console.error(`Couldn't handle the recording of "${m.topic}" (${m.start_time}): ${err}`);
        // It's all tried again next hour.
        ctx.rows = {};
      }
    }
  }
  setJson(PROP_RECORDINGS_SEEN, seen);
  applyUnassignedChoices(ctx);
  sendRecordingsReport(ctx, false);
}

/** Where a key's rows go (see recordingsTab): the sheet's owner (its Drive
 * property's value), and the tab's name and headings. */
function tabSpec(key) {
  if (key === UNASSIGNED) return { owner: COMMUNITY, name: UNASSIGNED_TAB, headings: UNASSIGNED_HEADINGS };
  if (key === HELD) return { owner: HELD, name: HELD_TAB, headings: HELD_HEADINGS };
  return { owner: key, name: RECORDINGS_TAB, headings: RECORDINGS_HEADINGS };
}

/**
 * Run by hand: brings every recordings sheet (each group's, the
 * community one with its Unassigned tab, and the held one) up to date (see
 * tidyRecordingsTab), logging what changed. The hourly run does the same
 * to a sheet it writes to, but only if its headings are out of date.
 */
function tidyRecordingSheets() {
  withLock(() => {
    const groups = loadGroups();
    const owners = [COMMUNITY, HELD].concat(groups.filter(g => !g.audience).map(g => g.email));
    let sheets = 0, dropped = 0;
    for (const owner of owners) {
      const found = findRecordingsBook(owner);
      if (!found) continue;
      const book = openRecordingsBook(found.id);
      for (const [name, headings] of [[RECORDINGS_TAB, RECORDINGS_HEADINGS],
                                      [UNASSIGNED_TAB, UNASSIGNED_HEADINGS],
                                      [HELD_TAB, HELD_HEADINGS]]) {
        if (book.tabs[name] === undefined) continue;
        dropped += tidyRecordingsTab(book, name, headings);
        sheets++;
      }
    }
    console.log(`Tidied ${sheets} tab(s); left out ${dropped} recording(s) under ` +
                `${MIN_RECORDING_MINUTES} minutes.`);
  });
}

/**
 * Lays out a recordings tab afresh under headings (see relayOutRows):
 * columns of an earlier layout (Passcode, Zoom topic) are dropped, rows of
 * recordings under MIN_RECORDING_MINUTES left out, and the formats and
 * widths set (see layOutRecordingsTab). A tab already up to date is only
 * reformatted. Returns how many rows were left out.
 */
function tidyRecordingsTab(book, name, headings) {
  const values = Sheets.Spreadsheets.Values.get(book.id, `'${name}'`, {
    valueRenderOption: 'UNFORMATTED_VALUE', dateTimeRenderOption: 'SERIAL_NUMBER',
  }).values || [];
  const [old = [], ...rows] = values;
  const out = relayOutRows(old.map(String), rows, headings, MIN_RECORDING_MINUTES);
  if (old.join('|') !== headings.join('|') || out.dropped) {
    Sheets.Spreadsheets.Values.clear({}, book.id, `'${name}'`);
    Sheets.Spreadsheets.Values.update({ values: [headings].concat(out.rows) }, book.id,
                                      `'${name}'!A1`, { valueInputOption: 'RAW' });
    console.log(`${book.url} ${name}: laid out afresh` +
                (out.dropped ? `, leaving out ${out.dropped} short recording(s).` : '.'));
  }
  layOutRecordingsTab(book, name, headings);
  return out.dropped;
}

/** A Zoom user's recordings from one day to another ('yyyy-MM-dd', at most
 * a month apart), for the hourly run; [] (logging why) if they can't be
 * read, as for a user with no cloud recording. */
function userRecordings(user, from, to) {
  try {
    return zoomList(`/users/${encodeURIComponent(user.id)}/recordings?from=${from}&to=${to}`,
                    'meetings');
  } catch (err) {
    console.error(`Couldn't list ${user.email}'s recordings from ${from} to ${to}: ${err}`);
    return [];
  }
}
