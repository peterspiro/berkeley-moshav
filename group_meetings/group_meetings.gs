/**
 * Group Meetings
 *
 * Looks after every group's Google calendar (see util/meeting_rooms.py,
 * which creates them). Runs as admin@, which owns the
 * calendars.
 *
 * Every 5 minutes (syncAll), for each event that changed on a group's
 * calendar:
 *   1. An event the group calendar organizes gets the group's Zoom room —
 *      its link in the location, and the link, meeting ID, passcode, and
 *      the Zoom user that owns the room in the description — plus a link
 *      to the group's agenda doc, if it has one (see agendaDocsByAddress;
 *      if its doc is trashed or deleted, the link is removed),
 *      and the all-events calendar and the group's Google Group as guests
 *      (see computeEventPatch in event_rules.gs).
 *   2. An event that's only a copy of someone's invitation (made on their
 *      own calendar, with the group calendar invited) can't be given those,
 *      since changes to a copy don't reach the other guests; its organizer
 *      and ALERT_EMAIL get one email asking them to create it on the group
 *      calendar instead.
 * It does the same for the account's other calendars (its primary, the
 * shared community calendar, and any others it owns), except that an event
 * one of them organizes gets only the all-events calendar as a guest, and
 * invitation copies on them are left alone. A calendar whose description
 * says "[not on all-events]" is left alone altogether.
 * On the same run, each group's meetings starting soon get their reminder
 * emails (see sendDueReminders): to the group's Google Group, by default
 * 24 hours before; a group can change that, or turn reminders off, in its
 * agenda doc's Remind before meetings row, and one meeting can be changed with a
 * tag in its description (see reminderLeads in event_rules.gs).
 * Every hour (hourly), new Zoom recordings get links on their calendar
 * events, in the group's agenda doc, and in a recordings sheet (see
 * recordings.gs).
 * Then, if anything changed, and every hour regardless (hourly), it looks for
 * meetings in the next OVERLAP_WEEKS weeks in rooms owned by the same Zoom
 * user (a Zoom user can run only one meeting at a time) that overlap or are
 * less than MIN_GAP_MINUTES apart, and emails the groups involved (and
 * ALERT_EMAIL, the Technology Circle) once per conflict, asking them to agree
 * which meeting moves (see overlapMessage in event_rules.gs).
 *
 * A community-wide calendar's admin group (its footer names the calendar's
 * audience: see parseFooter in event_rules.gs) is handled the same way,
 * except that its events invite the audience (an everybody group) instead
 * of the admin group, and get no FAQ line; their reminders go to the
 * audience, with replies to the admin group; and its clash emails name the
 * calendar. Its events also invite the addresses on the footer's "Also
 * invite" line, if any (they get no reminders). An event marked
 * "[no invite]" invites nobody, and gets no reminder unless it has a
 * reminder tag.
 *
 * Inviting a group or audience emails each of its members, and those
 * outside Google once more for each changed occurrence of a series. So
 * a series with more than MAX_EXCEPTIONS_TO_INVITE changed or cancelled
 * occurrences isn't invited: ALERT_EMAIL is told instead, since a series
 * made again is invited once. A changed occurrence never gets guests of
 * its own (its series has them). And one run sends invitations for at most
 * MAX_INVITING_CHANGES_PER_RUN events: the rest are held until someone
 * runs sendHeldInvites (or forgetHeldInvites) by hand, and ALERT_EMAIL is
 * told. See "Calendar changes and email" in CLAUDE.md.
 *
 * Which calendar and room are a group's comes from the group's own email
 * footer (written by update_groups.py), read hourly,
 * so new groups are picked up without redeploying.
 *
 * Setup: see README.md in this folder.
 */

const DOMAIN = 'berkeleymoshav.org';
// Addresses are put together from a name and a domain, so that none is
// written out whole in the repo (which is public) for a scraper to pick up.
const URBAN_MOSHAV_DOMAIN = 'urbanmoshav.org';
const ALL_EVENTS_CALENDAR_ID =
  'c_301c808f640b3a04f5344b1bbf266955d51fecaabd7835936b7591f9cff09222@group.calendar.google.com';
// The Technology Circle's address for alerts; it's also asked to move
// meetings scheduled directly in Zoom.
const ALERT_EMAIL = `calendaring-alerts@${DOMAIN}`;
const TECH_CIRCLE_NAME = 'Technology Circle';
const TIME_ZONE = 'America/Los_Angeles';
// Linked from every group-calendar event that gets the group's Zoom room.
const MEETINGS_FAQ_URL =
  'https://docs.google.com/document/d/1rr8WqPnsLKw-tgVea40NkyTxlwLFVVLnXbL3UVFQcZY';
// Bump when computeEventPatch's rules change, so the next syncAll rechecks
// every upcoming event, not just changed ones (see recheckIfRulesChanged).
const RULES_VERSION = 7;
const OVERLAP_WEEKS = 8;
// Meetings in rooms of the same Zoom user are flagged if they overlap, or if
// the second starts less than this many minutes after the first ends (in
// case the first runs over).
const MIN_GAP_MINUTES = 15;
// A series with more changed or cancelled occurrences than this isn't
// invited (each is emailed separately to guests outside Google).
const MAX_EXCEPTIONS_TO_INVITE = 5;
// One run sends invitations for at most this many events; the rest are held
// (see sendHeldInvites).
const MAX_INVITING_CHANGES_PER_RUN = 10;
// The number each Zoom user that owns rooms (see ROOM_USERS in
// util/zoom_utils.py) goes by in event descriptions, next to its name in
// Zoom; any other owner is shown by name or email alone.
// community-zoom-hosts@ (COMMUNITY_ROOMS_USER) owns the community-wide
// calendars' rooms.
const ZOOM_USER_NUMBERS = {
  [`circle-zoom-hosts@${DOMAIN}`]: '1',
  [`berkeley@${URBAN_MOSHAV_DOMAIN}`]: '2',
  [`community-zoom-hosts@${DOMAIN}`]: '3',
};

// Script Properties keys.
const PROP_GROUPS = 'groups';                // JSON [{ email, name, aliases, calendarId, zoomUrl,
                                             //         passcode, audience, alsoInvite, driveId,
                                             //         calendarName?, agendaUrl?, reminders?,
                                             //         staleAgendaUrl? }]
