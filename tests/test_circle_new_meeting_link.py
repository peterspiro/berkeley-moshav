"""
Tests for the repair of an agenda doc's "+ New meeting" link
(repairNewMeetingLink, circle_agendas/circle_docs.gs), run under Node
(skipped if Node isn't installed) on a fake DocumentApp doc.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent / "circle_agendas"
FILES = ["agenda_rules.gs", "doc_helpers.gs", "build_template.gs", "circle_docs.gs", "meetings.gs",
         "web_app.gs"]

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")

APP = "https://script.google.com/macros/s/APP/exec"
THIS, OTHER = "this-doc-0123456789abcdef", "other-doc-0123456789abcdef"
RIGHT = f"{APP}?action=meeting&doc={THIS}"
WRONG = f"{APP}?action=meeting&doc={OTHER}"
NOTE = "   (each meeting gets a tab of its own, listed at the left, titled with its date)"

TITLE = ["TITLE", [["Tech Circle Agenda", None]]]
HEADING = ["HEADING2", [["Create a new meeting", None]]]
LINE = ["NORMAL", [["+ New meeting", RIGHT], [NOTE, None]]]
ABOUT = ["HEADING2", [["About this circle", None]]]
END = ["NORMAL", [["Aims", None]]]
GOOD = [TITLE, HEADING, LINE, ABOUT, END]

HARNESS = r"""
const vm = require('vm'), fs = require('fs');
const [files, input, docId, app] = JSON.parse(fs.readFileSync(0, 'utf8'));
let saves = 0;
// A paragraph is its heading and characters, each with its link.
class Para {
  constructor(heading, runs) {
    this.heading = heading;
    this.chars = runs.flatMap(([t, link]) => [...t].map(c => ({c, link})));
  }
  getType() { return 'PARAGRAPH'; }
  getNumChildren() { return this.chars.length ? 1 : 0; }
  getText() { return this.chars.map(x => x.c).join(''); }
  getHeading() { return this.heading; }
  setHeading(h) { this.heading = h; return this; }
  setText(t) {
    if (!t) throw new Error('setText of nothing');
    this.chars = [...t].map(c => ({c, link: null}));
  }
  editAsText() { return this; }
  asText() { return this; }
  setBold() { return this; }
  getTextAttributeIndices() {
    return this.chars.map((x, i) => i).filter(i => !i || this.chars[i].link !== this.chars[i - 1].link);
  }
  getLinkUrl(i) { return this.chars[i].link; }
  setLinkUrl(a, b, url) {
    if (b >= this.chars.length) throw new Error('out of range');
    for (let i = a; i <= b; i++) this.chars[i].link = url;
  }
  setAttributes(a, b, attrs) { if (attrs.LINK_URL) this.setLinkUrl(a, b, attrs.LINK_URL); }
  removeFromParent() {
    if (paras.indexOf(this) === paras.length - 1) throw new Error('last paragraph');
    paras.splice(paras.indexOf(this), 1);
  }
  runs() {
    const at = this.getTextAttributeIndices();
    return at.map((s, i) => [this.getText().slice(s, at[i + 1]), this.chars[s].link]);
  }
}
const paras = input.map(([h, runs]) => new Para(h, runs));
const body = {
  getNumChildren: () => paras.length,
  getChild: i => paras[i],
  insertParagraph: (i, t) => {
    const p = new Para('NORMAL', t ? [[t, null]] : []);
    paras.splice(i, 0, p);
    return p;
  },
  findElement: (type, from) => {
    const start = from ? paras.indexOf(from.getElement()) + 1 : 0;
    const p = paras.slice(start).find(x => x.chars.length);
    return p ? {getElement: () => p} : null;
  },
};
const same = new Proxy({}, {get: (t, k) => k});
const ctx = vm.createContext({
  console,
  DocumentApp: {Attribute: same, ElementType: same, ParagraphHeading: same,
    HorizontalAlignment: same, VerticalAlignment: same,
    openById: () => ({getTabs: () => [{asDocumentTab: () => ({getBody: () => body})}],
      saveAndClose: () => { saves++; }})},
  PropertiesService: {getScriptProperties: () => ({getProperty: () => app})},
});
for (const f of files) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx);
const repair = () => vm.runInContext('repairNewMeetingLink(' + JSON.stringify(docId) + ')', ctx);
const did = repair();
const first = saves;
const again = repair();
process.stdout.write(JSON.stringify({did, again, saves: first, savesAgain: saves - first,
  paras: paras.map(p => [p.heading, p.runs()])}));
"""


def repair(paras):
    """Repair a doc twice; check the second run finds nothing to do (or it
    would change the doc every 10 minutes), and return what the first did."""
    files = [str(PROJECT / f) for f in FILES]
    result = subprocess.run(["node", "-e", HARNESS], input=json.dumps([files, paras, THIS, APP]),
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["again"] == "" and out["savesAgain"] == 0
    return out


def test_leaves_a_right_link_alone():
    out = repair(GOOD)
    assert out["did"] == "" and out["saves"] == 0
    assert out["paras"] == GOOD


def test_points_a_copied_link_at_this_doc():
    out = repair([TITLE, HEADING, ["NORMAL", [["+ New meeting", WRONG], [NOTE, None]]], ABOUT, END])
    assert out["did"] and out["saves"] == 1
    assert out["paras"] == GOOD


def test_fixes_a_copied_link_beside_a_right_one():
    copied = ["NORMAL", [["Add one", WRONG]]]
    assert repair([*GOOD, copied])["paras"] == [*GOOD, ["NORMAL", [["Add one", RIGHT]]]]


def test_links_the_label_again():
    out = repair([TITLE, HEADING, ["NORMAL", [["+ New meeting" + NOTE, None]]], ABOUT, END])
    assert out["paras"] == GOOD


@pytest.mark.parametrize("left", [
    [],                               # the whole line deleted
    [["NORMAL", []]],                 # its text deleted
    [["NORMAL", [[NOTE, None]]]],     # just the link deleted
    [["NORMAL", [[" ", RIGHT], [NOTE.lstrip(), None]]]],  # all but a linked space
])
def test_puts_a_deleted_link_back(left):
    assert repair([TITLE, HEADING, *left, ABOUT, END])["paras"] == GOOD


def test_puts_the_heading_back_too():
    assert repair([TITLE, ABOUT, END])["paras"] == GOOD
    assert repair([ABOUT, END])["paras"] == GOOD[1:]


def test_keeps_what_someone_wrote_under_the_heading():
    note = ["NORMAL", [["Meetings are on Tuesdays", None]]]
    assert repair([TITLE, HEADING, note, ABOUT, END])["paras"] == [TITLE, HEADING, LINE, note, ABOUT, END]


def test_ignores_other_links():
    other = ["NORMAL", [["Add item", f"{APP}?action=item&doc={OTHER}&meeting=m1"],
                        [" ", None], ["site", "https://example.org/?action=meeting"]]]
    assert repair([*GOOD, other])["did"] == ""
