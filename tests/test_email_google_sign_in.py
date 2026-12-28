"""Tests for email_google_sign_in.py, with made-up members."""

import sys
from datetime import date
from urllib.parse import parse_qs, urlsplit

import pytest

import email_google_sign_in as egs
from util.gather_utils import GatherUser
from util.google_group_utils import DOMAIN
from util.mail_draft import mailto_url

TODAY = date(2026, 6, 1)


def _user(uid, first, last, email="", **kw):
    return GatherUser(user_id=uid, first_name=first, last_name=last,
                      full_name=f"{first} {last}", email=email, **kw)


USERS = [
    _user("1", "Dana", "Smith", "dana@example.org"),
    _user("2", "José", "Ortiz", "jose@example.org"),
    _user("3", "Alex", "Green", "alex@example.org", google_email="alex@example.org"),
    _user("4", "Kid", "Smith", "kid@example.org", child=True),
    _user("5", "Gone", "Brown", "gone@example.org", departure_date="2026-01-01"),
    _user("6", "No", "Address"),
    _user("7", "Shared", "Admin", f"admin@{DOMAIN}"),
    _user("8", "Pat", "Smith", "dana@example.org"),
]


def _ids(**kw):
    return [u.user_id for u in egs.without_google(USERS, TODAY, **kw)]


def test_only_current_adults_with_an_address_and_no_google_email():
    assert _ids() == ["2", "1", "8"]


def test_only_and_exclude():
    assert _ids(only=["jose", "dana"]) == ["2", "1"]
    assert _ids(exclude=["SMITH"]) == ["2"]
    assert _ids(only=["smith"], exclude=["pat"]) == ["1"]
    assert _ids(only=["alex"]) == []


def test_shared_address_is_written_to_once():
    assert egs.bcc_addresses(egs.without_google(USERS, TODAY)) == [
        "jose@example.org", "dana@example.org"]


def test_mailto_bcc():
    url = mailto_url("", "S", "B", ["a+b@example.org", "c@example.org"])
    assert url.startswith("mailto:?")
    assert parse_qs(urlsplit(url).query)["bcc"] == ["a+b@example.org,c@example.org"]
    assert "bcc" not in mailto_url("a@example.org", "S", "B")


def _run(monkeypatch, *argv, opens=True):
    opened = []
    monkeypatch.setattr(sys, "argv", ["email_google_sign_in.py", *argv])
    monkeypatch.setattr(egs, "fetch_users", lambda: USERS)
    monkeypatch.setattr(egs, "open_draft", lambda *a: opened.append(a) or opens)
    egs.main()
    return opened


def test_opens_one_draft_with_everyone_in_bcc_only(monkeypatch):
    [(to, subject, body, bcc)] = _run(monkeypatch)
    assert to == ""
    assert (subject, body) == (egs.SUBJECT, egs.BODY)
    assert bcc == ["jose@example.org", "dana@example.org"]


def test_dry_run_opens_nothing(monkeypatch, capsys):
    assert _run(monkeypatch, "-n") == []
    assert "Bcc: jose@example.org, dana@example.org" in capsys.readouterr().out


def test_prints_the_email_if_no_mail_program_opens(monkeypatch, capsys):
    _run(monkeypatch, opens=False)
    assert egs.BODY in capsys.readouterr().out


def test_no_one_to_write_to(monkeypatch):
    assert _run(monkeypatch, "-m", "Alex") == []


def test_blank_name_is_refused(monkeypatch):
    with pytest.raises(SystemExit):
        _run(monkeypatch, "-x", "")
