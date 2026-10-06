# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""labels.py — the R-01/R-02 competency map: dimension (always from Q_Type) and the
adaptable/fixed classification (heuristic regex baseline, or an LLM provider path), plus
an optional 1-5 difficulty rating from the provider path only.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from personalize.bank import Bank, Question

LABEL_COLUMNS = (
    "qid", "qhash", "dimension", "subtopic", "adaptable", "adaptable_confidence",
    "adaptable_source", "difficulty", "difficulty_source", "human_override_adaptable",
    "human_override_difficulty", "notes",
)

# --------------------------------------------------------------------- heuristic regexes
# Each branch below is unit-tested positive and negative in tests/test_labels.py.

#: Branch 1 (adaptable): a scenario opener in the first 120 characters of the stem -
#: "A <short phrase> department/team/company/..." naming a workplace.
ADAPTABLE_OPENER_RE = re.compile(
    r"^(A|An|The)\s+[\w\- ]{0,40}(department|team|company|firm|clinic|hospital|agency|"
    r"university|startup|bank|retailer|manufacturer|organization|ministry|city|lab|"
    r"provider|platform|school|store)\b",
    re.IGNORECASE,
)

#: Branch 2 (adaptable): a scenario phrase anywhere in the stem.
ADAPTABLE_PHRASE_RE = re.compile(
    r"\bwants to\b|\bis experiencing\b|\bhas been\b|\bduring (?:a|the)\b|"
    r"\byou are (?:a|the|an)\b|\bas (?:a|the) (?:manager|facilitator|lead|analyst|"
    r"coordinator|director|officer|owner|consultant)\b",
    re.IGNORECASE,
)

#: Branch 3 (fixed): a definitional opener.
FIXED_START_RE = re.compile(
    r"^(Which of the following|What is|Define|According to|The term|Which statement)\b",
    re.IGNORECASE,
)

#: Branch 4 (fixed): asks for a list or a definition.
FIXED_LIST_DEF_RE = re.compile(r"^(List|Name|Enumerate|Identify)\b", re.IGNORECASE)


def classify_heuristic(stem: str) -> Tuple[str, float, str]:
    """Return (adaptable_or_fixed, confidence, note) from the regex heuristic (spec
    section 4).

    F10 (traceability, MAJOR, 2026-09-30 fix round): branch order was adaptable
    opener, adaptable *phrase*, fixed starters — so a definition question like
    "What is the term for coordinated activity during a service interaction?"
    matched the phrase branch (`during (a|the)`) before ever reaching the fixed
    opener check ("What is"), and was mislabelled adaptable even though the SOW
    treats fixed/definitional openers as authoritative. The fixed-opener checks
    now run before the broader phrase heuristic (the bank's own definitional
    openers are a much stronger signal than a bare "during the ..." substring);
    only the explicit scenario-opener regex (a named workplace noun) outranks it.
    """
    head = stem[:120]
    if ADAPTABLE_OPENER_RE.match(head):
        return "adaptable", 0.8, ""
    if FIXED_START_RE.match(stem) or FIXED_LIST_DEF_RE.match(stem):
        return "fixed", 0.7, ""
    if ADAPTABLE_PHRASE_RE.search(stem):
        return "adaptable", 0.65, ""
    return "fixed", 0.5, "needs_review"


# ------------------------------------------------------------------------------- rows
@dataclass(frozen=True)
class LabelRow:
    qid: str
    qhash: str
    dimension: str
    subtopic: str
    adaptable: str = ""
    adaptable_confidence: str = ""
    adaptable_source: str = ""
    difficulty: str = ""
    difficulty_source: str = ""
    human_override_adaptable: str = ""
    human_override_difficulty: str = ""
    notes: str = ""

    def effective_adaptable(self) -> str:
        return self.human_override_adaptable or self.adaptable

    def effective_difficulty(self) -> str:
        return self.human_override_difficulty or self.difficulty


def build_heuristic_labels(bank: Bank) -> List[LabelRow]:
    rows = []
    for q in bank.questions:
        adaptable, confidence, note = classify_heuristic(q.stem)
        rows.append(LabelRow(
            qid=q.qid, qhash=q.qhash, dimension=q.dimension, subtopic=q.subtopic,
            adaptable=adaptable, adaptable_confidence=f"{confidence:.2f}",
            adaptable_source="heuristic", difficulty="", difficulty_source="",
            notes=note,
        ))
    return rows


# --------------------------------------------------------------------------- provider
ADAPTABLE_SCHEMA = {
    "type": "object",
    "properties": {
        "adaptable": {"type": "string", "enum": ["adaptable", "fixed"]},
        "rationale": {"type": "string", "maxLength": 240},
        "confidence": {"type": "number"},
    },
    "required": ["adaptable", "rationale", "confidence"],
    "additionalProperties": False,
}

DIFFICULTY_SCHEMA = {
    "type": "object",
    "properties": {
        "difficulty": {"type": "integer", "minimum": 1, "maximum": 5},
        "rationale": {"type": "string", "maxLength": 240},
    },
    "required": ["difficulty", "rationale"],
    "additionalProperties": False,
}

_PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


def _render(template_name: str, **kwargs) -> str:
    text = (_PROMPTS_DIR / template_name).read_text(encoding="utf-8")
    for key, value in kwargs.items():
        text = text.replace("{" + key + "}", str(value))
    return text