const PROP_OTHER_CALENDARS = 'otherCalendars'; // JSON [{ id, name }], see refreshOtherCalendars
const PROP_SYNC_PREFIX = 'syncToken:';       // + calendar ID
const PROP_COPY_ALERTS = 'copyAlerts';       // JSON { iCalUID: forgetAfterMs }
const PROP_OVERLAP_ALERTS = 'overlapAlerts'; // JSON { conflictId: fingerprint }
const PROP_ZOOM_MEETINGS = 'zoomMeetings';   // JSON, fixed-time Zoom meetings
const PROP_ROOM_OWNER_PREFIX = 'roomOwner:'; // + Zoom meeting ID -> JSON { owner, type } or ''
const PROP_ZOOM_USER_NAMES = 'zoomUserNames'; // JSON { email: name in Zoom }
const PROP_RULES_VERSION = 'rulesVersion';
const PROP_REMINDERS_SENT = 'remindersSent'; // JSON { reminderKey: forgetAfterMs }
const PROP_EXCEPTION_ALERTS = 'exceptionAlerts'; // JSON { iCalUID: forgetAfterMs }
const PROP_HELD_INVITES = 'heldInvites';     // JSON { calendarId/eventId: { calendarId,
                                             //        eventId, summary, group } }
// Zoom app credentials (Script Properties, set by hand; see README.md).
const PROP_ZOOM_ACCOUNT_ID = 'ZOOM_ACCOUNT_ID';
const PROP_ZOOM_CLIENT_ID = 'ZOOM_CLIENT_ID';
const PROP_ZOOM_CLIENT_SECRET = 'ZOOM_CLIENT_SECRET';
// How many times a Zoom request is tried, if it fails in passing (see
// zoomFetch).
const ZOOM_FETCH_ATTEMPTS = 3;

const DAY_MS = 24 * 60 * 60 * 1000;
// A reminder is sent at most this long after it was due (runs can be
// skipped, or fail), and never for a meeting created after it was due.
const REMINDER_GRACE_MS = 60 * 60 * 1000;
// How far ahead explainReminders looks.
const REMINDER_EXPLAIN_DAYS = 3;

// A Script Property holds at most 9 KB, so larger JSON values are split
// across "<key>#0", "<key>#1", ..., with the number of parts in "<key>#n".
const PROPERTY_CHUNK = 8000;

// Every state a circle agenda doc's Drive label (circleAgendaState) can
// hold: "new", from util/circle_agenda_docs.py, or one that
// circle_agendas/circle_docs.gs wrote there before it kept docs' states
// itself (AGENDA_DRIVE_STATES there).
const AGENDA_DOC_STATES = ['new', 'building', 'built', 'not empty'];

/**
 * The IDs of the circle agenda docs labelled with each group address (see
 * circle_agendas/circle_docs.gs and util/circle_agenda_docs.py; the label
 * may hold an alias of the group's address): {address: [doc ID]}. Those
 * docs include ones not built yet, or never to be: their state is kept by
 * the circle_agendas project, where this one can't read it, so
 * refreshGroups links only a doc that readAgendaDoc finds built.
 */
function agendaDocsByAddress() {
  const docs = {};
  const state = s => `properties has { key='circleAgendaState' and value='${s}' }`;
  const q = '(' + AGENDA_DOC_STATES.map(state).join(' or ') + ') and trashed = false';
  let pageToken;
  do {
    const resp = Drive.Files.list({
      q, corpora: 'allDrives', includeItemsFromAllDrives: true, supportsAllDrives: true,
      fields: 'nextPageToken,files(id,properties)', pageToken,
    });
    for (const f of resp.files || []) {
      const address = ((f.properties || {}).circleAgendaGroup || '').toLowerCase();
      if (address) (docs[address] = docs[address] || []).push(f.id);
    }
    pageToken = resp.nextPageToken;
  } while (pageToken);
  return docs;
}

/** Tell ALERT_EMAIL about the invitations held this run (see sendHeldInvites). */
function alertHeldInvites(newlyHeld) {
  const lines = newlyHeld.map(h => `  - "${h.summary}" (${h.group})`);
  MailApp.sendEmail({
    to: ALERT_EMAIL,
    subject: `Group meetings held invitations for ${newlyHeld.length} events`,
    body:
      `Hi,\n\n` +
      `One run of the group_meetings Apps Script would have sent invitations for more ` +
      `than ${MAX_INVITING_CHANGES_PER_RUN} events, so it held these back (the rest of ` +
      `their changes were made):\n\n${lines.join('\n')}\n\n` +
      `If that's expected (a new group, or a calendar's audience or "Also invite" ` +
      `addresses changed), open the project in the Apps Script editor and run ` +
      `sendHeldInvites. If not, find out why before running it, and run ` +
      `forgetHeldInvites to drop them.\n\n` +
      `This message was sent automatically.\n`,
  });
  console.warn(`Held invitations for ${newlyHeld.length} events.`);
}

function alertInvitationCopy(event, group) {
  const alerted = getJson(PROP_COPY_ALERTS, {});
  const now = Date.now();
  for (const uid of Object.keys(alerted)) if (alerted[uid] < now) delete alerted[uid];
  const uid = event.iCalUID || event.id;
  if (alerted[uid]) {
    setJson(PROP_COPY_ALERTS, alerted);
    return;
  }

  const organizer = event.organizer.email;
  const when = formatWhen(event.start);
  const name = group.calendarName || group.name;
  const who = group.audience ? 'the community' : 'the group';
  MailApp.sendEmail({
    to: organizer,
    cc: ALERT_EMAIL,
    subject: `Your meeting "${event.summary || '(untitled)'}" on ${when} won't get ${name}'s Zoom room`,
    body:
      `Hi,\n\n` +
      `You created "${event.summary || '(untitled)'}" (${when}) on your own calendar and ` +
      `invited the ${name} calendar. The ${group.audience ? '' : 'group\'s '}calendar only ` +
      `gets a copy of an invitation like that, so its Zoom room link can't be added and ` +
      `${who} isn't invited.\n\n` +
      `To fix it, create the meeting on the ${name} calendar itself (there's a link ` +
      `to it at the bottom of every message to ${group.audience ? 'its admins\'' : 'the group\'s'} ` +
      `email list), or, if you can't add events to that calendar, ask someone who can to ` +
      `create it there. Then delete your original or remove the ${name} calendar from its ` +
      `guests.\n\n` +
      `This message was sent automatically.\n`,
  });
  console.log(`${group.email}: alerted ${organizer} about invitation copy "${event.summary}"`);
  alerted[uid] = event.recurrence ? now + 365 * DAY_MS : eventEndMs(event);
  setJson(PROP_COPY_ALERTS, alerted);
}

