/**
 * Continue Topics
 *
 * Each topic in a meeting ends with a grey "Continue at next meeting:"
 * line and a dropdown, No or Yes (CONTINUE_LABEL). Setting it to Yes, as
 * in the meeting, marks the topic to be carried over to the next meeting:
 * carryContinuedTopics copies each topic marked Yes, in any meeting before
 * a meeting, to that meeting, when it's added ("+ New meeting"), or when
 * its "⇣ Add continued topics" or "↻ Update times" link is clicked (for a
 * topic marked once the meeting was already added, or from further back).
 * A topic carried over loses its dropdown: its line becomes "→ Continued
 * on Sat Dec 27", linking the meeting it went to, so it's carried over
 * only once. The copy has a "↩ Continued from Dec 6" line under its title,
 * linking the meeting it came from, and a dropdown of its own, set to No;
 * its Notes and Follow-up start empty (Follow-up items already reach the
 * next meeting's Action Items Accountability).
 *
 * A dropdown's choice can be read only through the Docs API, and a topic
 * copied only through DocumentApp, so a topic is found by its meeting's
 * tab and its row in the meeting's table, which both see alike.
 *
 * Each meeting's tab has its own list of the dropdown's choices
 * (continueDropdownId), as each tab's dropdowns need.
 *
 * The topics of meetings added before there were such dropdowns get one
 * from addContinueDropdownsToCircleDocs, run once by hand
 * (countMissingContinueDropdowns says first how many each doc would get;
 * tryAddContinueDropdownsOnCopy tries it on a copy of a circle's doc), or,
 * one meeting at a time, from "↻ Update times". tryAddContinuedTopics and
 * tryAddContinueDropdowns try them on the latest preview. See "Continuing
 * a topic" in README.md.
 */

// The IDs of the dropdown's two choices.
const CONTINUE_NO_ID = 'dropdownItem.no';
const CONTINUE_YES_ID = 'dropdownItem.yes';

// Gives each topic (see topicRowIndices) in each meeting in a doc (or only
// in the tab onlyTabId) that has neither a "Continue at next meeting"
// dropdown nor a "→ Continued on …" line a dropdown, set to No; with
// dryRun, changes nothing. Returns how many it gave (or would give) one.
function addContinueDropdowns(docId, onlyTabId, dryRun) {
  // Each tab's list of the dropdown's choices, or the ID of a new one.
  const ids = {};
  const lacking = {};
  for (const t of apiDoc(docId, {includeTabsContent: true}).tabs) {
    const tabId = t.tabProperties.tabId;
    ids[tabId] = continueDropdownIdIn(t.documentTab.dropdownDefinitions);
    if (!ids[tabId]) {
      ids[tabId] = continueDropdownId(newMeetingId());
      lacking[tabId] = true;
    }
  }
  const doc = DocumentApp.openById(docId);
  const changed = [];
  let added = 0;
  for (const tab of allTabs(doc)) {
    const tabId = tab.getId();
    if ((onlyTabId && tabId !== onlyTabId) || !ids[tabId]) continue;
    const table = meetingTableIn(tab.asDocumentTab().getBody());
    const n = table ? addContinueDropdownsToTable(table, ids[tabId], dryRun) : 0;
    if (n) {
      added += n;
      changed.push(tabId);
    }
  }
  if (!added || dryRun) return added;
  doc.saveAndClose();
  for (const tabId of changed) {
    if (lacking[tabId]) {
      Docs.Documents.batchUpdate({requests: [continueDropdownRequest(ids[tabId], tabId)]}, docId);
    }
    replaceTokens(docId, tabId);
  }
  return added;
}

// Run once by hand, in the editor, after deploying the web app's new
// version: gives the topics in every circle's doc their "Continue at next
// meeting" dropdowns (see addContinueDropdowns), and logs how many each
// doc's got. Safe to run again (if it runs out of time, say): a topic that
// has one is passed over.
function addContinueDropdownsToCircleDocs() {
  let total = 0;
  for (const file of builtCircleDocs()) {
    try {
      const added = addContinueDropdowns(file.id);
      total += added;
      if (added) Logger.log(file.name + ': gave ' + added + ' topics a dropdown');
    } catch (e) {
      Logger.log(file.name + ': couldn\'t add dropdowns: ' + e.message);
    }
  }
  Logger.log('Gave ' + total + ' topics in all a dropdown.');
}

