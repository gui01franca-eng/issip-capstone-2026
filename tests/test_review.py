# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
import csv
import json

from personalize.review import (
    LOG_COLUMNS, PERSONA_KEYS, REGION_KEYS, kpi, make_batches, read_log, write_batches,
)


def _variant_record(stem_tag, source="llm", review_status="unreviewed"):
    return {
        "stem": f"[{stem_tag}] stem", "correct": "A", "distractors": ["B", "C", "D"],
        "hint": "h", "change_note": "", "competency_unchanged": True,
        "correct_answer_unchanged": True, "source": source, "review_status": review_status,
        "provenance_id": f"prov-{stem_tag}", "refused": False,
    }


def _build_variants(adaptable_qid, cultures_qid):
    variants = {}
    for p in PERSONA_KEYS:
        variants[(adaptable_qid, "persona", p)] = _variant_record(p)
    for r in REGION_KEYS:
        variants[(cultures_qid, "region", r)] = _variant_record(r)
    return variants


def test_make_batches_one_per_question_with_variants(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    variants = _build_variants(adaptable_qid, cultures_qid)

    batches = make_batches(sample_bank, sample_labels, variants)
    assert len(batches) == 2
    by_qid = {b.qid: b for b in batches}
    assert len(by_qid[adaptable_qid].entries) == 3
    assert by_qid[adaptable_qid].axis == "persona"
    assert len(by_qid[cultures_qid].entries) == 6
    assert by_qid[cultures_qid].axis == "region"


def test_write_batches_and_key_json_round_trip(sample_bank, sample_labels, tmp_path):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    variants = _build_variants(adaptable_qid, cultures_qid)
    batches = make_batches(sample_bank, sample_labels, variants)

    rows = write_batches(batches, tmp_path)
    assert len(rows) == 3 + 6  # one rating-sheet row per variant across both batches

    key_path = tmp_path / "batches" / f"{adaptable_qid}.key.json"
    assert key_path.is_file()
    key_map = json.loads(key_path.read_text(encoding="utf-8"))
    assert set(key_map.keys()) == {"A", "B", "C"}
    # the mapping round-trips to real (axis, key) pairs that were in the batch
    mapped_keys = {(v["axis"], v["key"]) for v in key_map.values()}
    assert mapped_keys == {("persona", p) for p in PERSONA_KEYS}

    md_path = tmp_path / "batches" / f"{adaptable_qid}.md"
    assert md_path.is_file()
    md_text = md_path.read_text(encoding="utf-8")
    assert "## Original" in md_text
    assert "## Variant A" in md_text

    rating_path = tmp_path / "rating-sheet.csv"
    assert rating_path.is_file()
    log_path = tmp_path / "log.csv"
    assert log_path.is_file()
    assert log_path.read_text(encoding="utf-8").strip().split(",") == list(LOG_COLUMNS)


# --------------------------------------------------------------- D4c/V3 (round-3, 2026-09-30)
def test_rating_sheet_variant_sha_column_has_correct_values(sample_bank, sample_labels, tmp_path):
    """D4/V3 guard: the rating sheet's `variant_sha` column (review.py:134)
    is the only place a human reviewer can copy `variant_sha` from into
    review/log.csv -- the exact binding `resolve_review_status` depends on
    for every "approved" outcome. Mutant V3 (blanking the written
    `variant_sha` to `""`) survived the round-2 suite because
    test_write_batches_and_key_json_round_trip only asserted the column
    EXISTS (row count, header), never that its VALUES are the record's real
    computed sha."""
    from personalize.variants import compute_variant_sha

    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    variants = _build_variants(adaptable_qid, cultures_qid)
    batches = make_batches(sample_bank, sample_labels, variants)
    write_batches(batches, tmp_path)

    rating_path = tmp_path / "rating-sheet.csv"
    with open(rating_path, "r", encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    header, data_rows = rows[0], rows[1:]
    assert "variant_sha" in header
    assert data_rows  # at least one row was written

    by_key = {}
    for p in PERSONA_KEYS:
        by_key[(adaptable_qid, "persona", p)] = variants[(adaptable_qid, "persona", p)]
    for r in REGION_KEYS:
        by_key[(cultures_qid, "region", r)] = variants[(cultures_qid, "region", r)]

    sha_idx = header.index("variant_sha")
    qid_idx, axis_idx, key_idx = header.index("qid"), header.index("axis"), header.index("key")
    prov_idx = header.index("provenance_id")
    for row in data_rows:
        rec = by_key[(row[qid_idx], row[axis_idx], row[key_idx])]
        expected_sha = compute_variant_sha(rec)
        assert row[sha_idx] == expected_sha
        assert row[sha_idx] != ""
        assert row[prov_idx] == rec["provenance_id"]


def test_ensure_log_header_does_not_clobber_existing_log(tmp_path):
    from personalize.review import ensure_log_header
    log_path = tmp_path / "log.csv"
    log_path.write_text(
        ",".join(LOG_COLUMNS) + "\nB-Q001,Q001,persona,industry,prov-1,,gui,2026-09-30,approved,n,n,\n",
        encoding="utf-8",
    )
    ensure_log_header(log_path)
    text = log_path.read_text(encoding="utf-8")
    assert text.count("B-Q001") == 1  # untouched, not duplicated


def test_read_log_latest_row_wins(tmp_path):
    # F3 (traceability, BLOCKER, 2026-09-30 fix round): read_log now returns the
    # full row (dict), not just the outcome string — the KPI gate needs
    # competency_changed/answer_changed/reviewer, which a bare string discards.
    log_path = tmp_path / "log.csv"
    log_path.write_text(
        ",".join(LOG_COLUMNS) + "\n"
        "B-Q001,Q001,persona,industry,prov-1,,gui,2026-09-30,revise,y,n,first pass\n"
        "B-Q001,Q001,persona,industry,prov-1,,gui,2026-10-01,approved,n,n,second pass\n",
        encoding="utf-8",
    )
    log = read_log(log_path)
    row = log[("Q001", "persona", "industry")]
    assert row["outcome"] == "approved"
    assert row["competency_changed"] == "n"
    assert row["reviewer"] == "gui"
    assert row["provenance_id"] == "prov-1"


def test_read_log_handles_bom_prefixed_file(tmp_path):
    # F5 (correctness, MAJOR, 2026-09-30 fix round): a log re-saved by Excel as
    # "CSV UTF-8" carries a BOM; utf-8 decoding (not utf-8-sig) would land it on the
    # first header name ("﻿batch_id"), making every DictReader row key wrong and
    # the real batch_id column vanish, silently dropping every row from the gate.
    log_path = tmp_path / "log.csv"
    log_path.write_bytes(
        ("﻿" + ",".join(LOG_COLUMNS) + "\n"
         "B-Q001,Q001,persona,industry,prov-1,,gui,2026-09-30,approved,n,n,\n").encode("utf-8")
    )
    log = read_log(log_path)
    assert ("Q001", "persona", "industry") in log
    row = log[("Q001", "persona", "industry")]
    assert row["batch_id"] == "B-Q001"
    assert row["outcome"] == "approved"


def test_read_log_outcomes_backcompat(tmp_path):
    from personalize.review import read_log_outcomes
    log_path = tmp_path / "log.csv"
    log_path.write_text(
        ",".join(LOG_COLUMNS) + "\n"
        "B-Q001,Q001,persona,industry,prov-1,,gui,2026-10-01,approved,n,n,\n",
        encoding="utf-8",
    )
    assert read_log_outcomes(log_path) == {("Q001", "persona", "industry"): "approved"}


# -------------------------------------------------------------------------- KPI
def _clean_row(outcome="approved", reviewer="gui"):
    return {"outcome": outcome, "reviewer": reviewer, "competency_changed": "n",
             "answer_changed": "n", "provenance_id": ""}


def test_kpi_zero_with_empty_log(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    variants = _build_variants(adaptable_qid, cultures_qid)
    result = kpi(sample_labels, variants, {})
    assert result["scenario_coverage"] == 0.0
    assert result["batches_pending"] == result["total_batches"] == 2


def test_kpi_full_approval_gives_coverage_1(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    variants = _build_variants(adaptable_qid, cultures_qid)
    log = {}
    for p in PERSONA_KEYS:
        log[(adaptable_qid, "persona", p)] = _clean_row()
    for r in REGION_KEYS:
        log[(cultures_qid, "region", r)] = _clean_row()
    expected_total = sum(1 for r in sample_labels
                          if r.effective_adaptable() == "adaptable" and r.dimension != "Cultures")
    expected_cultures_total = sum(1 for r in sample_labels if r.dimension == "Cultures")
    result = kpi(sample_labels, variants, log)
    assert result["scenario_covered"] == 1
    assert result["scenario_total"] == expected_total
    assert result["regional_covered"] == 1
    assert result["regional_total"] == expected_cultures_total
    assert result["batches_pending"] == 0


def test_kpi_partial_approval_not_counted_as_covered(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    variants = _build_variants(adaptable_qid, cultures_qid)
    log = {(adaptable_qid, "persona", "industry"): _clean_row()}  # only 1 of 3 personas
    result = kpi(sample_labels, variants, log)
    assert result["scenario_covered"] == 0
    assert result["batches_pending"] == 2  # neither batch is fully resolved


# -------------------------------------------------------- F3 (traceability, 2026-09-30)
def test_kpi_approval_with_no_reviewer_not_counted(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    variants = _build_variants(adaptable_qid, cultures_qid)
    log = {(adaptable_qid, "persona", p): _clean_row(reviewer="") for p in PERSONA_KEYS}
    result = kpi(sample_labels, variants, log)
    assert result["scenario_covered"] == 0


def test_kpi_approval_with_competency_changed_not_counted(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    variants = _build_variants(adaptable_qid, cultures_qid)
    log = {}
    for p in PERSONA_KEYS:
        row = _clean_row()
        row["competency_changed"] = "y"
        log[(adaptable_qid, "persona", p)] = row
    result = kpi(sample_labels, variants, log)
    assert result["scenario_covered"] == 0


def test_kpi_approval_with_answer_changed_not_counted(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    variants = _build_variants(adaptable_qid, cultures_qid)
    log = {}
    for p in PERSONA_KEYS:
        row = _clean_row()
        row["answer_changed"] = "y"
        log[(adaptable_qid, "persona", p)] = row
    result = kpi(sample_labels, variants, log)
    assert result["scenario_covered"] == 0


# --------------------------------------------------------------- R3 (round-2, 2026-09-30)
def test_kpi_approve_then_regenerate_variant_drops_coverage(sample_bank, sample_labels):
    """R3's own worked example: a full, clean approval, bound by provenance_id
    AND variant_sha, stops counting toward the KPI the moment the underlying
    variant content is regenerated — the approval goes "stale", not
    "approved", and batches_pending counts it as still-pending work."""
    from personalize.variants import compute_variant_sha

    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    variants = _build_variants(adaptable_qid, cultures_qid)
    log = {}
    for p in PERSONA_KEYS:
        rec = variants[(adaptable_qid, "persona", p)]
        row = _clean_row()
        row["provenance_id"] = rec["provenance_id"]
        row["variant_sha"] = compute_variant_sha(rec)
        log[(adaptable_qid, "persona", p)] = row
    for r in REGION_KEYS:
        rec = variants[(cultures_qid, "region", r)]
        row = _clean_row()
        row["provenance_id"] = rec["provenance_id"]
        row["variant_sha"] = compute_variant_sha(rec)
        log[(cultures_qid, "region", r)] = row

    result_before = kpi(sample_labels, variants, log)
    assert result_before["scenario_covered"] == 1
    assert result_before["regional_covered"] == 1
    assert result_before["batches_pending"] == 0

    # Regenerate ONE persona variant's content under the SAME slot (and even
    # the same provenance_id, to prove variant_sha alone is enough to catch
    # it — provenance_id reuse after a regenerate would be unusual, but the
    # text itself is what actually changed).
    regenerated = dict(variants)
    old = regenerated[(adaptable_qid, "persona", "industry")]
    regenerated[(adaptable_qid, "persona", "industry")] = {**old, "stem": old["stem"] + " v2"}

    result_after = kpi(sample_labels, regenerated, log)
    assert result_after["scenario_covered"] == 0
    assert result_after["batches_pending"] == 1


def test_kpi_refused_variant_not_counted_even_if_approved(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    variants = _build_variants(adaptable_qid, cultures_qid)
    for p in PERSONA_KEYS:
        variants[(adaptable_qid, "persona", p)]["refused"] = True
    log = {(adaptable_qid, "persona", p): _clean_row() for p in PERSONA_KEYS}
    result = kpi(sample_labels, variants, log)
    assert result["scenario_covered"] == 0


def test_kpi_realistic_drift_log_gives_zero_not_six_of_six(sample_bank, sample_labels):
    # Regression for the probe that motivated F3: every persona row approved with
    # competency_changed=y and answer_changed=y must give coverage 0, not "6/6".
    adaptable_qids = [r.qid for r in sample_labels
                       if r.effective_adaptable() == "adaptable" and r.dimension != "Cultures"]
    cultures_qids = [r.qid for r in sample_labels if r.dimension == "Cultures"]
    variants = {}
    log = {}
    for qid in adaptable_qids:
        for p in PERSONA_KEYS:
            variants[(qid, "persona", p)] = _build_variants(qid, cultures_qids[0])[(qid, "persona", p)]
            row = _clean_row()
            row["competency_changed"] = "y"
            row["answer_changed"] = "y"
            log[(qid, "persona", p)] = row
    for qid in cultures_qids:
        for r in REGION_KEYS:
            variants[(qid, "region", r)] = _build_variants(adaptable_qids[0], qid)[(qid, "region", r)]
            row = _clean_row()
            row["competency_changed"] = "y"
            row["answer_changed"] = "y"
            log[(qid, "region", r)] = row
    result = kpi(sample_labels, variants, log)
    assert result["scenario_covered"] == 0
    assert result["regional_covered"] == 0


def test_kpi_stem_diff_check_with_bank_excludes_identical_text(sample_bank, sample_labels):
    adaptable_qid = next(r.qid for r in sample_labels if r.effective_adaptable() == "adaptable")
    cultures_qid = next(q.qid for q in sample_bank.questions if q.dimension == "Cultures")
    original_stem = next(q.stem for q in sample_bank.questions if q.qid == adaptable_qid)
    variants = _build_variants(adaptable_qid, cultures_qid)
    for p in PERSONA_KEYS:
        variants[(adaptable_qid, "persona", p)]["stem"] = original_stem  # never actually rewritten
    log = {(adaptable_qid, "persona", p): _clean_row() for p in PERSONA_KEYS}
    result = kpi(sample_labels, variants, log, bank=sample_bank)
    assert result["scenario_covered"] == 0
    # Without a bank, the stem-diff sub-check is skipped (documented limitation).
    result_no_bank = kpi(sample_labels, variants, log)
    assert result_no_bank["scenario_covered"] == 1


def test_kpi_r11_departures_counted():
    variants = {
        ("Q001", "persona", "industry"): {"competency_unchanged": False, "correct_answer_unchanged": True},
        ("Q002", "persona", "academia"): {"competency_unchanged": True, "correct_answer_unchanged": True},
    }
    result = kpi([], variants, {})
    assert result["r11_departures"] == 1
