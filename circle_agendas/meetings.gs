/**
 * Meetings
 *
 * What the web app (web_app.gs) does to an agenda doc: add the circle's
 * next meeting, and, to a meeting, update its times or add an agenda item.
 *
 * Each meeting has a tab of its own, titled with its date, or, for a day's
 * second and later meetings, its date and start time (see
 * MEETING_TAB_TITLE_RE); newest first, after the first tab. It holds its
 * date, its "Time … Place …" line, and
 * its attendance, then one table (see meetingTable in build_template.gs):
 * a row of column headings; one row per item, in the columns COL names
 * (start time, duration in minutes, description, notes), and among them (just above Action Items Recap) the row of the
 * meeting's links; then the closing round; then the end time.
 *
 * A meeting is found by its ID, which is in its links' addresses. Adding a
 * meeting removes the links from the meetings that are over.
 *
 * Adding a meeting takes two runs, startNewMeeting and finishNewMeeting:
 * the first adds its tab with the Docs API, and DocumentApp, which builds
 * the meeting, doesn't see a tab added in the same run.
 *
 * Each returns {done, title, messages}: whether it changed the doc, a
 * heading for the page the web app shows, and anything the reader should
 * know, such as a duration that couldn't be read.
 *
 * Updating the times and adding an item both also bring the rest of the
 * meeting up to date (see updateMeetingDetails), with one read of the doc
 * and one change to it, shared with replacing a new item's tokens, as each
 * takes the reader's time.
 */

const NEW_ITEM_MINUTES = 5;
const PENDING_MEETING_SECONDS = 600;

// Adds a topic (with a Presenter dropdown, if the meeting has one, and
// bulleted lists), with a duration of NEW_ITEM_MINUTES, just above the links
// (or, without them, Action Items Recap, or the closing round), so the links
// stay just below the new item, and updates the times and the meeting's
// details, as updateTimes does.
function addItem(docId, meetingId) {
  const doc = DocumentApp.openById(docId);
  const found = findMeeting(doc, meetingId);
  if (!found) return notFound();
  const {table, tabId} = found;

  const closing = table.getNumRows() - 2;
  let at = linksRowIndex(table);
  for (let r = MEETING_HEADER_ROWS; r < closing && at < 0; r++) {
    if (table.getCell(r, COL.description).getText().trim().startsWith('Action Items Recap')) at = r;
  }
  if (at < 0) at = closing;
  const presenters = presenterDropdownId(meetingId);
  const hasPresenters = presenters in dropdownDefinitions(docId, tabId);
  // As many cells as the meeting's own columns (older meetings have fewer).
  const columns = table.getRow(0).getNumCells();
  const row = table.insertTableRow(at);
  for (let c = 0; c < columns; c++) row.appendTableCell();
  for (let c = 0; c < columns; c++) writeCell(row.getCell(c), [[]]);
  writeCell(row.getCell(COL.duration), [[[String(NEW_ITEM_MINUTES), MUTED]]]);
  padRow(row);
  writeCell(row.getCell(COL.description), topicLines(hasPresenters ? presenters : null));
  writeCell(row.getCell(COL.notes), [[[token('bullet')]]]);
  if (columns > COL.followUp) writeCell(row.getCell(COL.followUp), [[[token('bullet')]]]);
  shadeFollowUp(table, at);

  const messages = recalculate(table);
  doc.saveAndClose();
  messages.push(...updateMeetingDetails(docId, meetingId, tabId));
  return {done: true, title: 'Item added', messages};
}

// The rest of startNewMeeting, once it's found the meeting to add (event,
// on date at startText) and its tab's title and place (index, after the tab
// of previous, the meeting before it, or null): adds the tab, and keeps
// what finishNewMeeting needs.
function addMeetingTab(docId, circle,
  {event, following, date, startText, title, index, previous}) {
  const start = new Date(event.start.dateTime);
  const end = new Date(event.end.dateTime);
  const details = {
    date,
    title,
    start: startText,
    hours: formatHours((end - start) / 60000),
    place: circle.zoomUrl,
    circleEmail: circle.email,
    circleName: circle.name,
    attendees: circleMemberNames(circle),
    next: following ? Utilities.formatDate(new Date(following.start.dateTime), TIME_ZONE,
      'EEE yyyy-MM-dd, h:mm a') : 'not on the calendar yet',
  };
  if (previous) {
    details.previousTabId = previous.tabId;
    details.previousUrl = tabUrl(docId, details.previousTabId);
  }

  const reply = Docs.Documents.batchUpdate({requests: [{addDocumentTab: {
    tabProperties: {title: details.title, index},
  }}]}, docId);
  details.tabId = reply.replies[0].addDocumentTab.tabProperties.tabId;
  details.docId = docId;
  const key = 'newMeeting:' + Utilities.getUuid();
  CacheService.getScriptCache().put(key, JSON.stringify(details), PENDING_MEETING_SECONDS);
  return {pending: key, when: details.title};
}

