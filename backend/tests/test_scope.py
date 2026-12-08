"""Unrelated questions get a fixed reply written in code; mixed ones get a note; the check fails open."""
import guard
import scope
from agent import OUT_OF_SCOPE_TEXT, _route
from prompts import LEVELS


def test_scope_check_routes_out_of_scope():
    assert _route(["scope_check"], OUT_OF_SCOPE_TEXT) == "out_of_scope"
    assert _route(["web_search"], "תשובה") == "web_search"


def test_fixed_reply_passes_the_guards_unchanged():
    assert guard.final_violation(OUT_OF_SCOPE_TEXT) is None
    assert guard.neutralize_self_reference(OUT_OF_SCOPE_TEXT) == OUT_OF_SCOPE_TEXT
    assert guard.strip_trailing_offer(OUT_OF_SCOPE_TEXT) == OUT_OF_SCOPE_TEXT


def test_check_fails_open_when_the_api_errors(monkeypatch):
    def broken(**_kwargs):
        raise RuntimeError("network down")
    monkeypatch.setattr(scope.client.responses, "create", broken)
    assert scope.check([{"role": "user", "content": "מה מזג האוויר?"}]) == ("in_scope", "", "unchanged", (0, 0))


def test_check_returns_the_level_signal(monkeypatch):
    class Response:
        output_text = '{"verdict": "in_scope", "unrelated": "", "level": "advanced"}'
        usage = None
    monkeypatch.setattr(scope.client.responses, "create", lambda **_kwargs: Response())
    assert scope.check([{"role": "user", "content": "covered call vs protective put?"}]) == (
        "in_scope", "", "advanced", (0, 0))


def test_level_switches_only_on_a_valid_different_signal():
    assert scope.new_level("beginner", "advanced", LEVELS) == "advanced"
    assert scope.new_level("advanced", "beginner", LEVELS) == "beginner"
    assert scope.new_level("advanced", "advanced", LEVELS) is None
    assert scope.new_level("beginner", "unchanged", LEVELS) is None
    assert scope.new_level("beginner", "expert", LEVELS) is None
