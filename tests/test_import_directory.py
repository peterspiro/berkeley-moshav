"""import_directory.py against stand-ins for Gather's pages."""

from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import sync_playwright

from archive.data_import import import_directory
from archive.data_import.import_directory import (
    create_user, find_household_edit_url, find_user_edit_url, update_user)

BASE = "https://gather.example"
# At the top of every Gather page, before the list's own search box.
NAV = '<form action="/search"><input type="search" name="search"></form>'
LENS = '<form class="lens-bar"><input type="text" name="search"></form>'
DANA = {"first_name": "Dana", "last_name": "Smith", "email": "dana@example.org",
        "phone": "", "pronouns": "", "child": False}


def _user_form(first="", google_field=""):
    return f"""<form method="post" action="/users">
      <input name="user[first_name]" value="{first}">
      <input name="user[last_name]" value="Smith">
      <input name="user[email]">{google_field}
      <input name="user[mobile_phone]"><input name="user[pronouns]">
      <input type="submit" name="commit" value="Save">
      <input type="submit" name="save_and_invite" value="Save and Invite">
    </form>"""


@pytest.fixture
def gather(monkeypatch, tmp_path):
    """A page on a fake Gather, and the forms posted to it."""
    monkeypatch.setattr(import_directory, "log", lambda *a: None)
    monkeypatch.setattr(import_directory, "screenshot", lambda *a: None)
    posts = []

    def handle(route):
        request = route.request
        url = urlparse(request.url)
        query = parse_qs(url.query).get("search", [""])[0]
        body = ""
        if request.method == "POST":
            posts.append(parse_qs(request.post_data))
        elif url.path == "/households":
            body = LENS + ('<a href="/households/7">Smith &amp; Lee</a>'
                           if query == "Smith & Lee" else "")
        elif url.path == "/users":
            body = LENS + ('<a href="/users/8">Dana Smith</a>'
                           if query == "Dana Smith" else "")
        elif url.path == "/users/new":
            body = _user_form()
        elif url.path == "/users/8/edit":
            body = _user_form("Dan", '<input name="user[google_email]" disabled>')
        route.fulfill(content_type="text/html", body=NAV + body)

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as e:
            pytest.skip(f"no browser to test with: {e}")
        page = browser.new_page()
        page.set_default_timeout(3000)
        page.route("**/*", handle)
        yield page, posts
        browser.close()


def test_finds_existing_household_and_user(gather):
    page, _ = gather
    assert find_household_edit_url(page, BASE, "Smith & Lee") == f"{BASE}/households/7/edit"
    assert find_user_edit_url(page, BASE, DANA) == f"{BASE}/users/8/edit"


def test_missing_household_is_not_found(gather):
    page, _ = gather
    assert find_household_edit_url(page, BASE, "Green") is None


def test_creates_user_without_google_id_or_invitation(gather):
    page, posts = gather
    assert create_user(page, BASE, DANA, "Smith", None, dry_run=False)
    [post] = posts
    assert post["user[email]"] == ["dana@example.org"]
    assert "save_and_invite" not in post


def test_update_leaves_the_disabled_google_id_alone(gather):
    page, posts = gather
    assert update_user(page, f"{BASE}/users/8/edit", DANA, dry_run=False) == "updated"
    [post] = posts
    assert post["user[first_name]"] == ["Dana"]