/**
 * Tell ALERT_EMAIL (and a community calendar's admin group) that a series
 * wasn't invited because it has `count` changed or cancelled occurrences;
 * once a month per series.
 */
function alertManyExceptions(event, group, count) {
  const alerted = getJson(PROP_EXCEPTION_ALERTS, {});
  const now = Date.now();
  for (const uid of Object.keys(alerted)) if (alerted[uid] < now) delete alerted[uid];
  const uid = event.iCalUID || event.id;
  if (!alerted[uid]) {
    const name = group.calendarName || group.name;
    const title = event.summary || '(untitled)';
    const invitees = [group.audience || group.email].concat(group.alsoInvite || []).join(', ');
    MailApp.sendEmail(Object.assign({
      to: ALERT_EMAIL,
      subject: `"${title}" on the ${name} calendar wasn't invited: ${count} changed occurrences`,
      body:
        `Hi,\n\n` +
        `The recurring event "${title}" on the ${name} calendar should invite ${invitees}, ` +
        `but it has ${count} changed or cancelled occurrences. Google would email each ` +
        `guest who doesn't use Google Calendar once for the series and once for each of ` +
        `those, so they weren't invited.\n\n` +
        `To fix it, delete the series (choosing "Don't send"), and create it again on the ` +
        `${name} calendar: the new one is invited once. count_event_exceptions.py lists ` +
        `such series (see README.md in the berkeley-moshav repo).\n\n` +
        `This message was sent automatically.\n`,
    }, group.audience ? { cc: group.email } : {}));
    console.warn(`${group.email}: "${title}" not invited: ${count} changed occurrences`);
    alerted[uid] = now + 30 * DAY_MS;
  }
  setJson(PROP_EXCEPTION_ALERTS, alerted);
}

function alertOverlaps(conflicts) {
  const previous = getJson(PROP_OVERLAP_ALERTS, {});
  const current = {};
  for (const c of conflicts) {
    const id = conflictId(c);
    const fingerprint = conflictFingerprint(c);
    current[id] = fingerprint;
    if (previous[id] === fingerprint) continue;
    sendOverlapAlert(c);
  }
  // Resolved conflicts are dropped, so they're reported again if they recur.
  setJson(PROP_OVERLAP_ALERTS, current);
}

/**
 * Collect the next OVERLAP_WEEKS weeks of meetings — events on group
 * calendars whose Zoom link is a room in our account, and meetings
 * scheduled in Zoom at a fixed time — and alert about overlaps in rooms
 * owned by the same Zoom user.
 */
function checkOverlaps(groups) {
  const now = Date.now();
  const until = now + OVERLAP_WEEKS * 7 * DAY_MS;
  const meetings = [];

  for (const group of groups) {
    let pageToken;
    do {
      const resp = Calendar.Events.list(group.calendarId, {
        singleEvents: true, timeMin: new Date(now).toISOString(),
        timeMax: new Date(until).toISOString(), maxResults: 250, pageToken,
      });
      for (const event of resp.items || []) {
        if (event.status === 'cancelled' || !(event.start || {}).dateTime) continue;
        const start = new Date(event.start.dateTime).getTime();
        const end = new Date(event.end.dateTime).getTime();
        for (const id of zoomIdsInEvent(event)) {
          const room = roomOwner(id);
          if (!room) continue;  // not a meeting in our Zoom account
          meetings.push(Object.assign({
            // A fixed-time Zoom meeting is one meeting wherever it appears;
            // a room hosts many, told apart by their calendar events.
            key: room.type === 3 ? `${event.iCalUID}@${start}` : `zoom:${id}@${start}`,
            owner: room.owner, start, end,
            title: event.summary || '(untitled)',
            groups: [group.email], names: [group.name],
          }, group.audience ? {
            // A community-wide calendar's: its admins are greeted, and the
            // calendar named as where it is (see overlapMessage).
            names: [`${group.calendarName} admins`], calendars: [group.calendarName],
            community: true,
          } : {}));
          break;
        }
      }
      pageToken = resp.nextPageToken;
    } while (pageToken);
  }

  for (const m of loadZoomMeetings()) {
    if (m.end > now && m.start < until) meetings.push(Object.assign({ groups: [], names: [] }, m));
  }

  alertOverlaps(findOverlaps(meetings, MIN_GAP_MINUTES * 60 * 1000));
}

/**
 * computeEventPatch's ctx for a group's events. A community-wide calendar's
 * events invite its audience, not its admins, and the FAQ is for group
 * meetings only.
 */
function eventContext(group) {
  return {
    zoomUrl: group.zoomUrl,
    passcode: group.passcode,
    zoomUser: groupZoomUser(group),
    groupEmail: group.audience || group.email,
    alsoInvite: group.alsoInvite || [],
    allEventsCalendarId: ALL_EVENTS_CALENDAR_ID,
    faqUrl: group.audience ? null : MEETINGS_FAQ_URL,
    agendaUrl: group.agendaUrl || null,
    staleAgendaUrl: group.staleAgendaUrl || null,
  };
}

function eventEndMs(event) {
  // A recurring series' own end is its first instance's; keep it in play.
  if (event.recurrence) return Infinity;
  const end = event.end || {};
  return new Date(end.dateTime || end.date || 0).getTime();
}

/**
 * Run from the editor, to see why a reminder was or wasn't sent: logs,
 * for each group's meetings in the next REMINDER_EXPLAIN_DAYS days (or
 * only the groups whose address or name contains onlyGroup), when each
 * reminder is due and where it stands (see reminderTiming), and the
 * events passed over and why. Sends nothing.
 */
