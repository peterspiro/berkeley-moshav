"""
Tests for compare_member_lists.py: reading groups (nested groups, unreadable
ones), the members-and-explorers@ union, the contact list and Gather
directory, and the comparison by address.

All addresses are fictional.
"""

from types import SimpleNamespace

from google.auth.exceptions import RefreshError
from googleapiclient.errors import HttpError

from datetime import date

import compare_member_lists as cml
from compare_member_lists import (
    ALL_MEMBERS,
    BERKELEY_LLC,
    BERKELEY_MOSHAV,
    CHECK,
    CONTACTS,
    CROSS,
    EXPLORERS,
    GATHER,
    MEMBERS_AND_EXPLORERS,
    NA,
    Source,
    comparison_rows,
    format_report,
    gather_source,
    load_contacts,
    read_contacts,
    read_group,
    union,
)
from util.gather_utils import GatherUser
from util.google_group_utils import normalize_email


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
    return {normalize_email(a): a for a in addresses}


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
    a = Source("a@example.org", _members("dana@example.org"))
    b = Source("b@example.org", error="HTTP 403")
    assert union(a, b, label="ab@example.org").error
    c = Source("c@example.org", _members("sam@example.org"))
    assert set(union(a, c, label="ac@example.org").members) == {
        "dana@example.org", "sam@example.org"}


def _lists(all_members, explorers, moshav, llc, *others):
    lists = {
        ALL_MEMBERS: all_members,
        EXPLORERS: explorers,
        BERKELEY_MOSHAV: moshav,
        BERKELEY_LLC: llc,
    }
    lists[MEMBERS_AND_EXPLORERS] = union(all_members, explorers, label=MEMBERS_AND_EXPLORERS)
    for s in others:
        lists[s.label] = s
    return lists


def _rows(lists):
    return {address: marks for _, address, _, marks in comparison_rows(lists)}


# Columns: all.members, explorers, members-and-explorers, berkeley.moshav,
# berkeley.llc, contacts, gather.

def test_comparison_lists_only_those_missing_somewhere():
    lists = _lists(
        Source(ALL_MEMBERS, _members("dana@example.org", "sam@example.org")),
        Source(EXPLORERS, _members("pat@example.org")),
        Source(BERKELEY_MOSHAV, _members("dana@example.org", "sam@example.org",
                                         "pat@example.org")),
        Source(BERKELEY_LLC, _members("dana@example.org", "pat@example.org")),
    )
    rows = _rows(lists)
    assert "dana@example.org" not in rows
    assert rows["sam@example.org"] == [CHECK, CROSS, CHECK, CHECK, CROSS, NA, NA]
    assert rows["pat@example.org"] == [CROSS, CHECK, CHECK, CHECK, CHECK, NA, NA]


def test_comparison_skips_unreadable_list():
    lists = _lists(
        Source(ALL_MEMBERS, _members("dana@example.org")),
        Source(EXPLORERS, {}),
        Source(BERKELEY_MOSHAV, error="HTTP 403"),
        Source(BERKELEY_LLC, _members("dana@example.org", "sam@example.org")),
    )
    rows = _rows(lists)
    assert "dana@example.org" not in rows
    assert rows["sam@example.org"] == [CROSS, CROSS, CROSS, NA, CHECK, NA, NA]
    report = format_report(lists)
    assert "can't be read (HTTP 403)" in report
    assert "sam@example.org" in report


def test_report_when_everyone_matches():
    same = _members("dana@example.org")
    lists = _lists(Source(ALL_MEMBERS, same), Source(EXPLORERS, {}),
                   Source(BERKELEY_MOSHAV, same), Source(BERKELEY_LLC, same))
    assert "Every address is in all of" in format_report(lists)


def test_read_contacts_finds_email_columns_and_names():
    text = ("First Name\tLast Name\tEmail\tOther email\tPhone\n"
            "Dana\tSmith\tdana@example.org\tDana.Smith@gmail.com\t555-0101\n"
            "Sam\tLee\tsam@example.org; sam.lee@example.net\t\t\n"
            "Pat\tJones\t\t\t\n")
    c = read_contacts(text)
    assert c.error is None
    assert set(c.members) == {"dana@example.org", "danasmith@gmail.com",
                              "sam@example.org", "sam.lee@example.net"}
    assert c.names["danasmith@gmail.com"] == "Dana Smith"
    assert c.names["sam.lee@example.net"] == "Sam Lee"
    assert any("1 rows with a name but no address" in n for n in c.notes)


def test_read_contacts_csv_with_name_column():
    c = read_contacts('Name,E-mail address\n"Green, Alex",alex@example.org\n')
    assert c.names == {"alex@example.org": "Green, Alex"}


def test_read_contacts_skips_rows_above_the_headings():
    c = read_contacts("Contact list\t\t\nupdated monthly\t\t\n"
                      "First Name\tLast Name\tEmail\nAlex\tGreen\talex@example.org\n")
    assert c.names == {"alex@example.org": "Alex Green"}


def test_read_contacts_without_email_column():
    assert "no column" in read_contacts("Name,Phone\nDana,555-0101\n").error


def test_gather_source_keeps_adults_who_have_not_left():
    users = [
        GatherUser("1", "Dana", "Smith", "Dana Smith", email="dana@example.org",
                   google_email="dana.smith@gmail.com"),
        GatherUser("2", "Kit", "Smith", "Kit Smith", child=True, email="kit@example.org"),
        GatherUser("3", "Sam", "Lee", "Sam Lee", email="sam@example.org",
                   departure_date="2026-01-31"),
        GatherUser("4", "Pat", "Jones", "Pat Jones", email="pat@example.org",
                   departure_date="2027-06-30"),
        GatherUser("5", "Alex", "Green", "Alex Green"),
    ]
    g = gather_source(users, date(2026, 12, 14))
    assert set(g.members) == {"dana@example.org", "danasmith@gmail.com", "pat@example.org"}
    assert g.names["danasmith@gmail.com"] == "Dana Smith"
    assert any("1 adults without an address" in n for n in g.notes)


