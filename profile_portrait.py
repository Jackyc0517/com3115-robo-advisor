"""Optional educational portraits derived from a completed risk questionnaire."""
from urllib.parse import urlsplit

import streamlit as st

import ai_insights
from assistant_settings import ask_in_session
from risk import QUESTIONNAIRE


_POINTS = {
    question["id"]: {option["value"]: option["points"] for option in question["options"]}
    for question in QUESTIONNAIRE
}
_PROMPT = (
    "Write two short paragraphs, under 95 words in total, addressing the person who completed "
    "the questionnaire. First explain what the timing and loss-comfort signals together suggest. "
    "Limited flexibility and reluctance to endure losses reinforce each other. Describe tension "
    "only when the indicators genuinely conflict. In the second paragraph, give one practical "
    "learning activity in this dashboard (for example, comparing two drawdowns or tracing a "
    "recovery on the performance chart) related to their learning topic. Treat the indicators "
    "as self-reported and approximate. Avoid guesses about personal finances, suitability claims, "
    "specific securities, allocations or instructions to buy or sell."
)


def _paired_signal(first, second, low, mixed, high):
    """Strong disagreement or a middle total yields a mixed educational signal."""
    if abs(first - second) >= 2:
        return mixed
    if first + second <= 4:
        return low
    if first + second >= 6:
        return high
    return mixed


def portrait_facts(profile, answers):
    """Reduce eight validated choices to a band, three broad signals and one learning topic."""
    points = {name: options[answers[name]] for name, options in _POINTS.items()}
    foundational = points["experience"] <= 2
    if points["goal"] <= 2:
        topic = ("how price declines affect a preservation goal" if foundational
                 else "how to stress-test a preservation goal against a drawdown")
    else:
        topic = ("how volatility and drawdown differ in a growth strategy" if foundational
                 else "how recovery time affects a long-term growth scenario")
    return {
        "risk_band": profile["label"],
        "timing_flexibility": _paired_signal(
            points["horizon"], points["near_term_use"],
            "limited scheduling flexibility", "mixed indications about timing", "greater scheduling flexibility",
        ),
        "comfort_with_setbacks": _paired_signal(
            points["drawdown_reaction"], points["loss_tolerance"],
            "reluctant to endure setbacks", "mixed comfort with losses", "more willing to ride out setbacks",
        ),
        "capacity_to_absorb_disruption": _paired_signal(
            points["income_stability"], points["emergency_fund"],
            "a disruption could limit flexibility", "capacity merits a closer check", "more room to absorb disruption",
        ),
        "learning_topic": topic,
    }


def portrait_consent():
    """Show the optional disclosure beside the questionnaire submission controls."""
    requested = st.checkbox(
        "Generate my AI learning portrait", value=st.session_state.get("portrait_preference", True),
        key="portrait_consent",
    )
    config = st.session_state.get("ai_provider") or ai_insights.provider_config()
    st.caption(f"When you apply, {urlsplit(config.base_url).hostname} receives your risk band, broad signals about timing, "
               "comfort with losses and capacity to absorb a setback, plus a suggested learning topic. "
               "Your individual answers stay in this app.")
    return requested


def apply_portrait(profile, answers, requested=False):
    """Synchronise portrait state after the portfolio and questionnaire have been applied."""
    if answers:
        st.session_state.portrait_preference = requested
    if not (requested and answers):
        st.session_state.pop("profile_portrait", None)
        return

    # The exact choice key stays in this session; even same-band edits replace the old portrait.
    choices = tuple(answers[name] for name in _POINTS)
    if st.session_state.get("profile_portrait", {}).get("choices") == choices:
        return
    st.session_state.profile_portrait = {
        "choices": choices, "facts": portrait_facts(profile, answers), "status": "pending",
    }


def _retry():
    st.session_state.profile_portrait["status"] = "pending"


def render_portrait():
    """Generate once per requested submission; retries require a separate button click."""
    portrait = st.session_state.get("profile_portrait")
    if not portrait:
        return
    with st.container(key="learning_portrait"):
        title, interpretation = st.columns([1, 2.3], gap="medium")
        title.subheader("Your learning portrait")
        title.caption("AI interpretation of your questionnaire")
        if portrait["status"] == "pending":
            # A rerun that interrupts this request must not silently send a second request.
            portrait.update(status="failed", message="Generation was interrupted. You can try again.")
            with st.spinner("Preparing your learning portrait…"):
                try:
                    answer = ask_in_session(portrait["facts"], _PROMPT, [])
                except ai_insights.InsightError as error:
                    portrait["message"] = str(error)
                else:
                    portrait.update(status="ready", message=answer)
        if portrait["status"] == "ready":
            interpretation.markdown(portrait["message"])
        else:
            st.warning(portrait["message"])
            st.button("Retry learning portrait", key="retry_portrait", on_click=_retry)
