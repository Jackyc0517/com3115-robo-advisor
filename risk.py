"""Risk questionnaire scoring for the COM3115 robo-advisor (Part B).

The questionnaire is a short, transparent indicator of how much investment
risk a user is willing to accept.  It is *not* a validated suitability
assessment, a psychometric instrument, or financial advice.

The ``QUESTIONNAIRE`` definition below is the single source of truth for the
questions, the answer values and the points.  Part C (the Streamlit interface)
is expected to render its form directly from this structure, so the questions
shown to the user and the answers scored here can never drift apart.

Scoring rules
-------------
* Every question has four options worth 1, 2, 3 or 4 points.
* Points are summed over all eight questions, giving a total between 8 and 32.
* The total is mapped to one of five risk bands (see ``BANDS``).
* A higher total means a higher willingness to accept risk.

Each band also carries the two policy parameters used by the optimiser:

``risk_aversion``
    The lambda in the mean-variance objective
    ``maximise  w' mu - (lambda / 2) * w' Sigma w``.
    A larger lambda puts more weight on reducing variance.
``max_weight``
    The maximum fraction of the portfolio that may be held in one asset.
"""

DISCLAIMER = (
    "This questionnaire is a short educational risk-tolerance indicator. "
    "It is not a validated suitability assessment and does not constitute "
    "financial advice."
)

QUESTIONNAIRE = [
    {
        "id": "horizon",
        "text": "When do you expect to need the money invested in this portfolio?",
        "options": [
            {"value": "a", "label": "Within 1 year", "points": 1},
            {"value": "b", "label": "1 to 3 years", "points": 2},
            {"value": "c", "label": "3 to 7 years", "points": 3},
            {"value": "d", "label": "More than 7 years", "points": 4},
        ],
    },
    {
        "id": "drawdown_reaction",
        "text": "Your portfolio falls by 20% over a few months. What would you most likely do?",
        "options": [
            {"value": "a", "label": "Sell everything to avoid further losses", "points": 1},
            {"value": "b", "label": "Sell some of it and move to cash", "points": 2},
            {"value": "c", "label": "Hold and wait for a recovery", "points": 3},
            {"value": "d", "label": "Buy more at the lower prices", "points": 4},
        ],
    },
    {
        "id": "experience",
        "text": "How would you describe your investing experience?",
        "options": [
            {"value": "a", "label": "None", "points": 1},
            {"value": "b", "label": "Some: savings accounts or simple funds", "points": 2},
            {"value": "c", "label": "Moderate: I have bought stocks or bond funds", "points": 3},
            {"value": "d", "label": "Extensive: I regularly manage a diversified portfolio", "points": 4},
        ],
    },
    {
        "id": "income_stability",
        "text": "How stable is your income?",
        "options": [
            {"value": "a", "label": "Very unstable or no regular income", "points": 1},
            {"value": "b", "label": "Somewhat unstable", "points": 2},
            {"value": "c", "label": "Mostly stable", "points": 3},
            {"value": "d", "label": "Very stable and predictable", "points": 4},
        ],
    },
    {
        "id": "emergency_fund",
        "text": "Do you have an emergency fund covering 3 to 6 months of expenses?",
        "options": [
            {"value": "a", "label": "No", "points": 1},
            {"value": "b", "label": "Less than 3 months", "points": 2},
            {"value": "c", "label": "About 3 to 6 months", "points": 3},
            {"value": "d", "label": "More than 6 months", "points": 4},
        ],
    },
    {
        "id": "goal",
        "text": "What is the main goal of this investment?",
        "options": [
            {"value": "a", "label": "Protect the money I have", "points": 1},
            {"value": "b", "label": "Earn a little more than a savings account with low risk", "points": 2},
            {"value": "c", "label": "Grow the money over the long term, accepting some ups and downs", "points": 3},
            {"value": "d", "label": "Maximise long-term growth, accepting large swings", "points": 4},
        ],
    },
    {
        "id": "loss_tolerance",
        "text": "What is the largest one-year loss you could accept without changing your plan?",
        "options": [
            {"value": "a", "label": "0%: I cannot accept a loss", "points": 1},
            {"value": "b", "label": "Up to 10%", "points": 2},
            {"value": "c", "label": "Up to 20%", "points": 3},
            {"value": "d", "label": "More than 20%", "points": 4},
        ],
    },
    {
        "id": "near_term_use",
        "text": "Will you need a large part of this money within the next 3 years (for example a house deposit or tuition)?",
        "options": [
            {"value": "a", "label": "Yes, most of it", "points": 1},
            {"value": "b", "label": "Yes, a significant part", "points": 2},
            {"value": "c", "label": "Maybe a small part", "points": 3},
            {"value": "d", "label": "No", "points": 4},
        ],
    },
]

