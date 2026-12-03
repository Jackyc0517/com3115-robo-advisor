import copy
import json
from unittest.mock import Mock
from uuid import uuid4

import pytest

import chat_memory
from ai_providers import InsightError
from asset_experiment import CANDIDATES
from asset_experiment_ai import suggest_asset_candidate
from page_analysis import workbench_facts
from selection_context import image_selection_facts
from workbench_chat import handle_chat_event, workbench_view


@pytest.mark.parametrize("ticker,purpose", [("GLD", "exposure"), ("TIP", "risk"), ("VNQ", "weights"),
                                            (None, "no_match"), (None, "requires_results")])
def test_proposal_is_a_validated_catalogue_choice_with_no_performance_data(ticker, purpose):
    raw = json.dumps({"ticker": ticker, "reason": purpose})
    provider = Mock(return_value="```json\n" + raw + "\n```")
    result = suggest_asset_candidate("Compare inflation exposure", CANDIDATES, ask=provider)
    assert result["ticker"] == ticker and result["reason"] and len(result["reason"]) < 180
    if ticker:
        assert ticker in result["reason"]
        assert {"GLD": "gold bullion", "TIP": "nominal Treasury", "VNQ": "overlap"}[ticker] in result["reason"]
    facts, prompt, history = provider.call_args.args
    assert facts["objective"] == "Compare inflation exposure" and not history
    assert set(facts) == {"catalogue", "objective"}
    assert [row["ticker"] for row in facts["catalogue"]] == list(CANDIDATES)
    assert all(set(row) == {"ticker", "name", "asset_class", "exchange_market", "currency", "study_exposure"} for row in facts["catalogue"])
    assert "not rank returns" in prompt and "null" in prompt


@pytest.mark.parametrize("raw", [
    "AAA", '["GLD", "exposure"]', '{"ticker":"AAA","reason":"weights"}',
    '{"ticker":"GLD","reason":"Buy now for a 20% return."}', '{"ticker":"TIP","reason":[]}',
    '{"ticker":"GLD","reason":"risk","apply":true}', '{"ticker":null,"reason":"weights"}',
])
def test_malformed_out_of_catalogue_or_unsupported_model_reasons_are_rejected(raw):
    with pytest.raises(InsightError, match="unsupported ETF proposal"):
        suggest_asset_candidate("Look into gold", CANDIDATES, ask=Mock(return_value=raw))


def test_failed_provider_and_empty_objective_do_not_start_an_experiment():
    offline = Mock(side_effect=InsightError("Provider unavailable"))
    with pytest.raises(ValueError, match="research question"):
        suggest_asset_candidate("  ", CANDIDATES, ask=offline)
    offline.assert_not_called()
    with pytest.raises(InsightError, match="Provider unavailable"):
        suggest_asset_candidate("Explore gold", CANDIDATES, ask=offline)


def example_run(rid="gold-1"):
    baseline = {"tickers": ["VTI", "VXUS", "IEF", "SHY"], "weights_pct": {"VTI": 25},
                "metrics": {"total_return_pct": 12}, "equal_weight_metrics": {"total_return_pct": 10}}
    expanded = {**baseline, "tickers": [*baseline["tickers"], "GLD"], "weights_pct": {"GLD": 15},
                "metrics": {"total_return_pct": 14}, "equal_weight_metrics": {"total_return_pct": 11}}
    return {"requestId": rid, "ticker": "GLD", "candidate": dict(CANDIDATES["GLD"]),
            "period": {"test_start": "2024-01-02", "test_end": "2025-12-31"},
            "model": {"risk_aversion": 3.5}, "execution": {"currency": "USD", "transaction_cost_bps": 10},
            "baseline": baseline, "expanded": expanded, "delta": {"metrics": {"total_return_pct": 2}}}


