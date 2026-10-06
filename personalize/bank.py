# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""bank.py — parse and normalize the sponsor's key/value question-bank CSV.

Parsing mirrors the sponsor's own parser (`01 Slack/2026-psu/csg quiz copy.py`) for file
shape: utf-8-sig encoding, a blank row ends a question block, and a trailing block with no
following blank row is still kept. Where this module diverges on purpose: a block that is
missing its stem or its correct answer is a hard `BankError` (naming the block index)
rather than being silently dropped, per SPEC-personalize.md section 3.
"""
from __future__ import annotations

import csv
import hashlib
import io
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Tuple
from urllib.parse import urlsplit
import re

DIMENSIONS: Tuple[str, ...] = (
    "Disciplines", "Systems", "Cultures", "Technologies", "Practices", "Mindsets",
)

# URLs inside a Q_Hint field, matching the spec's regex exactly.
_LINK_RE = re.compile(r"https?://[^\s)\]]+")

# The six recognized key/value keys in the sponsor's CSV (section 1 of the spec).
_KEYS = ("Q_Type", "Q_Creator", "Q_Hint", "Q_Question", "Choice_Correct", "Choice_Distractor")


class BankError(Exception):
    """Raised when the sponsor bank CSV cannot be parsed into valid questions."""


@dataclass(frozen=True)
class Question:
    qid: str
    qhash: str
    q_type: str
    dimension: str
    subtopic: str
    creator: str
    stem: str
    correct: str
    distractors: Tuple[str, ...]
    hint: str
    links: Tuple[str, ...]
    providers: Tuple[str, ...]


@dataclass(frozen=True)
class Bank:
    questions: Tuple[Question, ...]
    sha: str
    source_path: Path

    def by_qid(self) -> Dict[str, Question]:
        return {q.qid: q for q in self.questions}


def parse_q_type(q_type: str) -> Tuple[str, str]:
    """Split a raw Q_Type ("T6_<Dimension>_<Subtopic>") into (dimension, subtopic).

    Raises BankError on an unrecognized dimension. "Culture" (singular — 3 rows in the
    sponsor bank) normalizes to "Cultures" (spec section 1 / SOW R-01 note). The subtopic
    is whatever text follows the dimension verbatim, including any "/", "&", "(" or spaces
    it carries — it is not itself underscore-tokenized.
    """
    raw = q_type or ""
    parts = raw.split("_", 2)
    if len(parts) < 2 or parts[0] != "T6":
        raise BankError(f"unrecognized Q_Type format: {q_type!r}")
    raw_dimension = parts[1]
    subtopic = parts[2] if len(parts) > 2 else ""
    if raw_dimension == "Culture":
        dimension = "Cultures"
    elif raw_dimension in DIMENSIONS:
        dimension = raw_dimension
    else:
        raise BankError(f"unknown T6-Model dimension {raw_dimension!r} in Q_Type {q_type!r}")
    return dimension, subtopic


def _extract_links(hint: str) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    links = tuple(_LINK_RE.findall(hint or ""))
    providers = []
    for link in links:
        host = urlsplit(link).netloc.split(":")[0].lower()
        if host.startswith("www."):
            host = host[4:]
        providers.append(host)
    return links, tuple(providers)


def compute_qhash(stem: str, correct: str, distractors: Tuple[str, ...]) -> str:
    """Public alias of the qhash formula (spec section 3) — used outside this
    module wherever a qhash needs re-deriving/verifying against the bank (labels.py,
    variants.py, checks.py R-16)."""
    payload = stem + "\x1f" + correct + "\x1f" + "\x1e".join(distractors)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _qhash(stem: str, correct: str, distractors: Tuple[str, ...]) -> str:
    return compute_qhash(stem, correct, distractors)


def _new_block() -> dict:
    return {
        "Q_Type": "", "Q_Creator": "", "Q_Hint": "", "Q_Question": "",
        "Choice_Correct": "", "distractors": [],
    }


def _finalize_block(raw: dict, block_index: int) -> Question:
    stem = (raw.get("Q_Question") or "").strip()
    correct = (raw.get("Choice_Correct") or "").strip()
    if not stem or not correct:
        raise BankError(
            f"block {block_index}: missing stem or correct answer "
            f"(Q_Question={stem!r}, Choice_Correct={correct!r})"
        )
    q_type = (raw.get("Q_Type") or "").strip()
    dimension, subtopic = parse_q_type(q_type)
    distractors = tuple(d.strip() for d in raw.get("distractors", []) if d.strip())
    hint = (raw.get("Q_Hint") or "").strip()
    links, providers = _extract_links(hint)
    qhash = _qhash(stem, correct, distractors)
    qid = f"Q{block_index + 1:03d}"
    return Question(
        qid=qid, qhash=qhash, q_type=q_type, dimension=dimension, subtopic=subtopic,
        creator=(raw.get("Q_Creator") or "").strip(), stem=stem, correct=correct,
        distractors=distractors, hint=hint, links=links, providers=providers,
    )


def load_bank(path) -> Bank:
    """Load and parse the sponsor's key/value CSV at `path` into a Bank."""
    path = Path(path)
    raw_bytes = path.read_bytes()
    sha = hashlib.sha256(raw_bytes).hexdigest()
    text = raw_bytes.decode("utf-8-sig")

    questions = []
    current = None
    block_index = -1

    # F8 (correctness, 2026-09-30 fix round): mirror the sponsor's parser exactly
    # (`01 Slack/2026-psu/csg quiz copy.py`), which opens the file in text mode and
    # hands the file object itself to csv.reader. Two consequences of our previous
    # `text.splitlines()` approach broke that equivalence:
    #   1. str.splitlines() treats U+2028 (LINE SEPARATOR) and U+0085 (NEL) as line
    #      breaks, silently truncating a cell at either character. io.StringIO
    #      iteration only breaks on '\n' (with newline="" disabling any further
    #      translation), matching plain file iteration.
    #   2. splitlines() strips the line terminator from every produced line, so
    #      csv.reader could no longer reconstruct an embedded newline inside a
    #      quoted multi-line cell. Iterating io.StringIO(text, newline="") keeps
    #      each line's trailing '\n', which is what lets csv.reader re-insert it
    #      when it continues a quoted field onto the next physical line.
    reader = csv.reader(io.StringIO(text, newline=""))
    for row in reader:
        # Sponsor's own blank-row test is bare truthiness (`not row or not
        # any(row)`), not "every cell strips to empty" — a whitespace-only cell is
        # still a non-empty string and must NOT be treated as a block-ending blank
        # row (it is simply a no-op data row: its key matches none of the known
        # fields below, per the sponsor's parser).
        if not row or not any(row):
            if current is not None:
                questions.append(_finalize_block(current, block_index))
                current = None
            continue
        key = row[0].strip()
        value = row[1].strip() if len(row) > 1 else ""
        if current is None:
            block_index += 1
            current = _new_block()
        if key == "Q_Type":
            current["Q_Type"] = value
        elif key == "Q_Creator":
            current["Q_Creator"] = value
        elif key == "Q_Hint":
            current["Q_Hint"] = value
        elif key == "Q_Question":
            current["Q_Question"] = value
        elif key == "Choice_Correct":
            current["Choice_Correct"] = value
        elif key == "Choice_Distractor" and value:
            current["distractors"].append(value)
    if current is not None:
        questions.append(_finalize_block(current, block_index))

    if not questions:
        raise BankError("bank contains 0 questions")

    return Bank(questions=tuple(questions), sha=sha, source_path=path)


