"""Exercise Markdown, retry and historical chart editing through the workbench widget."""
import json
from unittest.mock import Mock
from uuid import uuid4

import ai_insights
from test_app import market, open_app
from workbench_widget import chat, chat_view


def test_workbench_preserves_markdown_and_turns_across_failures_and_model_changes(market, monkeypatch, chat):
    service = Mock(side_effect=["**Range:** from $100 to $200.", ai_insights.InsightError("Provider unavailable"), "Market answer"])
    monkeypatch.setattr(ai_insights, "ask_insight", service)
    app = open_app()
    chat(app, "init")
    service.assert_not_called()
    first = chat(app, preset="overview")["history"][0]
    assert first["answer"] == "**Range:** from $100 to $200." and first["suggestions"]
    app.run()
    assert service.call_count == 1
    rid = str(uuid4())
    failed = chat(app, preset="market", requestId=rid)
    assert failed["error"] == "Provider unavailable" and failed["history"] == [first]
    recovered = chat(app, preset="market", requestId=rid)
    assert not recovered["error"] and [turn["answer"] for turn in recovered["history"]] == [first["answer"], "Market answer"]
    app.session_state["ai_provider"] = ai_insights.provider_config("openai", model="another-model")
    app.run()
    assert chat_view(app)["history"] == recovered["history"] and service.call_count == 3


def test_edit_request_passes_the_explicit_older_chart_instead_of_the_latest_chart(market, monkeypatch, chat):
    first = {"title": {"text": "First allocation"}, "series": [{"type": "pie", "data": [{"name": "VTI", "value": 40}]}]}
    second = {"title": {"text": "Second allocation"}, "series": [{"type": "pie", "data": [{"name": "SHY", "value": 28}]}]}
    replies = ["A chart.\n```echarts\n" + json.dumps(chart) + "\n```" for chart in [first, second]]
    service = Mock(side_effect=[*replies, "The first chart is the selected one."])
    monkeypatch.setattr(ai_insights, "ask_insight", service)
    app = open_app()
    a = chat(app, question="Show allocation.")["history"][0]["chart"]
    b = chat(app, question="Show another allocation.")["history"][1]["chart"]
    assert a == first and b == second
    edited = chat(app, question="Explain the first chart.", chart=a)
    assert not edited["error"] and service.call_args.args[0]["workbench_chat"]["previous_chart"] == first
    assert [turn["chart"] for turn in edited["history"][:2]] == [a, b]
