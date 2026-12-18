"""
Tests for update_groups.ensure_group_meeting_rooms
(which groups get a calendar and Zoom room) and for the footer step writing
their links.

All names, IDs, and addresses are fictional.
"""

import pytest

import update_groups as m
import util.meeting_rooms as mr
from tests.fakes_meeting_rooms import FakeCalendarService, FakeZoom, room
from util.google_group_footer import (
    ITEM_TYPE_FOLDER,
    build_footer_block,
    parse_footer_calendar_id,
    parse_footer_zoom_url,
)
from util.meeting_rooms import LinkedResources, RoomLink

GROUPS = {
    "1": {"name": "Technology Circle", "kind": "circle", "availability": "closed"},
    "2": {"name": "Full Community", "kind": "circle", "availability": "everybody"},
    "3": {"name": "Book Club", "kind": "club", "availability": "open"},
    "4": {"name": "No List Circle", "kind": "circle", "availability": "closed"},
    "5": {"name": "No Folder Circle", "kind": "circle", "availability": "closed"},
}
EMAILS = {"1": "tech@x.org", "2": "all@x.org", "3": "books@x.org", "5": "nofolder@x.org"}
FOLDERS = {"1": "F1", "2": "F2", "3": "F3", "4": "F4"}


class _Settings:
    def __init__(self, footers):
        self.footers = footers
        self.updated = {}
        self._op = None

    def groups(self):
        return self

    def get(self, groupUniqueId):
        self._op = ("get", groupUniqueId, None)
        return self

    def update(self, groupUniqueId, body):
        self._op = ("update", groupUniqueId, body)
        return self

    def execute(self):
        op, email, body = self._op
        if op == "get":
            return {"customFooterText": self.footers.get(email, ""), "includeCustomFooter": "true"}
        self.updated[email] = body
        return body


class _Directory:
    """Directory API stand-in: groups().get(groupKey=...) resolves aliases
    ({alias: primary}) and returns any other address as its own primary;
    members().list(groupKey=...) returns members ({group: [email, ...]})."""

    def __init__(self, aliases=None, members=None):
        self.aliases = aliases or {}
        self.members_by_group = members or {}
        self._key = None

    def members(self):
        directory = self

        class _Members:
            def list(self, groupKey, **kwargs):
                emails = directory.members_by_group.get(groupKey, [])

                class _Call:
                    def execute(self):
                        return {"members": [{"email": e, "role": "MEMBER"} for e in emails]}
                return _Call()
        return _Members()

    def groups(self):
        return self

    def get(self, groupKey):
        self._key = groupKey
        return self

    def execute(self):
        email = self.aliases.get(self._key, self._key)
        return {"id": email, "email": email, "name": email}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(mr, "ALL_EVENTS_CALENDAR_ID", "ae")
    monkeypatch.setattr(mr, "log", lambda *a, **k: None)
    monkeypatch.setattr(m, "log", lambda *a, **k: None)


def _run(settings, cal, zoom, dry_run=False):
    cals, urls = {}, {}
    m.ensure_group_meeting_rooms(
        _Directory(), settings, cal, zoom, GROUPS, FOLDERS, EMAILS, lambda: LinkedResources(),
        dry_run, cals, urls,
    )
    return cals, urls


def test_only_footered_non_everybody_groups_get_rooms():
    cal = FakeCalendarService({"ae": "All Berkeley Moshav Events"})
    zoom = FakeZoom()
    cals, urls = _run(_Settings({}), cal, zoom)
    assert set(cals) == set(urls) == {"1", "3"}
    topics = sorted(w[1] for w in zoom.writes if w[0] == "create")
    assert topics == ["Book Club Meeting Room", "Technology Circle Meeting Room"]


def test_footer_links_reused():
    footer = build_footer_block("1", "F1", "https://g", "Technology Circle",
                                calendar_id="c1", zoom_url="https://zoom.us/j/7?pwd=p")
    cal = FakeCalendarService(
        {"ae": "All Berkeley Moshav Events", "c1": "Technology Circle"},
        {"c1": [{"id": "r", "role": "writer", "scope": {"type": "group", "value": "tech@x.org"}}]})
    zoom = FakeZoom({7: room(7, "Technology Circle Meeting Room")},
                    last_used={"7": "2026-10-01T00:00:00Z"})
    groups = {"1": GROUPS["1"]}
    cals, urls = {}, {}
    m.ensure_group_meeting_rooms(
        _Directory(), _Settings({"tech@x.org": footer}), cal, zoom, groups, FOLDERS, EMAILS,
        lambda: LinkedResources(), False, cals, urls,
    )
    assert cals == {"1": "c1"} and urls == {"1": RoomLink("https://zoom.us/j/7?pwd=p", "135790")}
    assert cal.writes == [] and zoom.writes == []


