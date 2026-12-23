"""
Tests for count_event_exceptions.py and util.google_group_utils.scopes_cover.

All events, titles, and addresses are made up.
"""

import datetime

from count_event_exceptions import (
    differences,
    format_report,
    other_fields,
    response_changes,
    series_reports,
)
from util.google_group_utils import scopes_cover

TODAY = datetime.date(2027, 1, 1)
CAL = "https://www.googleapis.com/auth/calendar"


def _series(**extra):
    return {
        "id": "abc", "summary": "Weekly Sing", "description": "Songs",
        "location": "Common House",
        "start": {"dateTime": "2026-06-07T19:00:00-07:00"},
        "end": {"dateTime": "2026-06-07T20:00:00-07:00"},
        "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=SU"],
        "attendees": [{"email": "sing@example.org"},
                      {"email": "Dana@example.org", "responseStatus": "accepted"}],
        **extra,
    }


def _occurrence(day: str, **extra):
    """An occurrence of _series() on day, unchanged unless extra says."""
    return {
        "id": f"abc_{day.replace('-', '')}", "recurringEventId": "abc",
        "originalStartTime": {"dateTime": f"{day}T19:00:00-08:00"},
        "start": {"dateTime": f"{day}T19:00:00-08:00"},
        "end": {"dateTime": f"{day}T20:00:00-08:00"},
        "summary": "Weekly Sing", "description": "Songs", "location": "Common House",
        "attendees": [{"email": "dana@example.org", "responseStatus": "accepted"},
                      {"email": "sing@example.org"}],
        "updated": "2026-11-20T10:00:00Z",
        **extra,
    }


def test_unchanged_copy_differs_in_nothing_named():
    # Guests compare by address, ignoring case; a guest with no response
    # counts as "needsAction".
    occ = _occurrence("2027-01-03")
    assert differences(_series(), occ) == ["other"]
    assert other_fields(_series(), occ) == []


def test_other_fields_names_what_differs():
    occ = _occurrence("2027-01-03", colorId="5", transparency="transparent")
    assert differences(_series(transparency="opaque"), occ) == ["other"]
    assert other_fields(_series(transparency="opaque"), occ) == ["colorId", "transparency"]


def test_declined_occurrence_differs_in_responses():
    occ = _occurrence("2027-01-03", attendees=[
        {"email": "dana@example.org", "responseStatus": "declined"},
        {"email": "sing@example.org"},
        {"email": "new@example.org", "responseStatus": "accepted"}])
    assert differences(_series(), occ) == ["guests", "responses"]
    # Only guests of both are compared.
    assert response_changes(_series(), occ) == ["dana@example.org: declined"]


def test_differences_are_named():
    occ = _occurrence("2027-01-03", description="Songs\nRecording: https://zoom.example/rec",
                      attendees=[{"email": "sing@example.org"},
                                 {"email": "dana@example.org", "responseStatus": "accepted"},
                                 {"email": "all@example.org"}])
    assert differences(_series(), occ) == ["description", "guests"]


def test_moved_or_longer_occurrence_differs_in_time():
    moved = _occurrence("2027-01-03", start={"dateTime": "2027-01-03T18:00:00-08:00"},
                        end={"dateTime": "2027-01-03T19:00:00-08:00"})
    longer = _occurrence("2027-01-10", end={"dateTime": "2027-01-10T21:00:00-08:00"})
    assert differences(_series(), moved) == ["time"]
    assert differences(_series(), longer) == ["time"]


def test_cancelled_occurrence():
    cancelled = {"id": "abc_x", "recurringEventId": "abc", "status": "cancelled",
                 "originalStartTime": {"dateTime": "2027-02-07T19:00:00-08:00"}}
    assert differences(_series(), cancelled) == ["cancelled"]


def test_series_reports_count_from_today_and_sort():
    other = _series(id="xyz", summary="Book Club")
    events = [
        _series(), other,
        _occurrence("2026-12-20", description="past"),
        _occurrence("2027-03-07", description="x"),
        _occurrence("2027-01-03", location="Zoom"),
        {"id": "abc_y", "recurringEventId": "abc", "status": "cancelled",
         "originalStartTime": {"dateTime": "2027-02-07T19:00:00-08:00"}},
        dict(_occurrence("2027-01-10", summary="Book Club!"), id="xyz_1",
             recurringEventId="xyz"),
        {"id": "one-off", "summary": "Potluck"},
    ]
    reports = series_reports(events, TODAY)
    assert [r.title for r in reports] == ["Weekly Sing", "Book Club"]
    sing = reports[0]
    assert [d for d, _, _, _ in sing.exceptions] == [
        datetime.date(2027, 1, 3), datetime.date(2027, 2, 7), datetime.date(2027, 3, 7)]
    assert sing.past == 1 and sing.cancelled == 1 and sing.guests == 2
    assert sing.difference_counts() == {"location": 1, "cancelled": 1, "description": 1}
    assert [r.title for r in series_reports(events, TODAY, "BOOK")] == ["Book Club"]


def test_deleted_series_is_left_out():
    events = [_series(status="cancelled"),
              {"id": "abc_x", "recurringEventId": "abc", "status": "cancelled",
               "originalStartTime": {"dateTime": "2027-02-07T19:00:00-08:00"}}]
    assert series_reports(events, TODAY) == []


def test_format_report():
    events = [_series(), _occurrence("2027-01-03", location="Zoom")]
    lines = format_report(series_reports(events, TODAY)[0], verbose=True)
    assert lines[0] == ('  "Weekly Sing": 1 exception from today on (0 cancelled), '
                        "the last on 2027-01-03; 0 before today; 2 guests")
    assert lines[1:] == [
        "    repeats: RRULE:FREQ=WEEKLY;BYDAY=SU",
        "    differ in: location 1",
        "    last changed: 2026-11 (1)",
        "      2027-01-03  location  (changed 2026-11-20)",
    ]


def test_verbose_details():
    events = [
        _series(),
        _occurrence("2027-01-03", attendees=[
            {"email": "dana@example.org", "responseStatus": "declined"},
            {"email": "sing@example.org"}]),
        _occurrence("2027-01-10", sequence=3),
    ]
    lines = format_report(series_reports(events, TODAY)[0], verbose=True)
    assert lines[-2:] == [
        "      2027-01-03  responses  (changed 2026-11-20)  [dana@example.org: declined]",
        "      2027-01-10  other  (changed 2026-11-20)  [fields: sequence]",
    ]


def test_full_scope_covers_its_read_only_one():
    assert scopes_cover([CAL], [CAL + ".readonly"])
    assert scopes_cover([CAL + ".readonly"], [CAL + ".readonly"])
    assert not scopes_cover([CAL + ".readonly"], [CAL])
    assert not scopes_cover([CAL], [CAL, "https://www.googleapis.com/auth/gmail.send"])


def test_full_drive_scope_covers_the_files_the_app_made():
    drive = "https://www.googleapis.com/auth/drive"
    assert scopes_cover([drive], [drive + ".readonly", drive + ".file"])
    assert not scopes_cover([drive + ".readonly", drive + ".file"], [drive])