function explainReminders(onlyGroup) {
  const filter = typeof onlyGroup === 'string' ? lower(onlyGroup) : '';
  const sent = getJson(PROP_REMINDERS_SENT, {});
  const now = Date.now();
  const lines = [];
  for (const group of loadGroups()) {
    if (filter && !lower(group.email).includes(filter) && !lower(group.name).includes(filter)) continue;
    const setting = group.reminders === undefined || group.reminders === null
      ? (group.agendaUrl ? 'its agenda doc has no Remind before meetings row' : 'no agenda doc')
      : `agenda doc says "${group.reminders}"`;
    const to = group.audience ? `; reminders go to ${group.audience}` : '';
    lines.push(`${group.name} <${group.email}> (${setting}${to}; read hourly):`);
    let count = 0;
    let pageToken;
    do {
      const resp = Calendar.Events.list(group.calendarId, {
        singleEvents: true, orderBy: 'startTime', timeMin: new Date(now).toISOString(),
        timeMax: new Date(now + REMINDER_EXPLAIN_DAYS * DAY_MS).toISOString(),
        maxResults: 250, pageToken,
      });
      for (const event of resp.items || []) {
        if (event.status === 'cancelled') continue;
        count++;
        const title = `"${event.summary || '(untitled)'}"`;
        if (!(event.start || {}).dateTime) {
          lines.push(`  ${title} ${event.start.date}: all-day, so no reminder`);
          continue;
        }
        const start = new Date(event.start.dateTime).getTime();
        const when = formatRange(start, new Date(event.end.dateTime).getTime());
        if (lower((event.organizer || {}).email) !== lower(group.calendarId)) {
          lines.push(`  ${title} ${when}: organized by ${(event.organizer || {}).email}, ` +
                     'not the group calendar, so no reminder');
          continue;
        }
        const r = reminderLeads(event, group.reminders === undefined ? null : group.reminders);
        const created = event.created ? new Date(event.created).getTime() : null;
        const parts = r.leads.map(lead => {
          const timing = sent[reminderKey(group.calendarId, event, start, lead)]
            ? 'sent' : reminderTiming(start, created, lead, now, REMINDER_GRACE_MS);
          const due = Utilities.formatDate(new Date(start - lead), TIME_ZONE, 'EEE MMM d, h:mm a');
          return `${formatLead(lead)} before (due ${due}): ${timing}`;
        });
        lines.push(`  ${title} ${when}: from ${r.source}: ` +
                   (parts.length ? parts.join('; ') : 'no reminders') +
                   (r.error ? ` [couldn't read ${r.error}]` : ''));
      }
      pageToken = resp.nextPageToken;
    } while (pageToken);
    if (!count) lines.push(`  no meetings in the next ${REMINDER_EXPLAIN_DAYS} days`);
  }
  console.log(lines.join('\n') || `No group matches "${onlyGroup}".`);
}

/** Drop the cached room owners, so roomOwner() asks Zoom again. */
/** Run by hand: drop the held invitations (see sendHeldInvites) unsent. */
function forgetHeldInvites() {
  const held = getJson(PROP_HELD_INVITES, {});
  setJson(PROP_HELD_INVITES, {});
  console.log(`Dropped ${Object.keys(held).length} held invitations.`);
}

function forgetRoomOwners() {
  const props = PropertiesService.getScriptProperties();
  for (const key of props.getKeys()) {
    if (key.startsWith(PROP_ROOM_OWNER_PREFIX)) props.deleteProperty(key);
  }
}

function formatRange(startMs, endMs) {
  const day = Utilities.formatDate(new Date(startMs), TIME_ZONE, 'EEE MMM d');
  const t = ms => Utilities.formatDate(new Date(ms), TIME_ZONE, 'h:mm a');
  return `${day}, ${t(startMs)}–${t(endMs)}`;
}

function formatWhen(start) {
  if (!start) return 'an unknown date';
  if (start.date) return start.date;
  return Utilities.formatDate(new Date(start.dateTime), TIME_ZONE, 'EEE MMM d, h:mm a');
}

function getJson(key, fallback) {
  const props = PropertiesService.getScriptProperties();
  const n = Number(props.getProperty(key + '#n'));
  if (!n) return fallback;
  let text = '';
  for (let i = 0; i < n; i++) text += props.getProperty(`${key}#${i}`) || '';
  return JSON.parse(text);
}

/**
 * How the description should name the Zoom user owning the group's room
 * (see zoomUserLabel): null if the room isn't in our Zoom account, or
 * undefined (keep what the description says) if Zoom can't be asked now.
 */
function groupZoomUser(group) {
  const id = meetingIdFromUrl(group.zoomUrl);
  if (!id) return null;
  try {
    const room = roomOwner(id);
    return room ? zoomUserLabel(room.owner, ZOOM_USER_NUMBERS, loadZoomUserNames()) : null;
  } catch (err) {
    console.error(`Couldn't look up the owner of ${group.email}'s room: ${err}`);
    return undefined;
  }
}

/**
 * Bring an event on a group's calendar in line (see the header). budget
 * ({ invites, held }) counts this run's inviting changes, and collects the
 * events whose invitations are held; null sends without a limit (for
 * sendHeldInvites, run by hand).
 */
function handleEvent(event, group, groups, budget) {
  if (isInvitationCopy(event, group.calendarId, managedCalendarIds(groups))) {
    alertInvitationCopy(event, group);
    return;
  }
  if (lower((event.organizer || {}).email) !== lower(group.calendarId)) return;

  const ctx = eventContext(group);
  let change = computeEventPatch(event, ctx);
  if (!change) return;
  if (change.sendUpdates === 'all' && !mayInvite(event, group, budget)) {
    change = computeEventPatch(event, Object.assign({}, ctx, { inviteGuests: false }));
    if (!change) return;
  }
  Calendar.Events.patch(change.patch, group.calendarId, event.id,
                        { sendUpdates: change.sendUpdates });
  console.log(`${group.email}: updated "${event.summary}" (${Object.keys(change.patch).join(', ')})`);
}

/**
 * An event on one of the account's other calendars: if the calendar
 * organizes it, invite the all-events calendar, sending no email.
 * Invitation copies are left alone (they're how events reach the
 * community calendar).
 */
function handleOtherEvent(event, cal) {
  if (lower((event.organizer || {}).email) !== lower(cal.id)) return;
  const change = computeEventPatch(event, { allEventsCalendarId: ALL_EVENTS_CALENDAR_ID });
  if (!change) return;
  Calendar.Events.patch(change.patch, cal.id, event.id, { sendUpdates: change.sendUpdates });
  console.log(`${cal.name}: invited the all-events calendar to "${event.summary}"`);
}