def bank_summary(bank: Bank) -> dict:
    """Measured facts about a loaded bank, for the `inspect` CLI command and the
    `checks.py` BANK info check (spec section 1 and section 10)."""
    n = len(bank.questions)
    dimension_counts: Dict[str, int] = {d: 0 for d in DIMENSIONS}
    creator_counts: Dict[str, int] = {}
    provider_counts: Dict[str, int] = {}
    hint_link_total = 0
    hints_with_links = 0
    hints_empty = 0
    word_counts = []
    correct_position_counts = {"A": 0}  # always first in the source bank (R-06 note)
    duplicate_stems = 0
    seen_stems = set()

    for q in bank.questions:
        dimension_counts[q.dimension] = dimension_counts.get(q.dimension, 0) + 1
        creator_counts[q.creator] = creator_counts.get(q.creator, 0) + 1
        if not q.hint:
            hints_empty += 1
        if q.links:
            hints_with_links += 1
        hint_link_total += len(q.links)
        for p in q.providers:
            provider_counts[p] = provider_counts.get(p, 0) + 1
        word_counts.append(len(q.stem.split()))
        correct_position_counts["A"] += 1
        if q.stem in seen_stems:
            duplicate_stems += 1
        seen_stems.add(q.stem)

    return {
        "n": n,
        "bank_sha": bank.sha,
        "dimension_counts": dimension_counts,
        "creator_counts": creator_counts,
        "provider_counts": provider_counts,
        "hint_link_total": hint_link_total,
        "hints_with_links": hints_with_links,
        "hints_empty": hints_empty,
        "duplicate_stems": duplicate_stems,
        "stem_words_min": min(word_counts) if word_counts else 0,
        "stem_words_max": max(word_counts) if word_counts else 0,
        "stem_words_median": statistics.median(word_counts) if word_counts else 0,
        "correct_position_counts": correct_position_counts,
        "max_provider_share": (
            max(provider_counts.values()) / hint_link_total if hint_link_total else 0.0
        ),
    }