// addContinueDropdowns, in one meeting's table (in a doc DocumentApp has
// open, which the caller saves; it then replaces the tokens), with the
// dropdown's list of choices continueId.
function addContinueDropdownsToTable(table, continueId, dryRun) {
  const links = linksRowIndex(table);
  const closing = table.getNumRows() - 2;
  const texts = [];
  for (let r = MEETING_HEADER_ROWS; r < closing; r++) {
    texts.push(r === links || table.getRow(r).getNumCells() <= COL.description
      ? null : table.getCell(r, COL.description).getText());
  }
  let added = 0;
  for (const i of topicRowIndices(texts)) {
    const cell = table.getCell(MEETING_HEADER_ROWS + i, COL.description);
    if (hasContinueLine(cell)) continue;
    added++;
    if (!dryRun) writeRuns(cell.appendParagraph(''), continueRuns(continueId));
  }
  return added;
}

// The web app's "⇣ Add continued topics" action: brings in the topics
// marked to continue in the meetings before this one (see
// carryContinuedTopics).
function addContinuedTopics(docId, meetingId) {
  const found = findMeeting(DocumentApp.openById(docId), meetingId);
  if (!found) return notFound();
  const result = carryContinuedTopics(docId, found.tabId);
  if (!result.carried) {
    return {done: false, title: 'No topics to add', messages: [
      'No topic in an earlier meeting has "' + CONTINUE_LABEL.trim() + '" set to Yes. ' +
      'Set it to Yes on each topic to continue, and click "' + CARRY_LABEL + '" again.',
      ...result.messages]};
  }
  return {done: true, title: result.carried === 1 ? 'Topic added' : 'Topics added',
    messages: result.messages};
}

// Whether a Docs API table cell's "Continue at next meeting" dropdown is
// set to Yes.
function apiMarkedToContinue(cell) {
  let yes = false;
  walkParagraphs(cell.content, para => {
    for (const pe of para.elements || []) {
      const props = pe.dropdown && pe.dropdown.dropdownProperties;
      if (props && isContinueDropdownId(props.dropdownDefinitionId) &&
          (props.selectedOptionId === CONTINUE_YES_ID || props.displayValue === 'Yes')) {
        yes = true;
      }
    }
  });
  return yes;
}

// The meeting table in a tab's Docs API content (as meetingTableIn finds
// it with DocumentApp: the first with a meeting's links, or with the
// column headings), or null.
function apiMeetingTable(content) {
  for (const se of content || []) {
    if (!se.table) continue;
    if (apiMeetingId(se)) return se;
    const rows = se.table.tableRows || [];
    const cells = rows.length > MEETING_HEADER_ROWS
      ? rows[MEETING_HEADER_ROWS - 1].tableCells : [];
    if (cells.length > COL.notes &&
        apiCellText(cells[COL.description]).trim() === MEETING_HEADINGS[COL.description]) {
      return se;
    }
  }
  return null;
}

// The Presenter dropdown in a Docs API table cell: {index, name}, the
// index in the cell's content of the paragraph it's in, and the name
// chosen ('' for the "Presenter" default); or null if it has none. (A
// choice's name is read from the tab's list, definitions, as roleHolderIn
// does.)
function apiPresenter(cell, definitions) {
  const content = cell.content || [];
  for (let i = 0; i < content.length; i++) {
    for (const pe of (content[i].paragraph || {}).elements || []) {
      const props = pe.dropdown && pe.dropdown.dropdownProperties;
      if (!props || !isPresenterDropdownId(props.dropdownDefinitionId)) continue;
      if (props.selectedOptionId === PRESENTER_PLACEHOLDER_ID) return {index: i, name: ''};
      const list = (definitions || {})[props.dropdownDefinitionId];
      const option = list && ((list.dropdownDefinitionProperties || {}).options || [])
        .find(o => o.optionId === props.selectedOptionId);
      return {index: i, name: (option ? option.displayValue : props.displayValue) || ''};
    }
  }
  return null;
}

