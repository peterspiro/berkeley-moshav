"""Tests for util/changes_only_output.py (update_groups.py -n -q)."""

import io
import sys

from util.changes_only_output import ChangesOnlyOutput, changes_only_output
from util.gather_utils import log


def run(lines: list[str]) -> str:
    out = io.StringIO()
    filtered = ChangesOnlyOutput(out)
    for line in lines:
        filtered.write(line + "\n")
    return out.getvalue()


def logged(level: str, action: str, detail: str) -> str:
    return f"[2026-01-02T03:04:05] {level:7s} {action}: {detail}"


def test_keeps_changes_warnings_and_errors():
    lines = [
        logged("INFO", "fetch_groups", "12 group(s) found"),
        "'Book Club': calendar and Zoom room in place",
        "[dry-run] 'Book Club' (books@example.org): would update footer: FAQ link",
        logged("INFO", "would_update_footer", "Book Club (books@example.org): FAQ link"),
        logged("WARN", "meeting_rooms", "Garden: Google Group not found"),
        logged("ERROR", "agenda_doc", "Garden: failed"),
        logged("DRY-RUN", "gdrive_link_item", "would link gdrive folder 'F'"),
        logged("INFO", "member_names", "[DRY RUN] Would write 3 member name(s)"),
        logged("INFO", "would_delete_meeting", "Garden: 812 'Garden'"),
        "",
    ]
    assert run(lines).splitlines() == [
        lines[2], lines[4], lines[5], lines[6], lines[7], lines[8]]


def test_a_logged_change_after_another_print_is_kept():
    lines = [
        "'Book Club': calendar and Zoom room in place",
        logged("INFO", "would_create_room", "Garden"),
    ]
    assert run(lines).splitlines() == [lines[1]]


def test_counts_changes_not_warnings():
    filtered = ChangesOnlyOutput(io.StringIO())
    filtered.write(logged("WARN", "x", "y") + "\n")
    assert filtered.changes == 0
    filtered.write("  [dry-run] would create folder 'Garden'\n")
    filtered.write(logged("INFO", "would_ensure_folder", "Garden") + "\n")
    assert filtered.changes == 1


def test_a_question_comes_after_what_its_about():
    out = io.StringIO()
    filtered = ChangesOnlyOutput(out)
    filtered.write("'Book Club': calendar and Zoom room in place\n")
    filtered.write("  Matching Zoom meetings:\n    1. Garden Meeting Room\n\n")
    filtered.write("  [dry-run] 1. Garden Meeting Room — [u]se, [s]kip: ")
    assert out.getvalue() == ""
    filtered.flush()
    assert out.getvalue() == (
        "  Matching Zoom meetings:\n    1. Garden Meeting Room\n"
        "  [dry-run] 1. Garden Meeting Room — [u]se, [s]kip: ")


def test_context_manager_restores_stdout_and_says_when_nothing_changes(capsys):
    real = sys.stdout
    with changes_only_output():
        print("'Book Club': calendar and Zoom room in place")
        log("INFO", "fetch_groups", "1 group(s) found")
    assert sys.stdout is real
    assert capsys.readouterr().out == "Nothing would change.\n"


def test_context_manager_shows_changes(capsys):
    with changes_only_output():
        print("  [dry-run] would create folder 'Garden'")
    assert capsys.readouterr().out == "  [dry-run] would create folder 'Garden'\n"


def test_update_groups_quiet_needs_dry_run(monkeypatch, capsys):
    import pytest

    import update_groups
    monkeypatch.setattr(sys, "argv", ["update_groups.py", "-q"])
    with pytest.raises(SystemExit):
        update_groups.cli()
    assert "--quiet needs -n" in capsys.readouterr().err
