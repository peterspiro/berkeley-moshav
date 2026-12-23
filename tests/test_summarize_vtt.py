"""
Tests for summarize_vtt.py, against a made-up Drive answering at the HTTP
level and a stand-in for Gemini. All names are made up.
"""

import json
import re
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httplib2
import pytest
from google.auth.exceptions import RefreshError
from googleapiclient.discovery import build

import summarize_vtt as sv

URL = "https://drive.google.com/drive/u/0/folders/root?usp=sharing"
VTT = ("WEBVTT\n\nNOTE x\n\n1\n00:01.000 --> 00:02.000 align:start\n<c>Hello &amp; hi</c>\n\n"
       "00:02.000 --> 00:03.000\nHello &amp; hi\nworld\n")


class FakeDrive:
    """Files by ID, as (name, type, parent), listed two to a page."""

    def __init__(self, drive_id=None):
        self.drive_id = drive_id
        self.files = {
            "root": ("Videos", sv.FOLDER_MIME, None),
            "a": ("A", sv.FOLDER_MIME, "root"),
            "b": ("B", sv.FOLDER_MIME, "a"),
            "1": ("Demo v1.2.mp4", "video/mp4", "b"),
            "2": ("Cafe\u0301.MOV", "video/quicktime", "a"),
            "3": ("dup.mp4", "video/mp4", "a"),
            "4": ("dup.mp4", "video/mp4", "b"),
            "5": ("notes.txt", "text/plain", "root"),
        }
        self.uploads = []  # (name, parent)
        self.list_queries = []

    def request(self, uri, method="GET", body=None, headers=None, **_):
        url = urlparse(uri)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if method == "POST":
            raw = body if isinstance(body, bytes) else body.encode()
            meta = json.loads(re.search(rb"\{.*?\}", raw).group())
            self.uploads.append((meta["name"], meta["parents"][0]))
            file_id = f"new{len(self.uploads)}"
            self.files[file_id] = (meta["name"], "text/plain", meta["parents"][0])
            answer = {"id": file_id}
        elif "q" in query:
            self.list_queries.append(query)
            parent = re.match(r"'(\w+)' in parents", query["q"])[1]
            start = int(query.get("pageToken", 0))
            found = [{"id": i, "name": n, "mimeType": t}
                     for i, (n, t, p) in self.files.items() if p == parent]
            answer = {"files": found[start:start + 2]}
            if len(found) > start + 2:
                answer["nextPageToken"] = str(start + 2)
        else:
            name, mime_type, _ = self.files[url.path.split("/")[-1]]
            answer = {"name": name, "mimeType": mime_type}
            if self.drive_id:
                answer["driveId"] = self.drive_id
        return (httplib2.Response({"status": "200", "content-type": "application/json"}),
                json.dumps(answer).encode())


@pytest.fixture
def drive(monkeypatch):
    fake = FakeDrive()
    monkeypatch.setattr(sv, "connect_to_drive", lambda: build("drive", "v3", http=fake))
    return fake


@pytest.fixture
def gemini(monkeypatch):
    fake = SimpleNamespace(calls=[], reason="STOP")

    def generate_content(model, contents):
        fake.calls.append(contents)
        return SimpleNamespace(text="A summary",
                               candidates=[SimpleNamespace(finish_reason=fake.reason)])

    monkeypatch.setenv("GEMINI_API_KEY", "made-up")
    monkeypatch.setattr(sv.genai, "Client", lambda **_: SimpleNamespace(
        models=SimpleNamespace(generate_content=generate_content)))
    return fake


def _write(folder, *videos):
    for video in videos:
        (folder / f"{video}-en-asr.vtt").write_text(VTT, encoding="utf-8")


def test_vtt_to_text_drops_formatting_and_repeats():
    assert sv.vtt_to_text(VTT) == "[00:00:01] Hello & hi\n[00:00:02] world"


