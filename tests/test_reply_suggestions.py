"""Provider suggestion envelopes become buttons in both new replies and saved conversations."""
import json
from unittest.mock import Mock
from uuid import uuid4

import pytest

import chat_memory
from workbench_chat import handle_chat_event, parse_reply, workbench_view


QUESTIONS = ["How does fees < 1% affect the plan?", "债券占比能降低多少波动？"]
ENVELOPE = json.dumps({"suggestions": QUESTIONS}, ensure_ascii=False)


@pytest.mark.parametrize("body", [
    "```suggestions\n" + ENVELOPE + "\n```",
    "```suggestions\n" + json.dumps(QUESTIONS) + "\n```",
    "```json\r\n" + ENVELOPE + "\r\n```   \r\n",
    "```plain " + ENVELOPE + " ```",
    "```text\n" + ENVELOPE + "\n```",
    "```\n" + ENVELOPE + "\n```",
    ENVELOPE, json.dumps({"suggestions": QUESTIONS}, indent=2, ensure_ascii=False),
])
def test_common_suggestion_envelopes_yield_only_the_authored_buttons(body):
    answer, chart, choices = parse_reply("Portfolio **review**.\n\n" + body)
    assert answer == "Portfolio **review**." and chart is None and choices == QUESTIONS


def test_oneline_trailer_and_multiple_controls_preserve_the_answer_and_deduplicate():
    reply = "风险下降。 " + ENVELOPE + "\n```suggestions\n" + json.dumps([QUESTIONS[0], "Show a breakdown?"]) + "\n```"
    assert parse_reply(reply) == ("风险下降。", None, [*QUESTIONS, "Show a breakdown?"])


def test_only_four_distinct_readable_suggestions_become_buttons():
    choices = ["X" * 181, "  ONE?", "one?", "Two?", "Three?", "Four?", "Five?"]
    assert parse_reply("Return.\n" + json.dumps({"suggestions": choices}))[2] == ["ONE?", "Two?", "Three?", "Four?"]
    long_only = "收益上升。\n" + json.dumps({"suggestions": ["A" * 2000]})
    assert parse_reply(long_only) == ("收益上升。", None, ["哪些数字支持这个结论？", "接下来可以对比什么？"])


@pytest.mark.parametrize("example", [
    '```json\n{"suggestions":["X?"],"kind":"schema"}\n```',
    '```json\n["values","not controls"]\n```',
    '```python\nsettings = {"suggestions":["Example?"]}\n```',
    '````markdown\n```suggestions\n["Quoted example"]\n```\n````',
    'The object `{"suggestions":["Example?"]}` is part of this sentence.',
    'An example:\n```json\n{"suggestions":["Sample?"]}\n```',
    'An example:\n```suggestions\n{"suggestions":["Sample?"]}\n```',
    'Here is an example of a response:\n```json\n{"suggestions":["Sample?"]}\n```',
    '一个数据记录示例，供你参考：\n{"suggestions":["下一步？"]}',
    '    {"suggestions":["Indented code?"]}',
    '```json\n{"suggestions":["Sample?"]}\n```\nExplain this code in the next section.',
    '```suggestions\n{"unrelated": ["value"]}\n```',
])
def test_code_examples_and_unrelated_json_stay_in_the_markdown(example):
    initial = "Here is the result.\n\n" + example
    assert parse_reply(initial)[0] == initial


def test_scoped_repair_retains_authored_choices_and_cleans_display_recent_turns_and_older_summary(monkeypatch, tmp_path):
    monkeypatch.setenv("COM3115_CHAT_DB", str(tmp_path / "legacy.sqlite3"))
    owner, outsider = str(uuid4()), str(uuid4())
    fallback = ["哪些数字支持这个结论？", "接下来可以对比什么？"]
    old_answer = "**Growth** gained 12%.\n\n" + ENVELOPE
    with chat_memory.database() as db, chat_memory.write(db):
        cid, foreign = chat_memory.new_conversation(db, owner), chat_memory.new_conversation(db, outsider)
        for target in (cid, foreign):
            chat_memory.store_turn(db, target, "How did Growth do?", old_answer, [], [], [], None, fallback)
        for i in range(3):
            chat_memory.store_turn(db, cid, f"Question {i}", f"Observation {i}.", [], [], [], None, fallback)
        chartless = "Answer two.\n```json\n" + ENVELOPE + "\n```"
        chat_memory.store_turn(db, cid, "Second question", chartless, [], [], [], None, [QUESTIONS[1], "My other question?"])
    state = {}
    init = {"action": "init", "ownerId": owner, "conversationId": cid, "requestId": "init"}
    handle_chat_event(state, init)
    view = workbench_view(state)
    first, last = view["history"][0], view["history"][-1]
    assert first["answer"] == "**Growth** gained 12%." and first["suggestions"] == QUESTIONS
    assert last["answer"] == "Answer two." and last["suggestions"] == [*QUESTIONS, "My other question?"]
    assert workbench_view(state)["history"] == view["history"]
    ask = Mock(return_value="A follow-up answer.")
    handle_chat_event(state, {**init, "action":"send", "question":QUESTIONS[0], "requestId":"follow",
                             "followupTurnId":first["id"]}, {}, ask)
    contextual, _, history = ask.call_args.args
    assert history == [(first["question"], first["answer"])]
    ctx = contextual["workbench_chat"]
    assert ctx["followup_source"]["answer"] == first["answer"]
    assert "suggestions" not in ctx["rolling_summary"] and "12%" in ctx["rolling_summary"]
    with chat_memory.database() as db:
        untouched = db.execute("SELECT answer FROM turns WHERE conversation=?", (foreign,)).fetchone()
        assert untouched["answer"] == old_answer
        assert db.execute("SELECT COUNT(*) FROM reply_suggestions_v1 WHERE conversation=?", (cid,)).fetchone()[0] == 1
