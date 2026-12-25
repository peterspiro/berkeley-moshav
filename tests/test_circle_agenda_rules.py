"""
Tests for circle_agendas/agenda_rules.gs, the agenda arithmetic, run under
Node (skipped if Node isn't installed).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from util.google_group_footer import ITEM_TYPE_SHARED_DRIVE, build_footer_block

RULES = Path(__file__).resolve().parent.parent / "circle_agendas" / "agenda_rules.gs"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")


def js(expr: str):
    """Evaluate expr in a context holding agenda_rules.gs; return the result,
    converted from JSON."""
    program = f"""
const vm = require('vm'), fs = require('fs');
const ctx = vm.createContext({{}});
vm.runInContext(fs.readFileSync({json.dumps(str(RULES))}, 'utf8'), ctx);
const out = vm.runInContext({json.dumps("JSON.stringify(" + expr + ")")}, ctx);
process.stdout.write(out === undefined ? 'null' : out);
"""
    result = subprocess.run(["node", "-e", program], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


class TestScheduleTimes:
    def test_closing_round_gets_the_time_left(self):
        # 19:30, 90 minutes, items of 10, 3, 2, 3, 20, 20, 20, 5.
        result = js("scheduleTimes(1170, [10, 3, 2, 3, 20, 20, 20, 5], 90)")
        assert [js(f"formatTime({t})") for t in result["starts"]] == [
            "7:30", "7:40", "7:43", "7:45", "7:48", "8:08", "8:28", "8:48"]
        assert js(f"formatTime({result['closingStart']})") == "8:53"
        assert result["closingMinutes"] == 7
        assert js(f"formatTime({result['end']})") == "9:00"

    def test_overrun_gives_negative_closing(self):
        assert js("scheduleTimes(600, [50, 20], 60)")["closingMinutes"] == -10

    def test_no_items(self):
        assert js("scheduleTimes(600, [], 30)") == {
            "starts": [], "closingStart": 600, "closingMinutes": 30, "end": 630}


class TestTopicCount:
    # A meeting's items other than topics take 18 minutes.
    @pytest.mark.parametrize("total, topics", [
        (90, 6),   # 67 spare: 6 topics, closing round 12
        (83, 6),   # exactly 6 topics and a 5-minute closing round
        (82, 5),   # a minute short of a sixth
        (60, 3),
        (33, 1),
        (32, 0),   # too short for one
        (15, 0),   # the other items already overrun
    ])
    def test_counts(self, total, topics):
        assert js(f"topicCount({total}, 18)") == topics

    def test_closing_round_keeps_at_least_five_minutes(self):
        # From 23 minutes, the shortest meeting with 5 left after the other items.
        counts = js("Array.from({length: 158}, (_, i) => topicCount(23 + i, 18))")
        for total, n in zip(range(23, 181), counts):
            closing = total - 18 - 10 * n
            assert 5 <= closing < 15

    def test_unreadable_length(self):
        assert js("topicCount(NaN, 18)") == 0


class TestFormatTime:
    @pytest.mark.parametrize("minutes, text", [
        (0, "12:00"), (545, "9:05"), (720, "12:00"), (735, "12:15"), (1170, "7:30"),
        (1440 + 30, "12:30")])
    def test_formats(self, minutes, text):
        assert js(f"formatTime({minutes})") == text


class TestParsing:
    @pytest.mark.parametrize("text, minutes", [
        ("19:30", 1170), (" 9:05 ", 545), ("7:30 pm", 1170), ("7:30PM", 1170),
        ("7 p.m.", 1140), ("12:15 am", 15), ("12 pm", 720),
        ("25:00", None), ("19", None), ("13 pm", None), ("9:75", None), ("soon", None),
        ("", None)])
    def test_parse_time(self, text, minutes):
        assert js(f"parseTime({json.dumps(text)})") == minutes

    @pytest.mark.parametrize("text, minutes", [
        ("20", 20), (" 5 min", 5), ("10 minutes", 10),
        ("about 10", None), ("1.5", None), ("", None)])
    def test_parse_minutes(self, text, minutes):
        assert js(f"parseMinutes({json.dumps(text)})") == minutes

    @pytest.mark.parametrize("text, minutes", [
        ("1.5", 90), ("2 h", 120), ("0.75 hours", 45), ("1 hour", 60),
        ("1:30", 90), (" 0:45 ", 45), ("2:00", 120),
        ("1:75", None), ("1:3", None), ("90 min", None), ("", None)])
    def test_parse_hours(self, text, minutes):
        assert js(f"parseHours({json.dumps(text)})") == minutes


class TestHeaderTimeText:
    @pytest.mark.parametrize("line, text", [
        ("Time  19:30     Place  ", "19:30"),
        ("Time 7:30 pm Place Zoom", "7:30 pm"),
        ("Time 19:30", "19:30"),
        ("Time  19:30     Duration (hours)  1.5     Place  Zoom room", "19:30"),
        ("Time  7:30 pm     Duration (h:mm or h.hh format)  1.5     Place", "7:30 pm"),
        ("Time  Place", ""),
        ("When?", "")])
    def test_reads_time(self, line, text):
        assert js(f"headerTimeText({json.dumps(line)})") == text

    @pytest.mark.parametrize("line, text", [
        ("Time  19:30     Duration (hours)  1.5     Place  Zoom room", "1.5"),
        ("Time  19:30     Duration (h:mm or h.hh format)  1:30     Place  Zoom room", "1:30"),
        ("Time  19:30     Duration (h:mm or h.hh)  1:30     Place  Zoom room", "1:30"),
        ("Time 19:30 Duration 1:30", "1:30"),
        ("Time 19:30 Place Zoom", ""),
        ("Time  19:30     Duration (hours)     Place", "")])
    def test_reads_hours(self, line, text):
        assert js(f"headerHoursText({json.dumps(line)})") == text


class TestRoleChoices:
    def test_placeholder_names_holders_vacant(self):
        options = js('roleChoices(["Ann", "Bo"], ["Bo", "Cy", "", "—", "Vacant"])')
        assert options == [
            {"optionId": "dropdownItem.none", "displayValue": "—"},
            {"optionId": "dropdownItem.m0", "displayValue": "Ann"},
            {"optionId": "dropdownItem.m1", "displayValue": "Bo"},
            {"optionId": "dropdownItem.m2", "displayValue": "Cy"},
            {"optionId": "dropdownItem.vacant", "displayValue": "Vacant"}]

    def test_no_names_still_two_choices(self):
        assert len(js("roleChoices([], [])")) == 2

    def test_at_most_fifty(self):
        names = json.dumps([f"P{i}" for i in range(60)])
        assert len(js(f"roleChoices({names}, [])")) == 50

    @pytest.mark.parametrize("holder, option_id", [
        ("Bo", "dropdownItem.m1"), (" Bo ", "dropdownItem.m1"), ("Vacant", "dropdownItem.vacant"),
        ("", "dropdownItem.none"), ("Zed", "dropdownItem.none")])
    def test_option_id(self, holder, option_id):
        expr = f'roleOptionId(roleChoices(["Ann", "Bo"], []), {json.dumps(holder)})'
        assert js(expr) == option_id


class TestUpdatedRoleChoices:
    EXISTING = [
        {"optionId": "dropdownItem.none", "displayValue": "Name"},
        {"optionId": "dropdownItem.m0", "displayValue": "Ann"},
        {"optionId": "dropdownItem.m1", "displayValue": "Bo"},
        {"optionId": "dropdownItem.m2", "displayValue": "Cy"},
        {"optionId": "dropdownItem.hand", "displayValue": "Guest Rae"},
        {"optionId": "dropdownItem.vacant", "displayValue": "Vacant"}]

    def update(self, names, selected, existing=None):
        return js(f"updatedRoleChoices({json.dumps(existing or self.EXISTING)}, "
                  f"{json.dumps(names)}, {json.dumps(selected)})")

    def test_keeps_ids_adds_new_drops_unshown(self):
        # Ann stays; Bo left but is shown; Cy left and isn't; Dee joined;
        # the hand-added guest isn't shown.
        # The old "Name" placeholder becomes the dash, keeping its ID.
        result = self.update(["Ann", "Dee"], ["dropdownItem.m1", "dropdownItem.none"])
        assert result == {"options": [
            {"optionId": "dropdownItem.none", "displayValue": "—"},
            {"optionId": "dropdownItem.m0", "displayValue": "Ann"},
            {"optionId": "dropdownItem.m3", "displayValue": "Dee"},
            {"optionId": "dropdownItem.m1", "displayValue": "Bo"},
            {"optionId": "dropdownItem.vacant", "displayValue": "Vacant"}], "replacements": {}}

    def test_initial_loses_its_period_keeping_its_id(self):
        existing = [{"optionId": "dropdownItem.none", "displayValue": "—"},
                    {"optionId": "dropdownItem.m0", "displayValue": "Ada L."},
                    {"optionId": "dropdownItem.m1", "displayValue": "Ben"},
                    {"optionId": "dropdownItem.vacant", "displayValue": "Vacant"}]
        result = self.update(["Ada L", "Ben"], ["dropdownItem.m0"], existing)
        assert result["options"][1:3] == [{"optionId": "dropdownItem.m0", "displayValue": "Ada L"},
                                          {"optionId": "dropdownItem.m1", "displayValue": "Ben"}]
        assert result["replacements"] == {}

    def test_keeps_shown_hand_added_choice(self):
        options = self.update(["Ann"], ["dropdownItem.hand"])["options"]
        assert {"optionId": "dropdownItem.hand", "displayValue": "Guest Rae"} in options

    def test_unchanged(self):
        existing = js('roleChoices(["Ann", "Bo"], [])')
        result = self.update(["Ann", "Bo"], ["dropdownItem.m1"], existing)
        assert js(f"sameChoices({json.dumps(existing)}, {json.dumps(result['options'])})") is True

    def test_new_names_never_reuse_a_gone_choices_id(self):
        result = self.update(["Zed"], [])
        ids = {o["optionId"] for o in result["options"]}
        assert ids.isdisjoint({"dropdownItem.m0", "dropdownItem.m1", "dropdownItem.m2",
                               "dropdownItem.hand"})

    def test_replaces_choices_past_the_limit(self):
        names = [f"P{i}" for i in range(60)]
        result = self.update(names, ["dropdownItem.m2"])
        # Cy is shown, but comes after 48 names: past the limit.
        assert result["replacements"] == {"dropdownItem.m2": "dropdownItem.none"}
        assert len(result["options"]) == 50


class TestDateFromDisplayText:
    @pytest.mark.parametrize("text, date", [
        ("2026-11-03", "2026-11-03"), ("11/05/2026", "2026-11-05"), ("1/5/2027", "2027-01-05"),
        (" 12/31/2026 ", "2026-12-31"), ("13/01/2026", None), ("Nov 5, 2026", "2026-11-05"),
        ("September 30, 2027", "2027-09-30"), ("Foo 5, 2026", None), ("", None),
        (None, None)])
    def test_reads(self, text, date):
        assert js(f"dateFromDisplayText({json.dumps(text)})") == date


class TestTermEnded:
    @pytest.mark.parametrize("date, ended", [
        ("2026-11-02", True), ("2026-11-03", False), ("2027-01-01", False), ("", False),
        ("Nov 2, 2026", False)])
    def test_ended(self, date, ended):
        assert js(f'termEnded({json.dumps(date)}, "2026-11-03")') is ended


class TestMeetingIdFromUrl:
    @pytest.mark.parametrize("url, meeting_id", [
        ("https://script.google.com/macros/s/X/exec?action=times&doc=D&meeting=ab12cd34",
         "ab12cd34"),
        ("https://x/exec?meeting=a-b_c&action=item", "a-b_c"),
        ("https://x/exec?action=times&doc=D", None),
        ("", None)])
    def test_reads_id(self, url, meeting_id):
        assert js(f"meetingIdFromUrl({json.dumps(url)})") == meeting_id


class TestAnnounceUrl:
    ARGS = {
        "to": "tech@example.org", "circleName": "Technology Circle",
        "date": "2026-12-04", "zoomUrl": "https://us02web.zoom.us/j/123",
        "agendaUrl": "https://docs.google.com/document/d/D/edit?tab=t.abc"}

    def _parts(self, **changes):
        from urllib.parse import parse_qs, urlsplit
        url = js(f"announceUrl({json.dumps({**self.ARGS, **changes})})")
        assert url.startswith("https://mail.google.com/mail/?view=cm&fs=1&")
        assert js(f"isAnnounceUrl({json.dumps(url)})") is True
        # Not mistaken for one of the meeting's web app links.
        assert js(f"meetingIdFromUrl({json.dumps(url)})") is None
        query = parse_qs(urlsplit(url).query)
        return query["to"][0], query["su"][0], query["body"][0]

    def test_announces_the_meeting(self):
        to, subject, body = self._parts()
        assert to == "tech@example.org"
        assert subject == "Agenda ready: Dec 4 Technology Circle meeting"
        assert body == (
            "Hello Technology Circle,\n\n"
            "The agenda for our Fri Dec 4 meeting is ready:\n"
            "https://docs.google.com/document/d/D/edit?tab=t.abc\n\n"
            "Please review it, and let me know of any change requests as soon as possible.\n\n"
            "Thank you!\n\n"
            "Zoom: https://us02web.zoom.us/j/123")

    def test_leaves_out_what_it_cannot_read(self):
        _, subject, body = self._parts(date="soon", zoomUrl=None)
        assert subject == "Agenda ready: Technology Circle meeting"
        assert body == (
            "Hello Technology Circle,\n\n"
            "The agenda for our meeting is ready:\n"
            "https://docs.google.com/document/d/D/edit?tab=t.abc\n\n"
            "Please review it, and let me know of any change requests as soon as possible.\n\n"
            "Thank you!")

    @pytest.mark.parametrize("name", ["Technology Circle", "Food, Fun & Fêtes Circle"])
    def test_recipient_can_be_read_back(self, name):
        args = json.dumps({**self.ARGS, "circleName": name})
        assert js(f"announceRecipient(announceUrl({args}))") == {
            "to": "tech@example.org", "circleName": name}

    def test_other_links_have_no_recipient(self):
        assert js('announceRecipient("https://x/exec?action=times&doc=D&meeting=m")') is None
        assert js("announceRecipient(null)") is None

    def test_other_links_are_not_announce_links(self):
        assert js('isAnnounceUrl("https://x/exec?action=times&doc=D&meeting=m")') is False
        assert js("isAnnounceUrl(null)") is False


class TestFormatHours:
    @pytest.mark.parametrize("minutes, text", [(90, "1.5"), (120, "2"), (45, "0.75"), (100, "1.67")])
    def test_formats(self, minutes, text):
        assert js(f"formatHours({minutes})") == text


class TestParseCircleFooter:
    CAL = "c_abc123@group.calendar.google.com"
    ZOOM = "https://us06web.zoom.us/j/81234567890?pwd=enc"

    def test_reads_python_written_folder_footer(self):
        footer = "Notes\n\n" + build_footer_block(
            "1093", "FOLDER_id-1", "https://g", "Technology Circle",
            calendar_id=self.CAL, zoom_url=self.ZOOM, zoom_passcode="123456")
        assert js(f"parseCircleFooter({json.dumps(footer)})") == {
            "name": "Technology Circle", "gatherUrl": "https://g/groups/1093",
            "gatherId": "1093", "driveItemId": "FOLDER_id-1",
            "calendarId": self.CAL, "zoomUrl": self.ZOOM}

    def test_reads_shared_drive_footer_without_calendar(self):
        footer = build_footer_block("7", "0AFqDRIVE", "https://g", "Garden Pod",
                                    item_type=ITEM_TYPE_SHARED_DRIVE)
        assert js(f"parseCircleFooter({json.dumps(footer)})") == {
            "name": "Garden Pod", "gatherUrl": "https://g/groups/7", "gatherId": "7",
            "driveItemId": "0AFqDRIVE", "calendarId": None,
            "zoomUrl": None}

    def test_no_managed_block(self):
        assert js("parseCircleFooter('Just notes')") == {
            "name": None, "gatherUrl": None, "gatherId": None, "driveItemId": None,
            "calendarId": None, "zoomUrl": None}


class TestAboutReorder:
    OLD = ["Aims & Domain", "Parent Circle", "Sub-Circles", "Zoom room",
           "Circle email address", "Google Drive Folder", "Policies folder",
           "Other Key Links"]

    def test_old_drive_folder_labels_get_the_new_name(self):
        assert js("aboutLabel('Circle Google Drive Folder')") == "Google Drive Folder"
        assert js("aboutLabel('Circle Drive Folder\\nmore')") == "Google Drive Folder"
        assert js("aboutLabel(' Zoom room ')") == "Zoom room"

    def test_moves_only_the_rows_the_scripts_fill_in(self):
        assert js(f"aboutReorder({json.dumps(self.OLD)})")["move"] == [
            "Parent Circle", "Sub-Circles", "Zoom room", "Circle email address",
            "Google Drive Folder"]

    def test_moving_them_gives_the_new_order(self):
        plan = js(f"aboutReorder({json.dumps(self.OLD)})")
        kept = [label for label in self.OLD if label not in plan["move"]]
        # A doc as old as OLD lacks the rows added later.
        target = [label for label in js("ABOUT_LABELS") if label not in js("ABOUT_ADDED_LATER")]
        assert [label for label in target if label not in plan["move"]] == kept

    def test_already_in_order(self):
        assert js("aboutReorder(ABOUT_LABELS)") == {"move": [], "order": js("ABOUT_LABELS")}

    def test_unexpected_rows(self):
        labels = self.OLD[:-1] + ["Notes"]
        error = js(f"aboutReorder({json.dumps(labels)})")["error"]
        assert "missing: Other Key Links" in error and "unexpected: Notes" in error

    def test_rows_added_later_may_be_missing(self):
        assert js("aboutReorder(ABOUT_LABELS.filter(l => !ABOUT_ADDED_LATER.includes(l)))")[
            "move"] == []
        plan = js(f"aboutReorder({json.dumps(self.OLD)})")
        assert "error" not in plan
        assert not set(plan["move"]) & {"Circle calendar", "Remind before meetings"}
        assert "Circle calendar" not in plan["order"]

    def test_new_rows_come_below_zoom_room(self):
        labels = js("ABOUT_LABELS")
        i = labels.index("Zoom room")
        assert labels[i + 1:i + 3] == ["Circle calendar", "Remind before meetings"]

    def test_where_to_add_the_new_rows(self):
        layout2 = js("ABOUT_LABELS.filter(l => !ABOUT_ADDED_LATER.includes(l))")
        adds = js(f"aboutRowsToAdd({json.dumps(layout2)})")
        assert adds == [{"label": "Circle calendar", "index": 3},
                        {"label": "Remind before meetings", "index": 4}]
        labels = list(layout2)
        for add in adds:
            labels.insert(add["index"], add["label"])
        assert labels == js("ABOUT_LABELS")
        assert js("aboutRowsToAdd(ABOUT_LABELS)") == []
        with_calendar = [l for l in js("ABOUT_LABELS") if l != "Remind before meetings"]
        assert js(f"aboutRowsToAdd({json.dumps(with_calendar)})") == [
            {"label": "Remind before meetings", "index": 4}]
        assert "Zoom room" in js(
            f"aboutRowsToAdd({json.dumps([l for l in layout2 if l != 'Zoom room'])})")["error"]

    def test_calendar_url_matches_the_footer(self):
        from util.google_group_footer import calendar_url
        for cal in ["c_abc123@group.calendar.google.com", "a?>", "ab", "abc", "abcd",
                    "share@example.org"]:
            assert js(f"calendarUrl({json.dumps(cal)})") == calendar_url(cal)

    def test_reminder_default_and_examples_parse_as_meant(self):
        # The default, and each example in the label's grey line, reads as
        # the setting it shows.
        group_rules = RULES.parent.parent / "group_meetings" / "event_rules.gs"
        hint = js("REMINDER_HINT")
        examples = hint.split("e.g. ")[1].split("; ")
        assert examples[-1] == "none"
        texts = [js("REMINDER_DEFAULT_TEXT")] + examples
        program = f"""
