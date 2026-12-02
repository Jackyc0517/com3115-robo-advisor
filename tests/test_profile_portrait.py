"""Check the educational questionnaire portrait and its explicit external request."""
from unittest.mock import Mock

import pytest

import ai_insights
from profile_portrait import portrait_facts
from risk import QUESTIONNAIRE, score_risk
from test_app import fill_answers, market, open_app, open_profile, settle_dialog_close


@pytest.fixture
def service(monkeypatch):
    responder = Mock()
    monkeypatch.setattr(ai_insights, "ask_insight", responder)
    return responder


def apply_dialog(app):
    app.button(key="apply_profile").click().run()
    settle_dialog_close(app)


def visible(app, text):
    return any(node.value == text for node in app.markdown)


def test_same_score_can_produce_different_broad_learning_signals():
    first = {question["id"]: "c" for question in QUESTIONNAIRE}
    second = dict(first, horizon="a", near_term_use="d", experience="b", drawdown_reaction="d", goal="d")
    first_profile, second_profile = score_risk(first), score_risk(second)
    assert first_profile == second_profile
    regular = portrait_facts(first_profile, first)
    mixed = portrait_facts(second_profile, second)
    assert regular["risk_band"] == mixed["risk_band"] == "Growth"
    assert regular["timing_flexibility"] != mixed["timing_flexibility"]
    assert regular["learning_topic"] != mixed["learning_topic"]
    assert set(mixed) == {"risk_band", "timing_flexibility", "comfort_with_setbacks",
                          "capacity_to_absorb_disruption", "learning_topic"}
    for question in QUESTIONNAIRE:
        assert question["text"] not in mixed.values()
        assert all(option["label"] not in mixed.values() for option in question["options"])


@pytest.mark.parametrize(("question", "signal"), [
    ("horizon", "timing_flexibility"), ("near_term_use", "timing_flexibility"),
    ("drawdown_reaction", "comfort_with_setbacks"), ("loss_tolerance", "comfort_with_setbacks"),
    ("income_stability", "capacity_to_absorb_disruption"), ("emergency_fund", "capacity_to_absorb_disruption"),
    ("experience", "learning_topic"), ("goal", "learning_topic"),
])
def test_every_question_informs_a_derived_signal(question, signal):
    answers = {item["id"]: "b" for item in QUESTIONNAIRE}
    original = portrait_facts(score_risk(answers), answers)
    answers[question] = "d"
    updated = portrait_facts(score_risk(answers), answers)
    assert updated[signal] != original[signal]


def test_presets_and_opted_out_submissions_do_not_call_the_service(market, service):
    app = open_app()
    app.button(key="preset_aggressive").click().run()
    service.assert_not_called()
    open_profile(app)
    fill_answers(app, "c")
    consent = app.checkbox(key="portrait_consent")
    assert consent.value
    consent.uncheck()
    apply_dialog(app)
    assert app.session_state["applied_profile"]["band"] == "growth"
    assert "profile_portrait" not in app.session_state
    open_profile(app)
    assert not app.checkbox(key="portrait_consent").value
    service.assert_not_called()


def test_portrait_uses_only_derived_facts_and_replaces_same_band_edits(market, service):
    first_text = "Consider how a long-term goal affects recovery time."
    second_text = "Compare when you need access with how long a decline might last."
    third_text = "Use a recovery scenario to explore the timing of your goal."
    service.side_effect = [first_text, second_text, third_text]
    app = open_app()
    open_profile(app)
    fill_answers(app, "c")
    apply_dialog(app)
    assert visible(app, first_text)
    facts, _, history = service.call_args.args
    assert facts == portrait_facts(app.session_state["applied_profile"], app.session_state["applied_answers"])
    assert history == []
    open_profile(app)
    apply_dialog(app)
    assert service.call_count == 1

    open_profile(app)
    app.selectbox(key="horizon").select("a")
    app.selectbox(key="near_term_use").select("d")
    apply_dialog(app)
    assert app.session_state["applied_profile"]["band"] == "growth"
    assert service.call_count == 2
    changed_facts = service.call_args.args[0]
    assert facts["timing_flexibility"] != changed_facts["timing_flexibility"]
    assert visible(app, second_text) and not visible(app, first_text)

    # Changing an answer still invalidates the portrait when the broad signals coincide.
    open_profile(app)
    app.selectbox(key="experience").select("d")
    apply_dialog(app)
    assert service.call_args.args[0] == changed_facts
    assert visible(app, third_text) and not visible(app, second_text)
    app.button(key="preset_balanced").click().run()
    assert not app.exception and not visible(app, third_text)
    assert service.call_count == 3


def test_failed_portrait_keeps_profile_and_waits_for_a_manual_retry(market, service):
    answer = "Learn how a drawdown differs from ordinary volatility."
    service.side_effect = [ai_insights.InsightError("The AI service timed out."), answer]
    app = open_app()
    open_profile(app)
    fill_answers(app, "c")
    apply_dialog(app)
    assert any("timed out" in warning.value for warning in app.warning)
    assert app.session_state["result"][0]["band"] == "growth"
    assert app.session_state["applied_answers"] == {question["id"]: "c" for question in QUESTIONNAIRE}
    app.run()
    assert service.call_count == 1
    app.button(key="retry_portrait").click().run()
    assert not app.exception and visible(app, answer)
    assert service.call_count == 2
    assert not any(button.key == "retry_portrait" for button in app.button)
