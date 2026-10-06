# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
import json
import random
from dataclasses import replace

from personalize.bank import Bank, Question
from personalize.labels import LabelRow
from personalize.survey import Placement
from personalize.techniques import (
    BuildConfig, _balanced_positions, apply, apply_dimension_blocks, apply_difficulty_ramp,
    load_catalog, seed_int,
)


def _fake_question(qid, dimension="Mindsets", distractors=("B", "C", "D")):
    return Question(
        qid=qid, qhash=f"hash-{qid}", q_type=f"T6_{dimension}_Foo", dimension=dimension,
        subtopic="Foo", creator="T", stem=f"Stem {qid}", correct="A",
        distractors=tuple(distractors), hint="hint", links=(), providers=(),
    )


def _working(qid, dimension="Mindsets"):
    from personalize.techniques import _Working
    return _Working(eff_q=_fake_question(qid, dimension), resource_url=None,
                      resource_provider=None, variant_axis=None, variant_key=None,
                      provenance_id=None, review_status=None, source="original")


# ----------------------------------------------------------------------- load_catalog
def test_load_catalog_handles_bom_prefixed_file(tmp_path):
    # F5 (correctness, MAJOR, 2026-09-30 fix round): same BOM hazard as labels.csv and
    # review/log.csv if the team edits the resource catalog in Excel.
    catalog_path = tmp_path / "catalog.csv"
    catalog_path.write_bytes(
        "﻿provider,url_pattern\ncoursera.org,https://coursera.org/x\n".encode("utf-8")
    )
    rows = load_catalog(catalog_path)
    assert len(rows) == 1
    assert rows[0]["provider"] == "coursera.org"


# ------------------------------------------------------------- balanced positions
def test_balanced_positions_n100_gives_25_each():
    rng = random.Random(1)
    positions = _balanced_positions(100, ["A", "B", "C", "D"], rng)
    counts = {L: positions.count(L) for L in "ABCD"}
    assert counts == {"A": 25, "B": 25, "C": 25, "D": 25}


def test_balanced_positions_n10_max_share_3():
    rng = random.Random(2)
    positions = _balanced_positions(10, ["A", "B", "C", "D"], rng)
    counts = {L: positions.count(L) for L in "ABCD"}
    assert max(counts.values()) == 3
    assert sum(counts.values()) == 10


def test_balanced_positions_n3_each_letter_at_most_1():
    rng = random.Random(3)
    positions = _balanced_positions(3, ["A", "B", "C", "D"], rng)
    counts = {L: positions.count(L) for L in "ABCD"}
    assert all(c <= 1 for c in counts.values())
    assert sum(counts.values()) == 3


# ---------------------------------------------------- R9/CO-F12 (round-2, 2026-09-30)
def test_balanced_positions_remainder_spread_across_seeds_not_always_first_letter():
    """R9 (test gap) / CO-F12: the pre-fix code assigned the remainder to the
    FIRST `remainder` letters in alphabetical order on every call, so for
    n=5 (remainder=1 of 4 letters) the extra item landed on 'A' on every
    single seed. This guard runs 50 distinct seeds and requires more than one
    letter to ever win the extra slot — it fails under the pre-fix
    "first-letters" code and passes under the fix's `rng.sample`-based
    assignment."""
    winners = set()
    for seed in range(50):
        positions = _balanced_positions(5, ["A", "B", "C", "D"], random.Random(seed))
        counts = {L: positions.count(L) for L in "ABCD"}
        winners.add(max(counts, key=counts.get))
    assert len(winners) > 1, f"the remainder slot always landed on: {winners}"


def test_balanced_positions_n5_max_share_never_exceeds_spec_claim():
    """Companion to the spread test: whichever letter wins the remainder, no
    letter may ever exceed the spec's own n>=4 "max share <=30%" claim is not
    literally met at n=5 (2/5=40%), so this only pins what IS guaranteed —
    exactly one letter gets exactly one extra item, never two."""
    for seed in range(20):
        positions = _balanced_positions(5, ["A", "B", "C", "D"], random.Random(seed))
        counts = {L: positions.count(L) for L in "ABCD"}
        assert max(counts.values()) == 2
        assert sum(1 for c in counts.values() if c == 2) == 1