# Five contiguous bands covering the full 8-32 range.  ``risk_aversion`` is the
# lambda used in the mean-variance objective; higher lambda means a more
# conservative portfolio.  ``max_weight`` is a concentration guard applied to
# every band so that a single asset can never dominate the portfolio.
BANDS = [
    {
        "min_score": 8,
        "max_score": 12,
        "band": "conservative",
        "label": "Conservative",
        "risk_aversion": 8.0,
        "max_weight": 0.40,
    },
    {
        "min_score": 13,
        "max_score": 17,
        "band": "moderately_conservative",
        "label": "Moderately Conservative",
        "risk_aversion": 5.5,
        "max_weight": 0.40,
    },
    {
        "min_score": 18,
        "max_score": 22,
        "band": "balanced",
        "label": "Balanced",
        "risk_aversion": 3.5,
        "max_weight": 0.40,
    },
    {
        "min_score": 23,
        "max_score": 27,
        "band": "growth",
        "label": "Growth",
        "risk_aversion": 2.0,
        "max_weight": 0.40,
    },
    {
        "min_score": 28,
        "max_score": 32,
        "band": "aggressive",
        "label": "Aggressive",
        "risk_aversion": 1.0,
        "max_weight": 0.40,
    },
]

MIN_SCORE = sum(min(option["points"] for option in question["options"]) for question in QUESTIONNAIRE)
MAX_SCORE = sum(max(option["points"] for option in question["options"]) for question in QUESTIONNAIRE)


def _option_points(question):
    """Return a mapping of option value to points for one question."""
    return {option["value"]: option["points"] for option in question["options"]}


def score_risk(answers):
    """Validate questionnaire answers and determine a risk profile.

    Parameters
    ----------
    answers : dict
        Mapping from question id to the chosen option value, for example
        ``{"horizon": "c", "drawdown_reaction": "b", ...}``.  The keys must be
        exactly the ids in ``QUESTIONNAIRE`` and every value must be one of the
        option values for that question.

    Returns
    -------
    dict
        A risk profile with the keys ``score``, ``min_score``, ``max_score``,
        ``band``, ``label``, ``risk_aversion`` and ``max_weight``.  The last
        two are the policy parameters consumed by ``optimizer.optimize_portfolio``.

    Raises
    ------
    TypeError
        If ``answers`` is not a dictionary.
    ValueError
        If a question is missing, an unknown question is supplied, or an answer
        is not a valid option value.  The message names the offending question.
    """
    if not isinstance(answers, dict):
        raise TypeError(
            "answers must be a dict mapping question id to option value, "
            f"got {type(answers).__name__}"
        )

    questions_by_id = {question["id"]: question for question in QUESTIONNAIRE}
    missing = sorted(set(questions_by_id) - set(answers))
    unknown = sorted(set(answers) - set(questions_by_id))

    if missing:
        raise ValueError(f"missing answers for questions: {', '.join(missing)}")
    if unknown:
        raise ValueError(f"unknown question ids: {', '.join(unknown)}")

    total = 0
    for question_id, question in questions_by_id.items():
        value = answers[question_id]
        if not isinstance(value, str):
            raise ValueError(
                f"answer for '{question_id}' must be a string option value, "
                f"got {type(value).__name__}"
            )
        points_by_value = _option_points(question)
        if value not in points_by_value:
            raise ValueError(
                f"invalid option '{value}' for '{question_id}'; "
                f"expected one of {sorted(points_by_value)}"
            )
        total += points_by_value[value]

    for band in BANDS:
        if band["min_score"] <= total <= band["max_score"]:
            return {
                "score": total,
                "min_score": MIN_SCORE,
                "max_score": MAX_SCORE,
                "band": band["band"],
                "label": band["label"],
                "risk_aversion": band["risk_aversion"],
                "max_weight": band["max_weight"],
            }

    # Unreachable while BANDS covers MIN_SCORE..MAX_SCORE, but fail loudly if a
    # future edit to the questionnaire leaves a gap.
    raise ValueError(f"score {total} does not fall into any risk band")