def _run_one(name, kind, calendar_name, full_calendar_names, move_events=False):
    """Run the step for one group whose footer links a calendar named
    calendar_name; returns the calendar service's writes."""
    footer = build_footer_block("1", "F1", "https://g", name, calendar_id="c1",
                                zoom_url="https://zoom.us/j/7?pwd=p")
    cal = FakeCalendarService(
        {"ae": "All Berkeley Moshav Events", "c1": calendar_name},
        {"c1": [{"id": "r", "role": "writer", "scope": {"type": "group", "value": "tech@x.org"}}]})
    zoom = FakeZoom({7: room(7, f"{name} Meeting Room")}, last_used={"7": "2026-10-01T00:00:00Z"})
    groups = {"1": {"name": name, "kind": kind, "availability": "closed"}}
    m.ensure_group_meeting_rooms(
        _Directory(), _Settings({"tech@x.org": footer}), cal, zoom, groups, FOLDERS, EMAILS,
        lambda: LinkedResources(), False, {}, {}, move_events,
        full_calendar_names=full_calendar_names,
    )
    return cal.writes


@pytest.mark.parametrize("kind, full_name", [
    ("circle", "Technology Circle"), ("group", "Technology Working Group"),
])
def test_full_calendar_names_renames_to_full_name(kind, full_name):
    assert _run_one("Technology", kind, "Technology", True) == [("rename", "c1", full_name)]


def test_full_calendar_names_keeps_a_name_already_full():
    assert _run_one("Technology Circle", "circle", "Technology Circle", True) == []


def test_calendar_with_full_name_kept_without_the_option():
    assert _run_one("Technology", "circle", "Technology Circle", False) == []
    assert _run_one("Technology", "circle", "Tech", False) == [("rename", "c1", "Technology")]


@pytest.mark.parametrize("move_events", [False, True])
def test_move_events_hint_only_when_events_not_offered(monkeypatch, move_events):
    notes = []

    def fake_room(*args, events_note=None, **kwargs):
        notes.append(events_note)
        return RoomLink("https://zoom.us/j/7?pwd=p", "135790")
    monkeypatch.setattr(m, "ensure_zoom_room", fake_room)
    monkeypatch.setattr(m.EventMover, "offer", lambda *a, **k: None)
    _run_one("Technology Circle", "circle", "Technology Circle", False, move_events)
    assert notes == [None if move_events else m.MOVE_EVENTS_HINT]


def test_dry_run_changes_nothing():
    cal = FakeCalendarService({"ae": "All Berkeley Moshav Events"})
    zoom = FakeZoom()
    assert _run(_Settings({}), cal, zoom, dry_run=True) == ({}, {})
    assert cal.writes == [] and zoom.writes == []


def test_footer_step_writes_calendar_and_zoom_links(capsys):
    old = build_footer_block("1", "F1", "https://g", "Technology Circle")
    settings = _Settings({"tech@x.org": old})
    m.ensure_group_footers(
        settings, "https://g", {"1": GROUPS["1"]}, FOLDERS, {"1": ITEM_TYPE_FOLDER}, EMAILS,
        False, {"1": "c1@group.calendar.google.com"},
        {"1": RoomLink("https://zoom.us/j/7?pwd=p", "135790")},
    )
    footer = settings.updated["tech@x.org"]["customFooterText"]
    assert parse_footer_calendar_id(footer) == "c1@group.calendar.google.com"
    assert parse_footer_zoom_url(footer) == "https://zoom.us/j/7?pwd=p"
    assert "passcode 135790" in footer
    assert "calendar link; Zoom link" in capsys.readouterr().out


def test_calendar_shared_with_primary_address_not_alias():
    cal = FakeCalendarService({"ae": "All Berkeley Moshav Events"})
    cals, urls = {}, {}
    m.ensure_group_meeting_rooms(
        _Directory({"tech@x.org": "technology-circle@x.org"}), _Settings({}), cal, FakeZoom(),
        {"1": GROUPS["1"]}, FOLDERS, EMAILS, lambda: LinkedResources(), False, cals, urls,
    )
    shared = [w[2]["scope"]["value"] for w in cal.writes if w[0] == "acl_insert"]
    assert shared == ["technology-circle@x.org"]


def test_status_line_for_every_group(capsys):
    cal = FakeCalendarService({"ae": "All Berkeley Moshav Events"})
    _run(_Settings({}), cal, FakeZoom())
    out = capsys.readouterr().out
    assert "'Technology Circle': calendar and Zoom room in place" in out
    assert "'Book Club': calendar and Zoom room in place" in out
    assert "'Full Community': no calendar or Zoom room (an everybody group)" in out
    assert "'No List Circle': no calendar or Zoom room yet (no email list)" in out
    assert "'No Folder Circle': no calendar or Zoom room yet (no Drive folder)" in out


