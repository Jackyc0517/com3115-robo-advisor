"""Drive the real desk_assistant.workbench custom-component trigger from AppTest."""
import json
from uuid import uuid4

import pytest
from streamlit.components.v2.bidi_component.main import _make_trigger_id

from test_app import component


def chat_view(app):
    return json.loads(component(app, "desk_assistant").proto.json)["workbench"]


@pytest.fixture
def chat(monkeypatch, tmp_path):
    monkeypatch.setenv("COM3115_CHAT_DB", str(tmp_path / "app-chat.sqlite3"))
    owner = str(uuid4())

    def emit(app, action="send", **fields):
        view = chat_view(app)
        if not view["ownerId"] and action != "init":
            view = emit(app, "init")
        request = {"ownerId": owner, "conversationId": view["conversationId"], "action": action,
                   "requestId": str(uuid4()), **fields}
        if action == "send":
            request.setdefault("question", f"Explain the {fields.get('preset', 'selected')} analysis.")
        panel = component(app, "desk_assistant")
        widgets = app._tree.get_widget_states()
        widgets.widgets.add(id=panel.proto.id, json_value="{}")
        widgets.widgets.add(id=_make_trigger_id(panel.proto.id, "events"),
                            json_trigger_value=json.dumps([{"event": "workbench", "value": request}]))
        app._run(widget_state=widgets)
        assert not app.exception
        view = chat_view(app)
        assert view["responseId"] == request["requestId"]
        return view
    return emit
