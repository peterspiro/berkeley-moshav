"""
Tests for compare_member_lists.py: reading groups (nested groups, unreadable
ones), the members-and-explorers@ union, and the comparison.

All addresses are fictional.
"""

from types import SimpleNamespace

from googleapiclient.errors import HttpError

from compare_member_lists import (
    ALL_MEMBERS,
    BERKELEY_LLC,
    BERKELEY_MOSHAV,
    CHECK,
    CROSS,
    EXPLORERS,
    MEMBERS_AND_EXPLORERS,
    NA,
    GroupMembers,
    comparison_rows,
    format_report,
    read_group,
    union,
)


class _Call:
    def __init__(self, fn):
        self._fn = fn

    def execute(self):
        return self._fn()


class FakeCloudIdentity:
    """groups: address -> [(member address, type)]; an address in `denied`
    raises 403 on lookup."""

    def __init__(self, groups, denied=()):
        self._groups = groups
        self._denied = set(denied)

    def groups(self):
        return self

    def memberships(self):
        return self

    def lookup(self, groupKey_id):
        def run():
            if groupKey_id in self._denied or groupKey_id not in self._groups:
                status = 403 if groupKey_id in self._denied else 404
                raise HttpError(SimpleNamespace(status=status, reason="denied"), b"")
            return {"name": f"groups/{groupKey_id}"}
        return _Call(run)

    def list(self, parent, pageSize, pageToken):
        members = self._groups[parent.removeprefix("groups/")]
        return _Call(lambda: {"memberships": [
            {"preferredMemberKey": {"id": a}, "type": t} for a, t in members]})


def _members(*addresses):
    return {a.lower(): a for a in addresses}


def test_read_group_expands_nested_groups():
    service = FakeCloudIdentity({
        "outer@example.org": [("dana@example.org", "USER"), ("inner@example.org", "GROUP")],
        "inner@example.org": [("sam@example.org", "USER")],
    })
    g = read_group(service, "outer@example.org")
    assert g.error is None
    assert set(g.members) == {"dana@example.org", "sam@example.org"}
    assert any("inner@example.org is a group" in n for n in g.notes)


def test_read_group_keeps_unreadable_nested_group_as_address():
    service = FakeCloudIdentity({
        "outer@example.org": [("inner@example.org", "GROUP")],
        "inner@example.org": [],
    }, denied={"inner@example.org"})
    g = read_group(service, "outer@example.org")
    assert set(g.members) == {"inner@example.org"}
    assert "can't be read" in g.notes[0]


def test_read_group_reports_unreadable_group():
    g = read_group(FakeCloudIdentity({}, denied={"x@example.org"}), "x@example.org")
    assert g.error.startswith("HTTP 403")
    assert g.members == {}


def test_read_group_normalizes_gmail():
    service = FakeCloudIdentity({"g@example.org": [("Alex.Green@gmail.com", "USER")]})
    assert read_group(service, "g@example.org").members == {
        "alexgreen@gmail.com": "Alex.Green@gmail.com"}


def test_union_unreadable_if_a_part_is():
    a = GroupMembers("a@example.org", _members("dana@example.org"))
    b = GroupMembers("b@example.org", error="HTTP 403")
    assert union(a, b, email="ab@example.org").error
    c = GroupMembers("c@example.org", _members("sam@example.org"))
    assert set(union(a, c, email="ac@example.org").members) == {
        "dana@example.org", "sam@example.org"}


def _lists(all_members, explorers, moshav, llc):
    lists = {
        ALL_MEMBERS: all_members,
        EXPLORERS: explorers,
        BERKELEY_MOSHAV: moshav,
        BERKELEY_LLC: llc,
    }
    lists[MEMBERS_AND_EXPLORERS] = union(all_members, explorers, email=MEMBERS_AND_EXPLORERS)
    return lists


def test_comparison_lists_only_those_missing_somewhere():
    lists = _lists(
        GroupMembers(ALL_MEMBERS, _members("dana@example.org", "sam@example.org")),
        GroupMembers(EXPLORERS, _members("pat@example.org")),
        GroupMembers(BERKELEY_MOSHAV, _members("dana@example.org", "sam@example.org",
                                               "pat@example.org")),
        GroupMembers(BERKELEY_LLC, _members("dana@example.org", "pat@example.org")),
    )
    rows = dict(comparison_rows(lists))
    assert "dana@example.org" not in rows
    # Columns: all.members, explorers, members-and-explorers, berkeley.moshav, berkeley.llc
    assert rows["sam@example.org"] == [CHECK, CROSS, CHECK, CHECK, CROSS]
    assert rows["pat@example.org"] == [CROSS, CHECK, CHECK, CHECK, CHECK]


def test_comparison_skips_unreadable_list():
    lists = _lists(
        GroupMembers(ALL_MEMBERS, _members("dana@example.org")),
        GroupMembers(EXPLORERS, {}),
        GroupMembers(BERKELEY_MOSHAV, error="HTTP 403"),
        GroupMembers(BERKELEY_LLC, _members("dana@example.org", "sam@example.org")),
    )
    rows = dict(comparison_rows(lists))
    assert "dana@example.org" not in rows
    assert rows["sam@example.org"] == [CROSS, CROSS, CROSS, NA, CHECK]
    report = format_report(lists)
    assert "can't be read (HTTP 403)" in report
    assert "sam@example.org" in report


def test_report_when_everyone_matches():
    same = _members("dana@example.org")
    lists = _lists(GroupMembers(ALL_MEMBERS, same), GroupMembers(EXPLORERS, {}),
                   GroupMembers(BERKELEY_MOSHAV, same), GroupMembers(BERKELEY_LLC, same))
    assert "Everyone is on all of" in format_report(lists)
