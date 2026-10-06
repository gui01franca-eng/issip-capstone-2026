# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
from personalize.survey import (
    compute_persona, confirmation_table, load_questions, map_career_stage, place,
    prompt_for_answers,
)


def test_target_sector_wins_when_specific():
    persona, needs_human, reason = compute_persona("industry", "academia")
    assert persona == "academia" and not needs_human and reason == ""


def test_same_falls_back_to_current_sector():
    persona, needs_human, reason = compute_persona("government", "same")
    assert persona == "government" and not needs_human


def test_target_other_falls_back_to_current_sector():
    persona, needs_human, reason = compute_persona("industry", "other")
    assert persona == "industry" and not needs_human


def test_both_other_needs_human():
    persona, needs_human, reason = compute_persona("other", "other")
    assert persona is None and needs_human is True
    assert "other" in reason


def test_both_other_via_same_needs_human():
    persona, needs_human, reason = compute_persona("other", "same")
    assert persona is None and needs_human is True


def test_place_builds_full_placement():
    answers = {"s1": "industry", "s2": "academia", "s3": "western", "s4": "mid",
               "s5": "video", "s6": ["systems"], "s7": ["cultures"]}
    placement = place(answers)
    assert placement.persona == "academia"
    assert placement.region == "western"
    assert placement.career_stage == "mid"  # s4="mid" maps to career stage "mid"
    assert placement.strong == ("systems",)
    assert placement.weak == ("cultures",)
    assert placement.needs_human is False
    assert placement.placement_key() == "academia/mid/western"


# ----------------------------------------------------------- Amendment A (2026-09-30)
def test_map_career_stage_entry_to_early():
    assert map_career_stage("entry") == "early"


def test_map_career_stage_mid_to_mid():
    assert map_career_stage("mid") == "mid"


def test_map_career_stage_senior_and_executive_to_late():
    assert map_career_stage("senior") == "late"
    assert map_career_stage("executive") == "late"


def test_map_career_stage_unknown_is_empty():
    assert map_career_stage("") == ""
    assert map_career_stage("something_else") == ""


def test_placement_key_without_career_stage_is_two_axis():
    from personalize.survey import Placement
    p = Placement(persona="industry", region="western", career_stage="",
                   preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    assert p.placement_key() == "industry/western"


def test_load_default_questions_has_nine_items_no_pii():
    questions = load_questions()
    assert len(questions) == 9
    assert len(questions) <= 10
    for q in questions:
        assert "email" not in q["prompt"].lower()
        assert "name" not in q["prompt"].lower()


def test_prompt_for_answers_reasks_on_invalid_single():
    questions = [{"id": "s1", "prompt": "Pick one", "type": "single",
                   "options": [{"key": "a", "label": "A"}, {"key": "b", "label": "B"}]}]
    responses = iter(["bogus", "a"])
    printed = []
    answers = prompt_for_answers(questions, input_fn=lambda _: next(responses), print_fn=printed.append)
    assert answers == {"s1": "a"}
    assert any("invalid answer" in line for line in printed)


def test_prompt_for_answers_multi_accepts_comma_list():
    questions = [{"id": "s6", "prompt": "Pick any", "type": "multi",
                   "options": [{"key": "a", "label": "A"}, {"key": "b", "label": "B"}]}]
    answers = prompt_for_answers(questions, input_fn=lambda _: "a, b", print_fn=lambda _: None)
    assert answers == {"s6": ["a", "b"]}


def test_prompt_for_answers_multi_rejects_unknown_key_then_accepts():
    questions = [{"id": "s6", "prompt": "Pick any", "type": "multi",
                   "options": [{"key": "a", "label": "A"}]}]
    responses = iter(["z", "a"])
    answers = prompt_for_answers(questions, input_fn=lambda _: next(responses), print_fn=lambda _: None)
    assert answers == {"s6": ["a"]}


def test_confirmation_table_lists_every_answer():
    questions = load_questions()
    answers = {"s1": "industry", "s3": "western"}
    table = confirmation_table(questions, answers)
    assert "industry" in table and "western" in table
