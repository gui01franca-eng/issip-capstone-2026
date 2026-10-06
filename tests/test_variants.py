# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
import json as _json

from personalize.llm import MockProvider
from personalize.variants import (
    generate_variants, join_review_status, load_variants, select_questions_for_axis,
)


def test_select_questions_for_axis_persona_is_adaptable_only(sample_bank, sample_labels):
    # F9 (traceability, MAJOR, 2026-09-30 fix round): a Cultures question is only
    # ever joined on the region axis (techniques._axis_for_question), so even an
    # adaptable Cultures qid must be excluded here — generating a persona variant
    # for it would be pure wasted spend, since it can never be delivered.
    selected = select_questions_for_axis(sample_bank, sample_labels, "persona")
    adaptable_qids = {r.qid for r in sample_labels
                       if r.effective_adaptable() == "adaptable" and r.dimension != "Cultures"}
    assert {q.qid for q in selected} == adaptable_qids
    assert all(q.dimension != "Cultures" for q in selected)


def test_select_questions_for_axis_region_is_cultures_only(sample_bank, sample_labels):
    selected = select_questions_for_axis(sample_bank, sample_labels, "region")
    assert {q.qid for q in selected} == {q.qid for q in sample_bank.questions if q.dimension == "Cultures"}


def test_generate_variants_writes_cache_files(sample_bank, sample_labels, tmp_path):
    provider = MockProvider()
    variants_dir = tmp_path / "variants"
    provenance_path = tmp_path / "provenance" / "log.jsonl"
    results = generate_variants(
        sample_bank, sample_labels, provider, "persona", ["industry"], "run-1",
        variants_dir=variants_dir, provenance_path=provenance_path,
    )
    adaptable_count = sum(1 for r in sample_labels
                          if r.effective_adaptable() == "adaptable" and r.dimension != "Cultures")
    assert len(results) == adaptable_count
    assert all(r["source"] == "mock" for r in results)
    assert provenance_path.is_file()

    loaded = load_variants(variants_dir)
    assert len(loaded) == adaptable_count
    for (qid, axis, key), record in loaded.items():
        assert axis == "persona" and key == "industry"


def test_generate_variants_only_missing_skips_cached(sample_bank, sample_labels, tmp_path):
    provider = MockProvider()
    variants_dir = tmp_path / "variants"
    provenance_path = tmp_path / "provenance" / "log.jsonl"
    generate_variants(sample_bank, sample_labels, provider, "persona", ["industry"], "run-1",
                        variants_dir=variants_dir, provenance_path=provenance_path)
    n_records_after_first = len(provenance_path.read_text(encoding="utf-8").splitlines())

    # Second call with only_missing=True (default) must not call the provider again —
    # provenance log must not grow.
    generate_variants(sample_bank, sample_labels, provider, "persona", ["industry"], "run-2",
                        variants_dir=variants_dir, provenance_path=provenance_path, only_missing=True)
    n_records_after_second = len(provenance_path.read_text(encoding="utf-8").splitlines())
    assert n_records_after_second == n_records_after_first


def test_generate_variants_provenance_path_is_relative_not_absolute(
    sample_bank, sample_labels, tmp_path,
):
    # F12 (policy, MINOR, 2026-09-30 fix round): rendered_prompt_path in the R-10
    # log must be relative to variants_dir, never the absolute local path (which
    # embeds this machine's username and is unresolvable by ISSIP anyway).
    import json as _json
    provider = MockProvider()
    variants_dir = tmp_path / "variants"
    provenance_path = tmp_path / "provenance" / "log.jsonl"
    generate_variants(
        sample_bank, sample_labels, provider, "persona", ["industry"], "run-1",
        variants_dir=variants_dir, provenance_path=provenance_path,
    )
    records = [
        _json.loads(line) for line in provenance_path.read_text(encoding="utf-8").splitlines()
    ]
    assert records
    for rec in records:
        p = rec["rendered_prompt_path"]
        assert not str(tmp_path) in p
        assert not p.startswith("/") and not (len(p) > 1 and p[1] == ":")  # no abs drive letter


