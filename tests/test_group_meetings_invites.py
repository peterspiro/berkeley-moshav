"""
Tests for how group_meetings/group_meetings.gs limits the invitations it
sends: no guests for changed occurrences, no invitation for a series with
many changed occurrences, and at most MAX_INVITING_CHANGES_PER_RUN inviting
changes a run, the rest held for sendHeldInvites. Run under Node with fake
Apps Script services (skipped if Node isn't installed).

All names, IDs, and addresses are made up.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = [ROOT / "group_meetings" / "event_rules.gs", ROOT / "group_meetings" / "group_meetings.gs"]

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")

CAL = "c_tech@group.calendar.google.com"
GROUP = {"email": "tech@example.org", "name": "Tech Circle", "calendarId": CAL,
         "zoomUrl": None, "passcode": None, "audience": None, "alsoInvite": []}

# The fakes record what the script asks of Google in `calls`. EXCEPTIONS is
# the number of changed occurrences each series has; GET is what
# Calendar.Events.get returns.
FAKES = r"""
const calls = [];
const props = {};
const PropertiesService = { getScriptProperties: () => ({
  getProperty: k => (k in props ? props[k] : null),
  setProperty: (k, v) => { props[k] = v; },
  setProperties: o => Object.assign(props, o),
  deleteProperty: k => { delete props[k]; },
  getKeys: () => Object.keys(props),
}) };
const LockService = { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => {} }) };
const Calendar = { Events: {
  patch: (body, cal, id, opts) => { calls.push(['patch', id, (body.attendees || []).map(a => a.email),
                                                (opts || {}).sendUpdates]); },
  list: (cal, params) => {
    calls.push(['list', params.iCalUID]);
    const items = [];
    for (let i = 0; i < EXCEPTIONS; i++) items.push({ id: `s_${i}`, recurringEventId: 'series1' });
    items.push({ id: 'other_1', recurringEventId: 'another' });
    return { items };
  },
  get: (cal, id) => GET,
} };
const MailApp = { sendEmail: o => { calls.push(['mail', o.to, o.subject]); } };
"""


def run(code: str, exceptions: int = 0, get=None):
    """Run code in a context holding the two scripts, GROUP, and the fakes;
    return the calls the script made."""
    values = {"GROUP": GROUP, "EXCEPTIONS": exceptions, "GET": get}
    prelude = "".join(f"const {k} = {json.dumps(v)};\n" for k, v in values.items())
    loads = "".join(f"vm.runInContext(fs.readFileSync({json.dumps(str(p))}, 'utf8'), ctx);\n"
                    for p in SCRIPTS)
    program = f"""
const vm = require('vm'), fs = require('fs');
const ctx = vm.createContext({{ console: {{ log() {{}}, warn() {{}}, error() {{}} }} }});
vm.runInContext({json.dumps(prelude + FAKES)}, ctx);
{loads}
vm.runInContext({json.dumps(code)}, ctx);
process.stdout.write(JSON.stringify(vm.runInContext('calls', ctx)));
"""
    result = subprocess.run(["node", "-e", program], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def _event(event_id="series1", **extra):
    return {"id": event_id, "iCalUID": f"{event_id}@google.com", "summary": "Tech meeting",
            "organizer": {"email": CAL},
            "start": {"dateTime": "2027-01-15T19:00:00-08:00"},
            "end": {"dateTime": "2027-01-15T20:00:00-08:00"}, **extra}


SERIES = _event(recurrence=["RRULE:FREQ=MONTHLY;BYDAY=3FR"])


def _handle(event, budget="null"):
    return f"handleEvent({json.dumps(event)}, GROUP, [GROUP], {budget});"


def _patches(calls):
    return [c[1:] for c in calls if c[0] == "patch"]


def test_series_with_few_exceptions_is_invited():
    calls = run(_handle(SERIES) + "calls.push(['allEvents', ALL_EVENTS_CALENDAR_ID]);",
                exceptions=5)
    all_events = calls[-1][1]
    assert _patches(calls) == [["series1", [all_events, GROUP["email"]], "all"]]
    assert ["list", "series1@google.com"] in calls
    assert not [c for c in calls if c[0] == "mail"]


def test_series_with_many_exceptions_is_not_invited_and_alerts_once():
    calls = run(_handle(SERIES) + _handle(SERIES), exceptions=6)
    patches = _patches(calls)
    # Only the all-events calendar (no email), on both runs.
    assert len(patches) == 2
    assert all(p[2] == "none" and GROUP["email"] not in p[1] for p in patches)
    mails = [c for c in calls if c[0] == "mail"]
    assert len(mails) == 1 and "6 changed occurrences" in mails[0][2]


def test_one_off_event_needs_no_exception_check():
    calls = run(_handle(_event("oneoff")))
    assert _patches(calls)[0][2] == "all"
    assert not [c for c in calls if c[0] == "list"]


def test_changed_occurrence_gets_no_guests():
    occurrence = _event("series1_20270219", recurringEventId="series1",
                        originalStartTime={"dateTime": "2027-02-19T19:00:00-08:00"})
    assert _patches(run(_handle(occurrence))) == []


def test_invitations_past_the_runs_limit_are_held_then_sent_by_hand():
    events = [_event(f"e{i}") for i in range(12)]
    code = ("const budget = { invites: 0, held: [] };\n"
            + "".join(_handle(e, "budget") for e in events)
            + "calls.push(['held', budget.held.map(h => h.eventId)]);")
    calls = run(code)
    patches = _patches(calls)
    assert [p[2] for p in patches] == ["all"] * 10 + ["none"] * 2
    assert calls[-1] == ["held", ["e10", "e11"]]


def test_send_held_invites():
    held = {f"{CAL}/e10": {"calendarId": CAL, "eventId": "e10", "summary": "Tech meeting",
                           "group": GROUP["email"]}}
    code = (f"setJson(PROP_GROUPS, [GROUP]); setJson(PROP_HELD_INVITES, {json.dumps(held)});"
            " sendHeldInvites(); calls.push(['left', getJson(PROP_HELD_INVITES, null)]);")
    calls = run(code, get=_event("e10"))
    assert _patches(calls)[0][0] == "e10" and _patches(calls)[0][2] == "all"
    assert calls[-1] == ["left", {}]


def test_forget_held_invites():
    held = {f"{CAL}/e10": {"calendarId": CAL, "eventId": "e10", "summary": "x", "group": "g"}}
    code = (f"setJson(PROP_HELD_INVITES, {json.dumps(held)}); forgetHeldInvites();"
            " calls.push(['left', getJson(PROP_HELD_INVITES, null)]);")
    calls = run(code)
    assert not _patches(calls) and calls[-1] == ["left", {}]