# ------------------------------------------------------------------ dimension_blocks
def test_dimension_blocks_orders_by_persona_config():
    items = [_working("Q1", "Cultures"), _working("Q2", "Practices"), _working("Q3", "Systems")]
    order = {"industry": ["Practices", "Systems", "Technologies", "Disciplines", "Mindsets", "Cultures"]}
    placement = Placement(persona="industry", region="western", career_stage="", preferred_format="",
                             strong=(), weak=(), needs_human=False, reason="")
    result = apply_dimension_blocks(items, placement, order, random.Random(1))
    dims = [w.eff_q.dimension for w in result]
    assert dims == ["Practices", "Systems", "Cultures"]


# ------------------------------------------------------------------- difficulty_ramp
def test_difficulty_ramp_skips_when_no_labels_at_all():
    items = [_working("Q1"), _working("Q2")]
    labels_by_qid = {"Q1": LabelRow(qid="Q1", qhash="h1", dimension="Mindsets", subtopic=""),
                       "Q2": LabelRow(qid="Q2", qhash="h2", dimension="Mindsets", subtopic="")}
    result, skip_reason = apply_difficulty_ramp(items, labels_by_qid, "easy_first", random.Random(1))
    assert skip_reason == "skipped: no difficulty labels"
    assert result == items


def test_difficulty_ramp_sorts_ascending():
    items = [_working("Q1"), _working("Q2"), _working("Q3")]
    labels_by_qid = {
        "Q1": LabelRow(qid="Q1", qhash="h1", dimension="Mindsets", subtopic="", difficulty="4"),
        "Q2": LabelRow(qid="Q2", qhash="h2", dimension="Mindsets", subtopic="", difficulty="1"),
        "Q3": LabelRow(qid="Q3", qhash="h3", dimension="Mindsets", subtopic="", difficulty="3"),
    }
    result, skip_reason = apply_difficulty_ramp(items, labels_by_qid, "easy_first", random.Random(1))
    assert skip_reason is None
    assert [w.eff_q.qid for w in result] == ["Q2", "Q3", "Q1"]


def test_difficulty_ramp_unrated_go_last():
    items = [_working("Q1"), _working("Q2"), _working("Q3")]
    labels_by_qid = {
        "Q1": LabelRow(qid="Q1", qhash="h1", dimension="Mindsets", subtopic="", difficulty="2"),
        "Q2": LabelRow(qid="Q2", qhash="h2", dimension="Mindsets", subtopic="", difficulty=""),
        "Q3": LabelRow(qid="Q3", qhash="h3", dimension="Mindsets", subtopic="", difficulty=""),
    }
    result, _ = apply_difficulty_ramp(items, labels_by_qid, "easy_first", random.Random(1))
    assert result[0].eff_q.qid == "Q1"
    assert {result[1].eff_q.qid, result[2].eff_q.qid} == {"Q2", "Q3"}


# ---------------------------------------------------------------------- seed_int
def test_seed_int_is_deterministic():
    s1 = seed_int("bankSHA", "labelsSHA", "industry", "western", 0)
    s2 = seed_int("bankSHA", "labelsSHA", "industry", "western", 0)
    assert s1 == s2


def test_seed_int_changes_with_persona():
    s1 = seed_int("bankSHA", "labelsSHA", "industry", "western", 0)
    s2 = seed_int("bankSHA", "labelsSHA", "academia", "western", 0)
    assert s1 != s2


# ----------------------------------------------------------- apply() integration
def test_apply_resource_match_falls_back_to_hint_link(sample_bank, sample_labels):
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=("resource_match",), seed=0)
    ordered = apply(sample_bank, sample_labels, placement, config, {}, random.Random(1))
    q1_item = next(i for i in ordered.items if i.question.qid == "Q001")
    assert q1_item.resource_url == "https://www.coursera.org/learn/service-design"
    assert q1_item.resource_provider == "coursera.org"