def test_generate_variants_treats_errored_cache_as_missing_and_regenerates(
    sample_bank, sample_labels, tmp_path,
):
    # F16 (traceability, MINOR, 2026-09-30 fix round): a cache entry written by
    # the meta-is-None (batch result missing/errored) path in _save_variant must
    # be retried on the next run under --only-missing (its old default could
    # never be turned off either — see test_cli for the --no-only-missing fix),
    # not adopted forever as if it were real content.
    import json as _json
    from personalize.variants import variant_path

    provider = MockProvider()
    variants_dir = tmp_path / "variants"
    provenance_path = tmp_path / "provenance" / "log.jsonl"
    adaptable_qid = next(r.qid for r in sample_labels
                          if r.effective_adaptable() == "adaptable" and r.dimension != "Cultures")
    path = variant_path(variants_dir, "persona", "industry", adaptable_qid)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_json.dumps({
        "qid": adaptable_qid, "qhash": "x", "axis": "persona", "key": "industry",
        "stem": "", "correct": "", "distractors": [], "hint": "", "change_note": "",
        "competency_unchanged": None, "correct_answer_unchanged": None, "source": "mock",
        "review_status": "unreviewed", "provenance_id": None, "refused": None,
        "error": "batch_result_missing_or_errored",
    }), encoding="utf-8")

    results = generate_variants(
        sample_bank, sample_labels, provider, "persona", ["industry"], "run-1",
        variants_dir=variants_dir, provenance_path=provenance_path, only_missing=True,
    )
    record = next(r for r in results if r["qid"] == adaptable_qid)
    assert record.get("error") is None
    assert record["source"] == "mock"
    assert record["stem"]  # real content this time, not the empty errored stub


def test_generate_variants_region_axis_covers_cultures_x_regions(sample_bank, sample_labels, tmp_path):
    provider = MockProvider()
    variants_dir = tmp_path / "variants"
    provenance_path = tmp_path / "provenance" / "log.jsonl"
    regions = ["east_asia", "south_asia"]
    results = generate_variants(
        sample_bank, sample_labels, provider, "region", regions, "run-1",
        variants_dir=variants_dir, provenance_path=provenance_path,
    )
    cultures_count = sum(1 for q in sample_bank.questions if q.dimension == "Cultures")
    assert len(results) == cultures_count * len(regions)


def test_join_review_status_applies_outcome():
    variants = {("Q001", "persona", "industry"): {"review_status": "unreviewed"}}
    log = {("Q001", "persona", "industry"): "approved"}
    joined = join_review_status(variants, log)
    assert joined[("Q001", "persona", "industry")]["review_status"] == "approved"
    # original dict is untouched
    assert variants[("Q001", "persona", "industry")]["review_status"] == "unreviewed"


def test_join_review_status_leaves_unlogged_variants_alone():
    variants = {("Q001", "persona", "industry"): {"review_status": "unreviewed"}}
    joined = join_review_status(variants, {})
    assert joined[("Q001", "persona", "industry")]["review_status"] == "unreviewed"


# ----------------------------------------------------------- F2 (2026-09-30 fix round)
def test_join_review_status_dict_row_matching_provenance_applies():
    # D2 (round-3 fix, 2026-09-30): this test originally matched on
    # provenance_id ALONE and expected "approved" -- that was exactly the
    # gap D2 closed (a provenance_id match with no variant_sha to verify it
    # against never proves the row was written against this exact text; see
    # test_join_review_status_provenance_id_alone_does_not_approve below,
    # which now covers that id-alone case and expects "stale"). This test is
    # updated to also supply the matching variant_sha, so it still proves
    # its original point -- a log row that identifies the record it approved
    # gets that approval applied -- without resting on the now-closed gap.
    from personalize.variants import compute_variant_sha

    record = {
        "review_status": "unreviewed", "provenance_id": "prov-abc",
        "stem": "s", "correct": "A", "distractors": ["B", "C", "D"], "hint": "h",
    }
    variants = {("Q001", "persona", "industry"): record}
    log = {("Q001", "persona", "industry"): {
        "outcome": "approved", "provenance_id": "prov-abc",
        "variant_sha": compute_variant_sha(record), "reviewer": "gui",
        "competency_changed": "n", "answer_changed": "n",
    }}
    joined = join_review_status(variants, log)
    assert joined[("Q001", "persona", "industry")]["review_status"] == "approved"