def test_saved_comparison_is_immutable_scoped_and_recallable_from_its_turn(monkeypatch, tmp_path):
    monkeypatch.setenv("COM3115_CHAT_DB", str(tmp_path / "chat.sqlite3"))
    owner = str(uuid4())
    state = {"asset_experiment": example_run()}
    def action(name, **extra):
        return {"action": name, "ownerId": owner, "conversationId": state.get("workbench_conversation"),
                "requestId": str(uuid4()), **extra}
    handle_chat_event(state, action("init"))
    first_cid = state["workbench_conversation"]
    send = action("send", preset="asset_experiment", experimentRequestId="gold-1", question="Explain the run",
                  modules=[{"region": "bogus", "facts": {"fake_return": 999}}])
    facts = workbench_facts(state, send, None)
    expected = copy.deepcopy(state["asset_experiment"])
    state["asset_experiment"]["expanded"]["metrics"]["total_return_pct"] = 987
    ask = Mock(return_value="A historical what-if comparison.")
    handle_chat_event(state, send, facts, ask)
    turn = workbench_view(state)["history"][0]
    assert len(turn["modules"]) == 1
    assert (turn["modules"][0]["tab"], turn["modules"][0]["region"]) == ("Overview", "asset_experiment")
    assert turn["modules"][0]["facts"] == expected
    assert "most recent three-year" in facts["analysis_focus"]
    assert ask.call_args.args[0]["attached_modules"][0]["facts"] == expected

    state["asset_experiment"] = example_run("gold-2")
    with pytest.raises(ValueError, match="no longer current"):
        workbench_facts(state, send, None)
    state.pop("asset_experiment")
    with pytest.raises(ValueError, match="no longer current"):
        workbench_facts(state, send, None)
    followup = action("send", question="Compare the two benchmarks", followupTurnId=turn["id"])
    handle_chat_event(state, followup, workbench_facts(state, followup, None), ask)
    assert ask.call_args.args[0]["workbench_chat"]["followup_source"]["modules"][0]["facts"] == expected

    handle_chat_event(state, action("new"))
    assert state["workbench_conversation"] != first_cid
    assert not workbench_view(state)["history"]
    state["asset_experiment"] = expected
    with pytest.raises(ValueError, match="active conversation changed"):
        workbench_facts(state, send, None)
    unrelated = action("send", question="What is equal weight?")
    handle_chat_event(state, unrelated, workbench_facts(state, unrelated, None), ask)
    assert not ask.call_args.args[0]["workbench_chat"]["recent_module_attachments"]


def test_an_old_image_uses_its_own_pixels_instead_of_another_experiment():
    state = {"asset_experiment": example_run("new"), "insight_context": "study/1"}
    selection = {"regions": ["asset_experiment"], "tab": "Overview", "contextKey": "study/1",
                 "studyTools": {"activeTool": "asset_experiment", "experimentRequestId": "old"}}
    facts = image_selection_facts([selection], 1, state, {})[0]
    assert facts["sections"] == ["ETF universe experiment"]
    assert "Earlier dashboard state" in facts["snapshot"] and "selected_sections" not in facts


def test_followup_on_pre_overview_history_keeps_the_original_workbench_attachment(monkeypatch, tmp_path):
    monkeypatch.setenv("COM3115_CHAT_DB", str(tmp_path / "older.sqlite3"))
    owner, state = str(uuid4()), {}
    handle_chat_event(state, {"action":"init","ownerId":owner,"requestId":"init"})
    cid = state["workbench_conversation"]
    legacy = {"tab":"Workbench","region":"asset_experiment","label":"ETF experiment · GLD","facts":example_run()}
    with chat_memory.database() as db, chat_memory.write(db):
        chat_memory.store_turn(db, cid, "Explain this comparison", "Saved historical explanation.", [], [], [legacy], None, [])
    original = workbench_view(state)["history"][0]
    ask = Mock(return_value="The past experiment used a four-fund baseline.")
    handle_chat_event(state, {"action":"send","ownerId":owner,"conversationId":cid,"requestId":"follow",
                             "question":"Which universe was compared?","followupTurnId":original["id"]}, {}, ask)
    assert ask.call_args.args[0]["workbench_chat"]["followup_source"]["modules"] == [legacy]
    assert workbench_view(state)["history"][0] == original