// Copies each topic marked to continue (its dropdown set to Yes) in the
// meetings before the one in the tab targetTabId (see carrySources), oldest
// first, to that meeting: each in place of its first topic that no one has
// used (see isUnusedTopic, with no Presenter chosen), or, if it has none
// left, just above its links (see newItemIndex). A copy keeps the
// Description (but for its grey lines, which it gets anew; see
// copyDescription) and the duration; its Presenter dropdown becomes this
// meeting's, showing the same name (or "Presenter", with the name after it,
// if the name isn't among its choices). Then updates the meeting's times,
// and turns each topic's dropdown line into "→ Continued on …".
// Returns {carried, messages}: how many it copied, and what it did.
function carryContinuedTopics(docId, targetTabId) {
  const api = apiDoc(docId, {includeTabsContent: true});
  const tabOf = tabId => api.tabs.find(t => t.tabProperties.tabId === tabId);
  const meetings = apiMeetingTabs(api.tabs);
  const target = meetings.find(m => m.tabId === targetTabId);
  if (!target) return {carried: 0, messages: ['This meeting\'s tab isn\'t titled with its date.']};
  const sources = [];
  for (const title of carrySources(meetings.map(m => m.title), target.title)) {
    const tab = tabOf(meetings.find(m => m.title === title).tabId);
    const table = apiMeetingTable(tab.documentTab.body.content);
    if (!table) continue;
    table.table.tableRows.forEach((row, r) => {
      const cell = row.tableCells[COL.description];
      if (r < MEETING_HEADER_ROWS || !cell || !apiMarkedToContinue(cell)) return;
      sources.push({tabId: tab.tabProperties.tabId, title, row: r,
        presenter: apiPresenter(cell, tab.documentTab.dropdownDefinitions)});
    });
  }
  if (!sources.length) return {carried: 0, messages: []};

  const targetTab = tabOf(targetTabId);
  const targetApiTable = apiMeetingTable(targetTab.documentTab.body.content);
  if (!targetApiTable) return {carried: 0, messages: ['This meeting\'s table wasn\'t found.']};
  const meetingId = apiMeetingId(targetApiTable);
  const definitions = targetTab.documentTab.dropdownDefinitions || {};
  const presenterId = meetingId ? presenterDropdownId(meetingId) : null;
  const presenterList = presenterId ? definitions[presenterId] : undefined;
  const continueId = continueDropdownIdIn(definitions) || continueDropdownId(newMeetingId());
  // The rows whose topic has a Presenter chosen, so is in use.
  const presenterChosen = new Set();
  targetApiTable.table.tableRows.forEach((row, r) => {
    const cell = row.tableCells[COL.description];
    if (cell && (apiPresenter(cell, definitions) || {}).name) presenterChosen.add(r);
  });

  const doc = DocumentApp.openById(docId);
  const table = meetingTableIn(doc.getTab(targetTabId).asDocumentTab().getBody());
  if (!table) return {carried: 0, messages: ['This meeting\'s table wasn\'t found.']};
  const messages = [];
  const carried = [];
  // Rows taken by a copy, which mustn't be taken again. (A copy put in
  // place of a topic doesn't move the rows; one put above the links moves
  // only the rows below, none of which is a topic.)
  const taken = new Set();
  for (const source of sources) {
    const sourceTable = meetingTableIn(doc.getTab(source.tabId).asDocumentTab().getBody());
    const from = sourceTable && source.row < sourceTable.getNumRows() &&
      sourceTable.getRow(source.row).getNumCells() > COL.description
      ? sourceTable.getCell(source.row, COL.description) : null;
    if (!from || !hasContinueLine(from)) {
      messages.push('A topic in the meeting on ' + formatShortDate(meetingTabDate(source.title)) +
        ' was changed while this ran, so it wasn\'t brought in. Click "' + CARRY_LABEL +
        '" again.');
      continue;
    }
    let at = -1;
    for (let r = MEETING_HEADER_ROWS; r < table.getNumRows() && at < 0; r++) {
      const row = table.getRow(r);
      if (taken.has(r) || presenterChosen.has(r) || row.getNumCells() <= COL.notes) continue;
      const description = row.getCell(COL.description);
      if (!hasContinueLine(description)) continue;
      const other = [COL.notes, COL.followUp].filter(c => c < row.getNumCells())
        .map(c => row.getCell(c).getText()).join('');
      if (isUnusedTopic(description.getText().split('\n'), other)) at = r;
    }
    const replaced = at >= 0;
    if (replaced) table.removeRow(at);
    else at = newItemIndex(table);
    taken.add(at);

    const minutes = sourceTable.getCell(source.row, COL.duration).getText().trim();
    const columns = table.getRow(0).getNumCells();
    const row = table.insertTableRow(at);
    for (let c = 0; c < columns; c++) row.appendTableCell();
    for (let c = 0; c < columns; c++) writeCell(row.getCell(c), [[]]);
    writeCell(row.getCell(COL.duration), [[[minutes || String(NEW_ITEM_MINUTES), MUTED]]]);
    padRow(row);
    copyDescription(from, row.getCell(COL.description), {
      presenterIndex: source.presenter ? source.presenter.index : -1,
      presenterRuns: presenterRuns(source.presenter, presenterId, presenterList),
      fromRuns: [[CONTINUED_FROM_PREFIX + formatShortDate(meetingTabDate(source.title)),
        {...continueStyle(), [A.LINK_URL]: tabUrl(docId, source.tabId)}]],
      continueRuns: continueRuns(continueId),
    });
    writeCell(row.getCell(COL.notes), [[[token('bullet')]]]);
    if (columns > COL.followUp) writeCell(row.getCell(COL.followUp), [[[token('bullet')]]]);
    shadeFollowUp(table, at);
    carried.push(source);
    messages.push('Added "' + itemTitle(table, at) + '", from the meeting on ' +
      formatShortDate(meetingTabDate(source.title)) + ', ' +
      (replaced ? 'in place of an empty topic.' : 'just above the links.'));
  }
  if (!carried.length) return {carried: 0, messages};
  messages.push(...recalculate(table));
  doc.saveAndClose();

  if (!definitions[continueId]) {
    Docs.Documents.batchUpdate({requests: [continueDropdownRequest(continueId, targetTabId)]},
      docId);
  }
  replaceTokens(docId, targetTabId);
  fixCopiedDropdowns(docId, targetTabId, [...taken], presenterId);
  markContinued(docId, carried, targetTabId, meetingTabDate(target.title));
  if (meetingId) alignListIndents(docId, meetingId, targetTabId);
  return {carried: carried.length, messages};
}