def test_join_review_status_dict_row_mismatched_provenance_does_not_apply():
    # The reviewer approved an EARLIER generation of this slot (prov-OLD); the
    # cache now holds a regenerated variant (prov-NEW). The old approval must
    # not travel onto the new, never-reviewed content — it goes "stale", not
    # back to plain "unreviewed" (R3, round-2 fix, 2026-09-30): a stale
    # approval is a flagged risk (someone approved SOMETHING here, just not
    # this), not an ordinary never-touched draft.
    variants = {("Q001", "persona", "industry"): {
        "review_status": "unreviewed", "provenance_id": "prov-NEW",
    }}
    log = {("Q001", "persona", "industry"): {
        "outcome": "approved", "provenance_id": "prov-OLD", "reviewer": "gui",
        "competency_changed": "n", "answer_changed": "n",
    }}
    joined = join_review_status(variants, log)
    result = joined[("Q001", "persona", "industry")]
    assert result["review_status"] == "stale"
    assert result["review_stale"] is True


def test_join_review_status_dict_row_no_provenance_on_either_side_still_applies():
    # Neither side carries a provenance_id or a variant_sha (e.g. an older
    # cache file, or a hand-edited log) — nothing to bind, so the outcome
    # still applies.
    variants = {("Q001", "persona", "industry"): {"review_status": "unreviewed"}}
    log = {("Q001", "persona", "industry"): {"outcome": "approved", "reviewer": "gui"}}
    joined = join_review_status(variants, log)
    assert joined[("Q001", "persona", "industry")]["review_status"] == "approved"


# ------------------------------------------------------------- R3 (round-2, 2026-09-30)
def test_join_review_status_variant_sha_mismatch_goes_stale_even_with_matching_provenance():
    """R3: the provenance_id alone is not enough — a hand-edited/replayed cache
    file could carry the SAME provenance_id next to DIFFERENT text. The
    variant_sha (sha256 of stem|correct|distractors|hint) must also match."""
    variants = {("Q001", "persona", "industry"): {
        "review_status": "unreviewed", "provenance_id": "prov-abc",
        "stem": "a new stem the reviewer never saw", "correct": "X",
        "distractors": ["Y", "Z", "W"], "hint": "",
    }}
    log = {("Q001", "persona", "industry"): {
        "outcome": "approved", "provenance_id": "prov-abc", "reviewer": "gui",
        "variant_sha": "0" * 64,  # the sha of whatever text was actually reviewed
        "competency_changed": "n", "answer_changed": "n",
    }}
    joined = join_review_status(variants, log)
    assert joined[("Q001", "persona", "industry")]["review_status"] == "stale"


def test_join_review_status_approve_then_regenerate_variant_goes_stale():
    """R3's own worked example: approve a variant, then regenerate it (same
    provenance_id reused would be unusual, but even an identical provenance_id
    cannot save a regenerated variant whose actual text changed)."""
    from personalize.variants import compute_variant_sha

    original = {
        "review_status": "unreviewed", "provenance_id": "prov-1",
        "stem": "stem v1", "correct": "A", "distractors": ["B", "C", "D"], "hint": "",
    }
    log = {("Q001", "persona", "industry"): {
        "outcome": "approved", "provenance_id": "prov-1", "reviewer": "gui",
        "variant_sha": compute_variant_sha(original), "competency_changed": "n",
        "answer_changed": "n",
    }}
    regenerated = {**original, "stem": "stem v2 (regenerated)"}
    variants = {("Q001", "persona", "industry"): regenerated}
    joined = join_review_status(variants, log)
    assert joined[("Q001", "persona", "industry")]["review_status"] == "stale"