def test_apply_without_shuffle_keeps_correct_at_position_a(sample_bank, sample_labels):
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=(), seed=0)
    ordered = apply(sample_bank, sample_labels, placement, config, {}, random.Random(1))
    assert all(i.correct_letter == "A" for i in ordered.items)
    assert [i.question.qid for i in ordered.items] == [q.qid for q in sample_bank.questions]


def test_apply_with_shuffle_balances_positions_on_full_bank(sample_bank, sample_labels):
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=("shuffle",), seed=42)
    ordered = apply(sample_bank, sample_labels, placement, config, {}, random.Random(seed_int(
        sample_bank.sha, "L", "industry", "western", 42)))
    counts = {}
    for i in ordered.items:
        counts[i.correct_letter] = counts.get(i.correct_letter, 0) + 1
    assert max(counts.values()) <= 4  # n=12 -> floor(12/4)=3 each, no remainder


def test_cultures_question_only_uses_region_axis_never_persona(sample_bank, sample_labels):
    """SOW R-21 note: a cultures question is regionalized and not additionally
    rewritten per persona — the two axes are kept independent."""
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    variants = {
        (cultures_qid, "persona", "industry"): {
            "stem": "SHOULD NEVER APPEAR", "correct": "A", "distractors": ["B", "C", "D"],
            "hint": "h", "change_note": "", "source": "mock", "review_status": "approved",
            "provenance_id": "p1",
        },
    }
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=(), seed=0, allow_mock=True)
    ordered = apply(sample_bank, sample_labels, placement, config, variants, random.Random(1))
    item = next(i for i in ordered.items if i.question.qid == cultures_qid)
    assert item.source == "original"
    assert "SHOULD NEVER APPEAR" not in item.question.stem


def test_mock_variant_excluded_without_allow_mock(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    real_qhash = next(q.qhash for q in sample_bank.questions if q.qid == adaptable_qid)
    variants = {
        (adaptable_qid, "persona", "industry"): {
            "qhash": real_qhash,
            "stem": "MOCK CONTENT", "correct": "A", "distractors": ["B", "C", "D"], "hint": "h",
            "change_note": "", "source": "mock", "review_status": "approved", "provenance_id": "p1",
        },
    }
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config_no_mock = BuildConfig(techniques=(), seed=0, allow_mock=False)
    ordered = apply(sample_bank, sample_labels, placement, config_no_mock, variants, random.Random(1))
    item = next(i for i in ordered.items if i.question.qid == adaptable_qid)
    assert item.source == "original"

    config_mock = BuildConfig(techniques=(), seed=0, allow_mock=True)
    ordered2 = apply(sample_bank, sample_labels, placement, config_mock, variants, random.Random(1))
    item2 = next(i for i in ordered2.items if i.question.qid == adaptable_qid)
    assert item2.source == "mock"
    assert item2.question.stem == "MOCK CONTENT"


def test_unreviewed_variant_excluded_without_include_unreviewed(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    real_qhash = next(q.qhash for q in sample_bank.questions if q.qid == adaptable_qid)
    variants = {
        (adaptable_qid, "persona", "industry"): {
            "qhash": real_qhash,
            "stem": "UNREVIEWED CONTENT", "correct": "A", "distractors": ["B", "C", "D"],
            "hint": "h", "change_note": "", "source": "llm", "review_status": "unreviewed",
            "provenance_id": "p1",
        },
    }
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=(), seed=0, include_unreviewed=False)
    ordered = apply(sample_bank, sample_labels, placement, config, variants, random.Random(1))
    item = next(i for i in ordered.items if i.question.qid == adaptable_qid)
    assert item.source == "original"

    config2 = BuildConfig(techniques=(), seed=0, include_unreviewed=True)
    ordered2 = apply(sample_bank, sample_labels, placement, config2, variants, random.Random(1))
    item2 = next(i for i in ordered2.items if i.question.qid == adaptable_qid)
    assert item2.source == "llm"
    assert item2.review_status == "unreviewed"


# ----------------------------------------------------------- F4 (2026-09-30 fix round)
def test_rejected_variant_never_delivered_even_with_include_unreviewed(sample_bank, sample_labels):
    # D3 (MINOR, round-3 fix, 2026-09-30): this fixture used to carry NO
    # `qhash` field at all, which since the R6 fix means the record is
    # ALWAYS dropped as a qhash mismatch before the status gate below ever
    # runs -- the assertions passed for the wrong reason (fallback-to-
    # original on mismatch), not because the "rejected" gate actually fired.
    # Mutant T2 (techniques.py:185, admitting "rejected" under
    # --include-unreviewed) survived the whole suite as a result. Giving the
    # record the question's REAL qhash lets it reach the status gate, so
    # this test now actually exercises -- and kills -- that mutant.
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    real_qhash = next(q.qhash for q in sample_bank.questions if q.qid == adaptable_qid)
    variants = {
        (adaptable_qid, "persona", "industry"): {
            "qhash": real_qhash,
            "stem": "REJECTED CONTENT SHOULD NEVER APPEAR", "correct": "A",
            "distractors": ["B", "C", "D"], "hint": "h", "change_note": "",
            "source": "llm", "review_status": "rejected", "provenance_id": "p1",
        },
    }
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=(), seed=0, include_unreviewed=True)
    ordered = apply(sample_bank, sample_labels, placement, config, variants, random.Random(1))
    item = next(i for i in ordered.items if i.question.qid == adaptable_qid)
    assert item.source == "original"
    assert "REJECTED" not in item.question.stem
    assert ordered.qhash_mismatches == ()  # the qhash matched; this is the status gate, not F1


