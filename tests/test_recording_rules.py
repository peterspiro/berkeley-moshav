"""
Tests for group_meetings/recording_rules.gs, the recording links' pure
rules, run under Node with event_rules.gs (skipped if Node isn't
installed).

All names, IDs, and addresses are fictional.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from util.gdrive_config import DEFAULT_DRIVE_ID, MEETING_ADMIN_FOLDER_NAME

DIR = Path(__file__).resolve().parent.parent / "group_meetings"
FILES = [DIR / "event_rules.gs", DIR / "recording_rules.gs"]

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")

ROOM = "https://us06web.zoom.us/j/81234567890?pwd=enc"
OTHER_ROOM = "https://us06web.zoom.us/j/89999999999?pwd=enc"
COMMUNITY_ROOM = "https://us06web.zoom.us/j/85555555555?pwd=enc"
GROUPS = [
    {"email": "finance@example.org", "name": "Finance Circle", "aliases": ["money@example.org"],
     "calendarId": "c_fin@group.calendar.google.com", "zoomUrl": ROOM, "audience": None},
    {"email": "garden@example.org", "name": "Garden Club", "aliases": [],
     "calendarId": "c_gar@group.calendar.google.com", "zoomUrl": OTHER_ROOM, "audience": None},
    {"email": "finance-audit@example.org", "name": "Finance Circle Audit", "aliases": [],
     "calendarId": "c_aud@group.calendar.google.com", "zoomUrl": None, "audience": None},
    {"email": "cm-admins@example.org", "name": "Community Meetings Admins", "aliases": [],
     "calendarId": "c_cm@group.calendar.google.com", "zoomUrl": COMMUNITY_ROOM,
     "audience": "all.members@example.org", "calendarName": "Community Meetings"},
]
START = "2026-11-01T02:05:00Z"


def js(expr: str, **values):
    """Evaluate expr in a context holding the rules and values (as JSON
    globals); return the result, converted from JSON."""
    prelude = "".join(f"const {k} = {json.dumps(v)};\n" for k, v in values.items())
    files = json.dumps([str(f) for f in FILES])
    program = f"""
