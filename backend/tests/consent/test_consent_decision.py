import pytest

from callpilot.consent.decision import ConsentAnswer, ConsentStep, classify_answer, next_step


@pytest.mark.parametrize(
    "spoken", ["yes", "Yes, I agree", "YEAH", "sure", "okay fine", "haan", "yes please", "I agree"]
)
def test_clear_agreement_is_classified_as_yes(spoken):
    assert classify_answer(spoken) is ConsentAnswer.YES


@pytest.mark.parametrize(
    "spoken",
    ["no", "NO", "nahi", "nope", "I don't agree", "I do not agree", "absolutely not", "not now"],
)
def test_clear_refusal_is_classified_as_no(spoken):
    assert classify_answer(spoken) is ConsentAnswer.NO


@pytest.mark.parametrize(
    "spoken",
    ["", "hello?", "what?", "maybe", "I'm not sure", "I don't know", "yes no", "tell me more"],
)
def test_ambiguous_answer_is_classified_as_unclear(spoken):
    assert classify_answer(spoken) is ConsentAnswer.UNCLEAR


def test_agreement_is_never_downgraded_by_punctuation_and_case():
    assert classify_answer("  Yes!!!  ") is ConsentAnswer.YES


@pytest.mark.parametrize(
    "spoken",
    [
        "I don\u2019t agree",
        "I won\u2019t agree",
        "I can\u2019t agree, okay?",
        "don\u2019t record, okay",
        "I cannot agree",
        "I didn't agree to that",
        "I didn\u2019t say yes",
        "I wouldn't agree",
    ],
)
def test_refusals_with_any_apostrophe_or_negation_form_are_not_taken_as_agreement(spoken):
    assert classify_answer(spoken) is ConsentAnswer.NO


@pytest.mark.parametrize(
    "spoken",
    ["can't hear you", "I can\u2019t hear you", "didn't catch that", "say again", "pardon"],
)
def test_not_hearing_the_question_is_unclear_rather_than_refusal(spoken):
    assert classify_answer(spoken) is ConsentAnswer.UNCLEAR


@pytest.mark.parametrize(
    "spoken",
    ["yes, why not", "sure, I don't mind", "sure, I don\u2019t mind", "no problem, go ahead"],
)
def test_agreeing_idioms_that_contain_a_negation_word_are_agreement(spoken):
    assert classify_answer(spoken) is ConsentAnswer.YES


def test_go_ahead_and_transfer_me_is_agreement_by_design():
    assert classify_answer("go ahead and transfer me") is ConsentAnswer.YES


def test_i_wouldnt_mind_is_treated_as_a_refusal_by_design_because_refusal_is_the_safe_side():
    assert classify_answer("I wouldn\u2019t mind") is ConsentAnswer.NO


def test_agreeing_idiom_together_with_a_refusal_is_never_agreement():
    assert classify_answer("no problem, don't record me") is ConsentAnswer.UNCLEAR


def test_yes_moves_to_agreed_whatever_came_before():
    assert next_step(ConsentAnswer.YES, unclear_answers_so_far=1) is ConsentStep.AGREED


def test_no_moves_to_refused_straight_away():
    assert next_step(ConsentAnswer.NO, unclear_answers_so_far=0) is ConsentStep.REFUSED


def test_first_unclear_answer_asks_again():
    assert next_step(ConsentAnswer.UNCLEAR, unclear_answers_so_far=0) is ConsentStep.REASK


def test_second_unclear_answer_is_a_refusal():
    step = next_step(ConsentAnswer.UNCLEAR, unclear_answers_so_far=1)

    assert step is ConsentStep.REFUSED_AFTER_UNCLEAR


@pytest.mark.parametrize(
    ("step", "is_refusal"),
    [
        (ConsentStep.AGREED, False),
        (ConsentStep.REASK, False),
        (ConsentStep.REFUSED, True),
        (ConsentStep.REFUSED_AFTER_UNCLEAR, True),
    ],
)
def test_only_refusal_steps_count_as_refusals(step, is_refusal):
    assert step.is_refusal is is_refusal