# --------------------------------------------------------------- D1 (round-3, 2026-09-30)
def test_load_variants_never_trusts_a_cache_records_own_approved_status(tmp_path):
    """D1 (MAJOR): review status must come ONLY from review/log.csv, via
    `join_review_status`/`resolve_review_status` -- `_save_variant` only ever
    writes "unreviewed" or "revise" into a cache record's own `review_status`
    field, so any OTHER value found on disk (most importantly "approved")
    can only be a hand-edited or foreign cache file. `load_variants` is the
    one place every caller loads a record from disk, so it must neutralize
    that field to "unreviewed" before anything downstream (a join, or the
    build-time delivery gate) ever reads it -- without this, a build run
    with NO --review-log at all would deliver a hand-edited "approved" claim
    as approved."""
    variants_dir = tmp_path / "variants"
    path = variants_dir / "persona" / "industry" / "Q001.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_json.dumps({
        "qid": "Q001", "qhash": "h1", "axis": "persona", "key": "industry",
        "stem": "HAND-EDITED, CLAIMS APPROVED", "correct": "A",
        "distractors": ["B", "C", "D"], "hint": "h", "change_note": "",
        "source": "llm", "review_status": "approved", "provenance_id": "p1",
    }), encoding="utf-8")
    loaded = load_variants(variants_dir)
    assert loaded[("Q001", "persona", "industry")]["review_status"] == "unreviewed"


def test_load_variants_leaves_legitimate_unreviewed_and_revise_alone(tmp_path):
    """Companion to the guard above: the two statuses the generator actually
    writes must pass through load_variants unchanged -- the fix must
    neutralize untrusted claims, not every record."""
    variants_dir = tmp_path / "variants"
    for key, status in (("industry", "unreviewed"), ("academia", "revise")):
        path = variants_dir / "persona" / key / "Q001.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_json.dumps({
            "qid": "Q001", "qhash": "h1", "axis": "persona", "key": key,
            "stem": "s", "correct": "A", "distractors": ["B", "C", "D"], "hint": "h",
            "change_note": "", "source": "llm", "review_status": status,
            "provenance_id": "p1",
        }), encoding="utf-8")
    loaded = load_variants(variants_dir)
    assert loaded[("Q001", "persona", "industry")]["review_status"] == "unreviewed"
    assert loaded[("Q001", "persona", "academia")]["review_status"] == "revise"


# --------------------------------------------------------------- D2 (round-3, 2026-09-30)
def test_join_review_status_provenance_id_alone_does_not_approve():
    """D2 (MINOR): a log row carrying `provenance_id` but NOT `variant_sha`
    is an incomplete binding. The docstring on `resolve_review_status` has
    always said "a provenance_id match alone is no longer sufficient" (R3),
    but the code never enforced it: with no variant_sha in the row, the sha
    comparison branch never ran, so a provenance_id match alone always made
    it through to "approved" -- even though the text shown below was edited
    after the id was issued. This must resolve to "stale", not "approved"."""
    variants = {("Q001", "persona", "industry"): {
        "review_status": "unreviewed", "provenance_id": "prov-abc",
        "stem": "edited after the reviewer saw it", "correct": "X",
        "distractors": ["Y", "Z", "W"], "hint": "",
    }}
    log = {("Q001", "persona", "industry"): {
        "outcome": "approved", "provenance_id": "prov-abc", "reviewer": "gui",
        "competency_changed": "n", "answer_changed": "n",
        # no "variant_sha" at all
    }}
    joined = join_review_status(variants, log)
    assert joined[("Q001", "persona", "industry")]["review_status"] == "stale"


def test_compute_variant_sha_changes_when_text_changes():
    from personalize.variants import compute_variant_sha
    base = {"stem": "s", "correct": "c", "distractors": ["d1", "d2", "d3"], "hint": "h"}
    assert compute_variant_sha(base) != compute_variant_sha({**base, "stem": "s2"})
    assert compute_variant_sha(base) == compute_variant_sha(dict(base))
