# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""provenance.py — the R-10 AI-tool/model/prompt log, and the R-01 competency map.

Content text is never written here (it lives in variants/<axis>/<key>/<qid>.json,
gitignored). provenance_id uses a plain uuid.uuid4() — determinism (R-20) is checked on
the exported CSV/HTML bytes, not on this log, so a fresh, non-deterministic id here is
fine ("a seeded-ok uuid.uuid4()", spec section 8).
"""
from __future__ import annotations

import csv
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from personalize.llm import CallMeta


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def append_jsonl(path, record: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=True) + "\n")


def record_variant(
    log_path, *, qid: str, qhash: str, axis: str, key: str, tool: str, meta: CallMeta,
    prompt_template: str, prompt_version: str, system_sha256: str,
    rendered_prompt_path: Optional[str],
) -> dict:
    """One record per generated/rewritten item. `tool` is "anthropic-messages-api" or
    "mock". Returns the record written."""
    record = {
        "provenance_id": str(uuid.uuid4()),
        "ts": _now_iso(),
        "qid": qid,
        "qhash": qhash,
        "axis": axis,
        "key": key,
        "tool": tool,
        "model_requested": meta.model_requested,
        "model_served": meta.model_served,
        "response_id": meta.response_id,
        "prompt_template": prompt_template,
        "prompt_version": prompt_version,
        "prompt_sha256": meta.prompt_sha256,
        "system_sha256": system_sha256,
        "rendered_prompt_path": rendered_prompt_path,
        "input_tokens": meta.input_tokens,
        "output_tokens": meta.output_tokens,
        "cache_read_tokens": meta.cache_read_tokens,
        "stop_reason": meta.stop_reason,
        "refused": meta.refused,
        "flags": list(meta.flags),
        "reviewer": None,
        "review_outcome": None,
        "review_date": None,
    }
    append_jsonl(log_path, record)
    return record


def load_log(path) -> List[dict]:
    path = Path(path)
    if not path.is_file():
        return []
    records = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def summary(records: Iterable[dict]) -> dict:
    """Counts by model, axis, refused — provenance.summary() (spec section 8)."""
    by_model: Dict[str, int] = {}
    by_axis: Dict[str, int] = {}
    refused = 0
    total = 0
    for r in records:
        total += 1
        by_model[r.get("model_served", "unknown")] = by_model.get(r.get("model_served", "unknown"), 0) + 1
        by_axis[r.get("axis", "unknown")] = by_axis.get(r.get("axis", "unknown"), 0) + 1
        if r.get("refused"):
            refused += 1
    return {"total": total, "by_model": by_model, "by_axis": by_axis, "refused": refused}


def write_competency_map(label_rows, path) -> None:
    """competency_map.csv = qid,qhash,dimension,subtopic,adaptable — the R-01
    deliverable, derived from labels.csv."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["qid", "qhash", "dimension", "subtopic", "adaptable"])
        for r in label_rows:
            writer.writerow([r.qid, r.qhash, r.dimension, r.subtopic, r.effective_adaptable()])
