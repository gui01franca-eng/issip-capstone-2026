# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
import pytest

from personalize.readability import clamp_for_display, count_syllables, flesch_kincaid_grade


def test_simple_sentence_grade_is_about_minus_1_4():
    grade = flesch_kincaid_grade("The cat sat on the mat.")
    assert grade == pytest.approx(-1.4, abs=0.1)


def test_clamp_for_display_floors_at_zero():
    assert clamp_for_display(-1.4) == 0.0
    assert clamp_for_display(5.0) == 5.0


def test_two_sentence_paragraph_grade():
    text = ("The service team redesigned the onboarding flow. Customers now finish "
            "signup in under three minutes without calling support.")
    grade = flesch_kincaid_grade(text)
    # Two sentences, longer/more technical vocabulary than the trivial example —
    # expect a materially higher (less negative) grade.
    assert grade > -1.4


def test_adding_a_long_word_raises_the_grade():
    base = "The team improved the process this year."
    longer = "The team improved the extraordinarily multidimensional process this year."
    assert flesch_kincaid_grade(longer) > flesch_kincaid_grade(base)


def test_empty_text_returns_zero():
    assert flesch_kincaid_grade("") == 0.0


def test_count_syllables_basic_words():
    assert count_syllables("cat") == 1
    assert count_syllables("service") >= 2
    assert count_syllables("little") == 2  # trailing -le counted, not dropped as silent e
    assert count_syllables("make") == 1  # trailing silent e dropped
