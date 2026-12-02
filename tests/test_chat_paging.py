"""Display-page navigation, byte limits and model history are independent."""
import json
from unittest.mock import Mock
from uuid import uuid4

import pytest

import chat_memory as store
from test_ai_image_inputs import sized_png
from workbench_chat import handle_chat_event, workbench_view


@pytest.fixture
def state(monkeypatch, tmp_path):
    monkeypatch.setenv("COM3115_CHAT_DB", str(tmp_path / "pages.sqlite3"))
    state = {}
    handle_chat_event(state, {"action": "init", "ownerId": str(uuid4()), "requestId": "init"})
    return state


def request(state, action, *, ask=None, **fields):
    handle_chat_event(state, {"action": action, "ownerId": state["workbench_owner"],
                              "conversationId": state["workbench_conversation"], "requestId": str(uuid4()),
                              **fields}, ask=ask)
    return workbench_view(state)


def seed(state, count, images=()):
    with store.database() as db, store.write(db):
        for i in range(count):
            store.store_turn(db, state["workbench_conversation"], f"Question {i}", f"Answer {i}", list(images),
                             [{"index": 0}] if images else [], [], None, [])


def questions(view):
    assert not view["error"]
    return [turn["question"] for turn in view["history"]]


def test_page_back_and_forward_without_gaps_and_reset_on_new_question(state):
    seed(state, 27)
    latest = workbench_view(state)
    assert questions(latest) == [f"Question {i}" for i in range(15, 27)]
    assert latest["historyPage"]["newer"] is None
    middle = request(state, "history_page", cursor=latest["historyPage"]["earlier"])
    assert questions(middle) == [f"Question {i}" for i in range(3, 15)]
    oldest = request(state, "history_page", cursor=middle["historyPage"]["earlier"])
    assert questions(oldest) == ["Question 0", "Question 1", "Question 2"]
    assert oldest["historyPage"]["earlier"] is None
    same = request(state, "history_page", cursor=middle["historyPage"]["earlier"])
    assert same["history"] == oldest["history"]
    back = request(state, "history_page", cursor=oldest["historyPage"]["newer"])
    assert back["history"] == middle["history"]
    ask = Mock(return_value="Newest response")
    sent = request(state, "send", question="Ask from middle page", ask=ask)
    assert sent["historyPage"]["newer"] is None and questions(sent)[-1] == "Ask from middle page"
    model_history = ask.call_args.args[2]
    assert model_history == [(f"Question {i}", f"Answer {i}") for i in range(24, 27)]


def test_valid_eight_mib_image_turns_fit_each_page_and_roundtrip_intact(state):
    image = sized_png(2 * 1024 * 1024)
    images = [image] * 4
    seed(state, 3, images)
    page = workbench_view(state)
    visited = []
    while True:
        assert len(json.dumps(page)) < store.DISPLAY_BYTES
        assert len(page["history"]) == 1
        turn = page["history"][0]
        assert turn["images"] == images and turn["imageSelections"] == [{"index": 0}]
        visited.append(turn["id"])
        if page["historyPage"]["earlier"] is None:
            break
        page = request(state, "history_page", cursor=page["historyPage"]["earlier"])
    assert len(set(visited)) == 3
    for expected in reversed(visited[:-1]):
        page = request(state, "history_page", cursor=page["historyPage"]["newer"])
        assert page["history"][0]["id"] == expected and page["history"][0]["images"] == images
    assert page["historyPage"]["newer"] is None


def test_no_cursor_leaks_between_conversations_or_survives_switch(state):
    seed(state, 15)
    first = workbench_view(state)
    cursor = first["historyPage"]["earlier"]
    request(state, "history_page", cursor=cursor)
    assert request(state, "new")["historyPage"] == {"newer": None, "earlier": None}
    assert request(state, "history_page", cursor=cursor)["error"]
    reopened = request(state, "open", conversationId=first["conversationId"])
    assert reopened["history"] == first["history"]
