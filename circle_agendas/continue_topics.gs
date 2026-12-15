/**
 * Continue Topics
 *
 * Once the meeting after a meeting has been added, each topic in it ends
 * with a grey "→ Continue at next meeting" link (CONTINUE_LABEL): "+ New
 * meeting" gives them to the topics of every meeting but the newest (see
 * addContinueLinks), so a link appears only once clicking it can do
 * something. The link runs the web app's continue action (continueTopic):
 * it copies the topic's Description to the next meeting that hasn't been
 * held yet (see continueTarget, agenda_rules.gs), however many meetings
 * back the topic is, and the link becomes "→ Continued on Sat Dec 27",
 * linking that meeting's tab, so it can't be clicked twice. The copy has a
 * "↩ Continued from Dec 6" line under its title, linking the meeting it
 * came from (and, like the meeting's other topics, gets a link of its own
 * once the meeting after that is added); its Notes and Follow-up start
 * empty (Follow-up items already reach the next meeting's Action Items
 * Accountability).
 *
 * A topic's link carries an ID of its own, not its meeting's
 * (?action=continue&doc=<doc ID>&topic=<topic ID>), so it isn't mistaken
 * for the meeting's links row (found by its meeting ID), and it keeps
 * working once its meeting is over and that row is gone.
 *
 * The topics of meetings added before there were such links get one from
 * addContinueLinksToCircleDocs, run once by hand (countMissingContinueLinks
 * says first how many each doc would get; tryAddContinueLinksOnCopy tries
 * it on a copy of a circle's doc). tryContinueTopic and tryAddContinueLinks
 * try them on the latest preview. See "Continuing a topic" in README.md.
 */

// Gives each topic (see topicRowIndices) that has no "→ Continue at next
// meeting" link, or "→ Continued on …" line, a link, in each meeting in a
// doc but the newest (see newestMeetingTitle), which has no next meeting
// to continue it at yet; with dryRun, changes nothing. Returns how many it
// gave (or would give) one.
function addContinueLinks(docId, dryRun) {
  const doc = DocumentApp.openById(docId);
  const tabs = allTabs(doc);
  const newest = newestMeetingTitle(tabs.map(tab => tab.getTitle()));
  let added = 0;
  for (const tab of tabs) {
    if (!meetingTabDate(tab.getTitle()) || tab.getTitle() === newest) continue;
    const table = meetingTableIn(tab.asDocumentTab().getBody());
    if (table) added += addContinueLinksToTable(table, docId, dryRun);
  }
  if (added && !dryRun) doc.saveAndClose();
  return added;
}

// Run once by hand, in the editor, after deploying the web app's new
// version: gives the topics in every circle's doc (but in its newest
// meeting) their "→ Continue at next meeting" links (see
// addContinueLinks), and logs how many each doc got. Safe to run again (if it runs out of time, say): a topic that has
// a link is passed over.
function addContinueLinksToCircleDocs() {
  let total = 0;
  for (const file of builtCircleDocs()) {
    try {
      const added = addContinueLinks(file.id);
      total += added;
      if (added) Logger.log(file.name + ': gave ' + added + ' topics a link');
    } catch (e) {
      Logger.log(file.name + ': couldn\'t add links: ' + e.message);
    }
  }
  Logger.log('Gave ' + total + ' topics in all a link.');
}

