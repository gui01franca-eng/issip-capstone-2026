# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
import json

from personalize.llm import CallMeta
from personalize.provenance import load_log, record_variant, summary, write_competency_map


def _meta(**overrides):
    base = dict(
        provider="mock", model_requested="claude-fable-5-1", model_served="mock",
        response_id="resp-1", stop_reason="end_turn", input_tokens=100, output_tokens=50,
        cache_read_tokens=0, cache_write_tokens=0, refused=False, refusal_category=None,
        prompt_sha256="abc123", ts="2026-09-30T00:00:00.000Z",
    )
    base.update(overrides)
    return CallMeta(**base)


def test_record_variant_writes_all_fields_and_no_content_text(tmp_path):
    log_path = tmp_path / "provenance" / "log.jsonl"
    record = record_variant(
        log_path, qid="Q001", qhash="abcd1234abcd1234", axis="persona", key="industry",
        tool="mock", meta=_meta(), prompt_template="scenario_reset_v1.txt",
        prompt_version="v1", system_sha256="sys-sha", rendered_prompt_path=None,
    )
    assert record["qid"] == "Q001"
    assert record["axis"] == "persona"
    assert record["key"] == "industry"
    assert record["tool"] == "mock"
    assert record["model_served"] == "mock"
    assert record["input_tokens"] == 100
    assert record["reviewer"] is None
    assert record["review_outcome"] is None
    assert record["review_date"] is None
    assert "provenance_id" in record and record["provenance_id"]

    loaded = load_log(log_path)
    assert len(loaded) == 1
    assert loaded[0]["qid"] == "Q001"
    # No content fields at all — only identifiers and control-flow metadata (spec
    # section 8: content text lives in variants/, never in the provenance log).
    forbidden_keys = {"stem", "correct", "distractors", "hint", "change_note"}
    assert forbidden_keys.isdisjoint(loaded[0].keys())


def test_provenance_ids_are_unique_across_calls(tmp_path):
    log_path = tmp_path / "log.jsonl"
    r1 = record_variant(log_path, qid="Q001", qhash="h1", axis="persona", key="industry",
                          tool="mock", meta=_meta(), prompt_template="t", prompt_version="v1",
                          system_sha256="s", rendered_prompt_path=None)
    r2 = record_variant(log_path, qid="Q002", qhash="h2", axis="persona", key="industry",
                          tool="mock", meta=_meta(), prompt_template="t", prompt_version="v1",
                          system_sha256="s", rendered_prompt_path=None)
    assert r1["provenance_id"] != r2["provenance_id"]


def test_load_log_empty_when_missing(tmp_path):
    assert load_log(tmp_path / "nope.jsonl") == []


def test_summary_counts_by_model_axis_and_refused(tmp_path):
    log_path = tmp_path / "log.jsonl"
    record_variant(log_path, qid="Q001", qhash="h1", axis="persona", key="industry", tool="mock",
                     meta=_meta(model_served="mock"), prompt_template="t", prompt_version="v1",
                     system_sha256="s", rendered_prompt_path=None)
    record_variant(log_path, qid="Q002", qhash="h2", axis="region", key="western", tool="anthropic-messages-api",
                     meta=_meta(model_served="claude-fable-5-1", refused=True), prompt_template="t",
                     prompt_version="v1", system_sha256="s", rendered_prompt_path=None)
    records = load_log(log_path)
    result = summary(records)
    assert result["total"] == 2
    assert result["by_model"]["mock"] == 1
    assert result["by_model"]["claude-fable-5-1"] == 1
    assert result["by_axis"]["persona"] == 1
    assert result["by_axis"]["region"] == 1
    assert result["refused"] == 1


def test_write_competency_map_uses_effective_adaptable(tmp_path, sample_labels):
    path = tmp_path / "competency_map.csv"
    write_competency_map(sample_labels, path)
    text = path.read_text(encoding="utf-8")
    lines = text.strip().splitlines()
    assert lines[0] == "qid,qhash,dimension,subtopic,adaptable"
    assert len(lines) == 1 + len(sample_labels)
