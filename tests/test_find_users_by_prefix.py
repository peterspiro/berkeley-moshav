"""find_users_by_prefix: how add_new_group.py's -m finds the manager."""

from util.gather_utils import GatherUser, find_users_by_prefix


def _user(first, last, email=""):
    return GatherUser(user_id=f"{first}-{last}", first_name=first, last_name=last,
                      full_name=f"{first} {last}", email=email)


ALEX_GREEN = _user("Alex", "Green", "agreen@example.org")
ALEX_GRAY = _user("Alex", "Gray", "alexg@example.org")
ALEX_SMITH = _user("Alexandra", "Smith", "asmith@example.org")
DANA_SMITH = _user("Dana", "Smith", "dana@example.org")
MARY_ANN = _user("Mary Ann", "Okafor-Lee", "maryann@example.org")
USERS = [ALEX_GREEN, ALEX_GRAY, ALEX_SMITH, DANA_SMITH, MARY_ANN]


def names(prefix):
    return [u.full_name for u in find_users_by_prefix(USERS, prefix)]


def test_single_word_matches_first_last_or_email():
    assert names("dana") == ["Dana Smith"]
    assert names("smi") == ["Alexandra Smith", "Dana Smith"]
    assert names("agreen@") == ["Alex Green"]
    assert names("alex") == ["Alex Green", "Alex Gray", "Alexandra Smith"]


def test_first_name_and_last_initial():
    assert names("alex s") == ["Alexandra Smith"]
    assert names("Alex G") == ["Alex Green", "Alex Gray"]
    assert names("alex gre") == ["Alex Green"]


def test_trailing_period_and_extra_spaces():
    assert names("  dana   S. ") == ["Dana Smith"]


def test_first_name_with_a_space():
    assert names("mary ann o") == ["Mary Ann Okafor-Lee"]
    assert names("mary o") == ["Mary Ann Okafor-Lee"]
    assert names("mary s") == []


def test_no_match_or_empty():
    assert names("alex z") == []
    assert names("   ") == []
