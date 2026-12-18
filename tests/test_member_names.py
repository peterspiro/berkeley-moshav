"""
Tests for util/member_names.py. All names and addresses are fictional.
"""

import json

from util.gather_utils import GatherUser
from util.member_names import (
    MEMBER_NAMES_FILE,
    build_member_names,
    member_name_changes,
    publish_member_names,
)


def user(uid, first, last, email="", google_email=""):
    return GatherUser(user_id=uid, first_name=first, last_name=last,
                      full_name=f"{first} {last}".strip(), email=email,
                      google_email=google_email)


class TestBuildMemberNames:
    def test_lists_both_addresses(self):
        names = build_member_names([
            user("1", "Ada", "Lane", "Ada@Example.org", "ada.lane@gmail.com"),
            user("2", "Ben", "Ruiz", "ben@example.org"),
        ])
        assert names == {
            "ada@example.org": "Ada",
            "ada.lane@gmail.com": "Ada",
            "ben@example.org": "Ben",
        }

    def test_initial_only_when_first_name_is_shared(self):
        names = build_member_names([
            user("1", "Ada", "Lane", "a1@example.org"),
            user("2", "ada", "Moss", "a2@example.org"),
            user("3", "Ben", "Ruiz", "b@example.org"),
        ])
        assert names == {"a1@example.org": "Ada L", "a2@example.org": "ada M",
                         "b@example.org": "Ben"}

    def test_full_name_when_initial_is_shared_too(self):
        names = build_member_names([
            user("1", "Ada", "Lane", "a1@example.org"),
            user("2", "Ada", "Lowe", "a2@example.org"),
            user("3", "Ada", "Moss", "a3@example.org"),
        ])
        assert names == {"a1@example.org": "Ada Lane", "a2@example.org": "Ada Lowe",
                         "a3@example.org": "Ada M"}

    def test_counts_members_without_addresses(self):
        # Someone with no address still makes a shared first name ambiguous.
        names = build_member_names([user("1", "Ada", "Lane", "a@example.org"),
                                    user("2", "Ada", "Moss")])
        assert names == {"a@example.org": "Ada L"}

    def test_skips_users_without_names_or_addresses(self):
        assert build_member_names([user("1", "", "", "x@example.org"),
                                   user("2", "Cy", "Ng")]) == {}


class FakeRequest:
    def __init__(self, result):
        self.result = result

    def execute(self):
        return self.result


class FakeFiles:
    def __init__(self, existing=None):
        self.existing = existing  # (id, content) or None
        self.calls = []

    def list(self, q, fields):
        assert f"name = '{MEMBER_NAMES_FILE}'" in q
        return FakeRequest({"files": [{"id": self.existing[0]}] if self.existing else []})

    def get_media(self, fileId):
        return FakeRequest(self.existing[1].encode("utf-8"))

    def update(self, fileId, media_body):
        self.calls.append(("update", fileId, media_body.getbytes(0, media_body.size())))
        return FakeRequest({})

    def create(self, body, media_body, fields):
        self.calls.append(("create", body["name"], media_body.getbytes(0, media_body.size())))
        return FakeRequest({"id": "new"})


class FakeDrive:
    def __init__(self, existing=None):
        self._files = FakeFiles(existing)

    def files(self):
        return self._files


NAMES = {"ada@example.org": "Ada Lane"}


class TestPublishMemberNames:
    def test_creates_file(self):
        drive = FakeDrive()
        publish_member_names(drive, NAMES, dry_run=False)
        [(kind, name, data)] = drive.files().calls
        assert (kind, name) == ("create", MEMBER_NAMES_FILE)
        assert json.loads(data) == NAMES

    def test_updates_changed_file(self):
        drive = FakeDrive(existing=("f1", "{}"))
        publish_member_names(drive, NAMES, dry_run=False)
        [(kind, file_id, data)] = drive.files().calls
        assert (kind, file_id) == ("update", "f1")
        assert json.loads(data) == NAMES

    def test_leaves_unchanged_file_alone(self):
        content = json.dumps(NAMES, indent=1, ensure_ascii=False, sort_keys=True)
        drive = FakeDrive(existing=("f1", content))
        publish_member_names(drive, NAMES, dry_run=False)
        assert drive.files().calls == []

    def test_dry_run_writes_nothing(self):
        drive = FakeDrive()
        publish_member_names(drive, NAMES, dry_run=True)
        assert drive.files().calls == []

    def test_dry_run_shows_what_would_change(self, capsys):
        old = {"ada@example.org": "Ada", "ben@example.org": "Ben", "cy@example.org": "Cy"}
        new = {"ada@example.org": "Ada L", "cy@example.org": "Cy", "dee@example.org": "Dee"}
        drive = FakeDrive(existing=("f1", json.dumps(old)))
        publish_member_names(drive, new, dry_run=True)
        assert drive.files().calls == []
        out = capsys.readouterr().out
        assert "Would write 3 member name(s)" in out
        assert "1 added, 1 removed, 1 renamed" in out
        assert "would_add_member_name: dee@example.org: Dee" in out
        assert "would_remove_member_name: ben@example.org: Ben" in out
        assert "would_rename_member_name: ada@example.org: 'Ada' -> 'Ada L'" in out
        assert "cy@example.org" not in out

    def test_new_file_lists_no_names(self, capsys):
        publish_member_names(FakeDrive(), NAMES, dry_run=True)
        out = capsys.readouterr().out
        assert "(a new file)" in out and "ada@example.org" not in out

    def test_only_layout_changed(self, capsys):
        drive = FakeDrive(existing=("f1", json.dumps(NAMES)))
        publish_member_names(drive, NAMES, dry_run=False)
        assert "no names changed, only its layout" in capsys.readouterr().out

    def test_real_run_logs_the_changes(self, capsys):
        drive = FakeDrive(existing=("f1", "{}"))
        publish_member_names(drive, NAMES, dry_run=False)
        out = capsys.readouterr().out
        assert "Wrote 1 member name(s)" in out and "1 added" in out
        assert " add_member_name: ada@example.org: Ada Lane" in out


def test_member_name_changes():
    assert member_name_changes({"a@x.org": "A", "b@x.org": "B"},
                               {"a@x.org": "A2", "c@x.org": "C"}) == (
        {"c@x.org": "C"}, {"b@x.org": "B"}, {"a@x.org": ("A", "A2")})