def test_adds_files_beside_each_video_once(drive, gemini, tmp_path):
    _write(tmp_path, "Demo v1.2.mp4", "Caf\u00e9.MOV")
    assert sv.main([URL, str(tmp_path)]) == 0
    assert sorted(drive.uploads) == [
        ("Caf\u00e9.MOV-en-asr.vtt", "a"), ("Caf\u00e9.MOV.summary.txt", "a"),
        ("Demo v1.2.mp4-en-asr.vtt", "b"), ("Demo v1.2.mp4.summary.txt", "b")]
    assert sv.main([URL, str(tmp_path)]) == 0
    assert len(drive.uploads) == 4 and len(gemini.calls) == 2


def test_files_already_done_are_shown_only_if_verbose(drive, gemini, tmp_path, capsys):
    _write(tmp_path, "Demo v1.2.mp4")
    sv.main([URL, str(tmp_path)])
    _write(tmp_path, "Caf\u00e9.MOV")
    capsys.readouterr()
    sv.main([URL, str(tmp_path)])
    out = capsys.readouterr().out
    assert "Demo" not in out and "[1/2] Caf" in out
    assert out.endswith("Finished: 1 added, 1 already done\n")
    sv.main([URL, str(tmp_path), "-v"])
    assert "Videos/A/B/Demo v1.2.mp4: already done" in capsys.readouterr().out


def test_unmatched_files_stop_it_before_any_upload(drive, gemini, tmp_path):
    _write(tmp_path, "Demo v1.2.mp4", "dup.mp4", "none.mp4")
    with pytest.raises(sv.MatchError) as error:
        sv.main([URL, str(tmp_path)])
    assert "dup.mp4-en-asr.vtt: 2 videos named dup.mp4" in str(error.value)
    assert "none.mp4-en-asr.vtt: no video named none.mp4" in str(error.value)
    assert "Videos/A/B/Demo v1.2.mp4" not in str(error.value)
    assert not drive.uploads and not gemini.calls


def test_verbose_lists_every_video_when_a_file_is_unmatched(drive, gemini, tmp_path):
    _write(tmp_path, "none.mp4")
    with pytest.raises(sv.MatchError) as error:
        sv.main([URL, str(tmp_path), "-v"])
    assert str(error.value).endswith(
        "Videos under the Drive folder (4):\n"
        "  Videos/A/B/Demo v1.2.mp4\n  Videos/A/B/dup.mp4\n"
        "  Videos/A/Caf\u00e9.MOV\n  Videos/A/dup.mp4")


@pytest.mark.parametrize("name, video", [
    ("Electrical room.mp4-en-asr.vtt", "Electrical room.mp4"),
    ("Tour.MOV-pt-BR.vtt", "Tour.MOV"),
    ("a.mp4-b.mp4-en-asr.vtt", "a.mp4-b.mp4"),
    ("Tour.vtt", None),
    ("Tour.mp4-en-asr (1).vtt", None),
])
def test_video_name(name, video):
    assert sv.video_name(name) == video


def test_two_languages_of_one_video_get_one_summary(drive, gemini, tmp_path):
    for language in ("en-asr", "es"):
        (tmp_path / f"Demo v1.2.mp4-{language}.vtt").write_text(VTT)
    assert sv.main([URL, str(tmp_path)]) == 0
    assert len(drive.uploads) == 3 and len(gemini.calls) == 1


def test_list_missing_needs_captions_in_the_videos_own_folder(drive, capsys):
    # Captions with a slash in their name, and for only one of the two dup.mp4.
    drive.files["6"] = ("Q/A.mp4", "video/mp4", "a")
    drive.files["7"] = ("Q/A.mp4-en-asr.vtt", "text/vtt", "a")
    drive.files["8"] = ("dup.mp4-en-asr.vtt", "text/vtt", "a")
    assert sv.main([URL, "--list-missing"]) == 0
    assert capsys.readouterr().out == (
        "3 of 5 videos have no .vtt file beside them\n"
        "  Videos/A/B/Demo v1.2.mp4\n    https://drive.google.com/file/d/1/view\n"
        "  Videos/A/B/dup.mp4\n    https://drive.google.com/file/d/4/view\n"
        "  Videos/A/Caf\u00e9.MOV\n    https://drive.google.com/file/d/2/view\n")
    assert not drive.uploads