def test_dry_run_status_says_what_would_be_created(capsys):
    cal = FakeCalendarService({"ae": "All Berkeley Moshav Events"})
    _run(_Settings({}), cal, FakeZoom(), dry_run=True)
    out = capsys.readouterr().out
    assert ("'Technology Circle': calendar would be created; Zoom room would be created"
            in out)


def test_status_marks_calendar_members_cannot_edit(capsys):
    footer = build_footer_block("1", "F1", "https://g", "Technology Circle",
                                calendar_id="c1", zoom_url="https://zoom.us/j/7?pwd=p",
                                zoom_passcode="135790")
    cal = FakeCalendarService(
        {"ae": "All Berkeley Moshav Events", "c1": "Technology Circle"},
        {"c1": [{"id": "r", "role": "reader", "scope": {"type": "group", "value": "tech@x.org"}}]})
    zoom = FakeZoom({7: room(7, "Technology Circle Meeting Room")},
                    last_used={"7": "2026-10-01T00:00:00Z"})
    m.ensure_group_meeting_rooms(
        _Directory(), _Settings({"tech@x.org": footer}), cal, zoom, {"1": GROUPS["1"]},
        FOLDERS, EMAILS, lambda: LinkedResources(), False, {}, {},
    )
    assert cal.writes == []
    assert ("'Technology Circle': calendar (members can view, not edit) and Zoom room "
            "in place") in capsys.readouterr().out


def test_all_events_calendar_shared_with_everybody_groups():
    cal = FakeCalendarService({"ae": "All Berkeley Moshav Events"})
    _run(_Settings({}), cal, FakeZoom())
    shared = [(w[1], w[2]["scope"]["value"], w[2]["role"], w[3])
              for w in cal.writes if w[0] == "acl_insert" and w[1] == "ae"]
    assert shared == [("ae", "all@x.org", "reader", False)]


def test_all_events_shared_with_everybody_groups_given_to_a_single_group_run():
    cal = FakeCalendarService({"ae": "All Berkeley Moshav Events"})
    everybody = {"2": dict(GROUPS["2"], list_name="all", list_domain=m.DOMAIN)}
    m.ensure_group_meeting_rooms(
        _Directory(), _Settings({}), cal, FakeZoom(), {"1": GROUPS["1"]}, FOLDERS, EMAILS,
        lambda: LinkedResources(), False, {}, {}, everybody_groups=everybody)
    shares = [(w[1], w[2]) for w in cal.writes if w[0] == "acl_insert" and w[1] == "ae"]
    assert shares == [("ae", {"role": "reader", "scope": {"type": "group", "value": f"all@{m.DOMAIN}"}})]


ADMIN = {"6": {"name": "Community Meetings Admins", "kind": "squad", "availability": "closed"}}
ADMIN_EMAILS = {"6": "community-meetings-admins@x.org"}


def test_admin_group_room_under_the_community_zoom_user():
    cal = FakeCalendarService({"ae": "All Berkeley Moshav Events"})
    zoom = FakeZoom()
    cals, urls = {}, {}
    m.ensure_group_meeting_rooms(
        _Directory(), _Settings({}), cal, zoom, ADMIN, {"6": "F6"}, ADMIN_EMAILS,
        lambda: LinkedResources(), False, cals, urls,
    )
    assert set(cals) == set(urls) == {"6"}
    (meeting,) = zoom.meetings.values()
    assert meeting["host_email"] == m.COMMUNITY_ROOM_USERS[0]
    assert meeting["topic"] == "Community Meetings Zoom Room"
    names = [w[1]["summary"] for w in cal.writes if w[0] == "create"]
    assert names == ["Community Meetings"]


def test_footer_step_names_an_admin_groups_audience_and_host_key():
    old = build_footer_block("6", "F6", "https://g", "Community Meetings Admins")
    settings = _Settings({"community-meetings-admins@x.org": old})
    audiences = {}
    m.ensure_group_footers(settings, "https://g", ADMIN, {"6": "F6"}, {"6": ITEM_TYPE_FOLDER},
                           ADMIN_EMAILS, False, audience_by_group_id=audiences)
    footer = settings.updated["community-meetings-admins@x.org"]["customFooterText"]
    assert footer.endswith(
        f"\nZoom host key: {mr.COMMUNITY_HOST_KEY_DOC_URL}"
        f"\nAdmins' FAQ: {m.ADMIN_FAQ_URL}"
        f"\nCalendar audience: {m.COMMUNITY_CALENDAR_AUDIENCE}")
    assert audiences == {"6": m.COMMUNITY_CALENDAR_AUDIENCE}


