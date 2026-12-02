"""Exercise configuration through the assistant's actual widget events."""
import json
from unittest.mock import Mock

import pytest
from streamlit.components.v2.bidi_component.main import _make_trigger_id

import ai_insights
from test_app import component, fill_answers, market, open_app, open_profile, settle_dialog_close
from test_insight_flow import ask


def settings(app, action, request_id, **fields):
    panel = component(app, "desk_assistant")
    widgets = app._tree.get_widget_states()
    value = {"action": action, "requestId": request_id, **fields}
    widgets.widgets.add(id=panel.proto.id, json_value="{}")
    widgets.widgets.add(id=_make_trigger_id(panel.proto.id, "events"),
                        json_trigger_value=json.dumps([{"event": "configure", "value": value}]))
    app._run(widget_state=widgets)
    assert not app.exception
    return json.loads(component(app, "desk_assistant").proto.json)["providerSettings"]


@pytest.mark.parametrize("listing_fails", [False, True])
def test_discover_then_use_selected_model_for_chat_and_portrait(market, monkeypatch, listing_fails):
    listing = Mock(return_value=["study-model"])
    if listing_fails:
        listing.side_effect = ai_insights.InsightError("Model listing unavailable.")
    monkeypatch.setattr(ai_insights, "discover_models", listing)
    service = Mock(return_value="A study explanation.")
    monkeypatch.setattr(ai_insights, "ask_insight", service)
    app = open_app()
    endpoint = dict(provider="custom", protocol="anthropic", baseUrl="https://models.example.com/v1")
    secret = "test-session-key"
    discovery = settings(app, "discover", "one", apiKey=secret, **endpoint)
    assert discovery["canReuseKey"] and secret not in json.dumps(discovery)
    assert discovery["active"]["provider"] == "deepseek"
    assert bool(discovery.get("error")) == listing_fails
    saved = settings(app, "save", "two", discoveryId="one", model="study-model", **endpoint)
    assert saved["active"]["model"] == "study-model" and secret not in json.dumps(saved)
    ask(app)
    chosen = service.call_args.kwargs["config"]
    assert (chosen.protocol, chosen.api_key, chosen.model) == ("anthropic", secret, "study-model")
    open_profile(app)
    fill_answers(app, "c")
    app.button(key="apply_profile").click().run()
    settle_dialog_close(app)
    assert service.call_count == 2 and service.call_args.kwargs["config"] == chosen
    restored = settings(app, "reset", "three")
    assert restored["active"]["provider"] == "deepseek" and "ai_provider" not in app.session_state


def test_pending_credentials_are_limited_to_their_endpoint_and_draft(market, monkeypatch):
    monkeypatch.setattr(ai_insights, "discover_models", lambda config: ["alpha"])
    app = open_app()
    endpoint = dict(provider="custom", protocol="openai", baseUrl="https://models.example.com/v1")
    settings(app, "discover", "candidate", apiKey="fixture-only", **endpoint)
    for fields in [endpoint, {**endpoint, "baseUrl": "https://another.example.com/v1", "discoveryId": "candidate"},
                   {**endpoint, "protocol": "anthropic", "discoveryId": "candidate"}]:
        response = settings(app, "save", "save-attempt", model="alpha", **fields)
        assert response.get("error") and not response["canReuseKey"]
        assert response["active"]["provider"] == "deepseek"
