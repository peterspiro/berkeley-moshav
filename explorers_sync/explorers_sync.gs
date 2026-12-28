/**
 * Explorers Sync
 *
 * Keeps explorers@ in step with the contact list spreadsheet, hourly
 * (syncExplorers), as admin@:
 *   - an address on an Explorer or Waitlist row is added to the group;
 *   - a member whose address isn't on such a row is taken off: the sheet
 *     lists it only with another expected status (Renting, Member, Member
 *     & Consultant), or doesn't list it. The group's owners and managers,
 *     groups in it, and addresses with an unexpected Status are left alone.
 * People added or taken off aren't emailed: the Directory API doesn't
 * notify them.
 *
 * After a run that changed something, or found a Status that isn't
 * expected, a report goes to ALERT_EMAIL. A report that changes nothing
 * (unexpected statuses, or more changes than a run may make) is sent once,
 * and again only when it changes. The rules, and the report's wording,
 * are in explorers_rules.gs.
 *
 * The contact list is read by its link (it's shared as "anyone with the
 * link can view"), from the CONTACT_LIST_URL Script Property: the repo is
 * public, so the link isn't kept in it.
 *
 * Setup: see README.md in this folder.
 */

const DOMAIN = 'berkeleymoshav.org';
const GROUP = `explorers@${DOMAIN}`;
const ALERT_EMAIL = `group-sync-alerts@${DOMAIN}`;
// Script Properties.
const URL_PROPERTY = 'CONTACT_LIST_URL';
const MAX_CHANGES_PROPERTY = 'MAX_CHANGES';
const LAST_REPORT_PROPERTY = 'LAST_UNCHANGED_REPORT';

/**
 * The contact list's rows, read by its link. Throws if there's no link,
 * or the link doesn't give the sheet.
 */
function fetchContactRows_() {
  const url = PropertiesService.getScriptProperties().getProperty(URL_PROPERTY);
  if (!url) throw new Error(`Set the ${URL_PROPERTY} Script Property to the contact list's link.`);
  const response = UrlFetchApp.fetch(csvExportUrl(url), { muteHttpExceptions: true });
  const code = response.getResponseCode();
  const text = response.getContentText('UTF-8');
  if (code !== 200) {
    // The link stays out of the email, but the log shows what was asked for.
    console.log(`HTTP ${code} from ${csvExportUrl(url)}: ${text.slice(0, 500)}`);
    throw new Error(`Reading the contact list gave HTTP ${code}. Check the ${URL_PROPERTY} ` +
      'Script Property: it should be the sheet\'s link, with nothing before or after it. ' +
      'The log of this run (Executions) shows the link it read and Google\'s answer.');
  }
  if (/^\s*</.test(text)) {
    throw new Error('The contact list\'s link gave a web page, not the sheet: is it still ' +
      'shared as "anyone with the link can view"?');
  }
  return parseCsv(text.replace(/^﻿/, ''));
}

/**
 * Run once from the editor: schedules syncExplorers hourly, replacing any
 * earlier schedule.
 */
function installTrigger() {
  ScriptApp.getProjectTriggers()
    .filter(t => t.getHandlerFunction() === 'syncExplorers')
    .forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('syncExplorers').timeBased().everyHours(1).create();
  console.log('Hourly trigger installed.');
}

/**
 * The group's members, as the Directory API lists them.
 */
function listMembers_() {
  const members = [];
  let pageToken;
  do {
    const page = AdminDirectory.Members.list(GROUP, { maxResults: 200, pageToken });
    members.push(...(page.members || []));
    pageToken = page.nextPageToken;
  } while (pageToken);
  return members;
}

/**
 * Run from the editor to see what syncExplorers would change, without
 * changing anything: logs the report, and emails it only if `email`.
 */
function previewSync(email) {
  run_({ preview: true, email: email === true });
}

/**
 * Reads the sheet and the group, and makes the changes (unless
 * `preview`, or there are too many), then reports them.
 */
function run_({ preview, email }) {
  const props = PropertiesService.getScriptProperties();
  let contactList;
  try {
    contactList = contactListEntries(fetchContactRows_());
  } catch (e) {
    contactList = { error: e.message };
  }
  if (contactList.error) {
    sendReport_({
      subject: `${GROUP}: the contact list can't be read`,
      body: `Nothing was changed. ${contactList.error}\n`,
    }, { preview, email, onlyIfNew: true });
    return;
  }
  const plan = planSync(contactList, listMembers_());
  const maxChanges = Number(props.getProperty(MAX_CHANGES_PROPERTY)) || DEFAULT_MAX_CHANGES;
  const tooMany = plan.add.length + plan.remove.length > maxChanges;
  const added = [];
  const removed = [];
  const failures = [];
  if (!preview && !tooMany) {
    plan.add.forEach(address => {
      try {
        AdminDirectory.Members.insert({ email: address, role: 'MEMBER' }, GROUP);
        added.push(address);
      } catch (e) {
        failures.push({ address: `adding ${address}`, error: e.message });
      }
    });
    plan.remove.forEach(address => {
      try {
        AdminDirectory.Members.remove(GROUP, address);
        removed.push(address);
      } catch (e) {
        failures.push({ address: `removing ${address}`, error: e.message });
      }
    });
  }
  const changed = added.length + removed.length > 0;
  const report = syncReport({
    group: GROUP,
    add: preview || tooMany ? plan.add : added,
    remove: preview || tooMany ? plan.remove : removed,
    failures,
    unexpected: contactList.unexpected,
    tooMany,
    maxChanges,
    preview,
  });
  if (!report) {
    if (!preview) props.deleteProperty(LAST_REPORT_PROPERTY);
    console.log(`${GROUP} is in step with the contact list.`);
    return;
  }
  sendReport_(report, { preview, email, onlyIfNew: !changed });
}

/**
 * Logs the report, and emails it to ALERT_EMAIL: when previewing, only if
 * `email`; otherwise, with `onlyIfNew`, only if it isn't the one last
 * sent.
 */
function sendReport_(report, { preview, email, onlyIfNew }) {
  console.log(`${report.subject}\n\n${report.body}`);
  if (preview) {
    if (email) MailApp.sendEmail({ to: ALERT_EMAIL, subject: report.subject, body: report.body });
    return;
  }
  const props = PropertiesService.getScriptProperties();
  // A digest, since a Script Property holds only 9 KB.
  const digest = Utilities.base64Encode(Utilities.computeDigest(
    Utilities.DigestAlgorithm.SHA_256, `${report.subject}\n${report.body}`,
    Utilities.Charset.UTF_8));
  if (onlyIfNew) {
    if (props.getProperty(LAST_REPORT_PROPERTY) === digest) return;
    props.setProperty(LAST_REPORT_PROPERTY, digest);
  } else {
    props.deleteProperty(LAST_REPORT_PROPERTY);
  }
  MailApp.sendEmail({ to: ALERT_EMAIL, subject: report.subject, body: report.body });
}

/**
 * Hourly (see installTrigger): brings explorers@ in step with the contact
 * list.
 */
function syncExplorers() {
  run_({ preview: false, email: true });
}