/**
 * Every hour: re-read footers, the account's other calendars, and Zoom's
 * meetings (including which user owns each room, since a room can be
 * transferred to another Zoom user), then check overlaps, and add links to
 * new recordings (see syncRecordings in recordings.gs). A step that fails
 * is logged, and the rest still run.
 */
function hourly() {
  withLock(() => {
    const groups = refreshGroups();
    // One step failing (Zoom out of reach, say) doesn't keep the others
    // from running; each uses what the last run read, if it must.
    const step = (what, fn) => {
      try {
        fn();
      } catch (err) {
        console.error(`Couldn't ${what}: ${err}`);
      }
    };
    step('read the other calendars', () => refreshOtherCalendars(groups));
    step('recheck the rooms\' Zoom users', () => recheckZoomUsers(groups));
    step('read Zoom\'s scheduled meetings', refreshZoomMeetings);
    step('check for overlapping meetings', () => checkOverlaps(groups));
    step('add the recordings\' links', () => syncRecordings(groups));
  });
}

/** Run once from the editor: authorize, then install both triggers. */
function installTriggers() {
  ScriptApp.getProjectTriggers()
    .filter(t => ['syncAll', 'hourly'].includes(t.getHandlerFunction()))
    .forEach(t => ScriptApp.deleteTrigger(t));
  hourly();
  syncAll();
  ScriptApp.newTrigger('syncAll').timeBased().everyMinutes(5).create();
  ScriptApp.newTrigger('hourly').timeBased().everyHours(1).create();
  console.log('Triggers installed: syncAll every 5 minutes, hourly every hour.');
}

function isExpiredSyncToken(err) {
  const m = (err && err.message) || '';
  return (err && err.details && err.details.code === 410) || /sync token|410|full sync/i.test(m);
}

function loadGroups() {
  return getJson(PROP_GROUPS, null) || refreshGroups();
}

function loadOtherCalendars(groups) {
  return getJson(PROP_OTHER_CALENDARS, null) || refreshOtherCalendars(groups);
}

function loadZoomMeetings() {
  return getJson(PROP_ZOOM_MEETINGS, []);
}

/** { email: name } for every Zoom user, read from Zoom the first time. */
function loadZoomUserNames() {
  return getJson(PROP_ZOOM_USER_NAMES, null) || refreshZoomUserNames();
}

function managedCalendarIds(groups) {
  return groups.map(g => g.calendarId).concat([ALL_EVENTS_CALENDAR_ID]);
}

/**
 * A group's agenda doc, if it's been built (see builtAgendaTab):
 * { agendaUrl, reminders }, reminders being the text of the Remind before
 * meetings row in About this circle (null if the doc has no such row, as
 * docs built before it don't). Null if it hasn't been built. If the doc
 * can't be read, what the group (previous) had before is kept: the doc, if
 * it was the group's doc then, and its reminder setting.
 */
/**
 * Whether an event's change may invite its guests now: not a series with
 * more than MAX_EXCEPTIONS_TO_INVITE changed or cancelled occurrences
 * (ALERT_EMAIL is told), and not once this run's budget is spent (the event
 * is held for sendHeldInvites). budget null means no limit.
 */
function mayInvite(event, group, budget) {
  if (event.recurrence) {
    const count = seriesExceptionCount(group.calendarId, event);
    if (count > MAX_EXCEPTIONS_TO_INVITE) {
      alertManyExceptions(event, group, count);
      return false;
    }
  }
  if (!budget) return true;
  if (budget.invites >= MAX_INVITING_CHANGES_PER_RUN) {
    budget.held.push({ calendarId: group.calendarId, eventId: event.id,
                       summary: event.summary || '(untitled)', group: group.email });
    return false;
  }
  budget.invites++;
  return true;
}

function readAgendaDoc(docId, previous) {
  const agendaUrl = `https://docs.google.com/document/d/${docId}/edit`;
  try {
    const tab = builtAgendaTab(Docs.Documents.get(docId, { includeTabsContent: true }));
    return tab ? { agendaUrl, reminders: docRowValue(tab, REMINDER_ROW_LABEL) } : null;
  } catch (err) {
    console.error(`Couldn't read agenda doc ${docId}: ${err}`);
    if (!previous || previous.agendaUrl !== agendaUrl) return null;
    return { agendaUrl, reminders: previous.reminders !== undefined ? previous.reminders : null };
  }
}

/**
 * If RULES_VERSION changed since the last run, drop every calendar's sync
 * token, so this run handles every upcoming event (adding whatever the new
 * rules add) rather than only changed ones. Those changes send no email:
 * the groups are already invited.
 */
function recheckIfRulesChanged() {
  const props = PropertiesService.getScriptProperties();
  if (props.getProperty(PROP_RULES_VERSION) === String(RULES_VERSION)) return;
  for (const key of props.getKeys()) {
    if (key.startsWith(PROP_SYNC_PREFIX)) props.deleteProperty(key);
  }
  props.setProperty(PROP_RULES_VERSION, String(RULES_VERSION));
  console.log(`Rules version ${RULES_VERSION}: rechecking every upcoming event.`);
}

/**
 * Forget the cached room owners, so roomOwner() asks Zoom again, re-read
 * the Zoom users' names, and drop the sync token of each group whose room
 * moved to another Zoom user or whose Zoom user was renamed, so the next
 * syncAll rewrites the Zoom user in all its upcoming events.
 */
function recheckZoomUsers(groups) {
  const props = PropertiesService.getScriptProperties();
  const label = (owner, names) => owner ? zoomUserLabel(owner, ZOOM_USER_NUMBERS, names) : null;
  const oldNames = getJson(PROP_ZOOM_USER_NAMES, {});
  const before = groups.map(g => {
    const value = props.getProperty(PROP_ROOM_OWNER_PREFIX + meetingIdFromUrl(g.zoomUrl));
    if (value === null) return undefined;  // never looked up, so never written
    return label(value ? JSON.parse(value).owner : null, oldNames);
  });
  forgetRoomOwners();
  let names = oldNames;
  try {
    names = refreshZoomUserNames();
  } catch (err) {
    console.error(`Couldn't read the Zoom users' names: ${err}`);
  }
  groups.forEach((g, i) => {
    const id = meetingIdFromUrl(g.zoomUrl);
    if (!id || before[i] === undefined) return;
    let room;
    try {
      room = roomOwner(id);
    } catch (err) {
      console.error(`Couldn't look up the owner of ${g.email}'s room: ${err}`);
      return;
    }
    if (label(room ? room.owner : null, names) !== before[i]) {
      props.deleteProperty(PROP_SYNC_PREFIX + g.calendarId);
      console.log(`${g.email}: room's Zoom user changed; rechecking its events.`);
    }
  });
}

