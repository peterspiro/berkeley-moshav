"""
Tests for get_credentials in util/google_group_utils.py: the saved admin@
sign-in is refreshed, or asked for again when Google has expired it.
"""

import pickle
from types import SimpleNamespace

import pytest
from google.auth.exceptions import RefreshError

from util import google_group_utils as ggu


class FakeCreds:
    """A sign-in that can be pickled; `refused` is whether Google refuses
    to refresh it."""

    def __init__(self, name, valid, refused=False):
        self.name, self.valid, self.refused = name, valid, refused
        self.scopes, self.refresh_token = ggu.SCOPES, "made-up"

    def refresh(self, _):
        if self.refused:
            raise RefreshError("expired")
        self.valid = True


@pytest.mark.parametrize("refused, expected, sign_ins", [
    (False, "old", 0),
    (True, "new", 1),
])
def test_expired_sign_in_is_refreshed_or_asked_for_again(
        monkeypatch, tmp_path, refused, expected, sign_ins):
    token = tmp_path / "token.pkl"
    token.write_bytes(pickle.dumps(FakeCreds("old", valid=False, refused=refused)))
    monkeypatch.setattr(ggu, "TOKEN_PATH", token)
    asked = []

    def sign_in(**_):
        asked.append(1)
        return FakeCreds("new", valid=True)

    monkeypatch.setattr(ggu.InstalledAppFlow, "from_client_secrets_file",
                        lambda *_: SimpleNamespace(run_local_server=sign_in))
    assert ggu.get_credentials("client_secret.json").name == expected
    assert len(asked) == sign_ins
    saved = pickle.loads(token.read_bytes())
    assert (saved.name, saved.valid) == (expected, True)
