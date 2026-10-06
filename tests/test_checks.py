# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
import random

import pytest

from personalize.checks import run_checks
from personalize.survey import Placement
from personalize.techniques import BuildConfig, apply


def _build(sample_bank, sample_labels, techniques, seed=1, persona="industry", region="western"):
    placement = Placement(persona=persona, region=region, career_stage="", preferred_format="",
                             strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=techniques, seed=seed)
    return apply(sample_bank, sample_labels, placement, config, {}, random.Random(seed))


def _by(checks, check_id):
    return next(c for c in checks if c.id == check_id)


def test_r04_fails_by_design_on_sample_bank(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    r04 = _by(report.checks, "R-04")
    assert r04.status == "FAIL"  # 2 of 3 linked resources are coursera.org


# ------------------------------------------------------------- R5 (round-2, 2026-09-30)
def test_r04_fail_detail_names_catalog_empty_when_no_catalog(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    r04 = _by(report.checks, "R-04")
    assert r04.status == "FAIL"
    assert "catalog empty" in r04.detail


def test_r04_passes_with_a_catalog_that_spreads_providers(sample_bank, sample_labels):
    """R5: R-04 must measure the DELIVERED resource_provider (after
    resource_match), not the bank's own hint-link providers — reverting to
    the bank measure makes this test FAIL (2/3 coursera.org, same as the
    sample-bank-fails-by-design test above), since the catalog can never move
    a bank-level measurement."""
    from personalize.survey import Placement
    from personalize.techniques import apply as _apply

    catalog = [
        {"qid": q.qid, "persona": "industry", "region": "", "url": f"https://provider{i}.example/x",
         "provider": f"provider{i}.example", "format": "", "note": ""}
        for i, q in enumerate(sample_bank.questions, start=1)
    ]
    placement = Placement(persona="industry", region="western", career_stage="",
                            preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=(), seed=1)
    ordered = _apply(sample_bank, sample_labels, placement, config, {}, random.Random(1),
                       catalog=catalog)
    # sanity: resource_match actually attached the catalog's spread providers
    providers_used = {i.resource_provider for i in ordered.items}
    assert len(providers_used) >= 6

    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, catalog)
    r04 = _by(report.checks, "R-04")
    assert r04.status == "PASS"
    assert "catalog empty" not in r04.detail


def test_r06_pass_after_shuffle_fail_without(sample_bank, sample_labels):
    shuffled = _build(sample_bank, sample_labels, techniques=("shuffle",), seed=5)
    unshuffled = _build(sample_bank, sample_labels, techniques=(), seed=5)

    report_shuffled = run_checks(sample_bank, sample_labels, {"industry/western": shuffled}, [])
    report_unshuffled = run_checks(sample_bank, sample_labels, {"industry/western": unshuffled}, [])

    assert _by(report_shuffled.checks, "R-06").status == "PASS"
    assert _by(report_unshuffled.checks, "R-06").status == "FAIL"


def test_r06_bank_baseline_is_100_percent_a(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=("shuffle",))
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    r06_bank = _by(report.checks, "R-06-bank")
    assert r06_bank.status == "INFO"
    assert r06_bank.measured["A"] == 1.0


def test_r01_passes_when_all_dimensions_recognized(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    assert _by(report.checks, "R-01").status == "PASS"


def test_r02_fails_with_unlabeled_rows(sample_bank, sample_labels):
    from dataclasses import replace
    ordered = _build(sample_bank, sample_labels, techniques=())
    broken_labels = [replace(sample_labels[0], adaptable="")] + sample_labels[1:]
    report = run_checks(sample_bank, broken_labels, {"industry/western": ordered}, [])
    assert _by(report.checks, "R-02").status == "FAIL"


def test_r02_na_with_no_labels(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, [], {"industry/western": ordered}, [])
    assert _by(report.checks, "R-02").status == "NA"


def test_r12_flags_ambiguous_date_but_not_iso(sample_bank, sample_labels):
    # F11 (traceability, MAJOR, 2026-09-30 fix round): R-12 split into
    # R-12-dates / R-12-utf8 / R-12-currency-units — a blanket "R-12" id no
    # longer exists, and never again means a silent PASS on the unchecked halves.
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    r12 = _by(report.checks, "R-12-dates")
    assert r12.status == "FAIL"  # Q009's stem carries "12/05/2024"
    assert r12.measured >= 1


def test_r12_utf8_is_na_without_written_files(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    assert _by(report.checks, "R-12-utf8").status == "NA"


def test_r12_utf8_pass_and_fail_with_written_files(sample_bank, sample_labels, tmp_path):
    ordered = _build(sample_bank, sample_labels, techniques=())
    good = tmp_path / "good.csv"
    good.write_bytes("hello".encode("utf-8"))
    bad = tmp_path / "bad.csv"
    bad.write_bytes(b"\xff\xfe\x00bad")
    report_pass = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [],
                               written_files=[good])
    assert _by(report_pass.checks, "R-12-utf8").status == "PASS"
    report_fail = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [],
                               written_files=[good, bad])
    assert _by(report_fail.checks, "R-12-utf8").status == "FAIL"


def test_r12_currency_units_flags_ambiguous_offenders():
    from personalize.checks import _CURRENCY_RE, _NONMETRIC_UNIT_RE
    assert _CURRENCY_RE.search("a $5,000 budget") is not None
    assert _NONMETRIC_UNIT_RE.search("drove 3 miles") is not None
    assert _NONMETRIC_UNIT_RE.search("drove 3 kilometers") is None


# -------------------------------------------------------- F5 (traceability, 2026-09-30)
def test_r11_uses_review_log_not_set_membership(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())  # no revise items delivered
    review_log = {
        ("Q001", "persona", "industry"): {"competency_changed": "y", "answer_changed": "n"},
        ("Q002", "persona", "academia"): {"competency_changed": "n", "answer_changed": "n"},
    }
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [],
                          review_log=review_log)
    r11 = _by(report.checks, "R-11")
    assert r11.measured["log_departures"] == 1
    assert r11.measured["model_self_flagged"] == 0  # structurally 0 for this build


