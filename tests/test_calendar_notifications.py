"""
Tests for calendar_notifications/calendar_notifications.gs, run under Node
with fake Apps Script services (skipped if Node isn't installed).

All names, IDs, and addresses are made up.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = (Path(__file__).resolve().parent.parent
          / "calendar_notifications" / "calendar_notifications.gs")

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")

ADMIN = "admin@example.org"
COMMUNITY_CAL = "c_community@group.calendar.google.com"
MEMBERS = "members@example.org"

# The fakes record what the script asks of Google in `calls`.
FAKES = r"""
const calls = [];
const props = {};
const Session = { getEffectiveUser: () => ({ getEmail: () => ADMIN }),
                  getScriptTimeZone: () => 'America/Los_Angeles' };
const PropertiesService = { getScriptProperties: () => ({
  getProperty: k => (k in props ? props[k] : null),
  setProperty: (k, v) => { props[k] = v; },
  deleteProperty: k => { delete props[k]; },
}) };
const Calendar = {
  Acl: { list: () => ({ items: ACL }) },
  CalendarList: { list: opts => { calls.push(['calendarList', opts.minAccessRole]);
                                  return { items: CALENDARS }; } },
  Events: {
    list: (id, params) => { calls.push(['list', params.singleEvents]);
                            return { items: params.syncToken ? EVENTS : [], nextSyncToken: 'next' }; },
    remove: (cal, id, opts) => { calls.push(['remove', id, (opts || {}).sendUpdates]); },
    get: () => { throw new Error('unexpected get'); },
    patch: () => { throw new Error('unexpected patch'); },
  },
};
const AdminDirectory = { Members: { list: g => ({ members: (GROUPS[g] || []).map(email => ({ email })) }) } };
const MailApp = { sendEmail: o => { calls.push(['mail', o.to, o.subject]); } };
const Utilities = { formatDate: (d, tz, f) => d.toISOString() };
const console = { log: () => {}, warn: () => {}, error: () => {} };
"""


def run(events, calendars=(), acl=None, groups=None):
    """Run processChanges() once, with a sync token already stored, on
    events; return the calls the script made."""
    values = {
        "ADMIN": ADMIN, "EVENTS": events,
        "CALENDARS": [{"id": c} for c in calendars],
        "ACL": acl if acl is not None else [
            {"scope": {"type": "group", "value": MEMBERS}, "role": "reader"}],
        "GROUPS": groups if groups is not None else {MEMBERS: ["alex@example.org"]},
    }
    prelude = "".join(f"const {k} = {json.dumps(v)};\n" for k, v in values.items())
    program = f"""
const vm = require('vm'), fs = require('fs');
const ctx = vm.createContext({{}});
vm.runInContext({json.dumps(prelude + FAKES)}, ctx);
vm.runInContext(fs.readFileSync({json.dumps(str(SCRIPT))}, 'utf8'), ctx);
vm.runInContext("props[PROP_SYNC_TOKEN] = 'token'; processChanges();", ctx);
process.stdout.write(JSON.stringify(vm.runInContext('calls', ctx)));
"""
    result = subprocess.run(["node", "-e", program], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def _series(organizer, event_id="series1", **extra):
    """A recurring event sent to the admin account directly (it's a guest)."""
    return {"id": event_id, "summary": "Monthly Gathering", "organizer": {"email": organizer},
            "attendees": [{"email": ADMIN.upper(), "self": True}, {"email": MEMBERS}],
            "recurrence": ["RRULE:FREQ=MONTHLY;BYDAY=2MO"],
            "start": {"dateTime": "2027-01-11T19:00:00-08:00"},
            "end": {"dateTime": "2027-01-11T20:00:00-08:00"}, **extra}


def _occurrence(organizer, n, status="confirmed"):
    return {"id": f"series1_2027{n:02d}11", "recurringEventId": "series1", "status": status,
            "organizer": {"email": organizer},
            "originalStartTime": {"dateTime": f"2027-{n:02d}-11T19:00:00-08:00"},
            "start": {"dateTime": f"2027-{n:02d}-11T19:00:00-08:00"},
            "end": {"dateTime": f"2027-{n:02d}-11T20:00:00-08:00"}}


def test_reads_whole_events_not_occurrences():
    calls = run([])
    assert ["list", False] in calls
    assert ["list", True] not in calls


def test_not_allowed_series_is_removed_once_without_email():
    stranger = "stranger@example.net"
    events = [_series(stranger)] + [_occurrence(stranger, n) for n in range(2, 6)]
    calls = run(events)
    assert [c for c in calls if c[0] == "remove"] == [["remove", "series1", "none"]]


def test_own_calendars_organize_allowed_events():
    events = [_series(COMMUNITY_CAL)] + [_occurrence(COMMUNITY_CAL, n) for n in range(2, 6)]
    calls = run(events, calendars=[COMMUNITY_CAL.upper()])
    assert ["calendarList", "writer"] in calls
    assert not [c for c in calls if c[0] in ("remove", "mail")]


def test_calendar_not_on_the_list_is_still_not_allowed():
    other = "c_elsewhere@group.calendar.google.com"
    calls = run([_series(other)], calendars=[COMMUNITY_CAL])
    assert [c for c in calls if c[0] == "remove"] == [["remove", "series1", "none"]]


def test_members_series_is_announced_once():
    member = "alex@example.org"
    events = [_series(member)] + [_occurrence(member, n) for n in range(2, 6)]
    calls = run(events)
    assert [c for c in calls if c[0] == "mail"] == [
        ["mail", MEMBERS, "New community event: Monthly Gathering"]]
    assert not [c for c in calls if c[0] == "remove"]


def test_invitation_through_a_list_is_left_alone():
    # The admin is a member of a list the event invites, not a guest itself.
    for organizer in ("stranger@example.net", "alex@example.org"):
        events = [_series(organizer, attendees=[{"email": "list@example.org"}])]
        calls = run(events)
        assert not [c for c in calls if c[0] in ("remove", "mail")], organizer


def test_event_with_guests_left_out_is_left_alone():
    calls = run([_series("stranger@example.net", attendees=[], attendeesOmitted=True)])
    assert not [c for c in calls if c[0] in ("remove", "mail")]


def test_account_organized_event_needs_no_guests():
    calls = run([_series(ADMIN, attendees=[])], calendars=[])
    assert not [c for c in calls if c[0] in ("remove", "mail")]


def test_changed_or_cancelled_occurrences_alone_do_nothing():
    stranger = "stranger@example.net"
    calls = run([_occurrence(stranger, 3), _occurrence(stranger, 4, status="cancelled")])
    assert not [c for c in calls if c[0] in ("remove", "mail")]
