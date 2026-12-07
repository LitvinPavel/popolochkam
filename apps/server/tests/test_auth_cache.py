import pytest

from app import auth


@pytest.fixture(autouse=True)
def clean_token_cache():
    auth._token_cache.clear()
    yield
    auth._token_cache.clear()


def test_token_cache_evicts_expired_entries_first(monkeypatch):
    monkeypatch.setattr(auth, "_TOKEN_CACHE_MAXSIZE", 3)
    now = 1000.0
    auth._token_cache["expired"] = ("user", now - 1)
    auth._token_cache["old"] = ("user", now + 100)
    auth._token_cache["newer"] = ("user", now + 200)

    auth._store_token("fresh", "user", now + 300, now)

    assert list(auth._token_cache) == ["old", "newer", "fresh"]


def test_token_cache_evicts_oldest_entries_when_maxsize_is_reached(monkeypatch):
    monkeypatch.setattr(auth, "_TOKEN_CACHE_MAXSIZE", 2)
    now = 1000.0
    auth._token_cache["oldest"] = ("user", now + 100)
    auth._token_cache["newer"] = ("user", now + 200)

    auth._store_token("fresh", "user", now + 300, now)

    assert list(auth._token_cache) == ["newer", "fresh"]


def test_refreshing_a_token_moves_it_to_the_newest_position(monkeypatch):
    monkeypatch.setattr(auth, "_TOKEN_CACHE_MAXSIZE", 2)
    now = 1000.0
    auth._token_cache["old"] = ("user", now + 100)
    auth._token_cache["new"] = ("user", now + 200)

    auth._store_token("old", "user", now + 300, now)

    assert list(auth._token_cache) == ["new", "old"]