/**
 * Every Google Group whose footer links a calendar. A group whose Zoom link
 * or passcode changed (say, after reset_zoom_room.py) has its sync token
 * dropped, so the next syncAll rechecks all its upcoming events.
 */
function refreshGroups() {
  const previous = new Map((getJson(PROP_GROUPS, null) || []).map(g => [g.email, g]));
  const agendaDocs = agendaDocsByAddress();
  const groups = [];
  let pageToken;
  do {
    const resp = AdminDirectory.Groups.list({ domain: DOMAIN, maxResults: 200, pageToken });
    for (const g of resp.groups || []) {
      let footer;
      try {
        footer = GroupsSettings.Groups.get(g.email).customFooterText;
      } catch (err) {
        // Keep what we knew, rather than forgetting the group's calendar.
        console.error(`Couldn't read ${g.email}'s footer: ${err}`);
        const old = previous.get(g.email.toLowerCase());
        if (old) groups.push(old);
        continue;
      }
      const links = parseFooter(footer);
      if (links.calendarId) {
        const addresses = [g.email, ...(g.aliases || [])].map(a => a.toLowerCase());
        const email = g.email.toLowerCase();
        const aliases = (g.aliases || []).map(a => a.toLowerCase());
        const group = Object.assign({ email, name: g.name, aliases }, links);
        if (links.audience) group.calendarName = adminCalendarName(g.name);
        let agenda = null;
        for (const docId of addresses.flatMap(a => agendaDocs[a] || [])) {
          agenda = readAgendaDoc(docId, previous.get(email));
          if (agenda) break;
        }
        if (agenda) {
          Object.assign(group, agenda);
        } else {
          Object.assign(group, staleAgendaDoc(previous.get(email)));
        }
        groups.push(group);
      }
    }
    pageToken = resp.nextPageToken;
  } while (pageToken);
  for (const g of groups) {
    const old = previous.get(g.email);
    if (old && (old.zoomUrl !== g.zoomUrl || old.passcode !== g.passcode ||
                old.calendarId !== g.calendarId || old.agendaUrl !== g.agendaUrl ||
                (old.audience || null) !== g.audience ||
                (old.alsoInvite || []).join() !== g.alsoInvite.join())) {
      PropertiesService.getScriptProperties().deleteProperty(PROP_SYNC_PREFIX + old.calendarId);
      console.log(`${g.email}: Zoom room, calendar, agenda doc, or audience changed; ` +
                  'rechecking its events.');
    }
  }
  setJson(PROP_GROUPS, groups);
  console.log(`${groups.length} group calendar(s).`);
  return groups;
}

/**
 * The calendars the account owns besides the group calendars and the
 * all-events calendar, and not marked "[not on all-events]" (see
 * otherOwnedCalendars in event_rules.gs). A calendar the account no
 * longer has, or that's been marked, loses its sync token, so it's
 * rechecked in full if it comes back.
 */
function refreshOtherCalendars(groups) {
  const items = [];
  let pageToken;
  do {
    const resp = Calendar.CalendarList.list({ minAccessRole: 'owner', maxResults: 250, pageToken });
    items.push(...(resp.items || []));
    pageToken = resp.nextPageToken;
  } while (pageToken);
  const calendars = otherOwnedCalendars(
    items, Session.getEffectiveUser().getEmail(), managedCalendarIds(groups));
  const props = PropertiesService.getScriptProperties();
  const ids = new Set(calendars.map(c => c.id));
  for (const c of getJson(PROP_OTHER_CALENDARS, [])) {
    if (!ids.has(c.id)) props.deleteProperty(PROP_SYNC_PREFIX + c.id);
  }
  setJson(PROP_OTHER_CALENDARS, calendars);
  console.log(`${calendars.length} other calendar(s): ${calendars.map(c => c.name).join(', ')}.`);
  return calendars;
}

/**
 * Every Zoom user's meetings scheduled at a fixed time (types 2 and 8),
 * recurring ones expanded into occurrences, within the overlap window.
 */
function refreshZoomMeetings() {
  const now = Date.now();
  const until = now + OVERLAP_WEEKS * 7 * DAY_MS;
  const meetings = [];
  for (const user of zoomList('/users', 'users')) {
    for (const m of zoomList(`/users/${encodeURIComponent(user.id)}/meetings?type=upcoming`, 'meetings')) {
      if (m.type !== 2 && m.type !== 8) continue;
      const occurrences = m.type === 8
        ? ((zoomGet(`/meetings/${m.id}`) || {}).occurrences || [])
        : [{ start_time: m.start_time, duration: m.duration }];
      for (const o of occurrences) {
        const start = new Date(o.start_time).getTime();
        if (start > until) continue;
        const end = start + (o.duration || m.duration || 60) * 60 * 1000;
        if (end < now) continue;
        meetings.push({
          key: `zoom:${m.id}@${start}`, owner: lower(user.email), start, end,
          title: m.topic || '(untitled)',
        });
      }
    }
  }
  setJson(PROP_ZOOM_MEETINGS, meetings);
  console.log(`${meetings.length} fixed-time Zoom meeting(s) in the next ${OVERLAP_WEEKS} weeks.`);
}

/** Read every Zoom user's name (as Zoom shows it) and store them. */
function refreshZoomUserNames() {
  const names = {};
  for (const user of zoomList('/users', 'users')) {
    const name = user.display_name || [user.first_name, user.last_name].filter(Boolean).join(' ');
    if (name) names[lower(user.email)] = name;
  }
  setJson(PROP_ZOOM_USER_NAMES, names);
  return names;
}

/** { owner, type } for a meeting in our Zoom account, or null; cached. */
function roomOwner(meetingId) {
  const props = PropertiesService.getScriptProperties();
  const key = PROP_ROOM_OWNER_PREFIX + meetingId;
  const cached = props.getProperty(key);
  if (cached !== null) return cached ? JSON.parse(cached) : null;
  const meeting = zoomGet(`/meetings/${meetingId}`);
  const value = meeting ? { owner: lower(meeting.host_email), type: meeting.type } : null;
  props.setProperty(key, value ? JSON.stringify(value) : '');
  return value;
}