def test_characters_the_browser_replaced(drive, gemini, tmp_path, capsys):
    drive.files["6"] = ("Shut-off (Keep?).mp4", "video/mp4", "a")
    _write(tmp_path, "Shut-off (Keep_).mp4")
    assert sv.main([URL, str(tmp_path)]) == 0
    assert drive.uploads == [("Shut-off (Keep?).mp4-en-asr.vtt", "a"),
                             ("Shut-off (Keep?).mp4.summary.txt", "a")]
    assert sv.main([URL, str(tmp_path)]) == 0
    assert len(drive.uploads) == 2
    capsys.readouterr()
    sv.main([URL, "-l"])
    assert "Keep" not in capsys.readouterr().out

    # Another video that would be saved under the same name: can't tell which.
    drive.files["7"] = ("Shut-off (Keep_).mp4", "video/mp4", "b")
    with pytest.raises(sv.MatchError, match="2 videos named"):
        sv.main([URL, str(tmp_path)])


def test_dry_run_changes_nothing(drive, gemini, tmp_path, capsys):
    _write(tmp_path, "Demo v1.2.mp4")
    assert sv.main([URL, str(tmp_path), "-n"]) == 0
    assert "Demo v1.2.mp4-en-asr.vtt -> Videos/A/B/Demo v1.2.mp4" in capsys.readouterr().out
    assert not drive.uploads and not gemini.calls


def test_error_names_the_file_that_failed(drive, gemini, tmp_path, capsys):
    _write(tmp_path, "Demo v1.2.mp4", "Caf\u00e9.MOV")
    (tmp_path / "Demo v1.2.mp4-en-asr.vtt").write_text("WEBVTT\n")
    with pytest.raises(sv.ProcessingError) as error:
        sv.main([URL, str(tmp_path)])
    assert str(error.value) == (
        "This file failed: Demo v1.2.mp4-en-asr.vtt\n"
        "  Reason: no captions found in the file\n"
        "  Stopped there: 1 finished before it, 0 after it not tried.")
    assert "[2/2] Demo v1.2.mp4-en-asr.vtt" in capsys.readouterr().out


def test_incomplete_summary_stops_it(drive, gemini, tmp_path):
    _write(tmp_path, "Demo v1.2.mp4", "Caf\u00e9.MOV")
    gemini.reason = "MAX_TOKENS"
    with pytest.raises(sv.ProcessingError, match="This file failed: Caf"):
        sv.main([URL, str(tmp_path)])
    assert not drive.uploads and len(gemini.calls) == 1


def test_reads_downloads_by_default(drive, gemini, tmp_path, monkeypatch):
    monkeypatch.setattr(sv.Path, "home", lambda: tmp_path)
    (tmp_path / "Downloads").mkdir()
    _write(tmp_path / "Downloads", "Demo v1.2.mp4")
    assert sv.main([URL]) == 0
    assert len(drive.uploads) == 2


def test_searches_within_the_shared_drive(drive, gemini, tmp_path):
    drive.drive_id = "shared"
    _write(tmp_path, "Demo v1.2.mp4")
    sv.main([URL, str(tmp_path), "-n"])
    assert drive.list_queries
    assert all(q["corpora"] == "drive" and q["driveId"] == "shared"
               for q in drive.list_queries)


@pytest.mark.parametrize("url", ["https://drive.google.com/drive/my-drive",
                                 "https://example.org/folders/x"])
def test_rejects_other_urls(url):
    with pytest.raises(ValueError):
        sv.folder_id_from_url(url)


def test_expired_sign_in_asks_again_and_is_saved_privately(monkeypatch, tmp_path):
    token = tmp_path / "token.json"
    token.write_text("{}")
    monkeypatch.setattr(sv, "TOKEN_PATH", token)

    def refresh(_):
        raise RefreshError("expired")

    old = SimpleNamespace(valid=False, refresh_token="made-up", refresh=refresh)
    new = SimpleNamespace(valid=True, to_json=lambda: "new sign-in")
    flow = SimpleNamespace(run_local_server=lambda **_: new)
    monkeypatch.setattr(sv.Credentials, "from_authorized_user_file", lambda *_: old)
    monkeypatch.setattr(sv.InstalledAppFlow, "from_client_secrets_file", lambda *_: flow)
    assert sv.get_own_credentials() is new
    assert token.read_text() == "new sign-in"
    assert token.stat().st_mode & 0o777 == 0o600
