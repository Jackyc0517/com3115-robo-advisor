import json
import socket
from unittest.mock import Mock

import pytest
import requests

import ai_insights
from ai_insights import InsightError, ask_insight, discover_models, provider_config


def response(data, status=200):
    obj = Mock(status_code=status)
    obj.json.return_value = data
    return obj


def test_only_default_deepseek_can_use_server_credentials(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-server-token")
    monkeypatch.setenv("DEEPSEEK_MODEL", "server-model")
    dns = Mock(side_effect=AssertionError("configuration must not access DNS"))
    monkeypatch.setattr(socket, "getaddrinfo", dns)
    original = provider_config(base_url="https://API.DEEPSEEK.COM:443/v1/")
    assert original.base_url == "https://api.deepseek.com"
    assert original.api_key == "offline-server-token" and original.model == "server-model"
    assert "offline-server-token" not in repr(original)
    for target in [
        provider_config("openai"), provider_config("anthropic"),
        provider_config("custom", base_url="https://api.deepseek.com"),
        provider_config(base_url="https://gateway.example/v2"),
        provider_config(base_url="https://api.deepseek.com", protocol="anthropic"),
    ]:
        assert not target.api_key and not target.model
        with pytest.raises(InsightError, match="not been configured"):
            discover_models(target)
    assert provider_config("openai", base_url="https://api.openai.com").base_url.endswith("/v1")
    assert provider_config("custom", base_url="https://gateway.example/prefix/").base_url.endswith("/prefix")
    dns.assert_not_called()


def test_anthropic_discovery_follows_same_endpoint_and_hides_secret(monkeypatch):
    config = provider_config("anthropic", api_key="offline-claude-token")
    get = Mock(side_effect=[
        response({"data": [{"id": "claude-model-a"}, {"id": config.api_key}], "has_more": True, "last_id": "a"}),
        response({"data": [{"id": "claude-model-a"}, {"id": "claude-model-b"}], "has_more": False}),
    ])
    monkeypatch.setattr(requests, "get", get)
    assert discover_models(config) == ["claude-model-a", "claude-model-b"]
    for call in get.call_args_list:
        assert call.args == ("https://api.anthropic.com/v1/models",)
        assert call.kwargs["headers"] == {"x-api-key": config.api_key, "anthropic-version": "2023-06-01"}
        assert call.kwargs["allow_redirects"] is False
    assert get.call_args.kwargs["params"]["after_id"] == "a"


def test_anthropic_messages_separate_system_and_visible_answer(monkeypatch):
    config = provider_config("anthropic", api_key="offline-claude-token").with_model("claude-model-a")
    post = Mock(return_value=response({"content": [
        {"type": "thinking", "thinking": "internal trace"},
        {"type": "text", "text": "First paragraph."}, {"type": "text", "text": "Second paragraph."},
    ]}))
    monkeypatch.setattr(requests, "post", post)
    assert ask_insight({"profile": "Growth"}, "Explain this.", [("Earlier", "Reply")], config) == "First paragraph.\nSecond paragraph."
    assert post.call_args.args == ("https://api.anthropic.com/v1/messages",)
    body = post.call_args.kwargs["json"]
    assert isinstance(body["system"], str) and body["model"] == "claude-model-a" and body["max_tokens"] > 0
    assert [message["role"] for message in body["messages"]] == ["user", "assistant", "user"]
    assert json.loads(body["messages"][-1]["content"])["dashboard_facts"] == {"profile": "Growth"}
    assert config.api_key not in json.dumps(body)


def test_openai_discovery_and_selected_model(monkeypatch):
    config = provider_config("openai", api_key="offline-openai-token")
    get = Mock(return_value=response({"data": [{"id": "gpt-model-a"}, {"id": "gpt-model-b"}]}))
    post = Mock(return_value=response({"choices": [{"message": {"content": "Answer."}}]}))
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(requests, "post", post)
    assert discover_models(config) == ["gpt-model-a", "gpt-model-b"]
    assert get.call_args.args == ("https://api.openai.com/v1/models",)
    assert get.call_args.kwargs["headers"] == {"Authorization": "Bearer offline-openai-token"}
    assert ask_insight({}, "Help", [], config.with_model("gpt-model-b")) == "Answer."
    assert post.call_args.args == ("https://api.openai.com/v1/chat/completions",)
    body = post.call_args.kwargs["json"]
    assert body["model"] == "gpt-model-b" and "max_completion_tokens" in body
    assert "thinking" not in body


@pytest.mark.parametrize("base", [
    "http://gateway.example/v1", "https://127.0.0.1:8501", "https://[::1]",
    "https://router.local", "https://key@gateway.example/v1", "https://gateway.example/v1?key=secret",
    "https://gateway.example:bad/v1", "https://[::ffff:127.0.0.1]",
])
def test_rejects_unusable_or_internal_urls_without_network(base):
    with pytest.raises(InsightError, match="public HTTPS"):
        provider_config("custom", base_url=base)


def test_rejects_mixed_public_private_dns_before_sending(monkeypatch):
    config = provider_config("custom", base_url="https://gateway.example/api/v1", api_key="offline-gateway-token")
    addresses = [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (ip, 443)) for ip in ["8.8.8.8", "192.168.1.9"]]
    monkeypatch.setattr(socket, "getaddrinfo", Mock(return_value=addresses))
    send = Mock(side_effect=AssertionError("unexpected HTTP request"))
    monkeypatch.setattr(requests.Session, "request", send)
    with pytest.raises(InsightError, match="public Internet"):
        discover_models(config)
    send.assert_not_called()