const vm = require('vm'), fs = require('fs');
const ctx = vm.createContext({{}});
vm.runInContext(fs.readFileSync({json.dumps(str(group_rules))}, 'utf8'), ctx);
process.stdout.write(JSON.stringify({json.dumps(texts)}.map(t =>
  vm.runInContext('parseReminderLeads(' + JSON.stringify(t) + ')', ctx))));
"""
        out = json.loads(subprocess.run(["node", "-e", program], capture_output=True, text=True,
                                        check=True).stdout)
        hour = 60 * 60 * 1000
        assert out == [{"leads": [24 * hour]}, {"leads": [48 * hour]}, {"leads": [90 * 60 * 1000]},
                       {"leads": [48 * hour, hour]}, {"leads": []}]

    def test_hand_filled_rows_out_of_order(self):
        labels = ["Policies folder"] + [l for l in self.OLD if l != "Policies folder"]
        assert "another order" in js(f"aboutReorder({json.dumps(labels)})")["error"]


class TestListIndents:
    def test_outer_level(self):
        assert js("listIndents(0)") == pytest.approx({"firstLine": 5.76, "start": 19.44})

    def test_each_nested_level_is_a_quarter_inch_further_in(self):
        assert js("listIndents(2)") == pytest.approx({"firstLine": 41.76, "start": 55.44})

    def test_fixes_only_paragraphs_with_other_indents(self):
        fixes = js("listIndentFixes(["
                   "{start: 1, end: 5, level: 0, firstLine: 5.76, indentStart: 19.44},"
                   "{start: 5, end: 9, level: 1, firstLine: 54, indentStart: 72},"
                   "{start: 9, end: 12, level: 0}])")
        assert fixes == [
            pytest.approx({"start": 5, "end": 9, "firstLine": 23.76, "indentStart": 37.44}),
            pytest.approx({"start": 9, "end": 12, "firstLine": 5.76, "indentStart": 19.44}),
        ]


class TestNewMeetingPlan:
    HOUR = 60 * 60 * 1000
    # Milliseconds for 2026-12-10 at the given hour (UTC, which is all the
    # plan compares).
    @classmethod
    def at(cls, hour):
        return 1796860800000 + hour * cls.HOUR

    @staticmethod
    def plan(tabs, date, start_text="7:30 PM", now=0):
        event = {"date": date, "startText": start_text,
                 "start": js(f"parseTime({json.dumps(start_text)})"), "now": now}
        tabs = [{"start": None, "end": 0, **t} for t in tabs]
        return js(f"newMeetingPlan({json.dumps(tabs)}, {json.dumps(event)})")

    def test_first_meeting_has_no_previous(self):
        assert self.plan([], "2026-11-24") == {"title": "2026-11-24", "later": 0,
                                               "previous": None}

    def test_previous_is_the_newest_before_it(self):
        tabs = [{"title": "2026-11-10", "built": True}, {"title": "2026-11-17", "built": True}]
        result = self.plan(tabs, "2026-11-24")
        assert result["later"] == 0
        assert result["previous"]["title"] == "2026-11-17"

    def test_meeting_already_added(self):
        tabs = [{"title": "2026-12-10", "built": True, "start": 1170, "end": self.at(21)},
                {"title": "2026-12-03", "built": True}]
        result = self.plan(tabs, "2026-12-10", now=self.at(12))
        assert result["why"] == "same"
        assert result["existing"]["title"] == "2026-12-10"

    def test_empty_tab_for_its_date_counts_as_added(self):
        tabs = [{"title": "2026-11-24", "built": False, "end": None}]
        assert self.plan(tabs, "2026-11-24")["why"] == "empty"

    def test_tab_whose_end_cant_be_read_counts_as_added(self):
        tabs = [{"title": "2026-12-10", "built": True, "end": None}]
        assert self.plan(tabs, "2026-12-10", now=self.at(12))["why"] == "unreadable"

    def test_earlier_meeting_on_its_date_not_over(self):
        tabs = [{"title": "2026-12-10", "built": True, "start": 600, "end": self.at(12)}]
        result = self.plan(tabs, "2026-12-10", "8:00 PM", now=self.at(11))
        assert result["why"] == "notOver"

    def test_second_meeting_of_a_day_gets_its_time(self):
        tabs = [{"title": "2026-12-10", "built": True, "start": 600, "end": self.at(12)},
                {"title": "2026-12-03", "built": True}]
        result = self.plan(tabs, "2026-12-10", "8:00 PM", now=self.at(13))
        assert result["title"] == "2026-12-10 8:00 PM"
        assert result["later"] == 0
        assert result["previous"]["title"] == "2026-12-10"

    def test_third_meeting_of_a_day_goes_in_time_order(self):
        # 10:00 PM sorts after 8:00 PM by time, not by its text.
        tabs = [{"title": "2026-12-10 8:00 PM", "built": True, "end": self.at(21)},
                {"title": "2026-12-10", "built": True, "end": self.at(12)}]
        result = self.plan(tabs, "2026-12-10", "10:00 PM", now=self.at(21.5))
        assert result["title"] == "2026-12-10 10:00 PM"
        assert result["later"] == 0
        assert result["previous"]["title"] == "2026-12-10 8:00 PM"

    def test_goes_after_later_meetings(self):
        # Added ahead of time, before "+ New meeting" added only the next one.
        tabs = [{"title": "2026-12-08", "built": True}, {"title": "2026-12-01 8:00 PM", "built": True},
                {"title": "2026-12-01", "built": True}, {"title": "2026-11-17", "built": True}]
        result = self.plan(tabs, "2026-11-24")
        assert result["later"] == 3
        assert result["previous"]["title"] == "2026-11-17"

    def test_previous_skips_an_empty_tab(self):
        tabs = [{"title": "2026-11-17", "built": False}, {"title": "2026-11-10", "built": True}]
        assert self.plan(tabs, "2026-11-24")["previous"]["title"] == "2026-11-10"


class TestMeetingTabTitles:
    @pytest.mark.parametrize("title, date", [
        ("2026-12-10", "2026-12-10"),
        ("2026-12-10 8:00 PM", "2026-12-10"),
        ("2026-12-10 10:30 AM", "2026-12-10"),
        ("Backlog", None),
        ("2026-12-10 notes", None),
    ])
    def test_date(self, title, date):
        assert js(f"meetingTabDate({json.dumps(title)})") == date

    def test_sort_keys_order_a_day_by_time(self):
        titles = ["2026-12-10 10:00 PM", "2026-12-11", "2026-12-10", "2026-12-10 8:00 PM",
                  "2026-12-10 9:00 AM"]
        keys = js(f"{json.dumps(titles)}.map(meetingTabSortKey)")
        assert [t for _, t in sorted(zip(keys, titles))] == [
            "2026-12-10", "2026-12-10 9:00 AM", "2026-12-10 8:00 PM", "2026-12-10 10:00 PM",
            "2026-12-11"]

    def test_format_time_of_day(self):
        assert js("[0, 690, 720, 1200].map(formatTimeOfDay)") == [
            "12:00 AM", "11:30 AM", "12:00 PM", "8:00 PM"]


class TestRetitledMeetingTab:
    @staticmethod
    def retitle(title, date, start, others=()):
        return js(f"retitledMeetingTab({json.dumps(title)}, {json.dumps(date)}, "
                  f"{json.dumps(start)}, {json.dumps(list(others))})")

    def test_unchanged(self):
        assert self.retitle("2026-12-10", "2026-12-10", 600, ["2026-12-10 8:00 PM"]) is None

    def test_days_first_meeting_keeps_a_title_without_time(self):
        assert self.retitle("2026-12-10", "2026-12-10", 1200, ["2026-12-10 8:00 PM"]) is None

    def test_new_date(self):
        assert self.retitle("2026-12-10", "2026-12-11", 600, ["2026-12-03"]) == "2026-12-11"

    def test_new_date_that_has_a_tab_gets_the_time(self):
        assert self.retitle("2026-12-03", "2026-12-10", 1200, ["2026-12-10"]) == \
            "2026-12-10 8:00 PM"

    def test_time_kept_up_to_date(self):
        assert self.retitle("2026-12-10 8:00 PM", "2026-12-10", 1230, ["2026-12-10"]) == \
            "2026-12-10 8:30 PM"

    def test_time_dropped_on_a_date_with_no_other_meeting(self):
        assert self.retitle("2026-12-10 8:00 PM", "2026-12-11", 1200, ["2026-12-10"]) == \
            "2026-12-11"

    def test_unreadable_time_keeps_the_title(self):
        assert self.retitle("2026-12-10 8:00 PM", "2026-12-10", None, ["2026-12-10"]) is None

    def test_no_date_chip(self):
        assert self.retitle("2026-12-10", None, 600) is None


TITLES = ["Action Items Accountability", "Action Items Recap", "Administrative matters"]


class TestFollowUpTopic:
    def test_a_topic_is_its_first_line(self):
        assert js(f"followUpTopic('  Garden  budget ', {json.dumps(TITLES)})") == "Garden budget"

    def test_an_agenda_item_leaves_out_its_note(self):
        line = "Action Items Accountability (the action items from the previous meeting's recap)"
        assert js(f"followUpTopic({json.dumps(line)}, {json.dumps(TITLES)})") == (
            "Action Items Accountability")

    @pytest.mark.parametrize("line", ["Topic", "", "   "])
    def test_no_title(self, line):
        assert js(f"followUpTopic({json.dumps(line)}, {json.dumps(TITLES)})") == ""


class TestCarryOverItems:
    def test_follow_ups_get_their_topic(self):
        follow_ups = [{"topic": "Garden budget", "text": "Ask Dana Smith for quotes"},
                      {"topic": "", "text": "Book the hall"}]
        assert js(f"carryOverItems(['Send minutes'], {json.dumps(follow_ups)})") == [
            "Send minutes", "Garden budget: Ask Dana Smith for quotes", "Book the hall"]

    def test_an_item_in_the_recap_too_is_there_once(self):
        follow_ups = [{"topic": "Garden budget", "text": "Send minutes"}]
        assert js(f"carryOverItems(['Send minutes'], {json.dumps(follow_ups)})") == [
            "Send minutes"]

    def test_no_second_prefix_or_duplicate(self):
        follow_ups = [{"topic": "Garden budget", "text": "garden budget: Ask for quotes"},
                      {"topic": "Garden budget", "text": "Ask for quotes"},
                      {"topic": "Garden budget", "text": "Ask for quotes"}]
        assert js(f"carryOverItems([], {json.dumps(follow_ups)})") == [
            "garden budget: Ask for quotes", "Garden budget: Ask for quotes"]


class TestNextEvents:
    """nextEvents (circles.gs), which "+ New meeting" takes its meeting from."""

    def next_ids(self, items, count=2):
        program = f"""