/**
 * Email each group about its meetings whose reminder is due (see
 * dueReminderLeads in event_rules.gs): events the group calendar organizes
 * (not invitation copies, or all-day events) starting within
 * MAX_REMINDER_LEAD_MS. A community-wide calendar's go to its audience,
 * with replies to its admin group. Each reminder is sent once; a meeting
 * moved to another time gets its reminders again.
 */
function sendDueReminders(groups) {
  const sent = getJson(PROP_REMINDERS_SENT, {});
  const now = Date.now();
  for (const key of Object.keys(sent)) if (sent[key] < now) delete sent[key];
  for (const group of groups) {
    try {
      sendGroupReminders(group, sent, now);
    } catch (err) {
      console.error(`Error sending ${group.email}'s reminders: ${err}`);
    }
  }
  setJson(PROP_REMINDERS_SENT, sent);
}

function sendGroupReminders(group, sent, now) {
  let pageToken;
  do {
    const resp = Calendar.Events.list(group.calendarId, {
      singleEvents: true, timeMin: new Date(now).toISOString(),
      timeMax: new Date(now + MAX_REMINDER_LEAD_MS).toISOString(), maxResults: 250, pageToken,
    });
    for (const event of resp.items || []) {
      if (event.status === 'cancelled' || !(event.start || {}).dateTime) continue;
      if (lower((event.organizer || {}).email) !== lower(group.calendarId)) continue;
      const start = new Date(event.start.dateTime).getTime();
      const setting = reminderLeads(event, group.reminders === undefined ? null : group.reminders);
      const created = event.created ? new Date(event.created).getTime() : null;
      const due = dueReminderLeads(start, created, setting.leads, now, REMINDER_GRACE_MS)
        .filter(lead => !sent[reminderKey(group.calendarId, event, start, lead)]);
      if (!due.length) continue;
      const message = reminderMessage(event, {
        groupEmail: group.email, groupName: group.name,
        when: formatRange(start, new Date(event.end.dateTime).getTime()),
        lead: due[0], agendaUrl: group.agendaUrl || null,
        zoomUrl: group.zoomUrl, passcode: group.passcode,
        source: setting.source, error: setting.error,
        audience: group.audience || null, calendarName: group.calendarName || null,
      });
      MailApp.sendEmail({
        to: message.to, replyTo: group.email, subject: message.subject,
        body: message.body, htmlBody: textToHtml(message.body),
      });
      for (const lead of due) sent[reminderKey(group.calendarId, event, start, lead)] = start;
      console.log(`${group.email}: sent the ${formatLead(due[0])} reminder for "${event.summary}"` +
                  (setting.error ? ` (couldn't read ${setting.error})` : ''));
    }
    pageToken = resp.nextPageToken;
  } while (pageToken);
}

/**
 * Run by hand, after an alert says invitations were held: send them (each
 * event is read again, and a series with many changed occurrences is still
 * not invited).
 */
function sendHeldInvites() {
  withLock(() => {
    const held = getJson(PROP_HELD_INVITES, {});
    const groups = loadGroups();
    let sent = 0;
    for (const key of Object.keys(held)) {
      const h = held[key];
      const group = groups.find(g => lower(g.calendarId) === lower(h.calendarId));
      try {
        const event = group && Calendar.Events.get(h.calendarId, h.eventId);
        if (event && event.status !== 'cancelled') {
          handleEvent(event, group, groups, null);
          sent++;
        }
      } catch (err) {
        console.error(`Couldn't send the held invitation for "${h.summary}": ${err}`);
      }
      delete held[key];
    }
    setJson(PROP_HELD_INVITES, held);
    console.log(`Handled ${sent} held invitations.`);
  });
}

function sendOverlapAlert(c) {
  const message = overlapMessage(c, {
    alertEmail: ALERT_EMAIL,
    techName: TECH_CIRCLE_NAME,
    allEventsUrl: 'https://calendar.google.com/calendar/embed?src=' +
      encodeURIComponent(ALL_EVENTS_CALENDAR_ID) + '&ctz=' + encodeURIComponent(TIME_ZONE),
    minGapMinutes: MIN_GAP_MINUTES,
    formatRange,
  });
  MailApp.sendEmail({
    to: message.to.join(','),
    cc: message.cc.join(',') || undefined,
    replyTo: ALERT_EMAIL,
    subject: message.subject,
    body: message.body,
    htmlBody: textToHtml(message.body),
  });
  console.log(`Overlap alert: ${conflictId(c)}`);
}

/**
 * How many changed or cancelled occurrences a series on the calendar has
 * (its exceptions, which share its iCalUID).
 */
function seriesExceptionCount(calendarId, event) {
  let count = 0;
  let pageToken;
  do {
    const resp = Calendar.Events.list(calendarId, {
      iCalUID: event.iCalUID, singleEvents: false, showDeleted: true, maxResults: 2500, pageToken,
    });
    for (const e of resp.items || []) if (e.recurringEventId === event.id) count++;
    pageToken = resp.nextPageToken;
  } while (pageToken);
  return count;
}

function setJson(key, value) {
  const props = PropertiesService.getScriptProperties();
  const text = JSON.stringify(value);
  const old = Number(props.getProperty(key + '#n')) || 0;
  const parts = {};
  let n = 0;
  for (let i = 0; i < text.length || n === 0; i += PROPERTY_CHUNK) {
    parts[`${key}#${n++}`] = text.slice(i, i + PROPERTY_CHUNK);
  }
  parts[key + '#n'] = String(n);
  props.setProperties(parts);
  for (let i = n; i < old; i++) props.deleteProperty(`${key}#${i}`);
}

/**
 * For a group found with no agenda doc: the doc it last had, which was
 * trashed or deleted (or {} if none), kept until it has a doc again, so
 * its events lose their lines linking that doc (see computeEventPatch).
 */
function staleAgendaDoc(old) {
  const url = old && (old.agendaUrl || old.staleAgendaUrl);
  return url ? { staleAgendaUrl: url } : {};
}

