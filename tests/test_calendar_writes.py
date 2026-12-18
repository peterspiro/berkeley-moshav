"""
Every Calendar event write in the current code (not archive/ or tests/)
names who Google emails about it, with sendUpdates, rather than leaving it
to Google's default (see CLAUDE.md, "Calendar changes and email").

Writes are found by their calls: Calendar.Events.<write>( in Apps Script,
events().<write>( in Python.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

WRITE_RE = re.compile(
    r"Calendar\.Events\.(?:patch|insert|update|remove|move|import|quickAdd)\("
    r"|events\(\)\.(?:patch|insert|update|delete|move|import_|quickAdd)\(")


def _sources() -> list[Path]:
    return [p for p in sorted(ROOT.rglob("*")) if p.suffix in (".py", ".gs")
            and not ({"archive", "tests", ".venv", "venv", "node_modules"} & set(p.relative_to(ROOT).parts))]


def _call_arguments(text: str, open_paren: int) -> str:
    """The text inside the parentheses that open at open_paren."""
    depth = 0
    for i in range(open_paren, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return text[open_paren + 1:i]
    return text[open_paren + 1:]


def test_writes_are_found():
    # Guard against the search silently finding nothing.
    found = [m for p in _sources() for m in WRITE_RE.finditer(p.read_text())]
    assert len(found) >= 5


def test_every_calendar_write_passes_send_updates():
    missing = []
    for path in _sources():
        text = path.read_text()
        for m in WRITE_RE.finditer(text):
            if "sendUpdates" not in _call_arguments(text, m.end() - 1):
                line = text.count("\n", 0, m.start()) + 1
                missing.append(f"{path.relative_to(ROOT)}:{line}")
    assert not missing, (
        "Pass sendUpdates ('none' unless guests should be told) to these Calendar "
        "writes: " + ", ".join(missing))
