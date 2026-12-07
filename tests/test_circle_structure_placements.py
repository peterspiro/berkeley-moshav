"""
Tests for util/circle_structure_placements.py and seed_circle_structure.py.
All names are fictional.
"""

import json
import textwrap

import pytest

from seed_circle_structure import placements_from_tree
from util.circle_structure_placements import (
    PLACEMENTS_FILE, add_placements, read_placements, resolve_parent,
)
from util.gather_utils import GatherGroup
from util.hierarchy_wiki import parse_hierarchy


class FakeRequest:
    def __init__(self, result):
        self.result = result

    def execute(self):
        return self.result


class FakeFiles:
    def __init__(self, content=None):
        self.content = content
        self.created = []
        self.updated = []

    def list(self, q, fields):
        assert PLACEMENTS_FILE in q and "'root' in parents" in q
        return FakeRequest({"files": [{"id": "f1"}] if self.content is not None else []})

    def get_media(self, fileId):
        return FakeRequest(self.content.encode())

    def _body(self, media_body):
        return json.loads(media_body.getbytes(0, media_body.size()).decode())

    def update(self, fileId, media_body):
        self.updated.append(self._body(media_body))
        return FakeRequest({})

    def create(self, body, media_body, fields):
        assert body["name"] == PLACEMENTS_FILE
        self.created.append(self._body(media_body))
        return FakeRequest({"id": "f1"})


class FakeDrive:
    def __init__(self, content=None):
        self._files = FakeFiles(content)

    def files(self):
        return self._files


def test_creates_file():
    drive = FakeDrive()
    add_placements(drive, {"3": "2"}, dry_run=False)
    assert drive.files().created == [{"3": "2"}]


def test_adds_to_waiting_placements():
    drive = FakeDrive('{"5": "1"}')
    add_placements(drive, {"3": "2"}, dry_run=False)
    assert drive.files().updated == [{"3": "2", "5": "1"}]
    assert read_placements(FakeDrive('{"5": "1"}')) == {"5": "1"}


def test_dry_run_writes_nothing():
    drive = FakeDrive()
    add_placements(drive, {"3": "2"}, dry_run=True)
    assert drive.files().created == [] and drive.files().updated == []


# Made-up groups: id -> (name, Gather kind).
KINDS = {"1": ("Technology Circle", "circle"), "2": ("Tech Club", "club"),
         "3": ("Technology Working Group", "group"), "4": ("Finance Committee", "circle"),
         "5": ("Fun Club", "club")}
GROUPS = [GatherGroup(group_id=gid, name=name, kind="", availability="", description="")
          for gid, (name, _) in KINDS.items()]


def _parent(prefix, child_kind):
    asked = []

    def kind_of(g):
        asked.append(g.group_id)
        return KINDS[g.group_id][1]
    return resolve_parent(GROUPS, prefix, child_kind, kind_of).group_id, asked


@pytest.mark.parametrize("prefix, child_kind, parent", [
    ("tech", "circle", "1"),     # passes over the club and the working group
    ("tc", "circle", "1"),       # an acronym the club shares
    ("fc", "group", "4"),        # a committee is a circle; "Fun Club" is passed over
    ("technology w", "group", "3"),
])
def test_resolve_parent(prefix, child_kind, parent):
    assert _parent(prefix, child_kind)[0] == parent


def test_only_matching_groups_kinds_are_read():
    assert sorted(_parent("tech", "circle")[1]) == ["1", "2", "3"]


@pytest.mark.parametrize("prefix, child_kind, message", [
    ("tech", "group", "more than one circle or working group"),
    ("fun", "circle", "'Fun Club', but no circle"),
    ("technology w", "circle", "but no circle,"),
    ("xyz", "circle", "No circle's name starts with 'xyz'"),
])
def test_resolve_parent_errors(prefix, child_kind, message):
    with pytest.raises(ValueError, match=message):
        _parent(prefix, child_kind)


def test_placements_from_tree():
    root = parse_hierarchy(textwrap.dedent("""\
        - Full Community (Top Circle / HOA): [Members](/groups/1)
            - Land Circle: [Members](/groups/2)
                - Garden: [Members](/groups/3)
            - Unlinked Circle
                - Orphan: [Members](/groups/4)
            - Tech Circle: [Members](/groups/5) | [Wiki](/wiki/tech-wiki)
    """))
    placements, skipped = placements_from_tree(root)
    assert placements == {"2": "1", "3": "2", "5": "1"}
    assert skipped == ["Unlinked Circle", "Orphan"]