def test_comparison_by_address_with_names():
    gather = Source(GATHER)
    gather.add(["dana@example.org", "dana.smith@gmail.com"], "Dana Smith")
    gather.add(["sam@example.org"], "Sam Lee")
    contacts = Source(CONTACTS)
    contacts.add(["dana@example.org"], "Dana S.")
    contacts.add(["alex@example.org"], "Alex Green")
    lists = _lists(
        Source(ALL_MEMBERS, _members("dana.smith@gmail.com")),
        Source(EXPLORERS, {}),
        Source(BERKELEY_MOSHAV, _members("danasmith@gmail.com")),
        Source(BERKELEY_LLC, _members("dana.smith@gmail.com", "sam@example.org")),
        contacts, gather,
    )
    rows = {address: (name, marks) for name, address, _, marks in comparison_rows(lists)}
    # Dana's Gmail address is everywhere but the contact list; their other
    # address is only in Gather and the contact list. Gather's name wins.
    assert rows["dana.smith@gmail.com"] == ("Dana Smith", [CHECK, CROSS, CHECK, CHECK, CHECK, CROSS, CHECK])
    assert rows["dana@example.org"] == ("Dana Smith", [CROSS, CROSS, CROSS, CROSS, CROSS, CHECK, CHECK])
    assert rows["sam@example.org"][0] == "Sam Lee"
    assert rows["alex@example.org"][0] == "Alex Green"


def test_report_shows_names_beside_addresses():
    gather = Source(GATHER)
    gather.add(["sam@example.org"], "Sam Lee")
    lists = _lists(Source(ALL_MEMBERS, {}), Source(EXPLORERS, {}), Source(BERKELEY_MOSHAV, {}),
                   Source(BERKELEY_LLC, {}), gather)
    line = next(l for l in format_report(lists).splitlines() if l.startswith("sam@"))
    assert line.endswith("Sam Lee")


def test_load_contacts_reports_a_web_page(tmp_path):
    page = tmp_path / "page.html"
    page.write_text("<!DOCTYPE html><html>Sign in</html>")
    assert "web page" in load_contacts(str(page)).error


def test_comparison_marks_sources_not_given():
    lists = _lists(Source(ALL_MEMBERS, _members("dana@example.org")), Source(EXPLORERS, {}),
                   Source(BERKELEY_MOSHAV, {}), Source(BERKELEY_LLC, {}))
    assert _rows(lists)["dana@example.org"][5:] == [NA, NA]
    assert "contact list: not read" in format_report(lists)


def test_contact_list_status_is_shown():
    c = read_contacts("First Name\tLast Name\tEmail Address\tStatus\n"
                      "Alex\tGreen\talex@example.org\tExplorer\n"
                      "Dana\tSmith\tdana@example.org\t\n")
    assert c.statuses == {"alex@example.org": "Explorer"}
    lists = _lists(Source(ALL_MEMBERS, {}), Source(EXPLORERS, _members("alex@example.org")),
                   Source(BERKELEY_MOSHAV, {}), Source(BERKELEY_LLC, {}), c)
    rows = {address: status for _, address, status, _ in comparison_rows(lists)}
    assert rows == {"alex@example.org": "Explorer", "dana@example.org": ""}
    report = format_report(lists)
    assert "Status" in report
    line = next(l for l in report.splitlines() if l.startswith("alex@"))
    assert line.endswith("Explorer  Alex Green")


def test_rows_sorted_by_status_then_name():
    c = Source(CONTACTS)
    c.add(["d@example.org"], "Dana Smith", "Member")
    c.add(["s@example.org"], "Sam Lee", "Explorer")
    c.add(["a@example.org"], "Alex Green", "Member")
    c.add(["x@example.org"], "", "Explorer")
    c.add(["p@example.org"], "Pat Jones")
    lists = _lists(Source(ALL_MEMBERS, {}), Source(EXPLORERS, {}), Source(BERKELEY_MOSHAV, {}),
                   Source(BERKELEY_LLC, _members("z@example.org")), c)
    # Member first, as it is in the sheet.
    assert [a for _, a, _, _ in comparison_rows(lists)] == [
        "a@example.org", "d@example.org", "s@example.org", "x@example.org",
        "p@example.org", "z@example.org"]


def test_expired_sign_in_asks_again_and_is_saved(monkeypatch, tmp_path):
    token = tmp_path / "token.json"
    token.write_text("{}")
    monkeypatch.setattr(cml, "TOKEN_PATH", token)

    def refresh(_):
        raise RefreshError("expired")

    old = SimpleNamespace(valid=False, scopes=cml.SCOPES, refresh_token="made-up",
                          refresh=refresh)
    new = SimpleNamespace(valid=True, to_json=lambda: "new sign-in")
    flow = SimpleNamespace(run_local_server=lambda **_: new)
    monkeypatch.setattr(cml.Credentials, "from_authorized_user_file", lambda *_: old)
    monkeypatch.setattr(cml.InstalledAppFlow, "from_client_secrets_file", lambda *_: flow)
    assert cml.get_member_credentials("client_secret.json") is new
    assert token.read_text() == "new sign-in"