def test_custom_gateway_pins_dns_and_refuses_redirect(monkeypatch):
    config = provider_config("custom", base_url="https://gateway.example:8443/tenant/v1", api_key="offline-gateway-token")
    monkeypatch.setattr(socket, "getaddrinfo", Mock(return_value=[(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("8.8.8.8", 8443))]))
    def send(session, method, url, **options):
        assert session.trust_env is False
        assert method == "GET" and url == "https://8.8.8.8:8443/tenant/v1/models"
        assert options["headers"]["Host"] == "gateway.example:8443"
        assert options["headers"]["Authorization"] == f"Bearer {config.api_key}"
        assert options["allow_redirects"] is False
        pool = session.get_adapter(url).poolmanager.connection_pool_kw
        assert pool["server_hostname"] == pool["assert_hostname"] == "gateway.example"
        return response({}, 307)
    monkeypatch.setattr(requests.Session, "request", send)
    with pytest.raises(InsightError, match="redirected") as error:
        discover_models(config)
    assert config.api_key not in str(error.value)


def test_custom_anthropic_transport_uses_its_prefix_and_protocol(monkeypatch):
    config = provider_config("custom", base_url="https://gateway.example/provider/v1/", api_key="offline-gateway-token",
                             protocol="anthropic", model="my-claude")
    send = Mock(return_value=response({"content": [{"type": "text", "text": "Reply."}]}))
    monkeypatch.setattr(ai_insights, "custom_request", send)
    assert ask_insight({}, "Explain", [], config) == "Reply."
    assert send.call_args.args == ("POST", "https://gateway.example/provider/v1/messages")
    assert send.call_args.kwargs["headers"]["x-api-key"] == config.api_key


@pytest.mark.parametrize(("base", "target", "protocol"), [
    ("http://localhost:11434", "http://127.0.0.1:11434/v1", "openai"),
    ("http://127.0.0.1:1234/v1", "http://127.0.0.1:1234/v1", "openai"),
    ("https://[::1]:8443/v1", "https://[::1]:8443/v1", "anthropic"),
])
def test_keyless_loopback_discovery_and_chat_need_no_dns(monkeypatch, base, target, protocol):
    with pytest.raises(InsightError):
        provider_config("custom", base_url=base, protocol=protocol)
    config = provider_config("custom", base_url=base, protocol=protocol, allow_loopback=True)
    assert config.supports_keyless
    assert not provider_config("openai", allow_loopback=True).supports_keyless
    monkeypatch.setattr(socket, "getaddrinfo", Mock(side_effect=AssertionError("unexpected DNS lookup")))
    def send(session, method, url, **options):
        assert session.trust_env is False
        assert options["allow_redirects"] is False
        assert "Authorization" not in options["headers"] and "x-api-key" not in options["headers"]
        if method == "GET":
            assert url == target + "/models"
            return response({"data": [{"id": "local-model"}]})
        assert options["json"]["model"] == "local-model"
        if protocol == "anthropic":
            assert url == target + "/messages"
            return response({"content": [{"type": "text", "text": "Local reply."}]})
        assert url == target + "/chat/completions"
        return response({"choices": [{"message": {"content": "Local reply."}}]})
    monkeypatch.setattr(requests.Session, "request", send)
    assert discover_models(config) == ["local-model"]
    assert ask_insight({}, "Explain", [], config.with_model("local-model")) == "Local reply."


@pytest.mark.parametrize("base", [
    "http://10.1.2.3:1234", "https://192.168.1.1/v1", "http://gateway.example/v1",
    "http://localhost.example/v1", "http://[::ffff:127.0.0.1]:8080", "http://0.0.0.0:8000",
])
def test_loopback_opt_in_never_enables_other_hosts(base):
    with pytest.raises(InsightError):
        provider_config("custom", base_url=base, allow_loopback=True)


def test_loopback_opt_in_does_not_let_dns_alias_reach_loopback(monkeypatch):
    config = provider_config("custom", base_url="https://gateway.example/", api_key="offline-token", allow_loopback=True)
    assert not config.supports_keyless
    monkeypatch.setattr(socket, "getaddrinfo", Mock(return_value=[(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 443))]))
    with pytest.raises(InsightError, match="public Internet"):
        discover_models(config)


def test_loopback_does_not_follow_redirect_or_leak_supplied_key(monkeypatch):
    config = provider_config("custom", base_url="http://localhost:1234/v1",
                             api_key="offline-local-token", allow_loopback=True)
    redirected = response({}, 302)
    redirected.headers = {"Location": "http://10.1.2.3/another"}
    send = Mock(return_value=redirected)
    monkeypatch.setattr(requests.Session, "request", send)
    with pytest.raises(InsightError, match="redirected"):
        discover_models(config)
    send.assert_called_once()
    assert send.call_args.args[1] == "http://127.0.0.1:1234/v1/models"
    assert send.call_args.kwargs["allow_redirects"] is False
