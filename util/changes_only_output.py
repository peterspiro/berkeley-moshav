"""
Console output cut down to what a dry run would change (update_groups.py
-n -q).

While changes_only_output() is in effect, a line printed to stdout is
shown only if it describes a change the dry run would make, or is a
warning or error:

- a line marked "[dry-run]" or "[DRY RUN]", or logged at level DRY-RUN;
- a line logged (util.gather_utils.log()) with an action starting
  "would_", unless it just repeats the "[dry-run]" line printed right
  before it;
- a line logged at level WARN or ERROR.

Everything else (progress, and each group's "already in place" status) is
left out. The log file still gets every line, since log() writes it
directly.

A dry run can still ask a question (which Zoom meeting is a group's room,
which events to move with -m). Before the question, the lines left out
since the last unindented line are shown, since they're what the question
is about (a group's matching meetings, say). Only indented lines count:
the meeting rooms step prints a group's status line after its other lines,
so the unindented line before them is another group's.

At the end, if nothing would change, it says so.
"""

import contextlib
import re
import sys
from collections.abc import Iterator

# A log() line: "[<timestamp>] <LEVEL> <action>: <detail>".
_LOG_RE = re.compile(r"^\[\d{4}-[^\]]*\] (\S+)\s+(\S+?):")
_DRY_RUN_RE = re.compile(r"\[dry[- ]run\]", re.IGNORECASE)
_PROBLEM_LEVELS = {"WARN", "ERROR"}


class ChangesOnlyOutput:
    """A stand-in for sys.stdout that passes on only the lines that
    describe changes, warnings, and errors (see the module's docstring)."""

    def __init__(self, out):
        self._out = out
        self._pending = ""
        # The indented lines left out since the last unindented one:
        # shown before a question, as what it's about.
        self._context: list[str] = []
        self._last_was_dry_run_print = False
        self.changes = 0

    @property
    def encoding(self):
        return getattr(self._out, "encoding", "utf-8")

    def isatty(self) -> bool:
        return self._out.isatty()

    def write(self, text: str) -> int:
        self._pending += text
        *lines, self._pending = self._pending.split("\n")
        for line in lines:
            self._line(line)
        return len(text)

    def flush(self) -> None:
        # A partial line at a flush is a question waiting for an answer
        # (input() writes its prompt, then flushes): show it, after what
        # it's about.
        if self._pending:
            for line in self._context:
                self._out.write(line + "\n")
            self._context = []
            self._out.write(self._pending)
            self._pending = ""
            self._last_was_dry_run_print = False
        self._out.flush()

    def _line(self, line: str) -> None:
        log = _LOG_RE.match(line)
        if log:
            level, action = log.group(1), log.group(2)
            dry_run_print = False
            if level in _PROBLEM_LEVELS:
                keep = True
            elif level == "DRY-RUN" or _DRY_RUN_RE.search(line):
                keep = True
                self.changes += 1
            elif action.startswith("would_"):
                # Most changes are printed, then logged: show them once.
                keep = not self._last_was_dry_run_print
                if keep:
                    self.changes += 1
            else:
                keep = False
        else:
            dry_run_print = keep = bool(_DRY_RUN_RE.search(line))
            if keep:
                self.changes += 1
        self._last_was_dry_run_print = dry_run_print
        if keep:
            self._out.write(line + "\n")
        elif not log and line and not line[0].isspace():
            # A group's status line, which ends the lines about it.
            self._context = []
        elif line.strip():
            self._context.append(line)


@contextlib.contextmanager
def changes_only_output() -> Iterator[ChangesOnlyOutput]:
    """Show only the lines printed to stdout that describe a dry run's
    changes, warnings, and errors, until the block ends; then, if there
    were no changes, say so."""
    real = sys.stdout
    filtered = ChangesOnlyOutput(real)
    sys.stdout = filtered
    try:
        yield filtered
    finally:
        if filtered._pending:
            filtered._line(filtered._pending)
            filtered._pending = ""
        sys.stdout = real
        if not filtered.changes:
            print("Nothing would change.")