def test_revise_variant_needs_its_own_flag(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    real_qhash = next(q.qhash for q in sample_bank.questions if q.qid == adaptable_qid)
    variants = {
        (adaptable_qid, "persona", "industry"): {
            "qhash": real_qhash,
            "stem": "REVISE CONTENT", "correct": "A", "distractors": ["B", "C", "D"],
            "hint": "h", "change_note": "", "source": "llm", "review_status": "revise",
            "provenance_id": "p1",
        },
    }
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    # --include-unreviewed alone must NOT deliver a `revise` record.
    config = BuildConfig(techniques=(), seed=0, include_unreviewed=True, include_revise=False)
    ordered = apply(sample_bank, sample_labels, placement, config, variants, random.Random(1))
    item = next(i for i in ordered.items if i.question.qid == adaptable_qid)
    assert item.source == "original"

    config2 = BuildConfig(techniques=(), seed=0, include_unreviewed=True, include_revise=True)
    ordered2 = apply(sample_bank, sample_labels, placement, config2, variants, random.Random(1))
    item2 = next(i for i in ordered2.items if i.question.qid == adaptable_qid)
    assert item2.source == "llm"
    assert item2.review_status == "revise"


# -------------------------------------------------------------- F1 (2026-09-30 fix round)
def test_qhash_mismatch_drops_variant_and_is_reported(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    variants = {
        (adaptable_qid, "persona", "industry"): {
            "qhash": "0000000000000000", "stem": "WRONG QUESTION'S CONTENT", "correct": "A",
            "distractors": ["B", "C", "D"], "hint": "h", "change_note": "",
            "source": "llm", "review_status": "approved", "provenance_id": "p1",
        },
    }
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=(), seed=0)
    ordered = apply(sample_bank, sample_labels, placement, config, variants, random.Random(1))
    item = next(i for i in ordered.items if i.question.qid == adaptable_qid)
    assert item.source == "original"
    assert "WRONG QUESTION" not in item.question.stem
    assert adaptable_qid in ordered.qhash_mismatches


# ------------------------------------------------------ Amendment A (2026-09-30)
def _fake_bank(qids_with_dims):
    questions = tuple(_fake_question(qid, dim) for qid, dim in qids_with_dims)
    return Bank(questions=questions, sha="banksha", source_path=__file__)


def test_amendment_a_difficulty_direction_derived_from_career_stage():
    bank = _fake_bank([("Q1", "Mindsets"), ("Q2", "Mindsets"), ("Q3", "Mindsets")])
    labels = [
        LabelRow(qid="Q1", qhash="hash-Q1", dimension="Mindsets", subtopic="", difficulty="4"),
        LabelRow(qid="Q2", qhash="hash-Q2", dimension="Mindsets", subtopic="", difficulty="1"),
        LabelRow(qid="Q3", qhash="hash-Q3", dimension="Mindsets", subtopic="", difficulty="3"),
    ]
    config = BuildConfig(techniques=("difficulty_ramp",), seed=0)  # difficulty_direction=None -> derive

    placement_early = Placement(persona="industry", region="western", career_stage="early",
                                  preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    ordered_early = apply(bank, labels, placement_early, config, {}, random.Random(1))
    assert [i.question.qid for i in ordered_early.items] == ["Q2", "Q3", "Q1"]  # easy_first

    placement_late = Placement(persona="industry", region="western", career_stage="late",
                                 preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    ordered_late = apply(bank, labels, placement_late, config, {}, random.Random(1))
    assert [i.question.qid for i in ordered_late.items] == ["Q1", "Q3", "Q2"]  # hard_first


def test_amendment_a_explicit_difficulty_direction_overrides_career_default():
    bank = _fake_bank([("Q1", "Mindsets"), ("Q2", "Mindsets")])
    labels = [
        LabelRow(qid="Q1", qhash="hash-Q1", dimension="Mindsets", subtopic="", difficulty="1"),
        LabelRow(qid="Q2", qhash="hash-Q2", dimension="Mindsets", subtopic="", difficulty="5"),
    ]
    # career_stage="late" would derive hard_first, but an explicit easy_first wins.
    config = BuildConfig(techniques=("difficulty_ramp",), seed=0, difficulty_direction="easy_first")
    placement_late = Placement(persona="industry", region="western", career_stage="late",
                                 preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    ordered = apply(bank, labels, placement_late, config, {}, random.Random(1))
    assert [i.question.qid for i in ordered.items] == ["Q1", "Q2"]


def test_amendment_a_career_stage_never_changes_delivered_content(sample_bank, sample_labels):
    config = BuildConfig(techniques=("dimension_blocks",), seed=0)
    placement_early = Placement(persona="industry", region="western", career_stage="early",
                                  preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    placement_late = Placement(persona="industry", region="western", career_stage="late",
                                 preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    ordered_early = apply(sample_bank, sample_labels, placement_early, config, {}, random.Random(1))
    ordered_late = apply(sample_bank, sample_labels, placement_late, config, {}, random.Random(1))
    stems_early = {i.question.qid: i.question.stem for i in ordered_early.items}
    stems_late = {i.question.qid: i.question.stem for i in ordered_late.items}
    assert stems_early == stems_late  # career changes presentation order only, never content


# ------------------------------------------------------- F7 (correctness, 2026-09-30)
def test_shuffle_actually_reorders_distractors_under_fixed_seed(sample_bank, sample_labels):
    # T2: a mutant that dropped the distractor-order shuffle (techniques.py's
    # `rng.shuffle(distractors)` inside assign_answer_positions) survived the
    # old suite — assert the distractor ORDER actually differs from the bank's
    # own source order for at least one question under a fixed seed.
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=("shuffle",), seed=0)
    seed_val = seed_int(sample_bank.sha, "L", "industry", "western", 0)
    ordered = apply(sample_bank, sample_labels, placement, config, {}, random.Random(seed_val))
    bank_by_qid = sample_bank.by_qid()
    any_distractor_reordered = False
    for item in ordered.items:
        original_distractors = bank_by_qid[item.question.qid].distractors
        delivered_distractors = tuple(t for l, t in item.options if l != item.correct_letter)
        if set(delivered_distractors) == set(original_distractors) and len(original_distractors) > 1:
            if delivered_distractors != original_distractors:
                any_distractor_reordered = True
                break
    assert any_distractor_reordered


def test_shuffle_actually_reorders_full_question_sequence(sample_bank, sample_labels):
    # T3: a mutant that dropped `rng.shuffle(ordered)` (the full-order shuffle
    # that runs when no ordering technique set `order_set`) survived — assert
    # the delivered qid SEQUENCE differs from the bank's own file order.
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=("shuffle",), seed=0)
    seed_val = seed_int(sample_bank.sha, "L", "industry", "western", 0)
    ordered = apply(sample_bank, sample_labels, placement, config, {}, random.Random(seed_val))
    delivered_order = [i.question.qid for i in ordered.items]
    bank_order = [q.qid for q in sample_bank.questions]
    assert delivered_order != bank_order


def test_dimension_blocks_shuffles_within_each_block(sample_bank, sample_labels):
    # T6: a mutant that dropped `rng.shuffle(block)` inside
    # apply_dimension_blocks survived — build with ONLY dimension_blocks (no
    # `shuffle`) and assert at least one multi-question dimension block is not
    # in the bank's own original relative order.
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=("dimension_blocks",), seed=0)
    seed_val = seed_int(sample_bank.sha, "L", "industry", "western", 0)
    ordered = apply(sample_bank, sample_labels, placement, config, {}, random.Random(seed_val))
    bank_order = [q.qid for q in sample_bank.questions]
    by_dim: dict = {}
    for item in ordered.items:
        by_dim.setdefault(item.question.dimension, []).append(item.question.qid)
    any_block_reordered = False
    for dim, qids in by_dim.items():
        original_relative_order = [qid for qid in bank_order if qid in qids]
        if len(qids) > 1 and qids != original_relative_order:
            any_block_reordered = True
            break
    assert any_block_reordered


def test_qhash_match_delivers_variant_normally(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    real_qhash = next(q.qhash for q in sample_bank.questions if q.qid == adaptable_qid)
    variants = {
        (adaptable_qid, "persona", "industry"): {
            "qhash": real_qhash, "stem": "RIGHT CONTENT", "correct": "A",
            "distractors": ["B", "C", "D"], "hint": "h", "change_note": "",
            "source": "llm", "review_status": "approved", "provenance_id": "p1",
        },
    }
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=(), seed=0)
    ordered = apply(sample_bank, sample_labels, placement, config, variants, random.Random(1))
    item = next(i for i in ordered.items if i.question.qid == adaptable_qid)
    assert item.source == "llm"
    assert item.question.stem == "RIGHT CONTENT"
    assert ordered.qhash_mismatches == ()


# --------------------------------------------------------------- R6 (round-2, 2026-09-30)
def test_qhash_missing_field_also_drops_variant(sample_bank, sample_labels):
    """R6: a variant record with NO `qhash` field at all used to bypass the F1
    guard entirely (`if record_qhash and ...` short-circuits to False, never
    comparing anything, when `record_qhash` is falsy) — only reachable via a
    hand-edited or foreign cache file, since every record the code itself
    writes always carries a qhash, but exactly the unverifiable case the
    guard exists for."""
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    variants = {
        (adaptable_qid, "persona", "industry"): {
            # no "qhash" key at all
            "stem": "HAND-EDITED CONTENT, NO QHASH", "correct": "A",
            "distractors": ["B", "C", "D"], "hint": "h", "change_note": "",
            "source": "llm", "review_status": "approved", "provenance_id": "p1",
        },
    }
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=(), seed=0)
    ordered = apply(sample_bank, sample_labels, placement, config, variants, random.Random(1))
    item = next(i for i in ordered.items if i.question.qid == adaptable_qid)
    assert item.source == "original"
    assert "HAND-EDITED" not in item.question.stem
    assert adaptable_qid in ordered.qhash_mismatches


# --------------------------------------------------------------- R3/R4 (round-2, 2026-09-30)
def test_stale_review_status_admitted_as_draft_under_include_unreviewed(sample_bank, sample_labels):
    """R3/R4: a "stale" variant (an approval that no longer matches the
    regenerated content) is gated exactly like "unreviewed" — admitted only
    under --include-unreviewed, and its TRUE status ("stale") is carried
    through to the delivered item, never silently reported as "approved"."""
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    real_qhash = next(q.qhash for q in sample_bank.questions if q.qid == adaptable_qid)
    variants = {
        (adaptable_qid, "persona", "industry"): {
            "qhash": real_qhash, "stem": "STALE CONTENT", "correct": "A",
            "distractors": ["B", "C", "D"], "hint": "h", "change_note": "",
            "source": "llm", "review_status": "stale", "provenance_id": "p1",
        },
    }
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    item_qid = adaptable_qid

    not_included = apply(sample_bank, sample_labels, placement,
                           BuildConfig(techniques=(), seed=0), variants, random.Random(1))
    item0 = next(i for i in not_included.items if i.question.qid == item_qid)
    assert item0.source == "original"  # not admitted without the flag

    included = apply(sample_bank, sample_labels, placement,
                       BuildConfig(techniques=(), seed=0, include_unreviewed=True),
                       variants, random.Random(1))
    item1 = next(i for i in included.items if i.question.qid == item_qid)
    assert item1.source == "llm"
    assert item1.review_status == "stale"  # never reported as "approved"


# -------------------------------------------------------------------------- R-20
def test_r20_identical_seed_gives_identical_bytes(sample_bank, sample_labels, tmp_path):
    # F17 (correctness, NIT, 2026-09-30 fix round): writing to the shared
    # system temp directory (tempfile.gettempdir()) instead of pytest's
    # per-test `tmp_path` risks collisions between parallel test runs/processes
    # sharing that one directory and leaves files behind after the run.
    from personalize.export import write_csv
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=("resource_match", "dimension_blocks", "shuffle"), seed=7)
    seed_val = seed_int(sample_bank.sha, "L", "industry", "western", 7)
    s1 = apply(sample_bank, sample_labels, placement, config, {}, random.Random(seed_val))
    s2 = apply(sample_bank, sample_labels, placement, config, {}, random.Random(seed_val))
    b1 = write_csv(s1, tmp_path / "does-not-matter-1.csv")
    b2 = write_csv(s2, tmp_path / "does-not-matter-2.csv")
    assert b1 == b2


# --------------------------------------------------------------- D1 (round-3, 2026-09-30)
def test_hand_edited_approved_cache_record_delivered_as_unreviewed_without_review_log(
    sample_bank, sample_labels, tmp_path,
):
    """D1 (MAJOR): end-to-end version of the `load_variants` guard in
    tests/test_variants.py -- a variant cache FILE ON DISK hand-edited (or
    produced by a foreign tool) to claim `"review_status": "approved"` must
    be delivered as `"unreviewed"` (gated by --include-unreviewed, DRAFT
    banner, excluded from an approved-only build) when `build` runs with NO
    --review-log at all. This is the real production path: `cli.cmd_build`
    calls `load_variants` directly and only calls `join_review_status` when
    --review-log is actually passed, so the real exposure is at the
    load_variants/apply() boundary exercised here, not inside some
    construct-a-dict-by-hand test shortcut."""
    from personalize.variants import load_variants, variant_path

    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    real_qhash = next(q.qhash for q in sample_bank.questions if q.qid == adaptable_qid)
    variants_dir = tmp_path / "variants"
    path = variant_path(variants_dir, "persona", "industry", adaptable_qid)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "qid": adaptable_qid, "qhash": real_qhash, "axis": "persona", "key": "industry",
        "stem": "HAND-EDITED, CLAIMS APPROVED", "correct": "A",
        "distractors": ["B", "C", "D"], "hint": "h", "change_note": "",
        "source": "llm", "review_status": "approved", "provenance_id": "p1",
    }), encoding="utf-8")

    variants = load_variants(variants_dir)  # no --review-log join at all
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")

    # Excluded from an approved-only build (no --include-unreviewed).
    strict = apply(sample_bank, sample_labels, placement,
                     BuildConfig(techniques=(), seed=0), variants, random.Random(1))
    strict_item = next(i for i in strict.items if i.question.qid == adaptable_qid)
    assert strict_item.source == "original"

    # Delivered only as "unreviewed" under --include-unreviewed -- never as
    # the hand-edited "approved" claim.
    draft = apply(sample_bank, sample_labels, placement,
                    BuildConfig(techniques=(), seed=0, include_unreviewed=True),
                    variants, random.Random(1))
    draft_item = next(i for i in draft.items if i.question.qid == adaptable_qid)
    assert draft_item.source == "llm"
    assert draft_item.review_status == "unreviewed"