// The ID of a meeting's "Continue at next meeting" dropdown's list of
// choices (see continueDropdownRequest), in its tab.
function continueDropdownId(meetingId) {
  return 'kix.c' + meetingId;
}

// The ID of the "Continue at next meeting" dropdown's list of choices in a
// tab's dropdown definitions (from the Docs API), or null if it has none.
function continueDropdownIdIn(definitions) {
  return Object.keys(definitions || {}).find(isContinueDropdownId) || null;
}

// The request that creates a tab's "Continue at next meeting" dropdown's
// list of choices: No, the default, and Yes.
function continueDropdownRequest(id, tabId) {
  return {createDropdownDefinition: {tabId, dropdownDefinition: {
    dropdownDefinitionId: id,
    dropdownDefinitionProperties: {title: 'Continue at next meeting', options: [
      {optionId: CONTINUE_NO_ID, displayValue: 'No'},
      {optionId: CONTINUE_YES_ID, displayValue: 'Yes'},
    ]},
  }}};
}

// The runs of a topic's "Continue at next meeting: No" line, its dropdown
// (with the list of choices continueId) as a token.
function continueRuns(continueId) {
  return [[CONTINUE_LABEL, continueStyle()], [token('dropdown', continueId, CONTINUE_NO_ID)]];
}

// The style of the grey lines at the bottom of a topic's Description.
function continueStyle() {
  return {...MUTED, [A.BOLD]: false};
}

// Copies a topic's Description cell (from) into a new one (to): each
// paragraph, list item, and table, but for its grey lines
// (isContinueLine); with the Presenter's paragraph (parts.presenterIndex),
// if it holds nothing but the dropdown, replaced by parts.presenterRuns
// (or left out, if null); then parts.fromRuns, under the first thing
// copied (the title); and parts.continueRuns at the end. A Presenter
// dropdown that shares its paragraph is copied as it is
// (fixCopiedDropdowns then replaces it).
function copyDescription(from, to, parts) {
  const T = DocumentApp.ElementType;
  to.setText('');
  const leftover = to.getChild(0);
  const add = runs => writeRuns(to.appendParagraph(''), runs);
  let fromAdded = false;
  for (let i = 0; i < from.getNumChildren(); i++) {
    const el = from.getChild(i);
    const type = el.getType();
    if ((type === T.PARAGRAPH || type === T.LIST_ITEM) && isContinueLine(el.getText())) continue;
    if (i === parts.presenterIndex && type === T.PARAGRAPH && !el.asParagraph().getText().trim()) {
      if (parts.presenterRuns) add(parts.presenterRuns);
    } else if (type === T.PARAGRAPH) {
      to.appendParagraph(el.copy().asParagraph());
    } else if (type === T.LIST_ITEM) {
      to.appendListItem(el.copy().asListItem());
    } else if (type === T.TABLE) {
      to.appendTable(el.copy().asTable());
    } else {
      continue;
    }
    if (!fromAdded) {
      add(parts.fromRuns);
      fromAdded = true;
    }
  }
  if (!fromAdded) add(parts.fromRuns);
  add(parts.continueRuns);
  leftover.removeFromParent();
}

