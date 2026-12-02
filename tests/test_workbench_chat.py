"""Local persistence and request lifecycles, with all AI calls replaced by offline replies."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from ai_insights import InsightError, ask_insight, provider_config
import chat_memory
from test_ai_image_inputs import data_url, image_bytes, post
from workbench_chat import handle_chat_event, parse_reply, workbench_view


@pytest.fixture(autouse=True)
def local_db(monkeypatch, tmp_path):
    monkeypatch.setenv("COM3115_CHAT_DB", str(tmp_path / "workbench.sqlite3"))


def event(state, action, *, owner=None, rid=None, cid=None, ask=None, facts=None, **payload):
    request = {"action": action, "ownerId": owner or state.get("workbench_owner") or str(uuid4()),
               "requestId": rid or str(uuid4()), "conversationId": cid or state.get("workbench_conversation"), **payload}
    handle_chat_event(state, request, facts, ask)
    result = workbench_view(state)
    assert result["responseId"] == request["requestId"]
    return result


def stored_preferences(state):
    with chat_memory.database() as db:
        return chat_memory.memories(db, state["workbench_owner"])


def test_background_preferences_follow_the_browser_across_chats():
    state = {}
    event(state, "init")
    preference = "我更喜欢用表格比较收益。"
    ask = Mock(return_value="I prefer a line chart.")
    event(state, "send", question=preference + "比较两个 ETF。", ask=ask)
    event(state, "send", question=preference, ask=ask)
    new = event(state, "new")
    assert "summary" not in new and "memories" not in new
    assert [note["text"] for note in stored_preferences(state)] == [preference]
    event(state, "send", question="比较组合收益。", ask=ask)
    assert ask.call_args.args[0]["workbench_chat"]["saved_memories"] == [preference]
    other = {}
    event(other, "init")
    event(other, "send", question="Compare returns.", ask=ask)
    assert ask.call_args.args[0]["workbench_chat"]["saved_memories"] == []


def test_init_recovers_from_stale_or_foreign_saved_id_and_a_storage_outage(monkeypatch):
    a, b = {}, {}
    av = event(a, "init")
    newer = event(a, "new")
    foreign = event(b, "init")["conversationId"]
    recovered = event({}, "init", owner=av["ownerId"], cid=foreign)
    assert recovered["conversationId"] == newer["conversationId"] and not recovered["error"]
    assert foreign not in [item["id"] for item in recovered["conversations"]]
    assert event(a, "open", cid=foreign)["error"]
    remembered_id = newer["conversationId"]
    Path(os.environ["COM3115_CHAT_DB"]).unlink()
    restored = {}
    rid = str(uuid4())
    with monkeypatch.context() as blocked:
        blocked.setattr(chat_memory, "database", Mock(side_effect=OSError("private filesystem path")))
        failed = event(restored, "init", owner=av["ownerId"], rid=rid, cid=remembered_id)
        assert failed["ownerId"] == av["ownerId"] and failed["error"]
        assert "private filesystem path" not in failed["error"] and not failed["conversationId"] and not failed["history"]
    retry = event(restored, "init", owner=av["ownerId"], rid=rid, cid=remembered_id)
    assert retry["conversationId"] and retry["conversationId"] != remembered_id and not retry["error"]
    assert retry["history"] == [] and retry["conversations"] == []


def test_restart_restores_owner_conversations_images_verified_modules_and_explicit_memories():
    s = {}
    first = event(s, "init")
    owner, cid = first["ownerId"], first["conversationId"]
    image = data_url(image_bytes())
    selected = {"index": 0, "observed_date": "2025-12-31"}
    module = {"tab": "Overview", "region": "metrics", "label": "Historical metrics"}
    facts = {"attached_modules": [{**module, "facts": {"return_pct": 23.44}}], "image_selections": [selected]}
    ask = Mock(return_value="It returned **23.44%**.")
    sent = event(s, "send", question="Explain this result.", images=[image], modules=[{**module, "facts": {"fake": 99}}],
                 facts=facts, ask=ask)
    turn = sent["history"][0]
    assert turn["modules"] == facts["attached_modules"] and turn["images"] == [image] and turn["imageSelections"] == [selected]
    assert turn["suggestions"] and not stored_preferences(s)
    event(s, "remember", text="Always show the benchmark in return comparisons.")
    memory = stored_preferences(s)[0]
    assert event(s, "new")["history"] == []
    restored = json.loads(subprocess.check_output([
        sys.executable, "-c",
        "from workbench_chat import handle_chat_event,workbench_view;import json,sys;"
        "s={};handle_chat_event(s,{'action':'init','ownerId':sys.argv[1],'requestId':'boot','conversationId':sys.argv[2]});"
        "print(json.dumps(workbench_view(s)))", owner, cid], text=True, env=os.environ.copy()))
    assert restored["history"] == sent["history"] and restored["conversations"] == [{"id": cid, "title": "Explain this result."}]
    assert "memories" not in restored and "summary" not in restored
    event(s, "open", cid=cid)
    event(s, "send", question="What did the attached chart show?", ask=ask)
    context, _, recent = ask.call_args.args
    assert recent[0] == ("Explain this result.", turn["answer"], [image])
    assert context["workbench_chat"]["recent_module_attachments"] == [turn["modules"]]
    assert context["workbench_chat"]["recent_image_selections"] == [[selected]]
    assert memory["text"] in context["workbench_chat"]["saved_memories"]
    event(s, "forget", memoryId=memory["id"])
    assert stored_preferences(s) == []


def test_owner_isolation_and_credentials_do_not_reach_disk():
    a, b = {}, {}
    av, bv = event(a, "init"), event(b, "init")
    secret = "local-workbench-provider-test-credential"
    a["ai_provider"] = SimpleNamespace(api_key=secret)
    ask = Mock(return_value="Result " + secret)
    module = {"tab": "Overview", "region": "metrics", "label": "Metrics"}
    event(a, "send", question="Check " + secret, ask=ask, modules=[module],
          facts={"attached_modules": [{**module, "facts": {"apiKey": secret, "return_pct": 12}}]})
    event(a, "remember", text="My private preference " + secret)
    mem = stored_preferences(a)[0]
    assert event(b, "open", cid=av["conversationId"])["error"]
    assert event(b, "send", cid=av["conversationId"], question="Read it", ask=ask)["error"]
    assert event(b, "init", owner=av["ownerId"])["error"]
    event(b, "forget", memoryId=mem["id"])
    assert stored_preferences(b) == [] and stored_preferences(a) == [mem]
    assert workbench_view(b)["conversations"] == bv["conversations"]
    assert ask.call_count == 1
    assert secret not in json.dumps(workbench_view(a))
    with open(os.environ["COM3115_CHAT_DB"], "rb") as db_file:
        assert secret.encode() not in db_file.read()


def test_duplicate_request_failure_retry_and_concurrent_sends():
    a, other = {}, {}
    start = event(a, "init")
    event(other, "init", owner=start["ownerId"], cid=start["conversationId"])
    rid = str(uuid4())
    fail = Mock(side_effect=InsightError("The model timed out."))
    failed = event(a, "send", question="One question", rid=rid, ask=fail)
    assert "timed out" in failed["error"] and not failed["history"]
    entered, release = Event(), Event()

    def slow(*args):
        entered.set()
        assert release.wait(6)
        return "The completed reply."

    with ThreadPoolExecutor() as pool:
        pending = pool.submit(event, a, "send", question="One question", rid=rid, ask=slow)
        assert entered.wait(4)
        unused = Mock()
        duplicate = event(other, "send", question="One question", rid=rid, ask=unused)
        another = event(other, "send", question="Different request", ask=unused)
        assert duplicate["error"] and another["error"] and not unused.called
        release.set()
        assert len(pending.result()["history"]) == 1
    replay = event(other, "send", question="One question", rid=rid, ask=unused)
    assert not replay["error"] and len(replay["history"]) == 1 and not unused.called
    assert event(other, "send", question="Changed question", rid=rid, ask=unused)["error"]
    new_id = str(uuid4())
    first_new = event(other, "new", rid=new_id)
    assert event(other, "new", rid=new_id)["conversationId"] == first_new["conversationId"]
    assert workbench_view(other)["conversations"] == [{"id": start["conversationId"], "title": "One question"}]


def test_fts_retrieves_an_older_explicit_memory_in_a_new_chat_and_presets_keep_their_evidence():
    s = {}
    event(s, "init")
    preference = "Highlight duration risk whenever discussing Treasury funds."
    event(s, "remember", text=preference)
    chinese = "风险比较请先说明历史回撤。"
    event(s, "remember", text=chinese)
    for i in range(6):
        event(s, "remember", text=f"Format observation {i} as a table.")
    event(s, "new")
    ask = Mock(return_value="The duration figure is available in this module.")
    module = {"tab": "Market data", "region": "market_stats", "label": "Market estimates", "facts": {"duration": 6.4}}
    saved = event(s, "send", question="Explain Treasury duration.", facts={"attached_modules": [module]}, ask=ask)
    assert saved["history"][0]["modules"] == [module]
    assert preference in ask.call_args.args[0]["workbench_chat"]["saved_memories"]
    for i in range(4):
        event(s, "send", question=f"Another question {i}", ask=ask)
    event(s, "send", question="Return to the market estimates.", ask=ask)
    assert ask.call_args.args[0]["workbench_chat"]["recent_module_attachments"] == [[module]]
    event(s, "send", question="历史回撤如何理解？", ask=ask)
    assert chinese in ask.call_args.args[0]["workbench_chat"]["saved_memories"]


CHART = {"title": {"text": "Fund change"}, "xAxis": {"type": "category", "data": ["VTI", "IEF"]},
         "yAxis": {"type": "value", "name": "%"}, "series": [{"type": "bar", "name": "Change", "data": [14, 3]}]}


def test_suggestion_from_an_older_page_uses_that_turn_and_its_original_image_only_in_its_conversation():
    s = {}
    event(s, "init")
    image = data_url(image_bytes())
    module = {"tab": "Overview", "region": "metrics", "label": "Metrics", "facts": {"return_pct": 14}}
    anchor = "The initial chart shows a 14% change."
    ask = Mock(return_value=anchor + "\n```echarts\n" + json.dumps(CHART) +
               "\n```\n```suggestions\n[\"Explain this difference.\"]\n```")
    first = event(s, "send", question="Explain my first chart.", images=[image], ask=ask,
                  facts={"attached_modules": [module]})["history"][0]
    newer = {**CHART, "title": {"text": "New results"}}
    ask.return_value = "A different result.\n```echarts\n" + json.dumps(newer) + "\n```"
    for i in range(chat_memory.DISPLAY_TURNS):
        view = event(s, "send", question=f"Show newer result {i}.", ask=ask)
    assert first["id"] not in [turn["id"] for turn in view["history"]]
    older_page = event(s, "history_page", cursor=view["historyPage"]["earlier"])
    source = older_page["history"][0]
    ask.return_value = "The difference refers to the initial chart."
    result = event(s, "send", question=source["suggestions"][0], followupTurnId=source["id"], ask=ask)
    assert not result["error"] and result["history"][-1]["answer"] == ask.return_value
    facts, _, recent = ask.call_args.args
    context = facts["workbench_chat"]
    assert context["previous_chart"] == CHART and context["recent_module_attachments"] == [[module]]
    assert context["followup_source"]["id"] == first["id"] and context["followup_source"]["answer"] == first["answer"]
    assert context["followup_source"]["image_count"] == 1 and recent == [(first["question"], first["answer"], [image])]
    count = ask.call_count
    event(s, "new")
    rejected = event(s, "send", question=source["suggestions"][0], followupTurnId=source["id"], ask=ask)
    assert rejected["error"] and not rejected["history"] and ask.call_count == count


def test_rolling_summary_and_previous_chart_survive_beyond_the_recent_window():
    s = {}
    event(s, "init")
    ask = Mock(return_value="Returns by fund.\n```echarts\n" + json.dumps(CHART) +
               "\n```\nThe Treasury return was 3%.\n```suggestions\n[\"Compare with equities?\",\"Show a line chart?\"]\n```")
    first = event(s, "send", question="Summarize Treasury returns.", ask=ask)["history"][0]
    assert first["chart"] == CHART and first["suggestions"] == ["Compare with equities?", "Show a line chart?"]
    assert first["answer"].index("```echarts") < first["answer"].index("Treasury") and "```suggestions" not in first["answer"]
    for i in range(5):
        ask.return_value = f"Volatility observation {i}: the daily figures use the supplied price series."
        event(s, "send", question=f"Review observation {i}.", ask=ask)
    assert "summary" not in workbench_view(s)
    event(s, "send", question="Change the previous bar chart into a line graph.", ask=ask)
    facts, _, history = ask.call_args.args
    assert len(history) == 3 and history[0][0] == "Review observation 2."
    assert facts["workbench_chat"]["previous_chart"] == CHART and "3%" in facts["workbench_chat"]["rolling_summary"]
    assert len(workbench_view(s)["history"]) == 7


@pytest.mark.parametrize("change", [
    {"tooltip": {"formatter": "function() { return 'external'; }"}},
    {"title": {"text": "<script>"}},
    {"series": [{"type": "custom", "data": [1, 2]}]},
    {"series": [{"type": "line", "data": [56]}]},
    {"series": [{"type": "line", "data": [None, float("nan")]}]},
])
def test_unsafe_and_malformed_chart_options_are_removed_from_markdown(change):
    answer, chart, suggestions = parse_reply("Text.\n```echarts\n" + json.dumps({**CHART, **change}) + "\n```")
    assert chart is None and "```echarts" not in answer and suggestions


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
def test_provider_receives_historical_image_in_its_original_turn_and_chart_instructions(post, provider):
    image = data_url(image_bytes())
    config = provider_config(provider, model="demo", api_key="fake-test-key")
    answer = ask_insight({"workbench_chat": {"previous_chart": CHART}}, "Revise it.", [("Chart please", "A reply", [image])], config)
    assert answer == "Visual answer"
    payload = post.call_args.kwargs["json"]
    messages = payload["messages"]
    user_messages = [m for m in messages if m["role"] == "user"]
    assert user_messages[0]["content"][0]["type"] in ("image", "image_url")
    assert user_messages[0]["content"][-1]["text"] == "Chart please"
    assert isinstance(user_messages[-1]["content"], str)
    instructions = payload.get("system") or messages[0]["content"]
    assert "suggestions" in instructions and "![label](attachment:1)" in instructions
