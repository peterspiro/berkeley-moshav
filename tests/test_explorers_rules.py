"""
Tests for explorers_sync/explorers_rules.gs, the explorers@ sync's pure
rules, run under Node (skipped if Node isn't installed).

All names and addresses are fictional.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

RULES = Path(__file__).resolve().parent.parent / "explorers_sync" / "explorers_rules.gs"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")


def js(expr: str, **values):
    """Evaluate expr in a context holding explorers_rules.gs and values (as
    JSON globals); return the result, converted from JSON."""
    prelude = "".join(f"const {k} = {json.dumps(v)};\n" for k, v in values.items())
    program = f"""
const vm = require('vm'), fs = require('fs');
const ctx = vm.createContext({{}});
vm.runInContext(fs.readFileSync({json.dumps(str(RULES))}, 'utf8'), ctx);
const out = vm.runInContext({json.dumps(prelude + "JSON.stringify(" + expr + ")")}, ctx);
process.stdout.write(out === undefined ? 'null' : out);
"""
    result = subprocess.run(["node", "-e", program], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


SHEET = (
    'To request changes, please put the updated information in a COMMENT.,,,\n'
    'First Name,Last Name,Email Address,Status\n'
    'Alex,Green,alex@example.org,Explorer\n'
    'Dana,Smith,"Dana.Smith@gmail.com, dana@example.net",Waitlist\n'
    'Sam,Lee,sam@example.org,Member\n'
    'Pat,Jones,pat@example.org,Member & Consultant\n'
    'Kit,Brown,kit@example.org,Visitor\n'
    'Lee,Park,,Explorer\n'
    'Robin,Gray,robin@example.org,  explorer \n'
)


def entries(csv_text=SHEET):
    return js("contactListEntries(parseCsv(t))", t=csv_text)


class TestParseCsv:
    def test_quotes_commas_and_line_breaks(self):
        assert js("parseCsv(t)", t='a,"b, c","say ""hi""\nthere"\r\nd,,e\n') == [
            ["a", "b, c", 'say "hi"\nthere'], ["d", "", "e"]]

    def test_no_final_line_break(self):
        assert js("parseCsv(t)", t="a,b") == [["a", "b"]]


class TestContactListEntries:
    def test_reads_addresses_and_statuses_below_the_note(self):
        got = entries()
        assert [(e["address"], e["status"], e["row"]) for e in got["entries"]] == [
            ("alex@example.org", "Explorer", 3),
            ("Dana.Smith@gmail.com", "Waitlist", 4),
            ("dana@example.net", "Waitlist", 4),
            ("sam@example.org", "Member", 5),
            ("pat@example.org", "Member & Consultant", 6),
            ("robin@example.org", "Explorer", 9),
        ]

    def test_unexpected_status_reported(self):
        assert entries()["unexpected"] == [
            {"status": "Visitor", "addresses": ["kit@example.org"], "row": 7}]

    def test_blank_status_is_unexpected(self):
        got = entries("Email,Status\nalex@example.org,\n")
        assert got["unexpected"] == [{"status": "", "addresses": ["alex@example.org"], "row": 2}]

    def test_no_email_column(self):
        assert "email" in entries("Name,Status\nAlex,Explorer\n")["error"]

    def test_no_status_column(self):
        assert "Status" in entries("Name,Email\nAlex,alex@example.org\n")["error"]

    def test_no_addresses(self):
        assert "no addresses" in entries("Name,Email,Status\nAlex,,Explorer\n")["error"]


def plan(members, csv_text=SHEET):
    return js("planSync(contactListEntries(parseCsv(t)), m)", t=csv_text, m=members)


class TestPlanSync:
    def test_adds_explorers_and_waitlist_not_yet_members(self):
        got = plan([{"email": "alex@example.org", "role": "MEMBER", "type": "USER"}])
        assert got["add"] == ["Dana.Smith@gmail.com", "dana@example.net", "robin@example.org"]
        assert got["remove"] == []

    def test_gmail_spellings_match(self):
        got = plan([{"email": "danasmith@gmail.com"}])
        assert "Dana.Smith@gmail.com" not in got["add"]

    def test_removes_those_who_moved_on_or_are_not_listed(self):
        members = [
            {"email": "sam@example.org", "role": "MEMBER", "type": "USER"},
            {"email": "pat@example.org", "role": "MEMBER", "type": "USER"},
            {"email": "kit@example.org", "role": "MEMBER", "type": "USER"},
            {"email": "robin@example.org", "role": "MEMBER", "type": "USER"},
            {"email": "added.by.hand@example.org", "role": "MEMBER", "type": "USER"},
        ]
        assert plan(members)["remove"] == [
            "sam@example.org", "pat@example.org", "added.by.hand@example.org"]

    def test_member_without_an_address_is_left_alone(self):
        assert plan([{"role": "MEMBER", "type": "CUSTOMER"}, {"role": "MEMBER"}])["remove"] == []

    def test_never_removes_owners_managers_or_groups(self):
        members = [
            {"email": "sam@example.org", "role": "OWNER", "type": "USER"},
            {"email": "pat@example.org", "role": "MANAGER", "type": "USER"},
            {"email": "unlisted.owner@example.org", "role": "OWNER", "type": "USER"},
            {"email": "unlisted.list@example.org", "role": "MEMBER", "type": "GROUP"},
        ]
        assert plan(members)["remove"] == []
        sheet = "Email,Status\nlist@example.org,Member\n"
        assert plan([{"email": "list@example.org", "role": "MEMBER", "type": "GROUP"}],
                    sheet)["remove"] == []

    def test_explorer_row_wins_over_member_row(self):
        sheet = "Email,Status\nalex@example.org,Member\nalex@example.org,Explorer\n"
        assert plan([{"email": "alex@example.org"}], sheet) == {"add": [], "remove": []}

    def test_unexpected_row_keeps_address(self):
        sheet = "Email,Status\nalex@example.org,Member\nalex@example.org,Visitor\n"
        assert plan([{"email": "alex@example.org"}], sheet)["remove"] == []


def report(**result):
    base = {"group": "explorers@example.org", "add": [], "remove": [], "failures": [],
            "unexpected": [], "tooMany": False, "maxChanges": 10, "preview": False}
    base.update(result)
    return js("syncReport(r)", r=base)


class TestSyncReport:
    def test_nothing_to_report(self):
        assert report() is None

    def test_changes(self):
        got = report(add=["alex@example.org"], remove=["sam@example.org"])
        assert got["subject"] == "explorers@example.org: membership changes"
        assert "Added to explorers@example.org:\n  + alex@example.org" in got["body"]
        assert "Removed from explorers@example.org:\n  - sam@example.org" in got["body"]

    def test_too_many(self):
        got = report(add=["a@example.org"] * 11, tooMany=True)
        assert got["subject"] == "explorers@example.org: too many changes"
        assert got["body"].startswith("Nothing was changed")
        assert "Would add to" in got["body"]

    def test_unexpected_and_preview(self):
        got = report(unexpected=[{"status": "", "addresses": ["kit@example.org"], "row": 7}],
                     preview=True)
        assert got["subject"] == "[Preview] explorers@example.org: unexpected statuses"
        assert "row 7: (blank): kit@example.org" in got["body"]


def test_csv_export_url_without_gid_is_the_first_tab():
    assert js("csvExportUrl(u)", u="https://docs.google.com/spreadsheets/d/ABC/edit?usp=sharing") == \
        "https://docs.google.com/spreadsheets/d/ABC/export?format=csv"


def test_csv_export_url():
    assert js("csvExportUrl(u)", u="https://docs.google.com/spreadsheets/d/ABC/edit#gid=42") == \
        "https://docs.google.com/spreadsheets/d/ABC/export?format=csv&gid=42"
    tsv = "https://docs.google.com/spreadsheets/d/ABC/export?format=tsv"
    assert js("csvExportUrl(u)", u=tsv) == \
        "https://docs.google.com/spreadsheets/d/ABC/export?format=csv"
    other = "https://example.org/contacts.csv"
    assert js("csvExportUrl(u)", u=other) == other