const vm = require('vm'), fs = require('fs');
const ctx = vm.createContext({{}});
for (const f of {files}) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx);
const out = vm.runInContext({json.dumps(prelude + "JSON.stringify(" + expr + ")")}, ctx);
process.stdout.write(out === undefined ? 'null' : out);
"""
    result = subprocess.run(["node", "-e", program], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def rec(meeting_id="87777777777", topic="Some meeting", **extra):
    return {"id": "uuid1", "meetingId": meeting_id, "topic": topic,
            "start": 1761962700000, "minutes": 60, "host": "z@example.org",
            "url": "https://zoom.us/rec/share/abc?pwd=p", "passcode": "x1", **extra}


def categorize(r, event=None, titles=None, choices=None):
    return js("categorizeRecording(r, {groups, event, recurringTitles: titles, choices})",
              r=r, groups=GROUPS, event=event, titles=titles or {}, choices=choices or {})


class TestCategorize:
    def test_a_groups_room(self):
        assert categorize(rec("81234567890")) == {"dest": "finance@example.org", "rule": "room"}

    def test_a_community_room(self):
        assert categorize(rec("85555555555"))["dest"] == "community"

    def test_a_choice_wins(self):
        r = rec("81234567890")
        assert categorize(r, choices={"uuid1": "garden@example.org"})["dest"] == "garden@example.org"

    def test_guests_audience_is_community(self):
        event = {"summary": "Finance Circle", "attendees": [
            {"email": "finance@example.org"}, {"email": "All.Members@example.org"}]}
        assert categorize(rec(), event) == {"dest": "community", "rule": "guests"}

    def test_guests_one_group_by_alias_or_calendar(self):
        assert categorize(rec(), {"attendees": [{"email": "money@example.org"}]})["dest"] == \
            "finance@example.org"
        event = {"attendees": [{"email": "c_gar@group.calendar.google.com"}]}
        assert categorize(rec(), event)["dest"] == "garden@example.org"

    def test_guests_two_groups_fall_through_to_the_title(self):
        event = {"summary": "Garden Club social", "attendees": [
            {"email": "finance@example.org"}, {"email": "garden@example.org"}]}
        assert categorize(rec(), event) == {"dest": "garden@example.org", "rule": "group name"}

    def test_recurring_title_ignores_case_and_spaces(self):
        titles = js("recurringTitleIndex(e)", e=[
            {"title": "BM: Member + Explorer Meetings (1st Sundays)", "dest": "community"}])
        event = {"summary": "bm:  Member + Explorer Meetings (1st Sundays) "}
        assert categorize(rec(), event, titles) == {"dest": "community",
                                                    "rule": "recurring title"}

    def test_recurring_title_from_the_zoom_topic(self):
        titles = {"weekly check-in": ["garden@example.org"]}
        assert categorize(rec(topic="Weekly Check-in"), None, titles)["dest"] == "garden@example.org"

    def test_recurring_title_on_two_sheets_is_uncategorized(self):
        titles = js("recurringTitleIndex(e)", e=[
            {"title": "Check-in", "dest": "garden@example.org"},
            {"title": "check-in", "dest": "finance@example.org"}])
        result = categorize(rec(topic="Check-in Finance Circle"), {"summary": "Check-in"}, titles)
        assert result["dest"] is None
        assert "different sheets" in result["rule"]

    def test_group_name_as_whole_words_longest_wins(self):
        assert categorize(rec(topic="Finance Circle Audit review"))["dest"] == \
            "finance-audit@example.org"
        assert categorize(rec(topic="Finance Circle: budget"))["dest"] == "finance@example.org"
        assert categorize(rec(topic="Financial Circle"))["dest"] is None

    def test_group_name_ignores_plurals(self):
        # "Garden Club" is matched by "Gardens Club" and "Garden Clubs".
        assert categorize(rec(topic="First Gardens Club Meeting"))["dest"] == "garden@example.org"
        assert categorize(rec(topic="Garden Clubs (2nd/4th Fridays)"))["dest"] == \
            "garden@example.org"
        assert js("nameWords('Meals Circle: Class, Bus, Ideas')") == "meal circle class bus idea"

    def test_community_calendar_name(self):
        assert categorize(rec(topic="Community Meetings: November"))["dest"] == "community"

    def test_group_name_beats_keyword(self):
        assert categorize(rec(topic="Finance Circle Listening Session"))["dest"] == \
            "finance@example.org"

    def test_keywords(self):
        assert categorize(rec(topic="Listening session on parking")) == {
            "dest": "community", "rule": "keyword"}
        assert categorize(rec(topic="ASK ME ANYTHING with the board"))["dest"] == "community"
        assert categorize(rec(topic='"Ask Anything" update'))["dest"] == "community"

    def test_admin_calendar_title_after_group_name(self):
        admin = {"bm: member + explorer meetings (1st sundays)": ["community"],
                 "garden club (old)": ["community"]}
        expr = "categorizeRecording(r, {groups, adminTitles: a})"
        r = rec(topic="BM: Member + Explorer Meetings (1st Sundays)")
        assert js(expr, r=r, groups=GROUPS, a=admin) == {"dest": "community",
                                                          "rule": "admin title"}
        # A circle's old series kept on the admin calendar still goes to it.
        assert js(expr, r=rec(topic="Garden Club (old)"), groups=GROUPS, a=admin)["dest"] == \
            "garden@example.org"
        # The group and community calendars' titles decide first.
        titles = {"bm: member + explorer meetings (1st sundays)": ["garden@example.org"]}
        assert js("categorizeRecording(r, {groups, recurringTitles: t, adminTitles: a})",
                  r=r, groups=GROUPS, t=titles, a=admin)["dest"] == "garden@example.org"

    def test_member_explorer_meetings_are_community(self):
        for title in ["BM: Member + Explorer Meeting (Topic: Home closings and move-in)",
                      "BM: MEMBER + EXPLORER  MEETINGS (5th Tuesdays)",
                      "BM: Member meetings, with Explorers"]:
            assert categorize(rec(topic=title)) == {"dest": "community", "rule": "keyword"}, title

    def test_information_sessions_are_omitted(self):
        assert js("[recordingOmitted('Berkeley Moshav: Information Session'), "
                  "recordingOmitted('Berkeley Moshav information  session'), "
                  "recordingOmitted('Explorer Orientation'), recordingOmitted(''), "
                  "recordingOmitted(undefined)]") == [True, True, False, False, False]

    def test_too_short(self):
        assert js("[recordingTooShort({duration: 0}), recordingTooShort({duration: 4}), "
                  "recordingTooShort({duration: 5}), recordingTooShort({})]") == \
            [True, True, False, True]

    def test_nothing_matches(self):
        assert categorize(rec(topic="Potluck"))["dest"] is None

    def test_recurring_titles_read_only_when_needed(self):
        expr = ("(() => { let calls = 0; const f = () => { calls++; return {}; };"
                " categorizeRecording(r, {groups, recurringTitles: f}); return calls; })()")
        assert js(expr, r=rec("81234567890"), groups=GROUPS) == 0
        assert js(expr, r=rec(), groups=GROUPS) == 1


class TestRecordingEvent:
    def event(self, start, end, location="https://zoom.us/j/87777777777", **extra):
        return {"start": {"dateTime": start}, "end": {"dateTime": end}, "location": location,
                **extra}

    def test_joined_early(self):
        e = self.event("2026-11-01T02:30:00Z", "2026-11-01T03:30:00Z")
        assert js("recordingEvent(r, [e])", r=rec(start=js("Date.parse(s)", s=START)), e=e) == e

    def test_too_early_or_after_its_end(self):
        start = js("Date.parse(s)", s=START)
        early = self.event("2026-11-01T03:00:00Z", "2026-11-01T04:00:00Z")
        over = self.event("2026-11-01T01:00:00Z", "2026-11-01T02:00:00Z")
        assert js("recordingEvent(r, [a, b])", r=rec(start=start), a=early, b=over) is None

    def test_needs_its_zoom_meeting(self):
        start = js("Date.parse(s)", s=START)
        e = self.event("2026-11-01T02:00:00Z", "2026-11-01T03:00:00Z", location="Room 1")
        assert js("recordingEvent(r, [e])", r=rec(start=start), e=e) is None
        e["description"] = '<a href="https://us02web.zoom.us/j/87777777777">Join</a>'
        assert js("recordingEvent(r, [e])", r=rec(start=start), e=e) == e

    def test_closest_start_wins(self):
        start = js("Date.parse(s)", s=START)
        a = self.event("2026-11-01T01:30:00Z", "2026-11-01T03:00:00Z", id="a")
        b = self.event("2026-11-01T02:00:00Z", "2026-11-01T03:00:00Z", id="b")
        assert js("recordingEvent(r, [a, b]).id", r=rec(start=start), a=a, b=b) == "b"


class TestRecordingLines:
    URL = "https://zoom.us/rec/share/abc?pwd=p"

    def lines(self, description, urls):
        return js("withRecordingLines(d, u)", d=description, u=urls)

    def test_plain_description_no_passcode(self):
        assert self.lines("Agenda", [self.URL]) == f"Recording: {self.URL}\n\nAgenda"
        assert "passcode" not in self.lines("Agenda", [self.URL])

    def test_html_and_empty_descriptions(self):
        assert self.lines("<b>Hi</b>", [self.URL]).endswith("<br><br><b>Hi</b>")
        assert self.lines("", [self.URL]) == f"Recording: {self.URL}"
        assert self.lines("Agenda", []) == "Agenda"

    def test_several_recordings_one_line_each(self):
        assert self.lines("Agenda", [self.URL, "https://zoom.us/rec/share/def"]) == (
            f"Recording: {self.URL}\nRecording: https://zoom.us/rec/share/def\n\nAgenda")

    def test_replaces_earlier_lines_and_duplicates(self):
        old = ("Recording: https://zoom.us/rec/share/OLD1 (passcode x1)\n"
               "Recording: https://zoom.us/rec/share/OLD2 (passcode x1)\n\nAgenda")
        assert self.lines(old, [self.URL]) == f"Recording: {self.URL}\n\nAgenda"

    def test_replaces_lines_calendar_rewrote_as_html(self):
        old = ('Recording: <a href="https://zoom.us/rec/share/OLD1?pwd=a&amp;b=1">'
               'https://zoom.us/rec/share/OLD1?pwd=a&amp;b=1</a> (passcode x1)<br>'
               'Recording: <a href="https://zoom.us/rec/share/OLD2">x</a><br><br>'
               '<b>Agenda</b><br>Join Zoom meeting: https://zoom.us/j/1')
        assert self.lines(old, [self.URL]) == (
            f"Recording: {self.URL}<br><br><b>Agenda</b><br>Join Zoom meeting: https://zoom.us/j/1")

    def test_leaves_a_later_recording_mention_alone(self):
        d = "Agenda\nRecording: ask the host first"
        assert self.lines(d, [self.URL]) == f"Recording: {self.URL}\n\n{d}"


class TestFromZoom:
    def test_reads_a_recording(self):
        m = {"uuid": "u==", "id": 81234567890, "topic": "T", "start_time": START,
             "duration": 75, "share_url": "https://zoom.us/rec/share/abc",
             "password": "x1", "recording_play_passcode": "enc+code"}
        assert js("recordingFromZoom(m, 'Z@Example.org')", m=m) == {
            "id": "u==", "meetingId": "81234567890", "topic": "T",
            "start": js("Date.parse(s)", s=START), "minutes": 75, "host": "z@example.org",
            "url": "https://zoom.us/rec/share/abc?pwd=enc%2Bcode", "passcode": "x1"}

    def test_ready_once_every_file_is(self):
        assert js("recordingReady(m)", m={"recording_files": [
            {"status": "completed"}, {}]}) is True
        assert js("recordingReady(m)", m={"recording_files": [
            {"status": "completed"}, {"status": "processing"}]}) is False
        assert js("recordingReady(m)", m={}) is False

    def test_uuid_path(self):
        assert js("uuidPath('abc==')") == "abc%3D%3D"
        assert js("uuidPath('/ab//c')") == "%252Fab%252F%252Fc"


class TestSheets:
    def test_row(self):
        assert js("recordingRow(r, 'Title', 46000.5, null)", r=rec(minutes=65)) == [
            46000.5, 46000.5, "Title", "https://zoom.us/rec/share/abc?pwd=p", "1:05", "", "",
            "uuid1"]
        assert js("recordingRow(r, '', 1)[2]", r=rec()) == "Some meeting"
        # The event with its line, in the hidden columns.
        ref = {"calendarId": "c_fin@group.calendar.google.com", "eventId": "e1_20261101"}
        assert js("recordingRow(r, 't', 1, ref).slice(5)", r=rec(), ref=ref) == [
            "c_fin@group.calendar.google.com", "e1_20261101", "uuid1"]

    def test_unassigned_row(self):
        assert js("unassignedRow(r, 'Potluck', 46000.5, 'no rule', null)", r=rec(minutes=65)) == [
            "", 46000.5, 46000.5, "Potluck", "https://zoom.us/rec/share/abc?pwd=p", "1:05",
            "z@example.org", "no rule", "", "", "uuid1"]

    def test_held_row(self):
        ref = {"calendarId": "c_fin@group.calendar.google.com", "eventId": "e1"}
        assert js("heldRow(r, 'Budget', 46000.5, 'finance@example.org', 'room', ref)",
                  r=rec(minutes=65), ref=ref) == [
            "finance@example.org", 46000.5, 46000.5, "Budget",
            "https://zoom.us/rec/share/abc?pwd=p", "1:05", "z@example.org", "room",
            "c_fin@group.calendar.google.com", "e1", "uuid1"]

    def test_id_last_and_event_columns_hidden(self):
        for headings in ("RECORDINGS_HEADINGS", "UNASSIGNED_HEADINGS", "HELD_HEADINGS"):
            h = js(headings)
            assert h[-1] == "Recording ID", headings
            assert h[-3:] == js("HIDDEN_HEADINGS"), headings

    def test_headings_match_rows(self):
        assert js("RECORDINGS_HEADINGS.length") == len(js("recordingRow(r, 't', 1)", r=rec()))
        assert js("UNASSIGNED_HEADINGS.length") == \
            len(js("unassignedRow(r, 't', 1, 'why')", r=rec()))
        assert js("HELD_HEADINGS.length") == \
            len(js("heldRow(r, 't', 1, 'g@example.org', 'why')", r=rec()))
        assert "Passcode" not in js("RECORDINGS_HEADINGS.concat(UNASSIGNED_HEADINGS)")

    def test_day_follows_when(self):
        for headings in ("RECORDINGS_HEADINGS", "UNASSIGNED_HEADINGS", "HELD_HEADINGS"):
            h = js(headings)
            assert h.index("Day") == h.index("When") + 1, headings

    def test_length_minutes(self):
        assert js("[lengthMinutes('1:05'), lengthMinutes('0:04'), lengthMinutes(' 12:00 '), "
                  "lengthMinutes(''), lengthMinutes('5'), lengthMinutes(undefined)]") == [
            65, 4, 720, None, None, None]

    def test_relay_out_old_rows(self):
        old = ["When", "Title", "Recording", "Passcode", "Length", "Zoom topic", "Recording ID"]
        rows = [[46000.5, "Long", "https://l", "123", "1:05", "T", "u1"],
                [46000.6, "Short", "https://s", "456", "0:04", "T", "u2"],
                [46000.7, "Odd", "https://o", "", "", "T", "u3"]]
        out = js("relayOutRows(o, r, RECORDINGS_HEADINGS, MIN_RECORDING_MINUTES)", o=old, r=rows)
        # Day, which the old layout lacked, is taken from When.
        assert out == {"rows": [[46000.5, 46000.5, "Long", "https://l", "1:05", "", "", "u1"],
                                [46000.7, 46000.7, "Odd", "https://o", "", "", "", "u3"]],
                       "dropped": 1}

    def test_relay_out_unassigned_and_short_rows(self):
        old = ["Group", "When", "Title", "Recording", "Passcode", "Length", "Zoom topic",
               "Zoom user", "Why", "Recording ID"]
        rows = [["community", 1, "A", "https://a", "1", "0:30", "T", "z@example.org", "w", "u1"],
                ["", 2, "B", "https://b", "2", "0:02", "T", "z@example.org", "w", "u2"]]
        out = js("relayOutRows(o, r, UNASSIGNED_HEADINGS, 5)", o=old, r=rows)
        assert out == {"rows": [["community", 1, 1, "A", "https://a", "0:30", "z@example.org",
                                 "w", "", "", "u1"]], "dropped": 1}
        # A tab already up to date is unchanged.
        current = js("relayOutRows(UNASSIGNED_HEADINGS, r, UNASSIGNED_HEADINGS, 5)",
                     r=out["rows"])
        assert current == {"rows": out["rows"], "dropped": 0}

    def test_published_addresses(self):
        values = [["View the Circle Structure. Coordinating Circle: ..."],
                  ["Group", "Parent", "Publish recordings", "Type", "Gather ID", "Address"],
                  ["Finance Circle", "", "Yes", "circle", "1", "Finance@Example.org"],
                  ["Garden Club", "", "No", "club", "2", "garden@example.org"],
                  ["Audit", "", "", "working group", "3", "audit@example.org"],
                  ["Tech", "", "yes", "circle", "4"],
                  ["Meals Circle", "", " YES ", "circle", "5", "meals@example.org"]]
        assert js("publishedAddresses(v)", v=values) == ["finance@example.org",
                                                         "meals@example.org"]
        assert js("publishedAddresses(v)", v=[["Group", "Address"], ["A", "a@example.org"]]) == []
        assert js("publishedAddresses(undefined)") == []

    def test_sheet_serial(self):
        assert js("sheetSerial('1899-12-31T00:00:00')") == 1
        assert js("sheetSerial('2026-11-01T18:00:00')") == 46327.75
        assert js("UNASSIGNED_HEADINGS[UNASSIGNED_WHY_COLUMN]") == "Why"

    def test_unassigned_help(self):
        text = js("UNASSIGNED_HELP")
        for words in ('"community"', "delete its row", "within the hour", "held"):
            assert words in text, words

    def test_override(self):
        for typed, dest in [("Finance Circle", "finance@example.org"), (" money@Example.org ", "finance@example.org"),
                            ("Community", "community"), ("community meetings", "community"),
                            ("Community Meetings Admins", "community"), ("Nope", None),
                            ("", None)]:
            assert js("overrideDestination(t, groups)", t=typed, groups=GROUPS) == dest, typed



class TestReport:
    ITEM = {"title": "Finance Circle", "when": "Sat Oct 31, 7:05 PM\u20138:05 PM", "topic": "F",
            "host": "z@example.org", "url": "https://zoom.us/rec/share/abc", "rule": "room",
            "sheet": "Finance Circle Meeting Recordings", "sheetUrl": "https://s/fin",
            "unassigned": False, "event": "link added",
            "eventUrl": "https://calendar.example/e"}
    LOST = {**ITEM, "title": "Potluck", "rule": "no rule matched its title", "unassigned": True,
            "sheet": "Community Meeting Recordings, Unassigned tab", "sheetUrl": "https://s/com",
            "event": "no event found", "eventUrl": None}

    def report(self, items, backfill=False):
        return js("recordingsReport(items, {alertEmail: 'a@example.org', backfill: b})",
                  items=items, b=backfill)

    def test_says_how_each_was_assigned(self):
        r = self.report([self.ITEM])
        assert r["to"] == "a@example.org"
        assert r["subject"] == "1 Zoom recording linked"
        body = r["body"]
        assert "Sheet: Finance Circle Meeting Recordings (held in its Zoom room)" in body
        assert "Calendar event: link added\n  Event: https://calendar.example/e" in body
        assert "agenda doc gets the links" in body
        assert "- Finance Circle Meeting Recordings: https://s/fin" in body
        assert "Group column" not in body

    def test_unassigned_first_with_how_to_assign(self):
        r = self.report([self.ITEM, self.LOST], backfill=True)
        assert r["subject"] == "Recordings backfill: 2 Zoom recordings linked, 1 unassigned"
        body = r["body"]
        assert body.index("Potluck") < body.index('"Finance Circle"')
        assert ("UNASSIGNED: Community Meeting Recordings, Unassigned tab "
                "(no rule matched its title)") in body
        assert "Group column" in body
        assert "- Community Meeting Recordings: https://s/com" in body

    def test_moved_and_already_listed(self):
        moved = {**self.ITEM, "moved": True, "event": None,
                 "sheet": "Garden Club Meeting Recordings (already listed)"}
        body = self.report([moved])["body"]
        assert "(already listed) (moved off the Unassigned tab)" in body
        assert "- Garden Club Meeting Recordings: https://s/fin" in body

    def test_held_recordings(self):
        held = {**self.ITEM, "title": "Budget", "held": True, "group": "Finance Circle",
                "sheet": "Held Meeting Recordings", "sheetUrl": "https://s/held",
                "event": "not linked, as it's held"}
        r = self.report([self.ITEM, held, self.LOST])
        assert r["subject"] == "3 Zoom recordings linked, 1 unassigned, 1 held"
        body = r["body"]
        # Unassigned, then held, then the rest.
        assert body.index("Potluck") < body.index('"Budget"') < body.index('"Finance Circle"')
        assert ("HELD: Held Meeting Recordings, as Finance Circle hasn't chosen to publish its "
                "recordings (held in its Zoom room)") in body
        # Its link is shown, as the report goes only to the alert address.
        assert body.count("Recording: https://zoom.us/rec/share/abc") == 3
        assert "until its group's Publish recordings is Yes" in body
        plain = self.report([self.ITEM])
        assert "HELD:" not in plain["body"] and "Held Meeting Recordings" not in plain["body"]
        assert "held" not in plain["subject"]

    def test_describe_rule(self):
        assert js("describeRule('keyword')") == \
            ('its title says "listening session" or "ask me anything" or "ask anything" or '
             '"member + explorer meeting" or "member meetings, with explorers"')
        assert js("describeRule('something else')") == "something else"


def test_month_windows():
    now = js("Date.parse('2026-02-10T00:00:00Z')")
    assert js("monthWindows('2025-11-15', now)", now=now) == [
        {"month": "2025-11", "from": "2025-11-01", "to": "2025-11-30"},
        {"month": "2025-12", "from": "2025-12-01", "to": "2025-12-31"},
        {"month": "2026-01", "from": "2026-01-01", "to": "2026-01-31"},
        {"month": "2026-02", "from": "2026-02-01", "to": "2026-02-28"},
    ]


def test_format_length():
    assert js("[formatLength(0), formatLength(59.6), formatLength(125)]") == [
        "0:00", "1:00", "2:05"]


def test_project_compiles_together():
    """The project's files share one scope: they must parse, with no name
    declared twice."""
    files = json.dumps([str(f) for f in sorted(DIR.glob("*.gs"))])
    program = f"""