def label_with_provider(
    bank: Bank, rows: List[LabelRow], provider, run_id: str, *, with_difficulty: bool = False,
    batch: bool = False,
) -> List[LabelRow]:
    """Fill adaptable (and optionally difficulty) via an LLM provider, task slugs
    `label` and `difficulty`. Falls back to the existing heuristic row on refusal or a
    malformed response rather than dropping the question."""
    system = (_PROMPTS_DIR / "system_v1.txt").read_text(encoding="utf-8")
    by_qid = {r.qid: r for r in rows}
    bank_by_qid = bank.by_qid()

    def _user_prompt(template, q: Question) -> str:
        return _render(template, dimension=q.dimension, stem=q.stem, correct=q.correct,
                        distractors=" | ".join(q.distractors), hint=q.hint)

    if batch:
        requests = []
        for qid, row in by_qid.items():
            q = bank_by_qid[qid]
            requests.append((f"label-{qid}", system, _user_prompt("label_v1.txt", q), ADAPTABLE_SCHEMA))
        results = provider.generate_batch(requests, task="label")
        for qid in by_qid:
            data, meta = results.get(f"label-{qid}", ({}, None))
            by_qid[qid] = _apply_adaptable_result(by_qid[qid], data, meta)
        if with_difficulty:
            requests = []
            for qid, row in by_qid.items():
                q = bank_by_qid[qid]
                requests.append((f"difficulty-{qid}", system, _user_prompt("difficulty_v1.txt", q),
                                  DIFFICULTY_SCHEMA))
            results = provider.generate_batch(requests, task="difficulty")
            for qid in by_qid:
                data, meta = results.get(f"difficulty-{qid}", ({}, None))
                by_qid[qid] = _apply_difficulty_result(by_qid[qid], data, meta)
    else:
        for qid, row in list(by_qid.items()):
            q = bank_by_qid[qid]
            data, meta = provider.generate_json(
                system=system, user=_user_prompt("label_v1.txt", q), schema=ADAPTABLE_SCHEMA,
                task="label", run_id=run_id,
            )
            by_qid[qid] = _apply_adaptable_result(by_qid[qid], data, meta)
            if with_difficulty:
                data, meta = provider.generate_json(
                    system=system, user=_user_prompt("difficulty_v1.txt", q),
                    schema=DIFFICULTY_SCHEMA, task="difficulty", run_id=run_id,
                )
                by_qid[qid] = _apply_difficulty_result(by_qid[qid], data, meta)

    return [by_qid[r.qid] for r in rows]


def _apply_adaptable_result(row: LabelRow, data: dict, meta) -> LabelRow:
    if not data or "adaptable" not in data:
        note = (row.notes + ";provider_refused").strip(";")
        return replace(row, notes=note)
    return replace(
        row, adaptable=data["adaptable"], adaptable_confidence=f"{data.get('confidence', 0):.2f}",
        adaptable_source=getattr(meta, "provider", "provider") if meta else "provider",
    )


def _apply_difficulty_result(row: LabelRow, data: dict, meta) -> LabelRow:
    if not data or "difficulty" not in data:
        note = (row.notes + ";provider_refused_difficulty").strip(";")
        return replace(row, notes=note)
    return replace(
        row, difficulty=str(data["difficulty"]),
        difficulty_source=getattr(meta, "provider", "provider") if meta else "provider",
    )


# ------------------------------------------------------------------------------- I/O
def write_labels_csv(rows: List[LabelRow], path) -> str:
    """Write labels.csv and return its labels_sha (sha256 hex of the written bytes)."""
    path = Path(path)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(LABEL_COLUMNS)
    for r in rows:
        writer.writerow([getattr(r, c) for c in LABEL_COLUMNS])
    data = buf.getvalue().encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def load_labels_csv(path) -> Tuple[List[LabelRow], str]:
    # F5 (correctness, 2026-09-30 fix round): the Excel "CSV UTF-8" export adds a
    # BOM. Plain "utf-8" decoding leaves it glued onto the first header name
    # ("﻿qid"), so DictReader's first column never matches "qid" and every
    # row silently loses its first field. Decode utf-8-sig like bank.py does.
    path = Path(path)
    data = path.read_bytes()
    labels_sha = hashlib.sha256(data).hexdigest()
    text = data.decode("utf-8-sig")
    rows = []
    reader = csv.DictReader(io.StringIO(text))
    for d in reader:
        rows.append(LabelRow(**{c: d.get(c, "") or "" for c in LABEL_COLUMNS}))
    return rows, labels_sha


def validate_labels_against_bank(bank: Bank, rows: List[LabelRow]) -> List[str]:
    """F1 (traceability, BLOCKER): a labels.csv row whose qhash disagrees with the
    bank's own qhash for that qid is either stale (generated against a different
    bank version) or was hand-edited into disagreement — either way it must never
    silently drive personalization. Returns the list of mismatched qids (empty if
    every present qid's stored qhash agrees with the bank); a qid in labels.csv
    that the bank no longer has is also reported (as "<qid> (not in bank)")."""
    by_qid = bank.by_qid()
    mismatches = []
    for r in rows:
        q = by_qid.get(r.qid)
        if q is None:
            mismatches.append(f"{r.qid} (not in bank)")
        elif r.qhash and r.qhash != q.qhash:
            mismatches.append(r.qid)
    return mismatches


def summary(rows: List[LabelRow]) -> dict:
    """Counts per dimension, adaptable count, unlabeled count — used by `inspect`."""
    dim_counts: Dict[str, int] = {}
    adaptable_count = 0
    unlabeled = 0
    for r in rows:
        dim_counts[r.dimension] = dim_counts.get(r.dimension, 0) + 1
        eff = r.effective_adaptable()
        if eff == "adaptable":
            adaptable_count += 1
        if not eff:
            unlabeled += 1
    return {
        "dimension_counts": dim_counts,
        "adaptable_count": adaptable_count,
        "fixed_count": len(rows) - adaptable_count - unlabeled,
        "unlabeled": unlabeled,
        "total": len(rows),
    }