// Run from the editor: logs, for each circle's doc, how many topics
// addContinueDropdownsToCircleDocs would give a dropdown, changing nothing.
function countMissingContinueDropdowns() {
  let total = 0;
  for (const file of builtCircleDocs()) {
    try {
      const missing = addContinueDropdowns(file.id, null, true);
      total += missing;
      Logger.log(file.name + ': ' + missing);
    } catch (e) {
      Logger.log(file.name + ': couldn\'t be read: ' + e.message);
    }
  }
  Logger.log('In all: ' + total + ' topics without a dropdown.');
}

// In the topics just copied to a meeting's tab (in its table's rows),
// replaces each dropdown that came with them from another tab, whose list
// of choices this tab doesn't have (each tab has its own): a Presenter
// dropdown, by this meeting's (presenterId), showing the same name if it's
// a choice; any other, by its text.
function fixCopiedDropdowns(docId, tabId, rows, presenterId) {
  const tab = apiDoc(docId, {includeTabsContent: true}).tabs
    .find(t => t.tabProperties.tabId === tabId);
  if (!tab) return;
  const definitions = tab.documentTab.dropdownDefinitions || {};
  const table = apiMeetingTable(tab.documentTab.body.content);
  if (!table) return;
  const fixes = [];
  for (const r of rows) {
    const row = table.table.tableRows[r];
    const cell = row && row.tableCells[COL.description];
    if (!cell) continue;
    walkParagraphs(cell.content, para => {
      for (const pe of para.elements || []) {
        const props = pe.dropdown && pe.dropdown.dropdownProperties;
        if (!props) continue;
        const id = props.dropdownDefinitionId;
        if (!definitions[id] || (isPresenterDropdownId(id) && id !== presenterId)) {
          fixes.push({start: pe.startIndex, end: pe.endIndex, props});
        }
      }
    });
  }
  const list = presenterId && definitions[presenterId];
  const requests = [];
  for (const {start, end, props} of fixes.sort((a, b) => b.start - a.start)) {
    requests.push({deleteContentRange: {range: {startIndex: start, endIndex: end, tabId}}});
    const location = {index: start, tabId};
    if (isPresenterDropdownId(props.dropdownDefinitionId) && list) {
      const option = ((list.dropdownDefinitionProperties || {}).options || [])
        .find(o => o.displayValue === props.displayValue);
      requests.push({insertDropdown: {location, dropdownDefinitionId: presenterId,
        selectedOptionId: option ? option.optionId : PRESENTER_PLACEHOLDER_ID}});
    } else if (props.displayValue) {
      requests.push({insertText: {location, text: props.displayValue}});
    }
  }
  if (requests.length) Docs.Documents.batchUpdate({requests}, docId);
}

// Whether a Description cell has a "Continue at next meeting" line (with
// its dropdown) or a "→ Continued on …" line.
function hasContinueLine(cell) {
  return cell.getText().split('\n').some(line => {
    const t = line.trim();
    return t.startsWith(CONTINUE_LABEL.trim()) || t.startsWith(CONTINUED_ON_PREFIX.trim());
  });
}

// Whether a dropdown's list of choices (by its ID) is a meeting's
// "Continue at next meeting" dropdown's (see continueDropdownId).
function isContinueDropdownId(id) {
  return /^kix\.c[0-9a-f]{12}$/.test(id || '');
}