/** Every 5 minutes: fix changed events; check overlaps if anything changed. */
function syncAll() {
  withLock(() => {
    recheckIfRulesChanged();
    const groups = loadGroups();
    const budget = { invites: 0, held: [] };
    let changed = 0;
    for (const group of groups) {
      try {
        changed += syncCalendar(group.calendarId, group.email,
                                event => handleEvent(event, group, groups, budget));
      } catch (err) {
        console.error(`Error syncing ${group.email}: ${err}`);
      }
    }
    for (const cal of loadOtherCalendars(groups)) {
      try {
        syncCalendar(cal.id, cal.name, event => handleOtherEvent(event, cal));
      } catch (err) {
        console.error(`Error syncing ${cal.name}: ${err}`);
      }
    }
    if (budget.held.length) {
      const held = getJson(PROP_HELD_INVITES, {});
      for (const h of budget.held) held[`${h.calendarId}/${h.eventId}`] = h;
      setJson(PROP_HELD_INVITES, held);
      alertHeldInvites(budget.held);
    }
    sendDueReminders(groups);
    if (changed) checkOverlaps(groups);
  });
}

/**
 * Pass handle every event that changed on the calendar since the last run
 * (on the first run, every event that hasn't ended); label names the
 * calendar in the log. Returns how many events changed.
 */
function syncCalendar(calendarId, label, handle) {
  const props = PropertiesService.getScriptProperties();
  const tokenKey = PROP_SYNC_PREFIX + calendarId;
  const syncToken = props.getProperty(tokenKey);
  const now = Date.now();
  let pageToken, nextSyncToken, changed = 0;
  do {
    const params = { maxResults: 250, singleEvents: false, showDeleted: true, pageToken };
    if (syncToken) params.syncToken = syncToken;
    else params.timeMin = new Date(now).toISOString();
    let resp;
    try {
      resp = Calendar.Events.list(calendarId, params);
    } catch (err) {
      if (syncToken && isExpiredSyncToken(err)) {
        props.deleteProperty(tokenKey);
        console.warn(`Sync token for ${label} expired; starting over.`);
        return syncCalendar(calendarId, label, handle);
      }
      throw err;
    }
    for (const event of resp.items || []) {
      changed++;
      if (event.status === 'cancelled' || eventEndMs(event) < now) continue;
      handle(event);
    }
    pageToken = resp.nextPageToken;
    if (resp.nextSyncToken) nextSyncToken = resp.nextSyncToken;
  } while (pageToken);
  if (nextSyncToken) props.setProperty(tokenKey, nextSyncToken);
  return changed;
}

function withLock(fn) {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(30 * 1000)) {
    console.warn('Another run is still going; skipping this one.');
    return;
  }
  try {
    fn();
  } finally {
    lock.releaseLock();
  }
}

/** The Zoom app's credentials from Script Properties, trimmed; throws
 * naming any that are missing. */
function zoomCredentials() {
  const props = PropertiesService.getScriptProperties();
  const names = [PROP_ZOOM_ACCOUNT_ID, PROP_ZOOM_CLIENT_ID, PROP_ZOOM_CLIENT_SECRET];
  const values = names.map(n => (props.getProperty(n) || '').trim());
  const missing = names.filter((n, i) => !values[i]);
  if (missing.length) {
    throw new Error(`Missing Script Properties: ${missing.join(', ')} (see README.md)`);
  }
  return { accountId: values[0], clientId: values[1], clientSecret: values[2] };
}

/**
 * UrlFetchApp.fetch, tried again (up to ZOOM_FETCH_ATTEMPTS times, waiting
 * a little longer each time) when it fails in passing: a network error
 * such as "Address unavailable", or a 429 or 5xx reply (see
 * isTemporaryFetchError). Any other failure, or the last, is the caller's.
 */
function zoomFetch(url, options) {
  for (let attempt = 1; ; attempt++) {
    let resp;
    try {
      resp = UrlFetchApp.fetch(url, options);
    } catch (err) {
      if (attempt >= ZOOM_FETCH_ATTEMPTS || !isTemporaryFetchError(err.message || err)) throw err;
      console.warn(`Zoom request failed (${err.message || err}); trying again.`);
      Utilities.sleep(2000 * attempt);
      continue;
    }
    if (attempt < ZOOM_FETCH_ATTEMPTS && isTemporaryFetchError(resp.getResponseCode())) {
      console.warn(`Zoom answered ${resp.getResponseCode()}; trying again.`);
      Utilities.sleep(2000 * attempt);
      continue;
    }
    return resp;
  }
}

/** GET a Zoom API path; null on 404. */
function zoomGet(path) {
  const resp = zoomFetch('https://api.zoom.us/v2' + path, {
    headers: { Authorization: 'Bearer ' + zoomToken() },
    muteHttpExceptions: true,
  });
  const code = resp.getResponseCode();
  if (code === 404) return null;
  if (code >= 400) throw new Error(`Zoom GET ${path} failed (${code}): ${resp.getContentText()}`);
  return JSON.parse(resp.getContentText());
}

/** Every item of a paginated Zoom list. */
function zoomList(path, field) {
  const items = [];
  let pageToken = '';
  do {
    const sep = path.includes('?') ? '&' : '?';
    const data = zoomGet(`${path}${sep}page_size=300` +
                         (pageToken ? `&next_page_token=${pageToken}` : '')) || {};
    items.push(...(data[field] || []));
    pageToken = data.next_page_token || '';
  } while (pageToken);
  return items;
}

function zoomToken() {
  const cache = CacheService.getScriptCache();
  const cached = cache.get('zoomToken');
  if (cached) return cached;
  const creds = zoomCredentials();
  const resp = zoomFetch(
    'https://zoom.us/oauth/token?grant_type=account_credentials&account_id=' +
      encodeURIComponent(creds.accountId),
    {
      method: 'post',
      headers: {
        Authorization: 'Basic ' + Utilities.base64Encode(`${creds.clientId}:${creds.clientSecret}`),
      },
      muteHttpExceptions: true,
    });
  if (resp.getResponseCode() !== 200) {
    throw new Error(
      `Zoom sign-in failed (${resp.getResponseCode()}): ${resp.getContentText()}. Check the ` +
      `${PROP_ZOOM_ACCOUNT_ID}, ${PROP_ZOOM_CLIENT_ID}, and ${PROP_ZOOM_CLIENT_SECRET} ` +
      `Script Properties against the repo's zoom_credentials file.`);
  }
  const token = JSON.parse(resp.getContentText()).access_token;
  cache.put('zoomToken', token, 50 * 60);
  return token;
}