// addContinueLinks, in one meeting's table (in a doc that DocumentApp has
// open, which the caller saves).
function addContinueLinksToTable(table, docId, dryRun) {
  let added = 0;
  for (const r of topicRows(table)) {
    const cell = table.getCell(r, COL.description);
    if (continueLinkIn(cell) ||
        cell.getText().split('\n').some(l => l.trim().startsWith(CONTINUED_ON_PREFIX.trim()))) {
      continue;
    }
    added++;
    if (!dryRun) writeRuns(cell.appendParagraph(''), continueRuns(docId, newTopicId()));
  }
  return added;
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

// The cells, in the tables in a tab's Docs API content, that hold a
// "→ Continue at next meeting" link: [{topicId, cell}].
function apiTopicCells(content) {
  const found = [];
  for (const se of content || []) {
    if (!se.table) continue;
    for (const row of se.table.tableRows) {
      for (const cell of row.tableCells) {
        let topicId = null;
        walkParagraphs(cell.content, para => {
          for (const pe of para.elements || []) {
            const link = pe.textRun && pe.textRun.textStyle.link;
            if (!topicId && link) topicId = topicIdFromUrl(link.url);
          }
        });
        if (topicId) found.push({topicId, cell});
      }
    }
  }
  return found;
}

// The "→ Continue at next meeting" link in a cell: {index, topicId}, the
// index of the paragraph it's in, and its topic's ID; or null.
function continueLinkIn(cell) {
  for (let i = 0; i < cell.getNumChildren(); i++) {
    const el = cell.getChild(i);
    const type = el.getType();
    if (type !== DocumentApp.ElementType.PARAGRAPH && type !== DocumentApp.ElementType.LIST_ITEM) {
      continue;
    }
    const text = el.editAsText();
    for (const at of text.getTextAttributeIndices()) {
      const topicId = topicIdFromUrl(text.getLinkUrl(at));
      if (topicId) return {index: i, topicId};
    }
  }
  return null;
}

// The runs of a topic's "→ Continue at next meeting" link, in a doc.
function continueRuns(docId, topicId) {
  return [[CONTINUE_LABEL, {...continueStyle(), [A.LINK_URL]: continueUrl(docId, topicId)}]];
}

// The style of the grey lines at the bottom of a topic's Description.
function continueStyle() {
  return {...MUTED, [A.BOLD]: false};
}

// What the web app's continue action does: copies the topic whose
// "→ Continue at next meeting" link has topicId to the next meeting that
// hasn't been held (see continueTarget): in place of its first topic that
// no one has used (see isUnusedTopic, with no Presenter chosen), or, if
// it has none, just above its links (see newItemIndex). The copy keeps
// the Description (but for its grey lines: it gets a "↩ Continued from"
// line, and a link only if its meeting isn't the newest) and the
// duration; its Presenter dropdown becomes the next meeting's, showing the
// same name (or "Presenter", with the name after it, if the name isn't
// among its choices). Then updates the next meeting's times, and turns the
// link into "→ Continued on …".
function continueTopic(docId, topicId) {
  const api = apiDoc(docId, {includeTabsContent: true});
  let source = null;
  for (const tab of api.tabs) {
    const found = apiTopicCells(tab.documentTab.body.content).find(c => c.topicId === topicId);
    if (found) {
      source = {tab, cell: found.cell};
      break;
    }
  }
  if (!source) return topicNotFound();
  const sourceTitle = source.tab.tabProperties.title;
  const plan = continueTarget(apiMeetingTabs(api.tabs), sourceTitle, Date.now());
  if (plan.why) {
    return {done: false, title: plan.why === 'none' ? 'No next meeting yet' : 'Not continued',
      messages: [{
      source: 'This topic\'s tab, titled ' + sourceTitle + ', isn\'t titled with its ' +
        'meeting\'s date, so which meeting comes next can\'t be told.',
      none: 'There\'s no meeting after this one that hasn\'t been held yet. Add the next ' +
        'meeting with "+ New meeting", at the top of the ' + MAIN_TAB_TITLE + ' tab, and ' +
        'click "' + CONTINUE_LABEL + '" again.',
      unreadable: 'The Time or Duration at the top of the tab titled ' +
        (plan.tab && plan.tab.title) + ' can\'t be read, so it isn\'t clear whether that ' +
        'meeting is over. Correct them, and click "' + CONTINUE_LABEL + '" again.',
    }[plan.why]]};
  }
  const targetTabId = plan.target.tabId;
  const targetTab = api.tabs.find(t => t.tabProperties.tabId === targetTabId);
  const targetContent = targetTab.documentTab.body.content || [];
  const targetApiTable = targetContent.find(se => se.table && apiMeetingId(se));
  const meetingId = targetApiTable ? apiMeetingId(targetApiTable) : null;
  if (!meetingId) {
    return {done: false, title: 'Not continued', messages: [
      'The meeting in the tab titled ' + plan.target.title + ' has lost its row of links ' +
      '("+ Add item" …), so the topic can\'t be added to it.']};
  }
  const definitions = targetTab.documentTab.dropdownDefinitions || {};
  const presenterId = presenterDropdownId(meetingId);
  const presenter = apiPresenter(source.cell, source.tab.documentTab.dropdownDefinitions);
  // The rows whose topic has a Presenter chosen, so is in use.
  const presenterChosen = new Set();
  targetApiTable.table.tableRows.forEach((row, r) => {
    const cell = row.tableCells[COL.description];
    if (cell && (apiPresenter(cell, definitions) || {}).name) presenterChosen.add(r);
  });
  const isNewest = plan.target.title ===
    newestMeetingTitle(api.tabs.map(t => t.tabProperties.title));

  const doc = DocumentApp.openById(docId);
  const from = findTopic(doc, topicId);
  const table = meetingTableIn(doc.getTab(targetTabId).asDocumentTab().getBody());
  if (!from || !table) return topicNotFound();

  // Where the copy goes: in place of the first unused topic, if any.
  let at = -1;
  for (const r of topicRows(table)) {
    const row = table.getRow(r);
    if (presenterChosen.has(r) || row.getNumCells() <= COL.notes) continue;
    const other = [COL.notes, COL.followUp].filter(c => c < row.getNumCells())
      .map(c => row.getCell(c).getText()).join('');
    if (isUnusedTopic(row.getCell(COL.description).getText().split('\n'), other)) {
      at = r;
      break;
    }
  }
  const replaced = at >= 0;
  if (replaced) table.removeRow(at);
  else at = newItemIndex(table);

  const minutes = from.table.getCell(from.row, COL.duration).getText().trim();
  const columns = table.getRow(0).getNumCells();
  const row = table.insertTableRow(at);
  for (let c = 0; c < columns; c++) row.appendTableCell();
  for (let c = 0; c < columns; c++) writeCell(row.getCell(c), [[]]);
  writeCell(row.getCell(COL.duration), [[[minutes || String(NEW_ITEM_MINUTES), MUTED]]]);
  padRow(row);
  copyDescription(from.cell, row.getCell(COL.description), {
    presenterIndex: presenter ? presenter.index : -1,
    presenterRuns: presenterRuns(presenter, presenterId, definitions[presenterId]),
    fromRuns: [[CONTINUED_FROM_PREFIX + formatShortDate(meetingTabDate(sourceTitle)),
      {...continueStyle(), [A.LINK_URL]: tabUrl(docId, source.tab.tabProperties.tabId)}]],
    linkRuns: isNewest ? null : continueRuns(docId, newTopicId()),
  });
  writeCell(row.getCell(COL.notes), [[[token('bullet')]]]);
  if (columns > COL.followUp) writeCell(row.getCell(COL.followUp), [[[token('bullet')]]]);
  shadeFollowUp(table, at);
  const title = itemTitle(table, at);

  const targetDate = meetingTabDate(plan.target.title);
  const linkEl = from.cell.getChild(from.linkIndex);
  writeRuns(linkEl.getType() === DocumentApp.ElementType.LIST_ITEM
    ? linkEl.asListItem() : linkEl.asParagraph(), [[
    CONTINUED_ON_PREFIX + formatShortDate(targetDate, true),
    {...continueStyle(), [A.LINK_URL]: tabUrl(docId, targetTabId)}]]);

  const messages = recalculate(table);
  doc.saveAndClose();
  replaceTokens(docId, targetTabId);
  fixCopiedDropdowns(docId, targetTabId, at, presenterId);
  alignListIndents(docId, meetingId, targetTabId);
  return {done: true, title: 'Topic continued', messages: [
    'Added "' + title + '" to the meeting on ' + formatShortDate(targetDate, true) +
    ' (the tab titled ' + plan.target.title + '), ' +
    (replaced ? 'in place of its first empty topic.' : 'just above its links.') +
    ' Its link here now reads "' + CONTINUED_ON_PREFIX + formatShortDate(targetDate, true) + '".',
    ...messages]};
}

// The address of a topic's "→ Continue at next meeting" link.
function continueUrl(docId, topicId) {
  return actionUrl('continue', docId) + '&topic=' + topicId;
}

// Copies a topic's Description cell (from) into a new one (to): each
// paragraph, list item, and table, but for its grey lines
// (isContinueLine); with the Presenter's paragraph (parts.presenterIndex),
// if it holds nothing but the dropdown, replaced by parts.presenterRuns
// (or left out, if null); then parts.fromRuns, under the first thing
// copied (the title); and parts.linkRuns, if any, at the end. A Presenter dropdown
// that shares its paragraph is copied as it is (fixCopiedDropdowns then
// replaces it).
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
  if (parts.linkRuns) add(parts.linkRuns);
  leftover.removeFromParent();
}