// Turns the "Continue at next meeting" line of each topic carried over
// (sources: [{tabId, row}], a tab and a row of its meeting's table) into
// "→ Continued on Sat Dec 27", linking the meeting in the tab targetTabId
// on date ('yyyy-MM-dd').
function markContinued(docId, sources, targetTabId, date) {
  const text = CONTINUED_ON_PREFIX + formatShortDate(date, true);
  const url = tabUrl(docId, targetTabId);
  const api = apiDoc(docId, {includeTabsContent: true});
  for (const tabId of [...new Set(sources.map(s => s.tabId))]) {
    const tab = api.tabs.find(t => t.tabProperties.tabId === tabId);
    const table = tab && apiMeetingTable(tab.documentTab.body.content);
    if (!table) continue;
    const ranges = [];
    for (const s of sources.filter(s => s.tabId === tabId)) {
      const cell = (table.table.tableRows[s.row] || {tableCells: []}).tableCells[COL.description];
      if (!cell) continue;
      walkParagraphs(cell.content, para => {
        const elements = para.elements || [];
        if (!elements.some(pe => pe.dropdown &&
            isContinueDropdownId(pe.dropdown.dropdownProperties.dropdownDefinitionId))) {
          return;
        }
        // All but the paragraph's newline.
        ranges.push({start: elements[0].startIndex,
          end: elements[elements.length - 1].endIndex - 1});
      });
    }
    const requests = [];
    for (const {start, end} of ranges.sort((a, b) => b.start - a.start)) {
      requests.push(
        {deleteContentRange: {range: {startIndex: start, endIndex: end, tabId}}},
        {insertText: {location: {index: start, tabId}, text}},
        {updateTextStyle: {range: {startIndex: start, endIndex: start + text.length, tabId},
          textStyle: {link: {url}, bold: false, foregroundColor: apiColor(COLOR.muted)},
          fields: 'link,bold,foregroundColor'}});
    }
    if (requests.length) Docs.Documents.batchUpdate({requests}, docId);
  }
}

// The runs of a carried-over topic's Presenter paragraph, in the meeting
// it's carried to: its Presenter dropdown (presenterId; list, that
// dropdown's list of choices, from the Docs API, or undefined if the
// meeting has none) showing presenter's name (from apiPresenter), or, if
// the name isn't among its choices, "Presenter" and the name after it;
// without the dropdown, the name as text. Null (no paragraph) if there's
// no name to show and no dropdown to show it in.
function presenterRuns(presenter, presenterId, list) {
  const name = presenter ? presenter.name : '';
  if (!list) return name ? [['Presenter: ' + name]] : null;
  if (!presenter) return null;
  const option = ((list.dropdownDefinitionProperties || {}).options || [])
    .find(o => o.displayValue === name);
  if (!name || option) {
    return [[token('dropdown', presenterId, name ? option.optionId : PRESENTER_PLACEHOLDER_ID)]];
  }
  return [[token('dropdown', presenterId, PRESENTER_PLACEHOLDER_ID)], ['  ' + name]];
}

// Run from the editor: gives the topics in the latest preview's meetings
// their "Continue at next meeting" dropdowns (see addContinueDropdowns),
// as addContinueDropdownsToCircleDocs does to every circle's doc, and logs
// how many it gave one. To see it work, first delete some topics'
// dropdown lines by hand.
function tryAddContinueDropdowns() {
  const docId = PropertiesService.getScriptProperties().getProperty('previewDocId');
  if (!docId) throw new Error('No preview; run previewTemplate first.');
  Logger.log('Gave ' + addContinueDropdowns(docId) + ' topics a dropdown.');
  logLink('Preview:', DocumentApp.openById(docId).getUrl());
}

// Run from the editor: copies the first circle's doc that has topics
// without a dropdown into your My Drive, unlabelled (so no script acts on
// it), gives the copy's topics their dropdowns as
// addContinueDropdownsToCircleDocs would, and logs its link, to look at
// before running that. Delete the copy after.
function tryAddContinueDropdownsOnCopy() {
  const file = builtCircleDocs().find(f => addContinueDropdowns(f.id, null, true) > 0);
  if (!file) return Logger.log('No circle\'s doc has topics without a dropdown.');
  const copy = trialCopy(file, 'Continue dropdowns test');
  Logger.log('Gave ' + addContinueDropdowns(copy) + ' topics a dropdown in a copy of ' +
    file.name + '.');
  logLink('The copy:', 'https://docs.google.com/document/d/' + copy + '/edit');
}

// Run from the editor: brings the topics marked to continue in the latest
// preview's earlier meetings into its newest meeting with links, as its
// "⇣ Add continued topics" link does, and logs what it returned.
function tryAddContinuedTopics() {
  tryOnPreview(addContinuedTopics);
}