# --------------------------------------------------------------- D4a/T5 (round-3, 2026-09-30)
def test_refused_or_errored_variant_never_delivered_at_build_time(sample_bank, sample_labels):
    """D4/T5 guard: techniques.py:192's `has_content` gate must block a cache
    record whose own generation call was refused, or came back missing/
    errored (_save_variant's meta-is-None branch), from ever being adopted
    at BUILD time -- even when every other gate (qhash match,
    --include-unreviewed) would otherwise admit it. Mutant T5
    (`has_content = True`) survived the round-2 suite because
    tests/test_variants.py's existing coverage
    (test_generate_variants_treats_errored_cache_as_missing_and_regenerates)
    only exercises the separate GENERATE-time cache-reuse gate, never this
    build-time one."""
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    real_qhash = next(q.qhash for q in sample_bank.questions if q.qid == adaptable_qid)
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=(), seed=0, include_unreviewed=True)

    refused_variants = {
        (adaptable_qid, "persona", "industry"): {
            "qhash": real_qhash,
            "stem": "REFUSED CONTENT SHOULD NEVER APPEAR", "correct": "A",
            "distractors": ["B", "C", "D"], "hint": "h", "change_note": "",
            "source": "llm", "review_status": "unreviewed", "provenance_id": "p1",
            "refused": True,
        },
    }
    ordered = apply(sample_bank, sample_labels, placement, config, refused_variants, random.Random(1))
    item = next(i for i in ordered.items if i.question.qid == adaptable_qid)
    assert item.source == "original"
    assert "REFUSED" not in item.question.stem

    errored_variants = {
        (adaptable_qid, "persona", "industry"): {
            "qhash": real_qhash,
            "stem": "ERRORED CONTENT SHOULD NEVER APPEAR", "correct": "A",
            "distractors": ["B", "C", "D"], "hint": "h", "change_note": "",
            "source": "llm", "review_status": "unreviewed", "provenance_id": "p1",
            "error": "batch_result_missing_or_errored",
        },
    }
    ordered2 = apply(sample_bank, sample_labels, placement, config, errored_variants, random.Random(1))
    item2 = next(i for i in ordered2.items if i.question.qid == adaptable_qid)
    assert item2.source == "original"
    assert "ERRORED" not in item2.question.stem


def test_r20_different_seed_gives_different_bytes(sample_bank, sample_labels, tmp_path):
    from personalize.export import write_csv
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config_a = BuildConfig(techniques=("shuffle",), seed=1)
    config_b = BuildConfig(techniques=("shuffle",), seed=2)
    seed_a = seed_int(sample_bank.sha, "L", "industry", "western", 1)
    seed_b = seed_int(sample_bank.sha, "L", "industry", "western", 2)
    s1 = apply(sample_bank, sample_labels, placement, config_a, {}, random.Random(seed_a))
    s2 = apply(sample_bank, sample_labels, placement, config_b, {}, random.Random(seed_b))
    b1 = write_csv(s1, tmp_path / "r20_a.csv")
    b2 = write_csv(s2, tmp_path / "r20_b.csv")
    assert b1 != b2
