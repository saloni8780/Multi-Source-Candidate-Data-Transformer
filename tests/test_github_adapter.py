"""Tests for the GitHub adapter (src/adapters/github_adapter.py).

The live REST API is never hit here -- requests is monkeypatched so the
tests are deterministic and offline. Covers username parsing plus every
graceful-degradation path (404, 403 rate-limit, network error).
"""
import pytest

from src.adapters import github_adapter as G


# --- username parsing (pure, no network) ---------------------------------

@pytest.mark.parametrize("url,expected", [
    ("https://github.com/octocat", "octocat"),
    ("https://github.com/octocat/", "octocat"),
    ("http://github.com/torvalds", "torvalds"),
    ("github.com/some-user", "some-user"),
    ("octocat", "octocat"),                       # bare username allowed
])
def test_extract_username_valid(url, expected):
    assert G._extract_username(url) == expected


@pytest.mark.parametrize("bad", [
    "https://not-a-github-url.example.com/whoever",
    "https://github.com/user/repo/extra",         # not a profile root
    "totally invalid !!",
])
def test_extract_username_invalid_returns_none(bad):
    assert G._extract_username(bad) is None


# --- network paths (mocked) ----------------------------------------------

class _Resp:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


def test_malformed_url_contributes_nothing_without_network(monkeypatch):
    called = {"hit": False}

    def _boom(*a, **k):
        called["hit"] = True
        raise AssertionError("network must not be touched for a bad URL")

    monkeypatch.setattr(G.requests, "get", _boom)
    assert G.extract("https://not-github.example.com/foo") == []
    assert called["hit"] is False


def test_404_user_not_found_returns_empty(monkeypatch):
    monkeypatch.setattr(G.requests, "get", lambda *a, **k: _Resp(404))
    assert G.extract("https://github.com/ghost") == []


def test_403_rate_limited_returns_empty(monkeypatch):
    monkeypatch.setattr(G.requests, "get", lambda *a, **k: _Resp(403))
    assert G.extract("https://github.com/ghost") == []


def test_network_error_returns_empty(monkeypatch):
    import requests

    def _raise(*a, **k):
        raise requests.RequestException("connection reset")

    monkeypatch.setattr(G.requests, "get", _raise)
    assert G.extract("https://github.com/octocat") == []


def test_successful_profile_maps_expected_fields(monkeypatch):
    user_payload = {
        "name": "The Octocat",
        "bio": "I am a cat",
        "location": "San Francisco, USA",
        "html_url": "https://github.com/octocat",
        "blog": "https://octocat.example",
        "company": "@github",
    }
    repos_payload = [
        {"language": "Python"}, {"language": "Go"}, {"language": None},
    ]

    def _get(url, **k):
        if url.endswith("/users/octocat"):
            return _Resp(200, user_payload)
        if url.endswith("/users/octocat/repos"):
            return _Resp(200, repos_payload)
        return _Resp(404)

    monkeypatch.setattr(G.requests, "get", _get)
    records = G.extract("https://github.com/octocat")
    assert len(records) == 1
    r = records[0]
    assert r["source"] == "github"
    assert r["full_name"] == "The Octocat"
    assert r["headline"] == "I am a cat"
    assert r["company_raw"] == "github"          # leading "@" stripped
    assert set(r["languages_raw"]) == {"Python", "Go"}  # None language dropped
    assert r["github_url"] == "https://github.com/octocat"


def test_repos_failure_still_returns_profile(monkeypatch):
    import requests
    user_payload = {"name": "Octo", "html_url": "https://github.com/octocat"}

    def _get(url, **k):
        if url.endswith("/users/octocat"):
            return _Resp(200, user_payload)
        raise requests.RequestException("repos endpoint down")

    monkeypatch.setattr(G.requests, "get", _get)
    records = G.extract("https://github.com/octocat")
    assert len(records) == 1
    assert records[0]["full_name"] == "Octo"
    assert records[0]["languages_raw"] == []
