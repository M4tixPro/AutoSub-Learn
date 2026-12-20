import json

import pytest

from app.services.actions import apply_actions, parse_actions
from app.services.chat import propose_actions


def test_parse_valid_actions_from_json_and_provider_tool_call():
    encoded = json.dumps(
        {
            "message": "Am scurtat segmentele.",
            "actions": [
                {"type": "set_style", "style": {"color": "#FFFF00", "position": "bottom", "font_size": 500}},
                {"type": "split_long_segments", "max_seconds": 9},
            ],
        }
    )
    actions = parse_actions(encoded)
    assert actions[0]["style"]["font_size"] == 120
    assert actions[1]["max_seconds"] == 7
    assert parse_actions({"actions": actions}) == actions
    assert parse_actions(actions) == actions


def test_rejects_unknown_or_malformed_actions():
    with pytest.raises(ValueError, match="nepermis"):
        parse_actions({"actions": [{"type": "run_python", "code": "pass"}]})
    with pytest.raises(ValueError):
        parse_actions("nu este json")


def test_actions_only_change_a_copy_and_return_preview():
    project = {"style": {}, "segments": [{"id": "a", "start": 0, "end": 2, "text": "Bună lume"}]}
    actions = parse_actions({"actions": [{"type": "replace_text", "find": "lume", "replace": "România"}]})
    updated, changes = apply_actions(project, actions)
    assert project["segments"][0]["text"] == "Bună lume"
    assert updated["segments"][0]["text"] == "Bună România"
    assert changes[0]["before"] == "Bună lume"


def test_chat_has_local_fallback_when_no_provider_key_is_configured():
    result = propose_actions(
        "Scurtează segmentele.",
        {"segments": []},
        provider="openai_compatible",
        settings={"providers": {"openai_compatible": {"api_key": "", "model": "", "base_url": ""}}},
    )
    assert result["configured"] is False
    assert result["actions"] == []
    assert "Setări" in result["message"]


def test_mock_provider_tool_call_is_validated(monkeypatch):
    def fake_provider(config, messages):
        return "Propun o schimbare.", json.dumps({"actions": [{"type": "set_style", "style": {"color": "#FFFF00"}}]})

    monkeypatch.setattr("app.services.chat._openai_compatible", fake_provider)
    result = propose_actions(
        "Pune textul galben.",
        {"segments": []},
        provider="openai_compatible",
        settings={
            "providers": {
                "openai_compatible": {"api_key": "mock", "model": "mock", "base_url": "https://example.invalid/v1"}
            }
        },
    )
    assert result["configured"] is True
    assert result["actions"][0]["style"]["color"] == "#FFFF00"
