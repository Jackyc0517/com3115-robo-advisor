"""Unit tests for risk.py.

These tests only use the questionnaire definition and hand-built answers.
They are deterministic and offline: no market data or network access.
"""

import pytest

import risk


OPTION_VALUES = ["a", "b", "c", "d"]


def answers_for_score(target_score):
    """Build a valid answer dict whose total score equals ``target_score``."""
    extra = target_score - risk.MIN_SCORE
    if not 0 <= extra <= risk.MAX_SCORE - risk.MIN_SCORE:
        raise AssertionError(f"score {target_score} is outside the questionnaire range")

    points = []
    for _ in risk.QUESTIONNAIRE:
        step = min(3, extra)
        points.append(1 + step)
        extra -= step

    return {
        question["id"]: OPTION_VALUES[points[index] - 1]
        for index, question in enumerate(risk.QUESTIONNAIRE)
    }


def test_questionnaire_structure():
    assert len(risk.QUESTIONNAIRE) == 8

    ids = [question["id"] for question in risk.QUESTIONNAIRE]
    assert len(ids) == len(set(ids))

    for question in risk.QUESTIONNAIRE:
        values = [option["value"] for option in question["options"]]
        points = [option["points"] for option in question["options"]]
        assert values == OPTION_VALUES
        assert points == [1, 2, 3, 4]
        assert question["text"].strip()


def test_bands_cover_every_score_without_gaps():
    scores = range(risk.MIN_SCORE, risk.MAX_SCORE + 1)
    covered = set()
    for band in risk.BANDS:
        covered.update(range(band["min_score"], band["max_score"] + 1))
    assert covered == set(scores)

    # Bands must be ordered from low to high score and not overlap.
    for lower, upper in zip(risk.BANDS, risk.BANDS[1:]):
        assert lower["max_score"] + 1 == upper["min_score"]

    for band in risk.BANDS:
        assert 0.0 < band["max_weight"] <= 1.0
        assert band["risk_aversion"] > 0.0


def test_minimum_answers_give_lowest_band():
    answers = {question["id"]: "a" for question in risk.QUESTIONNAIRE}
    profile = risk.score_risk(answers)

    assert profile["score"] == risk.MIN_SCORE == 8
    assert profile["max_score"] == risk.MAX_SCORE == 32
    assert profile["band"] == "conservative"
    assert profile["label"] == "Conservative"


def test_maximum_answers_give_highest_band():
    answers = {question["id"]: "d" for question in risk.QUESTIONNAIRE}
    profile = risk.score_risk(answers)

    assert profile["score"] == 32
    assert profile["band"] == "aggressive"


@pytest.mark.parametrize(
    "score, expected_band",
    [
        (8, "conservative"),
        (12, "conservative"),
        (13, "moderately_conservative"),
        (17, "moderately_conservative"),
        (18, "balanced"),
        (22, "balanced"),
        (23, "growth"),
        (27, "growth"),
        (28, "aggressive"),
        (32, "aggressive"),
    ],
)
def test_band_boundaries(score, expected_band):
    profile = risk.score_risk(answers_for_score(score))
    assert profile["score"] == score
    assert profile["band"] == expected_band


def test_profile_contains_optimiser_policy():
    profile = risk.score_risk(answers_for_score(18))
    band = next(item for item in risk.BANDS if item["band"] == profile["band"])

    assert profile["risk_aversion"] == band["risk_aversion"]
    assert profile["max_weight"] == band["max_weight"]
    assert isinstance(profile["risk_aversion"], float)
    assert isinstance(profile["max_weight"], float)


def test_every_option_value_is_accepted():
    for question in risk.QUESTIONNAIRE:
        for option in question["options"]:
            answers = {item["id"]: "a" for item in risk.QUESTIONNAIRE}
            answers[question["id"]] = option["value"]
            profile = risk.score_risk(answers)
            assert profile["score"] >= risk.MIN_SCORE


def test_answers_must_be_a_dict():
    with pytest.raises(TypeError, match="answers must be a dict"):
        risk.score_risk(["a", "b"])


def test_missing_answer_raises():
    answers = {question["id"]: "a" for question in risk.QUESTIONNAIRE}
    removed = answers.pop("horizon")

    with pytest.raises(ValueError, match="missing answers for questions: horizon"):
        risk.score_risk(answers)


def test_unknown_question_raises():
    answers = {question["id"]: "a" for question in risk.QUESTIONNAIRE}
    answers["not_a_question"] = "a"

    with pytest.raises(ValueError, match="unknown question ids: not_a_question"):
        risk.score_risk(answers)


def test_invalid_option_raises():
    answers = {question["id"]: "a" for question in risk.QUESTIONNAIRE}
    answers["horizon"] = "z"

    with pytest.raises(ValueError, match="invalid option 'z' for 'horizon'"):
        risk.score_risk(answers)


def test_non_string_option_raises():
    answers = {question["id"]: "a" for question in risk.QUESTIONNAIRE}
    answers["horizon"] = 2

    with pytest.raises(ValueError, match="answer for 'horizon' must be a string"):
        risk.score_risk(answers)


def test_empty_answers_raise():
    with pytest.raises(ValueError, match="missing answers"):
        risk.score_risk({})