// Run from the editor: logs, for each circle's doc, how many topics
// addContinueLinksToCircleDocs would give a link, changing nothing.
function countMissingContinueLinks() {
  let total = 0;
  for (const file of builtCircleDocs()) {
    try {
      const missing = addContinueLinks(file.id, true);
      total += missing;
      Logger.log(file.name + ': ' + missing);
    } catch (e) {
      Logger.log(file.name + ': couldn\'t be read: ' + e.message);
    }
  }
  Logger.log('In all: ' + total + ' topics without a link.');
}

// The topic whose "→ Continue at next meeting" link has topicId, in any
// tab: {table, row, cell, linkIndex}, its meeting's table, its row, its
// Description cell, and the index of its link's paragraph there; or null.
function findTopic(doc, topicId) {
  for (const tab of allTabs(doc)) {
    const table = meetingTableIn(tab.asDocumentTab().getBody());
    if (!table) continue;
    for (let r = MEETING_HEADER_ROWS; r < table.getNumRows(); r++) {
      if (table.getRow(r).getNumCells() <= COL.description) continue;
      const cell = table.getCell(r, COL.description);
      const link = continueLinkIn(cell);
      if (link && link.topicId === topicId) return {table, row: r, cell, linkIndex: link.index};
    }
  }
  return null;
}

