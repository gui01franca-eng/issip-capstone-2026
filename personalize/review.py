# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""review.py — R-08 review batches, R-09 review log reader, and the KPI (Section 2.2
of the SOW: scenario personalization coverage)."""
from __future__ import annotations

import csv
import hashlib
import json
import random
import string
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from personalize.bank import Bank, Question
from personalize.labels import LabelRow
from personalize.variants import compute_variant_sha, resolve_review_status

PERSONA_KEYS = ("industry", "academia", "government")
REGION_KEYS = ("east_asia", "south_asia", "middle_east", "africa", "south_america", "western")

# R3 (round-2 fix, 2026-09-30): `provenance_id` AND `variant_sha` are now both on
# the rating sheet itself — a SME filling in log.csv by hand needs both values in
# front of them (previously only the batch .md/.key.json carried axis/key, and
# NEITHER carried provenance_id/variant_sha at all, so a real reviewer had no way
# to copy them into the log even though the join already expected them).
RATING_SHEET_COLUMNS = (
    "batch_id", "qid", "variant_label", "axis", "key", "provenance_id", "variant_sha",
    "q1_relevance_1_3", "q2_hint_usefulness_1_3", "q3_more_relevant", "q4_comment",
    "reviewer", "date",
)
# F2/F3/F12 (traceability, 2026-09-30 fix round): `provenance_id` was added so a log
# row can be bound to the EXACT generated content it approved (F2) — a SME approval
# is a decision about one specific piece of AI output, not a (qid, axis, key) slot
# that can be silently refilled with different regenerated text later. `reviewer`
# must be a named person (SOW Table A-1: "named-reviewer sign-off"), never blank.
# R3 (round-2 fix, 2026-09-30): `variant_sha` added alongside `provenance_id` — see
# `variants.resolve_review_status` for the binding rule both columns feed.
LOG_COLUMNS = (
    "batch_id", "qid", "axis", "key", "provenance_id", "variant_sha", "reviewer", "date",
    "outcome", "competency_changed", "answer_changed", "notes",
)


@dataclass
class Batch:
    batch_id: str
    qid: str
    axis: str  # "persona" | "region" | "both"
    question: Question
    entries: List[Tuple[str, str, dict]]  # (axis, key, record)


def make_batches(
    bank: Bank, labels: List[LabelRow], variants: Dict[Tuple[str, str, str], dict],
) -> List[Batch]:
    """One batch per question that has at least one variant — the original plus every
    variant of that question presented together (spec section 9 / SOW R-08)."""
    bank_by_qid = bank.by_qid()
    by_qid: Dict[str, List[Tuple[str, str, dict]]] = {}
    for (qid, axis, key), record in variants.items():
        by_qid.setdefault(qid, []).append((axis, key, record))

    batches = []
    for qid in sorted(by_qid):
        entries = sorted(by_qid[qid], key=lambda e: (e[0], e[1]))
        axes_present = sorted({a for a, _, _ in entries})
        axis = axes_present[0] if len(axes_present) == 1 else "both"
        q = bank_by_qid.get(qid)
        if q is None:
            continue
        batches.append(Batch(batch_id=f"B-{qid}", qid=qid, axis=axis, question=q, entries=entries))
    return batches


def _batch_seed(qid: str) -> int:
    return int(hashlib.sha256(f"review-batch|{qid}".encode("utf-8")).hexdigest()[:16], 16)


def write_batches(batches: List[Batch], out_dir) -> List[dict]:
    """Writes review/batches/<qid>.md + <qid>.key.json for every batch, plus the
    template review/rating-sheet.csv and review/log.csv header. Returns the
    rating-sheet rows written (for tests)."""
    out_dir = Path(out_dir)
    batch_dir = out_dir / "batches"
    batch_dir.mkdir(parents=True, exist_ok=True)

    rating_rows = []
    for batch in batches:
        rng = random.Random(_batch_seed(batch.qid))
        order = list(range(len(batch.entries)))
        rng.shuffle(order)
        letters = list(string.ascii_uppercase[:len(order)])
        key_map: Dict[str, dict] = {}

        lines = [
            f"# Batch {batch.batch_id} — {batch.qid} ({batch.axis})", "",
            "## Original", "",
            f"**Dimension:** {batch.question.dimension}", "",
            f"**Stem:** {batch.question.stem}", "",
            f"**Correct:** {batch.question.correct}", "",
            f"**Distractors:** {', '.join(batch.question.distractors)}", "",
            f"**Hint:** {batch.question.hint}", "", "---", "",
        ]
        for letter, idx in zip(letters, order):
            axis, key, record = batch.entries[idx]
            # R3 (round-2 fix, 2026-09-30): carry provenance_id/variant_sha into
            # the key.json mapping too, not just the rating sheet — recomputed
            # from the record's own text (never trusting a stored field alone),
            # so key.json always reflects the content actually shown here.
            variant_sha = compute_variant_sha(record)
            key_map[letter] = {
                "axis": axis, "key": key, "provenance_id": record.get("provenance_id"),
                "variant_sha": variant_sha,
            }
            lines += [
                f"## Variant {letter}", "",
                f"**Stem:** {record.get('stem', '')}", "",
                f"**Correct:** {record.get('correct', '')}", "",
                f"**Distractors:** {', '.join(record.get('distractors') or [])}", "",
                f"**Hint:** {record.get('hint', '')}", "",
                f"**Change note:** {record.get('change_note', '')}", "",
                f"**Provenance ID (copy into review/log.csv):** {record.get('provenance_id') or ''}",
                "",
                f"**Variant SHA (copy into review/log.csv):** {variant_sha}", "", "---", "",
            ]
            rating_rows.append({
                "batch_id": batch.batch_id, "qid": batch.qid, "variant_label": letter,
                "axis": axis, "key": key, "provenance_id": record.get("provenance_id") or "",
                "variant_sha": variant_sha,
                "q1_relevance_1_3": "", "q2_hint_usefulness_1_3": "", "q3_more_relevant": "",
                "q4_comment": "", "reviewer": "", "date": "",
            })

        (batch_dir / f"{batch.qid}.md").write_text("\n".join(lines), encoding="utf-8")
        (batch_dir / f"{batch.qid}.key.json").write_text(
            json.dumps(key_map, indent=2, ensure_ascii=False), encoding="utf-8",
        )

    write_rating_sheet(rating_rows, out_dir / "rating-sheet.csv")
    ensure_log_header(out_dir / "log.csv")
    return rating_rows


def write_rating_sheet(rows: List[dict], path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=RATING_SHEET_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in RATING_SHEET_COLUMNS})


def ensure_log_header(path) -> None:
    path = Path(path)
    if path.is_file():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerow(LOG_COLUMNS)


def read_log(path) -> Dict[Tuple[str, str, str], dict]:
    """dict[(qid,axis,key)] -> the full latest row (not just `outcome`) — F3
    (traceability, BLOCKER, 2026-09-30 fix round): the KPI gate needs
    `competency_changed`/`answer_changed`/`reviewer`, which a bare outcome string
    discards. Latest row wins (later rows overwrite earlier ones for the same key,
    in file order)."""
    path = Path(path)
    if not path.is_file():
        return {}
    out: Dict[Tuple[str, str, str], dict] = {}
    # F5 (correctness, MAJOR, 2026-09-30 fix round): utf-8-sig, not utf-8 -- a log
    # re-saved by Excel as "CSV UTF-8" carries a BOM that would otherwise land on the
    # first header name (qid -> ﻿qid), silently emptying every row's key.
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            key = (row.get("qid", ""), row.get("axis", ""), row.get("key", ""))
            out[key] = dict(row)
    return out


def read_log_outcomes(path) -> Dict[Tuple[str, str, str], str]:
    """Back-compat convenience: dict[(qid,axis,key)] -> outcome only, for callers
    (techniques.py's build-time join) that only ever needed the outcome string."""
    return {k: (v.get("outcome", "") or "") for k, v in read_log(path).items()}


def _is_clean_approval(row: Optional[dict], variant_record: Optional[dict],
                        original_stem: Optional[str]) -> bool:
    """F3 (traceability, BLOCKER): an approval only counts toward the KPI when the
    SOW's condition is actually met — the SME approved it *without changing the
    skill being tested or the correct answer* (SOW §2.2). A row with no reviewer
    name, a flagged competency/answer change, a refused/errored variant, or a
    variant whose text never actually changed from the original, is not that.

    R3 (round-2 fix, 2026-09-30): the EFFECTIVE status, through the same
    `resolve_review_status` build-time uses, must be "approved" — a row whose
    outcome literally says "approved" but whose provenance_id/variant_sha no
    longer matches the cached variant resolves to "stale" and is excluded here
    too, so the KPI and a build's delivery gate can never disagree about the
    same (row, record) pair."""
    if not row or resolve_review_status(row, variant_record) != "approved":
        return False
    if not (row.get("reviewer") or "").strip():
        return False
    if (row.get("competency_changed") or "").strip().lower() == "y":
        return False
    if (row.get("answer_changed") or "").strip().lower() == "y":
        return False
    if variant_record is not None:
        if variant_record.get("refused") or variant_record.get("error"):
            return False
        if original_stem is not None and variant_record.get("stem") == original_stem:
            return False
    return True


def kpi(
    labels: List[LabelRow], variants: Dict[Tuple[str, str, str], dict],
    log: Dict[Tuple[str, str, str], dict], bank: Optional[Bank] = None,
) -> dict:
    """`log` is the dict-of-full-rows shape `read_log` returns. `bank` is optional
    (omitting it skips the "variant text actually differs from the original"
    sub-check, for callers — tests included — that only have labels/variants in
    hand); every other F3 gate (reviewer named, no competency/answer drift,
    not refused/errored) is enforced either way."""
    adaptable_qids = [r.qid for r in labels
                       if r.effective_adaptable() == "adaptable" and r.dimension != "Cultures"]
    cultures_qids = [r.qid for r in labels if r.dimension == "Cultures"]
    bank_by_qid = bank.by_qid() if bank is not None else {}

    def approved(qid: str, axis: str, key: str) -> bool:
        row = log.get((qid, axis, key))
        variant_record = variants.get((qid, axis, key))
        original_stem = bank_by_qid[qid].stem if qid in bank_by_qid else None
        return _is_clean_approval(row, variant_record, original_stem)

    scenario_covered = sum(
        1 for qid in adaptable_qids if all(approved(qid, "persona", p) for p in PERSONA_KEYS)
    )
    regional_covered = sum(
        1 for qid in cultures_qids if all(approved(qid, "region", r) for r in REGION_KEYS)
    )

    r11_departures = sum(
        1 for v in variants.values()
        if v.get("competency_unchanged") is False or v.get("correct_answer_unchanged") is False
    )

    batch_qids = sorted({qid for (qid, _, _) in variants.keys()})
    resolved = 0
    for qid in batch_qids:
        keys_for_qid = [(a, k) for (q, a, k) in variants.keys() if q == qid]

        def _is_resolved(axis: str, key: str) -> bool:
            row = log.get((qid, axis, key))
            record = variants.get((qid, axis, key))
            # R3 (round-2 fix, 2026-09-30): a "stale" effective status (an
            # approval that no longer matches the regenerated content) is NOT
            # resolved — it is exactly the thing still pending re-review, so
            # it must count toward batches_pending, not away from it.
            status = resolve_review_status(row, record)
            return bool(status) and status != "stale"

        if keys_for_qid and all(_is_resolved(a, k) for a, k in keys_for_qid):
            resolved += 1
    total_batches = len(batch_qids)
    batches_pending = total_batches - resolved

    return {
        "scenario_covered": scenario_covered,
        "scenario_total": len(adaptable_qids),
        "scenario_coverage": (scenario_covered / len(adaptable_qids)) if adaptable_qids else 0.0,
        "regional_covered": regional_covered,
        "regional_total": len(cultures_qids),
        "regional_coverage": (regional_covered / len(cultures_qids)) if cultures_qids else 0.0,
        "r11_departures": r11_departures,
        "total_batches": total_batches,
        "batches_pending": batches_pending,
    }


def kpi_markdown(result: dict) -> str:
    lines = [
        "| Metric | Value |",
        "|---|---|",
        f"| Scenario personalization coverage (R-08/KPI) | {result['scenario_covered']}/"
        f"{result['scenario_total']} ({result['scenario_coverage']:.1%}) |",
        f"| Regional coverage (Cultures, R-21) | {result['regional_covered']}/"
        f"{result['regional_total']} ({result['regional_coverage']:.1%}) |",
        f"| R-11 departures flagged | {result['r11_departures']} |",
        f"| Review batches pending | {result['batches_pending']} / {result['total_batches']} |",
    ]
    return "\n".join(lines)