const vm = require('vm'), fs = require('fs');
const ctx = vm.createContext({{}});
for (const f of {files}) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx, {{filename: f}});
"""
    subprocess.run(["node", "-e", program], check=True)


def test_circle_agendas_compiles_together():
    """circle_agendas, with its recordings.gs, parses as one script (as Apps
    Script runs a project's files), declaring no name twice. Compiled, not
    run: its constants call Apps Script services."""
    files = json.dumps([str(f) for f in sorted((DIR.parent / "circle_agendas").glob("*.gs"))])
    program = f"""
const vm = require('vm'), fs = require('fs');
new vm.Script({files}.map(f => fs.readFileSync(f, 'utf8')).join('\\n;\\n'));
"""
    subprocess.run(["node", "-e", program], check=True)


def test_circle_agendas_finds_the_sheets_group_meetings_makes():
    ours = (DIR / "recordings.gs").read_text() + (DIR / "recording_rules.gs").read_text()
    theirs = (DIR.parent / "circle_agendas" / "recordings.gs").read_text()
    prop = re.search(r"const SHEET_PROPERTY = '([^']+)';", ours).group(1)
    tab = re.search(r"const RECORDINGS_TAB = '([^']+)';", ours).group(1)
    assert f"const RECORDINGS_SHEET_PROPERTY = '{prop}';" in theirs
    assert f"const RECORDINGS_SHEET_TAB = '{tab}';" in theirs
    for heading in ("When", "Recording"):
        assert f"'{heading}'" in ours and f"col('{heading}')" in theirs


def test_both_projects_name_the_publish_column_alike():
    ours = (DIR / "recording_rules.gs").read_text()
    theirs = (DIR.parent / "circle_agendas" / "structure.gs").read_text()
    for name in ("PUBLISH_HEADING", "STRUCTURE_SHEET_NAME", "STRUCTURE_TAB_NAME",
                 "STRUCTURE_SHEET_PROPERTY"):
        value = re.search(rf"const {name} = '([^']+)';", ours).group(1)
        assert f"const {name} = '{value}';" in theirs, name
    assert "['address', 'Address']" in theirs


def test_shared_drive_matches_python():
    text = (DIR / "recordings.gs").read_text()
    assert f"const SHARED_DRIVE_ID = '{DEFAULT_DRIVE_ID}';" in text
    assert f"const MEETING_ADMIN_FOLDER_NAME = '{MEETING_ADMIN_FOLDER_NAME}';" in text