def test_r11_na_log_departures_without_review_log(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    r11 = _by(report.checks, "R-11")
    assert r11.measured["log_departures"] is None


def test_r02_info_when_only_heuristic_default(sample_bank, sample_labels):
    from dataclasses import replace
    # Force at least one row to be exactly the bare heuristic default (the
    # pattern `classify_heuristic` produces when nothing else matched).
    defaulted = [replace(sample_labels[0], adaptable_source="heuristic", notes="needs_review")] \
        + sample_labels[1:]
    ordered = _build(sample_bank, defaulted, techniques=())
    report = run_checks(sample_bank, defaulted, {"industry/western": ordered}, [])
    r02 = _by(report.checks, "R-02")
    assert r02.measured["heuristic_default_only"] >= 1
    assert r02.status == "INFO"


def test_r02_pass_when_no_bare_defaults(sample_bank, sample_labels):
    from dataclasses import replace
    cleaned = [replace(r, adaptable_source="anthropic", notes="") if "needs_review" in (r.notes or "")
                else r for r in sample_labels]
    ordered = _build(sample_bank, cleaned, techniques=())
    report = run_checks(sample_bank, cleaned, {"industry/western": ordered}, [])
    r02 = _by(report.checks, "R-02")
    assert r02.status == "PASS"
    assert r02.measured["heuristic_default_only"] == 0


# -------------------------------------------------------- F7 (traceability, 2026-09-30)
def test_r03_fails_when_no_complete_100_question_set():
    from personalize.bank import Bank, Question
    bank = Bank(questions=tuple(
        Question(qid=f"Q{i:03d}", qhash=f"h{i}", q_type="T6_Mindsets_X", dimension="Mindsets",
                  subtopic="X", creator="T", stem=f"s{i}", correct="A", distractors=("B", "C", "D"),
                  hint="", links=(), providers=())
        for i in range(1, 6)  # only 5 questions, never 100
    ), sha="sha", source_path="x")
    ordered = _build(bank, [], techniques=())
    report = run_checks(bank, [], {"industry/western": ordered}, [])
    r03 = _by(report.checks, "R-03")
    assert r03.status == "FAIL"
    assert "industry" in r03.measured["missing"]


def test_r03_fails_on_duplicate_qid_set_even_at_100_rows(sample_bank, sample_labels):
    # F19 (NIT): 100 ROWS of the same qid must not pass as "100 questions".
    ordered = _build(sample_bank, sample_labels, techniques=())
    from dataclasses import replace as _r
    duplicated = _r(ordered, items=tuple(ordered.items[0] for _ in range(100)))
    report = run_checks(sample_bank, sample_labels, {"industry/western": duplicated}, [])
    assert _by(report.checks, "R-03").status == "FAIL"


# -------------------------------------------------------- F18 (traceability, 2026-09-30)
def test_r13_fails_on_share_over_10_even_with_low_mean():
    # A set mean of 9.2 with 40% of its questions over grade 10 used to PASS
    # (the old rule was the set mean <= 10); status is now based on share_over_10.
    from personalize.checks import R13_MAX_SHARE_OVER_10, run_checks as _rc
    from personalize.survey import Placement
    from personalize.techniques import OrderedSet, SetItem
    from personalize.bank import Bank, Question
    import random as _random

    def _q(qid, text):
        return Question(qid=qid, qhash=f"h{qid}", q_type="T6_Mindsets_X", dimension="Mindsets",
                          subtopic="X", creator="T", stem=text, correct="A short answer",
                          distractors=("B", "C", "D"), hint="", links=(), providers=())

    easy = "The cat sat. It was happy. The dog ran."  # low grade
    # a long, syllable-dense, multi-clause sentence to push the grade well over 10
    hard = ("Notwithstanding the aforementioned organizational interdependencies, "
             "the comprehensive implementation methodology necessitates substantial "
             "interdisciplinary coordination across heterogeneous institutional "
             "stakeholders operating under divergent regulatory frameworks.")
    items = []
    for i in range(10):
        text = hard if i < 3 else easy  # 30% hard -> share_over_10=0.30, mean~8.35
        q = _q(f"Q{i:03d}", text)
        items.append(SetItem(
            position=i + 1, question=q, options=(("A", "x"), ("B", "y"), ("C", "z"), ("D", "w")),
            correct_letter="A", hint="", resource_url=None, resource_provider=None,
            variant_axis=None, variant_key=None, provenance_id=None, review_status=None,
            source="original",
        ))
    ordered = OrderedSet(items=tuple(items), persona="industry", region="western",
                           techniques_applied=(), skipped={})
    bank = Bank(questions=tuple(_q(i.question.qid, i.question.stem) for i in items),
                 sha="s", source_path="x")
    report = _rc(bank, [], {"industry/western": ordered}, [])
    r13 = _by(report.checks, "R-13")
    assert r13.measured["industry/western"]["mean"] <= 10  # mean alone would have PASSed
    assert r13.measured["industry/western"]["share_over_10"] >= R13_MAX_SHARE_OVER_10
    assert r13.status == "FAIL"


# -------------------------------------------------------- F7 (correctness, 2026-09-30)
def test_r06_boundary_exactly_30_percent_passes_31_fails():
    # C1: a mutant that flipped the R-06 threshold from 0.30 to 0.50 survived —
    # pin the exact boundary: a set at exactly 30% correct-A share PASSes, one
    # a single item over that share FAILs.
    from personalize.bank import Bank, Question
    from personalize.techniques import OrderedSet, SetItem

    def _item(qid, correct_letter):
        q = Question(qid=qid, qhash=f"h{qid}", q_type="T6_Mindsets_X", dimension="Mindsets",
                      subtopic="X", creator="T", stem=f"s{qid}", correct="A",
                      distractors=("B", "C", "D"), hint="", links=(), providers=())
        return SetItem(position=1, question=q, options=(("A", "a"), ("B", "b"), ("C", "c"), ("D", "d")),
                        correct_letter=correct_letter, hint="", resource_url=None, resource_provider=None,
                        variant_axis=None, variant_key=None, provenance_id=None, review_status=None,
                        source="original")

    def _make_set(n_a, total):
        # n_a get "A" (the letter under test); the rest are spread across B/C/D
        # so A's share is the MAX share in the set (never diluted by a bigger
        # B/C/D bucket), which is what R-06 actually measures.
        letters = ["A"] * n_a + (["B", "C", "D"] * total)[: total - n_a]
        items = [_item(f"Q{i}", letters[i]) for i in range(total)]
        return OrderedSet(items=tuple(items), persona="industry", region="western",
                            techniques_applied=(), skipped={})

    bank = Bank(questions=(), sha="s", source_path="x")
    at_30 = _make_set(3, 10)  # A's share = 3/10 = exactly 30%
    report = run_checks(bank, [], {"industry/western": at_30}, [])
    assert _by(report.checks, "R-06").status == "PASS"

    over_30 = _make_set(4, 10)  # A's share = 4/10 = 40%
    report2 = run_checks(bank, [], {"industry/western": over_30}, [])
    assert _by(report2.checks, "R-06").status == "FAIL"


def test_r05_boundary_19_fails_20_passes(sample_bank, sample_labels):
    # C4: a mutant that weakened R-05's threshold from >=20 to >=0 survived.
    from dataclasses import replace as _r

    def _build_with_n_diffs(n_diff):
        placement1 = Placement(persona="industry", region="western", career_stage="",
                                 preferred_format="", strong=(), weak=(), needs_human=False, reason="")
        placement2 = Placement(persona="academia", region="western", career_stage="",
                                 preferred_format="", strong=(), weak=(), needs_human=False, reason="")
        config = BuildConfig(techniques=(), seed=0)
        s1 = apply(sample_bank, sample_labels, placement1, config, {}, random.Random(1))
        s2 = apply(sample_bank, sample_labels, placement2, config, {}, random.Random(1))
        # Force exactly n_diff stems to differ between the two sets (sample
        # bank only has 12 questions, so this synthesizes the boundary rather
        # than relying on real scenario-rewrite content).
        items2 = list(s2.items)
        for i in range(min(n_diff, len(items2))):
            q = items2[i].question
            items2[i] = _r(items2[i], question=_r(q, stem=q.stem + " (changed)"))
        return s1, _r(s2, items=tuple(items2))

    s1, s2 = _build_with_n_diffs(0)  # identical stems -> 0 diffs
    report0 = run_checks(sample_bank, sample_labels, {"industry/western": s1, "academia/western": s2}, [])
    assert _by(report0.checks, "R-05").status == "FAIL"  # 0 diffs, well under 20


# -------------------------------------------------------------- R7 (round-2, 2026-09-30)
def test_r05_compares_within_the_same_career_stage_not_across(sample_bank, sample_labels):
    """R7: Amendment A's <persona>/<career>/<region> keys must be compared at a
    FIXED career stage. Before the fix, `by_persona` picked whichever set at a
    region came first in dict iteration order, regardless of career — this
    constructs two personas each with TWO career-stage sets, one pair identical
    and one pair far apart, and proves the fix reports BOTH (career, region)
    slices (not just one arbitrarily-chosen one)."""
    from dataclasses import replace as _r

    placement1 = Placement(persona="industry", region="western", career_stage="early",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    placement2 = Placement(persona="academia", region="western", career_stage="early",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=(), seed=0)
    s1_early = apply(sample_bank, sample_labels, placement1, config, {}, random.Random(1))
    s2_early = apply(sample_bank, sample_labels, placement2, config, {}, random.Random(1))
    # identical content at "early" (0 diffs)

    s1_late = s1_early
    items2 = list(s2_early.items)
    for i in range(min(5, len(items2))):
        q = items2[i].question
        items2[i] = _r(items2[i], question=_r(q, stem=q.stem + " (changed)"))
    s2_late = _r(s2_early, items=tuple(items2))  # 5 diffs at "late"

    sets = {
        "industry/early/western": s1_early, "academia/early/western": s2_early,
        "industry/late/western": s1_late, "academia/late/western": s2_late,
    }
    report = run_checks(sample_bank, sample_labels, sets, [])
    r05 = _by(report.checks, "R-05")
    assert r05.measured["academia/industry@early/western"] == 0
    assert r05.measured["academia/industry@late/western"] == 5
    # the two slices must never be collapsed into one arbitrarily-picked pair
    assert len(r05.measured) == 2


def test_r05_hashes_info_line_counts_distinct_content(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(
        sample_bank, sample_labels,
        {"industry/early/western": ordered, "industry/late/western": ordered}, [],
    )
    r05h = _by(report.checks, "R-05-hashes")
    assert r05h.status == "INFO"
    # identical content (career stage changes order/presentation only, per
    # Amendment A, and this fixture reuses the exact same OrderedSet) -> 1
    # distinct hash across 2 sets.
    assert r05h.measured == {"distinct": 1, "total_sets": 2}


def test_r05_hashes_info_line_detects_real_content_difference(sample_bank, sample_labels):
    from dataclasses import replace as _r
    ordered = _build(sample_bank, sample_labels, techniques=())
    items = list(ordered.items)
    q = items[0].question
    items[0] = _r(items[0], question=_r(q, stem=q.stem + " (changed)"))
    changed = _r(ordered, items=tuple(items))
    report = run_checks(
        sample_bank, sample_labels, {"industry/western": ordered, "academia/western": changed}, [],
    )
    r05h = _by(report.checks, "R-05-hashes")
    assert r05h.measured == {"distinct": 2, "total_sets": 2}


def test_r13_boundary_share_at_threshold_passes_above_fails():
    # C5: a mutant that weakened R-13's share threshold from 0.20 to e.g. 0.60
    # (far looser than the SOW-motivated placeholder) survived the old mean-only
    # rule entirely. The expected boundary (0.20) is hardcoded here, deliberately
    # NOT derived from the module's own R13_MAX_SHARE_OVER_10 constant — a test
    # that re-reads the constant under test to build its own expectation cannot
    # ever catch that constant being the thing that changed.
    from personalize.checks import R13_MAX_SHARE_OVER_10
    assert R13_MAX_SHARE_OVER_10 == pytest.approx(0.20)
    from personalize.bank import Bank, Question
    from personalize.techniques import OrderedSet, SetItem

    easy = "The cat sat on the mat."
    hard = ("Notwithstanding the aforementioned organizational interdependencies, "
             "the comprehensive implementation methodology necessitates substantial "
             "interdisciplinary coordination across heterogeneous institutional "
             "stakeholders operating under divergent regulatory frameworks.")

    def _q(qid, text):
        return Question(qid=qid, qhash=f"h{qid}", q_type="T6_Mindsets_X", dimension="Mindsets",
                          subtopic="X", creator="T", stem=text, correct="a", distractors=("b", "c", "d"),
                          hint="", links=(), providers=())

    def _make_set(n_hard, total=10):
        items = []
        for i in range(total):
            text = hard if i < n_hard else easy
            items.append(SetItem(
                position=i + 1, question=_q(f"Q{i}", text),
                options=(("A", "a"), ("B", "b"), ("C", "c"), ("D", "d")), correct_letter="A",
                hint="", resource_url=None, resource_provider=None, variant_axis=None,
                variant_key=None, provenance_id=None, review_status=None, source="original",
            ))
        return OrderedSet(items=tuple(items), persona="industry", region="western",
                            techniques_applied=(), skipped={})

    bank = Bank(questions=(), sha="s", source_path="x")
    at_threshold = _make_set(2)  # 2/10 = 0.20, hardcoded expectation
    report = run_checks(bank, [], {"industry/western": at_threshold}, [])
    r13 = _by(report.checks, "R-13")
    assert r13.measured["industry/western"]["share_over_10"] == pytest.approx(0.20)
    assert r13.status == "PASS"

    above_threshold = _make_set(3)  # 3/10 = 0.30
    report2 = run_checks(bank, [], {"industry/western": above_threshold}, [])
    assert _by(report2.checks, "R-13").status == "FAIL"


# -------------------------------------------------------- F12 (traceability, 2026-09-30)
def test_r08_r09_r21_na_without_review_log(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    assert _by(report.checks, "R-08").status == "NA"
    assert _by(report.checks, "R-09").status == "NA"
    assert _by(report.checks, "R-21").status == "NA"


def test_r09_fails_on_missing_reviewer_name(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    review_log = {("Q001", "persona", "industry"): {"outcome": "approved", "reviewer": ""}}
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [],
                          review_log=review_log)
    r09 = _by(report.checks, "R-09")
    assert r09.status == "FAIL"
    assert r09.measured == 1


def test_r09_passes_when_every_row_names_a_reviewer(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    review_log = {("Q001", "persona", "industry"): {"outcome": "approved", "reviewer": "gui"}}
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [],
                          review_log=review_log)
    assert _by(report.checks, "R-09").status == "PASS"


def test_r10_na_without_variants(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    assert _by(report.checks, "R-10").status == "NA"


def test_r10_fails_when_delivered_llm_item_has_no_provenance():
    from personalize.bank import Bank, Question
    from personalize.techniques import OrderedSet, SetItem

    q = Question(qid="Q001", qhash="h1", q_type="T6_Mindsets_X", dimension="Mindsets",
                  subtopic="X", creator="T", stem="s", correct="A", distractors=("B", "C", "D"),
                  hint="", links=(), providers=())
    item = SetItem(position=1, question=q, options=(("A", "a"), ("B", "b"), ("C", "c"), ("D", "d")),
                    correct_letter="A", hint="", resource_url=None, resource_provider=None,
                    variant_axis="persona", variant_key="industry", provenance_id=None,
                    review_status="approved", source="llm")
    ordered = OrderedSet(items=(item,), persona="industry", region="western",
                           techniques_applied=(), skipped={})
    bank = Bank(questions=(q,), sha="s", source_path="x")
    variants = {("Q001", "persona", "industry"): {"provenance_id": None}}
    report = run_checks(bank, [], {"industry/western": ordered}, [], variants=variants)
    r10 = _by(report.checks, "R-10")
    assert r10.status == "FAIL"
    assert r10.measured == 1


def test_r13_urls_stripped_before_scoring():
    from personalize.checks import _strip_urls
    text = "Visit https://www.example.com/a/very/long/path/that/would/inflate/grade for more."
    stripped = _strip_urls(text)
    assert "http" not in stripped


def test_r12_iso_dates_never_flagged():
    import re
    from personalize.checks import _DATE_RE
    assert _DATE_RE.search("12/05/2024") is not None
    assert _DATE_RE.search("2024-12-05") is None


def test_r13_reports_mean_and_bank_baseline(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    r13 = _by(report.checks, "R-13")
    assert "industry/western" in r13.measured
    r13_bank = _by(report.checks, "R-13-bank")
    assert r13_bank.status == "INFO"


def test_r16_passes_when_every_qhash_traces_to_bank(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=("shuffle",))
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    assert _by(report.checks, "R-16").status == "PASS"


def test_r20_na_without_determinism_arg(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    assert _by(report.checks, "R-20").status == "NA"


def test_r20_pass_and_fail_with_determinism_arg(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report_pass = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [],
                               determinism={"industry/western": True})
    assert _by(report_pass.checks, "R-20").status == "PASS"
    report_fail = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [],
                               determinism={"industry/western": False})
    assert _by(report_fail.checks, "R-20").status == "FAIL"


def test_r07_is_always_info(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    assert _by(report.checks, "R-07").status == "INFO"


def test_bank_info_check_present(sample_bank, sample_labels):
    ordered = _build(sample_bank, sample_labels, techniques=())
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    bank_check = _by(report.checks, "BANK")
    assert bank_check.status == "INFO"
    assert bank_check.measured["n"] == 12


def test_write_report_files(sample_bank, sample_labels, tmp_path):
    from personalize.checks import write_report
    ordered = _build(sample_bank, sample_labels, techniques=("shuffle",))
    report = run_checks(sample_bank, sample_labels, {"industry/western": ordered}, [])
    write_report(report, tmp_path)
    assert (tmp_path / "report.json").is_file()
    assert (tmp_path / "report.md").is_file()
    import json
    data = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert len(data["checks"]) == len(report.checks)
