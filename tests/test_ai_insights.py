import json
from unittest.mock import Mock

import pytest
import requests

from ai_insights import InsightError, ask_insight


@pytest.fixture
def post(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-test-token")
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)
    send = Mock()
    monkeypatch.setattr("ai_insights.requests.post", send)
    return send


def test_sends_current_facts_and_three_recent_turns(post):
    post.return_value.status_code = 200
    post.return_value.json.return_value = {"choices": [{"message": {"content": " A clear answer. "}}]}
    facts = {"profile": "Growth", "current_weights": None}
    history = [(f"question {i}", f"answer {i}") for i in range(4)]
    assert ask_insight(facts, " What is drawdown? ", history) == "A clear answer."
    url, = post.call_args.args
    assert url == "https://api.deepseek.com/chat/completions"
    options = post.call_args.kwargs
    assert options["headers"]["Authorization"] == "Bearer offline-test-token"
    assert options["allow_redirects"] is False
    payload = options["json"]
    assert payload["model"] == "deepseek-flash"
    assert "offline-test-token" not in json.dumps(payload)
    messages = payload["messages"]
    assert messages[0]["role"] == "system"
    assert [item["content"] for item in messages[1:-1]] == [
        "question 1", "answer 1", "question 2", "answer 2", "question 3", "answer 3",
    ]
    assert json.loads(messages[-1]["content"]) == {"dashboard_facts": facts, "question": "What is drawdown?"}


def test_missing_key_never_sends_a_request(post, monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY")
    with pytest.raises(InsightError, match="not been configured"):
        ask_insight({}, "What is volatility?", [])
    post.assert_not_called()


@pytest.mark.parametrize(("status", "message"), [(401, "credentials"), (402, "credit"), (429, "too many"), (503, "could not complete")])
def test_provider_failure_hides_response_details(post, status, message):
    post.return_value.status_code = status
    post.return_value.text = "sensitive upstream detail"
    with pytest.raises(InsightError, match=message) as error:
        ask_insight({}, "What is volatility?", [])
    assert "sensitive" not in str(error.value)
    assert "offline-test-token" not in str(error.value)


def test_timeout_and_unreadable_response_are_safe(post, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
    post.side_effect = requests.Timeout("sensitive upstream detail")
    with pytest.raises(InsightError, match="timed out") as error:
        ask_insight({}, "What is volatility?", [])
    assert "sensitive" not in str(error.value)
    assert post.call_args.kwargs["json"]["model"] == "deepseek-v4-pro"
    post.side_effect = None
    post.return_value.status_code = 200
    post.return_value.json.return_value = {"choices": []}
    with pytest.raises(InsightError, match="no readable answer"):
        ask_insight({}, "What is volatility?", [])
