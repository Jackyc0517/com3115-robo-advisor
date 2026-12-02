"""Session-only provider settings shared by the assistant and questionnaire."""
from dataclasses import replace

import streamlit as st

import ai_insights


def _local_dashboard():
    return st.get_option("server.address") in ("127.0.0.1", "::1", "localhost")


def _public(config):
    return {"provider": config.provider, "protocol": config.protocol, "baseUrl": config.base_url,
            "model": config.model, "configured": bool(config.api_key or config.supports_keyless),
            "allowLoopback": _local_dashboard()}


def provider_view(state):
    active = state.get("ai_provider") or ai_insights.provider_config()
    public = _public(active)
    return {**public, "models": [], **state.get("ai_settings_result", {}), "active": public}


def configure_provider():
    state = st.session_state
    event = state["desk_assistant"].configure
    if not event:
        return
    action = event.get("action")
    reply = {"requestId": event.get("requestId"), "action": action, "models": [], "canReuseKey": False}
    if action == "reset":
        state.pop("ai_provider", None)
        state.pop("ai_provider_draft", None)
        state.ai_settings_result = {**reply, "message": "Server default restored."}
        return
    try:
        if action not in ("discover", "save"):
            raise ai_insights.InsightError("Unknown provider settings action.")
        config = ai_insights.provider_config(event.get("provider", ""), base_url=event.get("baseUrl", ""),
                                            protocol=event.get("protocol", ""), api_key=event.get("apiKey", ""),
                                            model=event.get("model", ""), allow_loopback=_local_dashboard())
        previous = state.get("ai_provider")
        draft = state.get("ai_provider_draft")
        if draft and event.get("discoveryId") == draft[0]:
            previous = draft[1]
        if previous and not event.get("apiKey") and (
            config.provider, config.protocol, config.base_url
        ) == (previous.provider, previous.protocol, previous.base_url):
            config = replace(config, api_key=previous.api_key)
        reply.update(_public(config), canReuseKey=bool(config.api_key or config.supports_keyless))
        if not reply["canReuseKey"]:
            raise ai_insights.InsightError("Enter an API key for this provider.")
        if action == "discover":
            state.ai_provider_draft = (reply["requestId"], config)
            reply["models"] = ai_insights.discover_models(config)
            reply["message"] = "Available models loaded." if reply["models"] else "Enter a model ID."
        else:
            if not event.get("model", "").strip():
                raise ai_insights.InsightError("Choose a model or enter its ID.")
            state.ai_provider = config
            state.pop("ai_provider_draft", None)
            reply["message"] = "Model saved for this session."
    except ai_insights.InsightError as error:
        reply["error"] = str(error)
    state.ai_settings_result = reply


def ask_in_session(facts, question, history, *, images=None):
    config = st.session_state.get("ai_provider")
    options = {} if config is None else {"config": config}
    if images is not None and images != []:
        options["images"] = images
    return ai_insights.ask_insight(facts, question, history, **options)