def test_footer_step_keeps_an_admin_groups_own_audience():
    old = build_footer_block("6", "F6", "https://g", "Community Meetings Admins",
                             audience="everyone@x.org", host_key_url=mr.COMMUNITY_HOST_KEY_DOC_URL,
                             faq_url=m.ADMIN_FAQ_URL)
    settings = _Settings({"community-meetings-admins@x.org": old})
    audiences = {}
    m.ensure_group_footers(settings, "https://g", ADMIN, {"6": "F6"}, {"6": ITEM_TYPE_FOLDER},
                           ADMIN_EMAILS, False, audience_by_group_id=audiences)
    assert settings.updated == {}
    assert audiences == {"6": "everyone@x.org"}


def test_footer_step_gives_circles_no_audience():
    old = build_footer_block("1", "F1", "https://g", "Technology Circle")
    settings = _Settings({"tech@x.org": old})
    m.ensure_group_footers(settings, "https://g", {"1": GROUPS["1"]}, FOLDERS,
                           {"1": ITEM_TYPE_FOLDER}, EMAILS, False)
    assert settings.updated == {}


def test_admin_group_without_zoom_gets_no_room(capsys):
    footer = build_footer_block("6", "F6", "https://g", "Community Meetings Admins",
                                calendar_id="c6", no_zoom=True, audience="all@x.org")
    cal = FakeCalendarService({"ae": "All Berkeley Moshav Events", "c6": "Community Meetings"})
    zoom = FakeZoom()
    cals, rooms = {}, {}
    m.ensure_group_meeting_rooms(
        _Directory(), _Settings({"community-meetings-admins@x.org": footer}), cal, zoom, ADMIN,
        {"6": "F6"}, ADMIN_EMAILS, lambda: LinkedResources(), False, cals, rooms,
    )
    assert cals == {"6": "c6"} and rooms == {"6": None}
    assert zoom.writes == []
    assert "no Zoom room (its footer says none)" in capsys.readouterr().out


def test_footer_step_keeps_no_zoom_and_adds_no_host_key():
    old = build_footer_block("6", "F6", "https://g", "Community Meetings Admins",
                             calendar_id="c6", no_zoom=True, audience="all@x.org",
                             faq_url=m.ADMIN_FAQ_URL)
    settings = _Settings({"community-meetings-admins@x.org": old})
    m.ensure_group_footers(settings, "https://g", ADMIN, {"6": "F6"}, {"6": ITEM_TYPE_FOLDER},
                           ADMIN_EMAILS, False, {"6": "c6"}, {"6": None})
    assert settings.updated == {}


def test_footer_step_adds_the_faq_link_to_an_existing_admin_footer():
    old = build_footer_block("6", "F6", "https://g", "Community Meetings Admins",
                             calendar_id="c6", no_zoom=True, audience="all@x.org")
    settings = _Settings({"community-meetings-admins@x.org": old})
    m.ensure_group_footers(settings, "https://g", ADMIN, {"6": "F6"}, {"6": ITEM_TYPE_FOLDER},
                           ADMIN_EMAILS, False, {"6": "c6"}, {"6": None})
    footer = settings.updated["community-meetings-admins@x.org"]["customFooterText"]
    assert footer == old.replace("\nCalendar audience:",
                                 f"\nAdmins' FAQ: {m.ADMIN_FAQ_URL}\nCalendar audience:")


def test_footer_step_sets_and_keeps_also_invite():
    from util.google_group_footer import parse_footer_also_invite
    old = build_footer_block("6", "F6", "https://g", "Community Meetings Admins",
                             audience="all@x.org", host_key_url=mr.COMMUNITY_HOST_KEY_DOC_URL,
                             also_invite=["old@example.org"], faq_url=m.ADMIN_FAQ_URL)
    settings = _Settings({"community-meetings-admins@x.org": old})
    m.ensure_group_footers(settings, "https://g", ADMIN, {"6": "F6"}, {"6": ITEM_TYPE_FOLDER},
                           ADMIN_EMAILS, False)
    assert settings.updated == {}
    m.ensure_group_footers(settings, "https://g", ADMIN, {"6": "F6"}, {"6": ITEM_TYPE_FOLDER},
                           ADMIN_EMAILS, False,
                           also_invite_by_group_id={"6": ["a@example.org", "b@example.com"]})
    footer = settings.updated["community-meetings-admins@x.org"]["customFooterText"]
    assert parse_footer_also_invite(footer) == ["a@example.org", "b@example.com"]