// In a topic just copied to a meeting's tab (in row r of its table),
// replaces each dropdown that came with it from the other tab, whose list
// of choices this tab doesn't have (each tab has its own): a Presenter
// dropdown, by this meeting's (presenterId), showing the same name if it's
// a choice; any other, by its text.
function fixCopiedDropdowns(docId, tabId, r, presenterId) {
  const tab = apiDoc(docId, {includeTabsContent: true}).tabs
    .find(t => t.tabProperties.tabId === tabId);
  if (!tab) return;
  const definitions = tab.documentTab.dropdownDefinitions || {};
  const table = (tab.documentTab.body.content || []).find(se => se.table && apiMeetingId(se));
  const row = table && table.table.tableRows[r];
  const cell = row && row.tableCells[COL.description];
  if (!cell) return;
  const fixes = [];
  walkParagraphs(cell.content, para => {
    for (const pe of para.elements || []) {
      const props = pe.dropdown && pe.dropdown.dropdownProperties;
      if (!props) continue;
      const id = props.dropdownDefinitionId;
      const foreign = !definitions[id] || (isPresenterDropdownId(id) && id !== presenterId);
      if (foreign) fixes.push({start: pe.startIndex, end: pe.endIndex, props});
    }
  });
  const requests = [];
  for (const {start, end, props} of fixes.sort((a, b) => b.start - a.start)) {
    requests.push({deleteContentRange: {range: {startIndex: start, endIndex: end, tabId}}});
    const location = {index: start, tabId};
    const list = definitions[presenterId];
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

// A new topic's ID, for its "→ Continue at next meeting" link.
function newTopicId() {
  return newMeetingId();
}

// The runs of a continued topic's Presenter paragraph, in the next meeting:
// its Presenter dropdown (presenterId; list, that dropdown's list of
// choices, from the Docs API, or undefined if the meeting has none)
// showing presenter's name (from apiPresenter), or, if the name isn't
// among its choices, "Presenter" and the name after it; without the
// dropdown, the name as text. Null (no paragraph) if there's no name to
// show and no dropdown to show it in.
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

function topicNotFound() {
  return {done: false, title: 'Topic not found', messages: [
    'This topic isn\'t in the doc any more, or it has already been continued (its link ' +
    'then reads "' + CONTINUED_ON_PREFIX + '…").']};
}

// The rows of a meeting's table (in DocumentApp) that are topics (see
// topicRowIndices).
function topicRows(table) {
  const links = linksRowIndex(table);
  const closing = table.getNumRows() - 2;
  const texts = [];
  for (let r = MEETING_HEADER_ROWS; r < closing; r++) {
    texts.push(r === links || table.getRow(r).getNumCells() <= COL.description
      ? null : table.getCell(r, COL.description).getText());
  }
  return topicRowIndices(texts).map(i => MEETING_HEADER_ROWS + i);
}

// Run from the editor: gives the topics in the latest preview's meetings
// (but its newest) their "→ Continue at next meeting" links (see addContinueLinks), as
// addContinueLinksToCircleDocs does to every circle's doc, and logs how
// many it gave one. To see it work, first delete some topics' links by
// hand.
function tryAddContinueLinks() {
  const docId = PropertiesService.getScriptProperties().getProperty('previewDocId');
  if (!docId) throw new Error('No preview; run previewTemplate first.');
  Logger.log('Gave ' + addContinueLinks(docId) + ' topics a link.');
  logLink('Preview:', DocumentApp.openById(docId).getUrl());
}

// Run from the editor: copies the first circle's doc that has topics
// without a link into your My Drive, unlabelled (so no script acts on it),
// gives the copy's topics their links as addContinueLinksToCircleDocs
// would, and logs its link, to look at before running that. (The copy's
// links name the copy, which the web app won't act on: this is to see how
// it looks.) Delete the copy after.
function tryAddContinueLinksOnCopy() {
  const file = builtCircleDocs().find(f => addContinueLinks(f.id, true) > 0);
  if (!file) return Logger.log('No circle\'s doc has topics without a link.');
  const copy = trialCopy(file, 'Continue links test');
  Logger.log('Gave ' + addContinueLinks(copy) + ' topics a link in a copy of ' + file.name + '.');
  logLink('The copy:', 'https://docs.google.com/document/d/' + copy + '/edit');
}

// Run from the editor: continues, in the latest preview, the first topic
// with a "→ Continue at next meeting" link in its newest meeting that's
// over, as clicking the link does, and logs what it returned. (See
// "Continuing a topic" in README.md for making a meeting that's over.)
function tryContinueTopic() {
  const docId = PropertiesService.getScriptProperties().getProperty('previewDocId');
  if (!docId) throw new Error('No preview; run previewTemplate first.');
  const api = apiDoc(docId, {includeTabsContent: true});
  const now = Date.now();
  const over = apiMeetingTabs(api.tabs).filter(t => t.end !== null && t.end < now)
    .sort((a, b) => meetingTabSortKey(b.title).localeCompare(meetingTabSortKey(a.title)));
  for (const meeting of over) {
    const tab = api.tabs.find(t => t.tabProperties.tabId === meeting.tabId);
    const topic = apiTopicCells(tab.documentTab.body.content)[0];
    if (!topic) continue;
    Logger.log('Continuing a topic from the meeting in the tab titled ' + meeting.title + '.');
    Logger.log(JSON.stringify(continueTopic(docId, topic.topicId), null, 2));
    logLink('Preview:', DocumentApp.openById(docId).getUrl());
    return;
  }
  throw new Error('The preview has no meeting that\'s over with a topic to continue; see ' +
    '"Continuing a topic" in README.md.');
}