// Every tab in a doc, child tabs included.
function allTabs(doc) {
  const flatten = tabs => tabs.flatMap(tab => [tab, ...flatten(tab.getChildTabs())]);
  return flatten(doc.getTabs());
}

// The requests that bring a meeting's "✉ Announce agenda" link (see
// announceUrl) up to date with date and the Zoom room linked in the "Time …
// Duration … Place …" line of its tab's Docs API content; none if it's up
// to date already, or the meeting has no such link, or one that can't be
// read. The circle's email address and name are the link's own, which
// "+ New meeting" looked up: looking them up again takes several Drive calls.
function announceLinkRequests(docId, tabId, content, table, date) {
  const linkOf = pe => (pe.textRun && (pe.textRun.textStyle || {}).link || {}).url;
  const runs = [];
  walkParagraphs([table], para => {
    runs.push(...(para.elements || []).filter(pe => isAnnounceUrl(linkOf(pe))));
  });
  const recipient = runs.length ? announceRecipient(linkOf(runs[0])) : null;
  if (!recipient) return [];
  const timeLine = apiTimeLine(content);
  const zoom = ((timeLine && timeLine.elements) || []).map(linkOf)
    .find(link => /zoom\.us\//.test(link || ''));
  const url = announceUrl({...recipient, date, zoomUrl: zoom || null, agendaUrl: tabUrl(docId, tabId)});
  return runs.filter(pe => linkOf(pe) !== url).map(pe => ({updateTextStyle: {
    range: {startIndex: pe.startIndex, endIndex: pe.endIndex, tabId},
    textStyle: {link: {url}}, fields: 'link'}}));
}

// The "Time … Duration … Place …" line above a meeting's table, from its
// tab's Docs API content: its paragraph, or null.
function apiTimeLine(content) {
  const line = (content || []).find(se => se.paragraph && /^\s*Time\b/.test(paraText(se.paragraph)));
  return line ? line.paragraph : null;
}

// The text of the "Time … Duration … Place …" line above a meeting's table,
// from its tab's Docs API content, or ''.
function apiTimeLineText(content) {
  const line = apiTimeLine(content);
  return line ? paraText(line) : '';
}

// The text of each non-empty paragraph and list item in a table cell, from
// its child at index `from` (1 skips a heading such as "Action Items Recap").
function cellItems(cell, from) {
  const items = [];
  for (let i = from; i < cell.getNumChildren(); i++) {
    const el = cell.getChild(i);
    const type = el.getType();
    if (type === DocumentApp.ElementType.LIST_ITEM || type === DocumentApp.ElementType.PARAGRAPH) {
      const text = el.getText().trim();
      if (text) items.push(text);
    }
  }
  return items;
}

// A tab's dropdowns' lists of choices, by ID (each tab has its own).
function dropdownDefinitions(docId, tabId) {
  const tab = apiDoc(docId, {includeTabsContent: true}).tabs
    .find(t => t.tabProperties.tabId === tabId);
  return (tab && tab.documentTab.dropdownDefinitions) || {};
}

// The meeting with this ID, in any tab: {table, tabId}, or null.
function findMeeting(doc, meetingId) {
  for (const tab of allTabs(doc)) {
    const table = meetingTableIn(tab.asDocumentTab().getBody());
    if (table && meetingIdOf(table) === meetingId) return {table, tabId: tab.getId()};
  }
  return null;
}

// The second run: builds the meeting in the tab startNewMeeting added, and
// removes the links from the meetings that are over.
function finishNewMeeting(key) {
  const cached = CacheService.getScriptCache().get(key);
  if (!cached) {
    return {done: false, title: 'Meeting not finished', messages: [
      'Its details were lost, so its tab was left empty. Delete the tab, and click ' +
      '"+ New meeting" again.']};
  }
  const details = JSON.parse(cached);
  const docId = details.docId;
  const doc = DocumentApp.openById(docId);
  const tab = doc.getTab(details.tabId);
  if (!tab) {
    return {done: false, title: 'Meeting not finished', messages: [
      'Its tab wasn\'t ready yet. Delete the empty tab titled ' + (details.title || details.date) +
      ', and click ' +
      '"+ New meeting" again.']};
  }
  if (details.previousTabId) {
    const previousTab = doc.getTab(details.previousTabId);
    const previous = previousTab && meetingTableIn(previousTab.asDocumentTab().getBody());
    if (previous) {
      details.carryOver = carryOverItems(recapItems(previous), followUpItems(previous));
    }
  }
  details.facilitator = roleHolder(docId, 'Facilitator');
  details.secretary = roleHolder(docId, 'Secretary');
  details.roleOptions = roleChoices(details.attendees, [details.facilitator, details.secretary]);
  const body = tab.asDocumentTab().getBody();
  const leftover = body.getChild(0);
  const meetingId = meetingTable(body, docId, details);
  body.appendParagraph('');
  leftover.removeFromParent();

  // The meetings that are over lose their links.
  for (const other of allTabs(doc)) {
    if (other.getId() === details.tabId) continue;
    const otherBody = other.asDocumentTab().getBody();
    const table = meetingTableIn(otherBody);
    const links = table ? linksRowIndex(table) : -1;
    const end = meetingEnd(other.getTitle(), timeLineText(otherBody));
    if (links >= 0 && end !== null && end < Date.now()) table.removeRow(links);
  }
  doc.saveAndClose();

  Docs.Documents.batchUpdate({requests: [
    roleDropdownRequest(meetingRolesDropdownId(meetingId), details.roleOptions, details.tabId),
    ...(details.attendees.length
      ? [presenterDropdownRequest(meetingId, details.attendees, details.tabId)] : []),
  ]}, docId);
  replaceTokens(docId, details.tabId);
  finishMeeting(docId, meetingId, details.tabId);
  // The members just read keep the Roles table's choices up to date too.
  try {
    updateRoleDropdowns(docId, details.attendees);
  } catch (e) {
    console.error('Couldn\'t update the Roles choices: ' + e.message);
  }
  CacheService.getScriptCache().remove(key);
  return {done: true, title: 'Meeting added', messages: [
    'Added the meeting on ' + details.date + ' at ' + details.start + ', in a tab of its own ' +
    'at the left, titled with its date.']};
}

// A doc's first tab, from the Docs API: {content, dropdownDefinitions}.
function firstApiTab(docId) {
  const tab = apiDoc(docId, {includeTabsContent: true}).tabs[0].documentTab;
  return {content: tab.body.content || [], dropdownDefinitions: tab.dropdownDefinitions || {}};
}

// Each non-empty item in a meeting's Follow-up column, row by row, as
// {topic, text}: topic, its row's title (see followUpTopic), and text, the
// item's (none in a meeting added before there was a Follow-up column, or
// in a row, such as the links', with fewer cells).
function followUpItems(table) {
  const titles = [...AGENDA.map(item => item.title), CLOSING_ROUND.title, ADMIN_TITLE]
    .filter(Boolean);
  const items = [];
  for (let r = MEETING_HEADER_ROWS; r < table.getNumRows(); r++) {
    const row = table.getRow(r);
    if (row.getNumCells() <= COL.followUp) continue;
    const texts = cellItems(row.getCell(COL.followUp), 0);
    if (!texts.length) continue;
    const topic = followUpTopic(row.getCell(COL.description).getText().split('\n')[0], titles);
    items.push(...texts.map(text => ({topic, text})));
  }
  return items;
}

// Whether an item's row is blank, apart from the start time recalculate
// may have given it: a row someone inserted and hasn't filled in, or emptied.
function isBlankRow(table, r) {
  for (let c = 0; c < table.getRow(r).getNumCells(); c++) {
    if (c !== COL.time && table.getCell(r, c).getText().trim()) return false;
  }
  return true;
}

function isMeetingTable(table) {
  if (table.getNumRows() <= MEETING_HEADER_ROWS) return false;
  const row = table.getRow(MEETING_HEADER_ROWS - 1);
  return row.getNumCells() > COL.notes &&
    row.getCell(COL.description).getText().trim() === MEETING_HEADINGS[COL.description];
}

// The first line with any text in an item's description, shortened; or ''.
function itemTitle(table, r) {
  return snippet(table.getCell(r, COL.description).getText().trim().split('\n')[0], 40);
}

// The meeting ID in a link in a cell, or null.
function linkedMeetingId(cell) {
  const text = cell.editAsText();
  for (const i of text.getTextAttributeIndices()) {
    const id = meetingIdFromUrl(text.getLinkUrl(i));
    if (id) return id;
  }
  return null;
}

// The index of the row holding a meeting's links, or -1.
function linksRowIndex(table) {
  for (let r = MEETING_HEADER_ROWS; r < table.getNumRows(); r++) {
    if (table.getRow(r).getNumCells() > COL.description &&
        linkedMeetingId(table.getCell(r, COL.description))) {
      return r;
    }
  }
  return -1;
}

// The requests that give each bulleted or numbered paragraph in a meeting's
// table (from the Docs API) the indents of its nesting level (see
// listIndents), as Docs gives a nested one its list's own, wider, indent.
// The attendance checklist, outside the table, keeps Docs' own.
function listIndentRequests(table, tabId) {
  const paragraphs = [];
  walkParagraphs([table], para => {
    const elements = para.elements || [];
    if (!para.bullet || !elements.length) return;
    const style = para.paragraphStyle || {};
    paragraphs.push({
      start: elements[0].startIndex, end: elements[elements.length - 1].endIndex,
      level: para.bullet.nestingLevel || 0,
      firstLine: style.indentFirstLine && style.indentFirstLine.magnitude,
      indentStart: style.indentStart && style.indentStart.magnitude,
    });
  });
  return listIndentFixes(paragraphs).map(f => ({updateParagraphStyle: {
    range: {startIndex: f.start, endIndex: f.end, tabId},
    paragraphStyle: {
      indentFirstLine: {magnitude: f.firstLine, unit: 'PT'},
      indentStart: {magnitude: f.indentStart, unit: 'PT'},
    }, fields: 'indentFirstLine,indentStart'}}));
}

// When a meeting ends (milliseconds since 1970), from its tab's title (its
// date) and the text of its "Time … Duration … " line; null if they can't
// be read.
function meetingEnd(title, line) {
  const date = meetingTabDate(title);
  if (!date) return null;
  const start = parseTime(headerTimeText(line));
  const length = parseHours(headerHoursText(line));
  if (start === null || length === null) return null;
  return Utilities.parseDate(date, TIME_ZONE, 'yyyy-MM-dd').getTime() + (start + length) * 60000;
}

// The ID in a meeting table's links, or null if the table isn't a meeting.
function meetingIdOf(table) {
  const r = linksRowIndex(table);
  return r < 0 ? null : linkedMeetingId(table.getCell(r, COL.description));
}

// The first meeting table (one with links, or with the column headings) in
// a body, or null.
function meetingTableIn(body) {
  for (let i = 0; i < body.getNumChildren(); i++) {
    const el = body.getChild(i);
    if (el.getType() !== DocumentApp.ElementType.TABLE) continue;
    const table = el.asTable();
    if (meetingIdOf(table) || isMeetingTable(table)) return table;
  }
  return null;
}

// The new title of a meeting's tab (one of tabs, from the Docs API), from
// the date in its date chip, and, if its title has a start time, or another
// meeting tab already has its new date, the start in its "Time …" line (see
// retitledMeetingTab); or null if it keeps its title.
function movedTabTitle(tabs, tab) {
  const content = tab.documentTab.body.content;
  let date = null;
  walkParagraphs(content, para => {
    for (const pe of para.elements || []) {
      if (!date && pe.dateElement) date = chipDate(pe.dateElement);
    }
  });
  const start = parseTime(headerTimeText(apiTimeLineText(content)));
  const others = tabs.filter(t => t !== tab).map(t => t.tabProperties.title);
  return retitledMeetingTab(tab.tabProperties.title, date, start, others);
}

function newMeetingId() {
  return Utilities.getUuid().replace(/-/g, '').slice(0, 12);
}

function notFound() {
  return {done: false, title: 'Meeting not found', messages: [
    'This meeting isn\'t in the doc any more, or the row holding its links was changed.']};
}

// Rewrites each item's start time, the closing round's duration, and the end
// time, from the meeting's start time and length and the other items'
// durations. A duration that can't be read is shown in red and counted as
// 0; one that's missing is counted as 0; a blank row is left out, with no
// start time. Returns what the reader should know.
function recalculate(table) {
  const messages = [];
  const timeLine = timeLineText(table.getParent());
  const startText = headerTimeText(timeLine);
  const start = parseTime(startText);
  if (start === null) {
    return ['Couldn\'t read the start time "' + startText + '" after "Time"; ' +
      'nothing was changed. Write it like 19:30 or 7:30 pm.'];
  }
  const lengthText = headerHoursText(timeLine);
  const total = parseHours(lengthText);
  if (total === null) {
    return ['Couldn\'t read the meeting\'s Duration "' + lengthText + '"; ' +
      'nothing was changed. Write it like 1.5 or 1:30.'];
  }

  const last = table.getNumRows() - 1;
  const closing = last - 1;
  const links = linksRowIndex(table);
  const itemRows = [];
  for (let r = MEETING_HEADER_ROWS; r < closing; r++) {
    if (r === links) continue;
    if (!isBlankRow(table, r)) itemRows.push(r);
    else if (table.getCell(r, COL.time).getText()) writeMuted(table.getCell(r, COL.time), '');
  }
  const durations = [];
  for (const r of itemRows) {
    const cell = table.getCell(r, COL.duration);
    const text = cell.getText().trim();
    const minutes = parseMinutes(text);
    if (minutes === null) {
      const title = itemTitle(table, r);
      const item = title ? '"' + title + '"' : 'the untitled item in row ' + (r + 1) + ' of the table';
      messages.push(text
        ? 'Couldn\'t read the duration "' + text + '" of ' + item +
          ', so it was counted as 0 and shown in red. Write it as a number of minutes.'
        : 'There\'s no duration for ' + item +
          ', so it was counted as 0. Write one as a number of minutes.');
    }
    if (text) cell.editAsText().setForegroundColor(minutes === null ? PROBLEM_COLOR : COLOR.muted);
    durations.push(minutes || 0);
  }

  const times = scheduleTimes(start, durations, total);
  times.starts.forEach((t, i) => writeMuted(table.getCell(itemRows[i], COL.time), formatTime(t)));
  writeMuted(table.getCell(closing, COL.time), formatTime(times.closingStart));
  const noTimeLeft = times.closingMinutes <= 0;
  writeMuted(table.getCell(closing, COL.duration), String(times.closingMinutes),
    {[A.ITALIC]: true, [A.FOREGROUND_COLOR]: noTimeLeft ? PROBLEM_COLOR : COLOR.muted});
  writeMuted(table.getCell(last, COL.time), formatTime(times.end));
  if (times.closingMinutes < 0) {
    messages.push('The items before the closing round run ' + -times.closingMinutes +
      ' minutes past the end of the meeting, so its duration is negative.');
  } else if (noTimeLeft) {
    messages.push('The items before the closing round take the whole meeting, so it has ' +
      'no time left.');
  }
  return messages;
}

// The text of each non-empty item under a meeting's Action Items Recap.
// (Only the text: Accountability makes each a checklist item.)
function recapItems(table) {
  for (let r = MEETING_HEADER_ROWS; r < table.getNumRows(); r++) {
    const cell = table.getCell(r, COL.description);
    if (!cell.getText().trim().startsWith('Action Items Recap')) continue;
    return cellItems(cell, 1);
  }
  return [];
}

// Who holds a role, from the Circle Info tab's Roles table: the choice in
// its Name dropdown (or, in docs built before it had one, the cell's text),
// or '' if none has been chosen.
function roleHolder(docId, role) {
  const tab = firstApiTab(docId);
  return roleHolderIn(tab.content, role, tab.dropdownDefinitions);
}

// roleHolder, from the Circle Info tab's Docs API content.
// A dropdown's choice is read from its list (definitions, the tab's
// dropdownDefinitions), which has its current name: the chip's own copy of
// the name can be out of date after the list's choices are renamed (as
// updatedRoleChoices renames "Ada L." to "Ada L").
function roleHolderIn(content, role, definitions) {
  for (const se of content) {
    if (!se.table) continue;
    for (const row of se.table.tableRows) {
      const cells = row.tableCells;
      if (cells.length < 2 || !apiCellText(cells[0]).trim().startsWith(role + ' (')) continue;
      let chosen = null;
      walkParagraphs(cells[1].content, para => {
        for (const pe of para.elements || []) {
          const props = pe.dropdown && pe.dropdown.dropdownProperties;
          if (chosen === null && props) {
            const list = (definitions || {})[props.dropdownDefinitionId];
            const option = list && ((list.dropdownDefinitionProperties || {}).options || [])
              .find(o => o.optionId === props.selectedOptionId);
            chosen = props.selectedOptionId === ROLE_PLACEHOLDER_ID ? ''
              : (option ? option.displayValue : props.displayValue) || '';
          }
        }
      });
      return chosen === null ? apiCellText(cells[1]).trim() : chosen;
    }
  }
  return '';
}

// The first of the two runs that add the circle's next meeting: the first
// timed event on the circle's calendar that hasn't ended (one under way
// counts). Only that one: if a tab with its date holds a meeting that isn't
// over (by its Time and Duration), it adds nothing and says so, so the
// meeting after can only be added once it's over; but once that meeting is
// over, another meeting on its date gets a tab of its own, titled with its
// date and start time (see newMeetingPlan). Adds the meeting's tab (among
// the meeting tabs, in order), and keeps what the second run needs for
// PENDING_MEETING_SECONDS; returns {pending: key} for finishNewMeeting, or
// a result saying why it didn't.
//
// The meeting's date, start, and length come from the event; its Place is
// the circle's Zoom room; its attendance list is the circle's members; its
// Administrative matters link the previous meeting's tab (its minutes) and
// give the event after as the next meeting; and the
// items of the previous meeting's Action Items Recap, then those of its
// Follow-up column (each after its row's topic title), are copied to its
// Action Items Accountability (see carryOverItems; the previous meeting is the newest one before it:
// see newMeetingPlan). The Circle Info tab's Roles dropdowns get the
// members as their choices (see updateRoleDropdowns).
function startNewMeeting(docId) {
  const circle = circleForDoc(docId);
  if (!circle) {
    return {done: false, title: 'Circle not found', messages: [
      'This doc isn\'t in a circle\'s Drive folder, so there\'s no calendar to take the ' +
      'meeting from. Move it into the circle\'s folder and try again.']};
  }
  if (!circle.calendarId) {
    return {done: false, title: 'No calendar', messages: [
      circle.name + ' has no calendar yet; ask the Technology Circle to set one up.']};
  }

  // The calendar's events are those ending after now, so one under way is
  // the next meeting.
  const now = new Date();
  const [event, following] = nextEvents(circle, now, 2);
  if (!event) {
    return {done: false, title: 'No meeting to add', messages: [
      'There\'s no meeting coming up on ' + circle.name + '\'s calendar. ' +
      'Add it to the calendar first. (All-day events, and events marked [no agenda], ' +
      'don\'t count.)']};
  }
  const start = new Date(event.start.dateTime);
  const date = Utilities.formatDate(start, TIME_ZONE, 'yyyy-MM-dd');
  const startText = Utilities.formatDate(start, TIME_ZONE, 'h:mm a');

  // (Two clicks at once can't both add the tab: the web app's runLocked
  // handles one click at a time, so the second finds the first's tab.)
  const api = apiDoc(docId, {includeTabsContent: true});
  const meetingTabs = api.tabs.filter(t => meetingTabDate(t.tabProperties.title))
    .map(t => {
      const content = t.documentTab.body.content || [];
      const line = apiTimeLineText(content);
      return {title: t.tabProperties.title, tabId: t.tabProperties.tabId,
        built: content.some(se => se.table), start: parseTime(headerTimeText(line)),
        end: meetingEnd(t.tabProperties.title, line)};
    });
  const plan = newMeetingPlan(meetingTabs,
    {date, startText, start: parseTime(startText), now: now.getTime()});
  if (plan.existing) {
    const tab = plan.existing.title;
    return {done: false,
      title: plan.why === 'notOver' ? 'Meeting not over yet' : 'Meeting already added',
      messages: [{
      same: 'The next meeting, on ' + date + ' at ' + startText + ', is already in the tab ' +
        'titled ' + tab + '. The meeting after it can be added once it\'s over.',
      notOver: 'The meeting in the tab titled ' + tab + ' isn\'t over yet, by the Time and ' +
        'Duration at its top. The next meeting on the calendar, on ' + date + ' at ' +
        startText + ', can be added once it is.',
      unreadable: 'The tab titled ' + tab + ' has a meeting on ' + date + ', but the Time or ' +
        'Duration at its top can\'t be read, so it isn\'t clear whether it\'s the next ' +
        'meeting on the calendar (at ' + startText + ') or an earlier one that\'s over. If ' +
        'it\'s an earlier one, correct its Time and Duration, and click "+ New meeting" again.',
      empty: 'The next meeting, on ' + date + ', is being added, or adding it didn\'t finish: ' +
        'its tab, titled ' + tab + ', is empty. If it\'s still empty in a minute, delete ' +
        'it, and click "+ New meeting" again.',
    }[plan.why]]};
  }
  // Meeting tabs go after the others (Circle, Backlog), newest first.
  const index = api.tabs.length - meetingTabs.length + plan.later;
  return addMeetingTab(docId, circle, {event, following, date, startText, title: plan.title,
    index, previous: plan.previous});
}

function tabUrl(docId, tabId) {
  return 'https://docs.google.com/document/d/' + docId + '/edit?tab=' + tabId;
}

// The text of the "Time … Duration … Place …" line above a
// meeting's table, in the body (its tab's) that holds it, or ''.
function timeLineText(body) {
  for (let i = 0; i < body.getNumChildren(); i++) {
    const el = body.getChild(i);
    if (el.getType() !== DocumentApp.ElementType.PARAGRAPH) continue;
    const text = el.asParagraph().getText();
    if (/^\s*Time\b/.test(text)) return text;
  }
  return '';
}

// Brings the rest of a meeting up to date, once DocumentApp has saved its
// times: replaces its tab's tokens, if any (a new item's), retitles the tab
// if its date chip has been changed (see movedTabTitle), lines up its
// table's lists (see listIndentRequests), and rewrites its "✉ Announce
// agenda" link (see announceLinkRequests), all in one change. Returns what
// the reader should know.
function updateMeetingDetails(docId, meetingId, tabId) {
  let title = null;
  const error = replaceTokens(docId, tabId, doc => {
    const tab = doc.tabs.find(t => t.tabProperties.tabId === tabId);
    const content = tab.documentTab.body.content;
    title = movedTabTitle(doc.tabs, tab);
    const requests = title ? [{updateDocumentTabProperties: {
      tabProperties: {tabId, title}, fields: 'title'}}] : [];
    const table = content.find(se => se.table && apiMeetingId(se) === meetingId);
    if (table) {
      requests.push(...listIndentRequests(table, tabId), ...announceLinkRequests(
        docId, tabId, content, table, meetingTabDate(title || tab.tabProperties.title)));
    }
    return requests;
  });
  if (error) {
    return ['Couldn\'t update the tab\'s title, the lists\' indents, and the "' + ANNOUNCE_LABEL +
      '" link: ' + error.message];
  }
  return title ? ['The meeting\'s tab is now titled ' + title + '.'] : [];
}

// Updates a meeting's times, and its details (see updateMeetingDetails).
function updateTimes(docId, meetingId) {
  const doc = DocumentApp.openById(docId);
  const found = findMeeting(doc, meetingId);
  if (!found) return notFound();
  const messages = recalculate(found.table);
  doc.saveAndClose();
  messages.push(...updateMeetingDetails(docId, meetingId, found.tabId));
  return {done: true, title: 'Times updated', messages};
}

function writeMuted(cell, text, extra) {
  writeCell(cell, [[[text, {...MUTED, ...extra}]]]);
}
