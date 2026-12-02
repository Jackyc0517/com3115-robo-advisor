"""Exercise ordered visual inputs through both provider protocols without network access."""
import base64
from io import BytesIO
import json
from unittest.mock import Mock

import pytest
from PIL import Image, PngImagePlugin

import assistant_settings
from ai_insights import InsightError, ask_insight, provider_config


def image_bytes(fmt="PNG", *, size=(3, 2), **options):
    stream = BytesIO()
    with Image.new("RGB", size, "navy") as image:
        image.save(stream, fmt, **options)
    return stream.getvalue()


def data_url(raw, mime="image/png"):
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


@pytest.fixture
def post(monkeypatch):
    send = Mock()
    monkeypatch.setattr("ai_insights.requests.post", send)
    send.return_value.status_code = 200
    send.return_value.json.return_value = {
        "choices": [{"message": {"content": "Visual answer"}}],
        "content": [{"type": "text", "text": "Visual answer"}],
    }
    return send


@pytest.mark.parametrize("provider", ["openai", "anthropic", "deepseek"])
def test_protocol_preserves_image_bytes_order_and_current_question(post, provider):
    config = provider_config(provider, api_key="offline-key", model="vision-fixture")
    formats = [("image/webp", "WEBP"), ("image/png", "PNG"), ("image/jpeg", "JPEG")]
    images = [data_url(image_bytes(fmt), mime) for mime, fmt in formats]
    facts = {"profile": "Growth"}
    assert ask_insight(facts, " Compare them. ", [("Earlier?", "Earlier.")], config, images=images) == "Visual answer"
    post.assert_called_once()
    payload = post.call_args.kwargs["json"]
    messages = payload["messages"]
    assert [turn["content"] for turn in messages[-3:-1]] == ["Earlier?", "Earlier."]
    parts = messages[-1]["content"]
    assert parts[-1]["type"] == "text"
    assert json.loads(parts[-1]["text"]) == {"dashboard_facts": facts, "question": "Compare them."}
    if provider == "anthropic":
        assert parts[:-1] == [
            {"type": "image", "source": {"type": "base64", "media_type": mime, "data": url.split(",", 1)[1]}}
            for (mime, _), url in zip(formats, images)
        ]
    else:
        assert parts[:-1] == [{"type": "image_url", "image_url": {"url": url}} for url in images]


@pytest.mark.parametrize(("inputs", "error"), [
    (lambda: "https://example.com/image.png", "list"),
    (lambda: ["https://example.com/image.png"], "data URL"),
    (lambda: [None], "data URL"),
    (lambda: [data_url(b"<svg/>", "image/svg+xml")], "PNG, JPEG or WebP"),
    (lambda: ["data:image/png;base64,###"], "base64"),
    (lambda: [data_url(image_bytes("PNG"), "image/jpeg")], "format"),
    (lambda: [data_url(image_bytes()[:-15])], "damaged"),
    (lambda: [data_url(image_bytes("JPEG")[:-10], "image/jpeg")], "damaged"),
    (lambda: [data_url(image_bytes(size=(8001, 1)))], "Resize"),
    (lambda: [data_url(image_bytes())] * 7, "six"),
])
def test_rejects_invalid_attachments_before_contacting_provider(post, inputs, error):
    config = provider_config("openai", api_key="offline-key", model="fixture")
    with pytest.raises(InsightError, match=error):
        ask_insight({}, "Read these", [], config, images=inputs())
    post.assert_not_called()


def sized_png(byte_count):
    # A private ancillary chunk pads a real PNG to the exact byte limit.
    metadata = PngImagePlugin.PngInfo()
    metadata.add(b"paDd", bytes(byte_count - len(image_bytes()) - 12))
    raw = image_bytes(pnginfo=metadata)
    assert len(raw) == byte_count
    return data_url(raw)


def test_exact_attachment_byte_limits_and_count(post):
    config = provider_config("openai", api_key="offline-key", model="fixture")
    size = 2 * 1024 * 1024
    maximum = sized_png(size)
    tiny = data_url(image_bytes())
    ask_insight({}, "Compare", [], config, images=[maximum] * 4)
    ask_insight({}, "Compare", [], config, images=[tiny] * 6)
    with pytest.raises(InsightError, match="2 MiB"):
        ask_insight({}, "Read", [], config, images=[sized_png(size + 1)])
    with pytest.raises(InsightError, match="8 MiB"):
        ask_insight({}, "Read", [], config, images=[maximum] * 4 + [tiny])
    assert post.call_count == 2


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
def test_image_rejection_is_explicit_and_does_not_retry_without_images(post, provider):
    config = provider_config(provider, api_key="offline-key", model="text-only")
    post.return_value.status_code = 400
    post.return_value.json.return_value = {"error": {"message": "Sensitive rejected payload: offline-key"}}
    with pytest.raises(InsightError, match="vision-capable") as error:
        ask_insight({}, "Read this", [], config, images=[data_url(image_bytes())])
    assert "offline-key" not in str(error.value)
    post.assert_called_once()


@pytest.mark.parametrize("custom", [False, True])
def test_session_forwards_images_only_when_present(monkeypatch, custom):
    config = provider_config("anthropic", api_key="offline-key", model="fixture")
    monkeypatch.setattr(assistant_settings.st, "session_state", {"ai_provider": config} if custom else {})
    send = Mock()
    monkeypatch.setattr(assistant_settings.ai_insights, "ask_insight", send)
    options = {"config": config} if custom else {}
    images = [data_url(image_bytes())]
    assistant_settings.ask_in_session({}, "Read", [], images=images)
    send.assert_called_with({}, "Read", [], **options, images=images)
    assistant_settings.ask_in_session({}, "Read", [], images=[])
    send.assert_called_with({}, "Read", [], **options)
