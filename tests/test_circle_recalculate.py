"""
Tests for how "↻ Update times" and "+ Add item" rewrite a meeting's times
(recalculate, circle_agendas/meetings.gs), run under Node (skipped if Node
isn't installed) with a fake table.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "circle_agendas"
FILES = ["agenda_rules.gs", "doc_helpers.gs", "build_template.gs", "meetings.gs"]

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")

# writeCell and linksRowIndex, which need more of DocumentApp, are replaced.
PROGRAM = """
const vm = require('vm'), fs = require('fs');
const ctx = vm.createContext({
  DocumentApp: {Attribute: new Proxy({}, {get: (_, k) => String(k)})}, ROWS, red: []});
for (const f of FILES) vm.runInContext(fs.readFileSync(f, 'utf8'), ctx);
process.stdout.write(vm.runInContext(`
  timeLineText = () => 'Time  19:30     Duration (h:mm or h.hh)  1.5     Place  ';
  linksRowIndex = () => ROWS.findIndex(row => row[COL.description] === 'LINKS');
  writeCell = (cell, paragraphs) => cell.set(paragraphs[0][0][0]);
  const table = {
    getParent: () => null,
    getNumRows: () => ROWS.length,
    getRow: r => ({getNumCells: () => ROWS[r].length}),
    getCell: (r, c) => ({
      getText: () => ROWS[r][c],
      set: text => { ROWS[r][c] = text; },
      editAsText: () => ({setForegroundColor: color => {
        if (color === PROBLEM_COLOR) red.push(r);
      }}),
    }),
  };
  const messages = recalculate(table);
  JSON.stringify({messages, red, times: ROWS.map(row => row[COL.time]),
    closing: ROWS[ROWS.length - 2][COL.duration]});
`, ctx));
"""


def recalculate(*items):
    """Recalculate a 90-minute meeting from 19:30 with these item rows."""
    rows = [["", "", "Description", "Notes", ""], *map(list, items),
            ["", "", "LINKS", "", ""], ["", "", "Closing Round", "", ""],
            ["", "end", "", "", ""]]
    program = (f"const ROWS = {json.dumps(rows)};"
               f"const FILES = {json.dumps([str(SCRIPTS / f) for f in FILES])};" + PROGRAM)
    result = subprocess.run(["node", "-e", program], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


@pytest.mark.parametrize("stale_time", ["", "7:40"])
def test_blank_row_is_ignored(stale_time):
    out = recalculate(["", "10", "Opening", "", ""], [stale_time, " ", "\n", "", ""],
                      ["", "20", "Budget", "", ""])
    assert out == {"messages": [], "red": [], "closing": "60",
                   "times": ["", "7:30", "", "7:40", "", "8:00", "9:00"]}


def test_missing_duration_names_the_item():
    out = recalculate(["", "", "\nBudget\nmore", "", ""], ["", "20", "Garden", "", ""])
    assert out["messages"] == ['There\'s no duration for "Budget", so it was counted as 0. '
                               'Write one as a number of minutes.']
    assert out["red"] == []
    assert out["times"][1:3] == ["7:30", "7:30"]


def test_untitled_row_with_notes_is_named_by_its_row():
    [message] = recalculate(["", "", "", "a note", ""])["messages"]
    assert message.startswith("There's no duration for the untitled item in row 2 of the table,")


def test_unreadable_duration_is_red():
    out = recalculate(["", "a while", "Budget", "", ""])
    assert out["messages"] == ['Couldn\'t read the duration "a while" of "Budget", so it was '
                               'counted as 0 and shown in red. Write it as a number of minutes.']
    assert out["red"] == [1]