const vm = require('vm'), fs = require('fs');
const ctx = vm.createContext({{Calendar: {{Events: {{list: () => ({{items: {json.dumps(items)}}})}}}}}});
for (const f of ['agenda_rules.gs', 'circles.gs']) {{
  vm.runInContext(fs.readFileSync({json.dumps(str(RULES.parent))} + '/' + f, 'utf8'), ctx);
}}
process.stdout.write(vm.runInContext(
  "JSON.stringify(nextEvents({{calendarId: 'c'}}, new Date(0), {count}).map(e => e.id))", ctx));
"""
        result = subprocess.run(["node", "-e", program], capture_output=True, text=True, check=True)
        return json.loads(result.stdout)

    def test_passes_over_events_marked_no_agenda(self):
        timed = {"start": {"dateTime": "2026-12-10T19:00:00-08:00"}}
        assert self.next_ids([
            {"id": "party", "summary": "Work party [No agenda]", **timed},
            {"id": "social", "description": "Potluck<br><b>[no&nbsp;agenda]</b>", **timed},
            {"id": "all-day", "start": {"date": "2026-12-10"}},
            {"id": "meeting", "summary": "Meeting", "description": "No agenda yet", **timed},
            {"id": "tagged", "summary": "[no agenda]", **timed},
            {"id": "following", **timed},
        ]) == ["meeting", "following"]
