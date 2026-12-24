"""
Tests for what "↻ Update times" and "+ Add item" change in a meeting through
the Docs API (updateMeetingDetails, circle_agendas/meetings.gs), run under
Node (skipped if Node isn't installed) with a fake Docs service. All names
and addresses are fictional.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "circle_agendas"
FILES = ["agenda_rules.gs", "doc_helpers.gs", "build_template.gs", "meetings.gs"]
ZOOM = "https://us02web.zoom.us/j/123"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")

# DOC, ERRORS (what each batchUpdate throws, null: nothing), and SETUP come
# from run(). There are no Drive or directory services, so a lookup of the
# circle would fail.
PROGRAM = """
const vm = require('vm'), fs = require('fs');
const out = {reads: 0, writes: [], sleeps: 0};
const ctx = vm.createContext({
  DocumentApp: {Attribute: new Proxy({}, {get: (_, k) => String(k)})},
  Docs: {Documents: {
    get: () => { out.reads++; return DOC; },
    batchUpdate: body => {
      out.writes.push(body);
      const err = ERRORS[out.writes.length - 1];
      if (err) throw new Error(err);
    },
  }},
  Utilities: {sleep: () => { out.sleeps++; }},
});
for (const f of FILES) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx);
vm.runInContext(SETUP, ctx);
try {
  out.messages = vm.runInContext(CALL, ctx);
} catch (e) {
  out.error = e.message;
}
process.stdout.write(JSON.stringify(out));
"""


def announce_url(date="2026-12-04", zoom=ZOOM):
    program = (
        "const vm = require('vm'), fs = require('fs'); const ctx = vm.createContext({});"
        f"vm.runInContext(fs.readFileSync({json.dumps(str(SCRIPTS / FILES[0]))}, 'utf8'), ctx);"
        "process.stdout.write(vm.runInContext("
        + json.dumps("announceUrl(" + json.dumps({
            "to": "tech@example.org", "circleName": "Technology Circle", "date": date,
            "zoomUrl": zoom,
            "agendaUrl": "https://docs.google.com/document/d/D/edit?tab=t.m"}) + ")")
        + ", ctx));")
    return subprocess.run(["node", "-e", program], capture_output=True, text=True,
                          check=True).stdout


def make_doc(chip="Dec 4, 2026", announce=None, indent=None, token=False):
    """A doc with one meeting, in tab t.m, titled 2026-12-04."""
    index = 0

    def text(content, link=None):
        nonlocal index
        start, index = index, index + len(content)
        style = {"link": {"url": link}} if link else {}
        return {"startIndex": start, "endIndex": index,
                "textRun": {"content": content, "textStyle": style}}

    def para(*elements, **more):
        return {"paragraph": {"elements": list(elements), **more}}

    date = {"startIndex": 0, "endIndex": 1,
            "dateElement": {"dateElementProperties": {"displayText": chip}}}
    index = 1
    line = para(text("Time 7:30 pm   Duration 1.5   Place "), text("Zoom", ZOOM), text("\n"))
    item = [para(text("⟦bullet⟧\n"))] if token else []
    bullet = para(text("Buy paint\n"), bullet={"listId": "l"},
                  paragraphStyle=indent or {})
    links = [text("+ Add item", "https://x/exec?action=item&doc=D&meeting=m1")]
    if announce:
        links += [text("    "), text("✉ Announce agenda", announce)]
    table = {"startIndex": 60, "table": {"tableRows": [
        {"tableCells": [{"content": [*item, bullet, para(*links, text("\n"))]}]}]}}
    return {"revisionId": "r1", "tabs": [
        {"tabProperties": {"tabId": "t.0", "title": "Circle Info"},
         "documentTab": {"body": {"content": []}}},
        {"tabProperties": {"tabId": "t.m", "title": "2026-12-04"},
         "documentTab": {"body": {"content": [para(date), line, table]}}}]}


def run(doc, errors=(), setup="", call="updateMeetingDetails('D', 'm1', 't.m')"):
    values = {"DOC": doc, "ERRORS": list(errors), "SETUP": setup, "CALL": call,
              "FILES": [str(SCRIPTS / f) for f in FILES]}
    head = "".join(f"const {k} = {json.dumps(v)};\n" for k, v in values.items())
    result = subprocess.run(["node", "-e", head + PROGRAM], capture_output=True, text=True,
                            check=True)
    return json.loads(result.stdout)


def kinds(write):
    return [next(iter(r)) for r in write["requests"]]



def aligned():
    program = (
        "const vm = require('vm'), fs = require('fs'); const ctx = vm.createContext({});"
        f"vm.runInContext(fs.readFileSync({json.dumps(str(SCRIPTS / FILES[0]))}, 'utf8'), ctx);"
        "process.stdout.write(vm.runInContext('JSON.stringify(listIndents(0))', ctx));")
    want = json.loads(subprocess.run(["node", "-e", program], capture_output=True, text=True,
                                     check=True).stdout)
    return {"indentFirstLine": {"magnitude": want["firstLine"]},
            "indentStart": {"magnitude": want["start"]}}


def test_everything_in_one_read_and_one_change():
    out = run(make_doc(chip="Dec 11, 2026", announce=announce_url(), token=True))
    assert out["reads"] == 1
    [write] = out["writes"]
    # The tokens last, as replacing them moves what's after them.
    assert kinds(write) == [
        "updateDocumentTabProperties", "updateParagraphStyle", "updateTextStyle",
        "deleteContentRange", "createParagraphBullets", "updateParagraphStyle"]
    assert write["writeControl"] == {"requiredRevisionId": "r1"}
    assert write["requests"][0]["updateDocumentTabProperties"]["tabProperties"] == {
        "tabId": "t.m", "title": "2026-12-11"}
    # The new date, to the address and name in the old link.
    link = write["requests"][2]["updateTextStyle"]["textStyle"]["link"]["url"]
    assert link == announce_url(date="2026-12-11")
    assert out["messages"] == ["The meeting's tab is now titled 2026-12-11."]


def test_nothing_to_change_writes_nothing():
    out = run(make_doc(announce=announce_url(), indent=aligned()))
    assert (out["reads"], out["writes"], out["messages"]) == (1, [], [])


def test_link_gets_the_zoom_room_in_the_time_line():
    out = run(make_doc(announce=announce_url(zoom="https://us02web.zoom.us/j/9"),
                       indent=aligned()))
    [write] = out["writes"]
    [request] = write["requests"]
    assert request["updateTextStyle"]["textStyle"]["link"]["url"] == announce_url()


@pytest.mark.parametrize("link", [
    None,
    "https://mail.google.com/mail/?view=cm&fs=1&to=tech%40example.org",
    "https://mail.google.com/mail/?view=cm&fs=1&to=%E0%A4%A&body=Hello%20A%2C",
])
def test_missing_or_unreadable_link_is_left_alone(link):
    out = run(make_doc(announce=link, indent=aligned()))
    assert (out["writes"], out["messages"]) == ([], [])


def test_reads_again_if_the_doc_has_moved_on():
    out = run(make_doc(token=True), errors=["The required revision ID does not match"])
    assert (out["reads"], out["sleeps"], len(out["writes"])) == (2, 1, 2)
    assert out["writes"][0] == out["writes"][1]
    assert out["messages"] == []


def test_new_item_is_finished_even_if_the_rest_fails():
    out = run(make_doc(chip="Dec 11, 2026", token=True), errors=["Invalid title"])
    assert kinds(out["writes"][1]) == [
        "deleteContentRange", "createParagraphBullets", "updateParagraphStyle"]
    [message] = out["messages"]
    assert message.startswith("Couldn't update the tab's title") and "Invalid title" in message


@pytest.mark.parametrize("action", ["updateTimes", "addItem"])
def test_both_actions_update_the_details(action):
    # The DocumentApp part is faked: a table that takes whatever's done to it.
    setup = """
const any = new Proxy(function () {}, {
  get: (t, k) => k === Symbol.toPrimitive ? () => 0 : any, apply: () => any});
DocumentApp.openById = () => ({saveAndClose: () => {}});
findMeeting = () => ({table: any, tabId: 't.m'});
linksRowIndex = () => 1;
recalculate = () => ['from recalculate'];
writeCell = padRow = shadeFollowUp = () => {};
"""
    out = run(make_doc(chip="Dec 11, 2026"), setup=setup, call=f"{action}('D', 'm1')")
    assert "error" not in out
    assert out["messages"]["done"] is True
    assert out["messages"]["messages"] == [
        "from recalculate", "The meeting's tab is now titled 2026-12-11."]
    assert len(out["writes"]) == 1
    # Adding an item also reads the tab's lists of choices first.
    assert out["reads"] == (2 if action == "addItem" else 1)
