# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""techniques.py — the technique registry (techniques.json) and the deterministic
personalization pipeline that builds one persona/region question set.

Fixed pipeline order (spec section 6): variants join -> resource_match ->
(difficulty_ramp | dimension_blocks, mutually exclusive) -> shuffle (answer positions,
and full question order too when neither ordering technique ran).

Revised 2026-10-28 by Claude Sonnet 5.5 (a workflow subagent, via Claude Code) at the
direction of Guilherme Franca (Treasurer); see AI-USE.md. The variants join tries the
"<persona>-<career stage>" key of a draft-2 import before the bare persona key; a variants
directory without such records behaves exactly as before.
"""
from __future__ import annotations

import csv
import json
import random
import string
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from personalize.bank import Bank, Question
from personalize.labels import LabelRow
from personalize.survey import Placement

_REGISTRY_PATH = Path(__file__).resolve().parent / "techniques.json"
_DEFAULT_CATALOG_PATH = Path(__file__).resolve().parent / "resources" / "catalog.csv"


def load_registry(path=None) -> Dict[str, dict]:
    path = Path(path) if path else _REGISTRY_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    return {t["id"]: t for t in data["techniques"]}


def load_catalog(path=None) -> List[dict]:
    path = Path(path) if path else _DEFAULT_CATALOG_PATH
    path = Path(path)
    if not path.is_file():
        return []
    # F5 (correctness, MAJOR, 2026-09-30 fix round): utf-8-sig, not utf-8 -- same BOM
    # hazard as labels.csv/review log.csv if the team edits the catalog in Excel.
    with open(path, "r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def seed_int(
    bank_sha: str, labels_sha: str, persona: Optional[str], region: str, seed,
    career: Optional[str] = None,
) -> int:
    """R-20 determinism: derive the per-build RNG seed from every input that can
    change the output (spec section 0). `career` is Amendment A's (2026-09-30)
    third placement axis — included in the hash only when given, so every
    pre-Amendment call site (and every two-axis --persona/--region build without
    --career-stage) hashes exactly as it always did."""
    import hashlib
    payload = f"{bank_sha}|{labels_sha}|{persona}|{region}|{seed}"
    if career:
        payload += f"|{career}"
    return int(hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16], 16)


@dataclass(frozen=True)
class BuildConfig:
    techniques: Tuple[str, ...]
    seed: int = 0
    include_unreviewed: bool = False
    # F4 (traceability/correctness, MAJOR, 2026-09-30 fix round): `revise` is a
    # distinct, model-self-flagged "this may have departed from the original
    # competency/answer" status (spec section 7 / R-11) — it is not the same risk
    # tier as a plain not-yet-reviewed draft, so it gets its own opt-in flag
    # rather than riding along on --include-unreviewed.
    include_revise: bool = False
    allow_mock: bool = False
    dimension_order_override: Optional[Dict[str, List[str]]] = None
    # Amendment A (2026-09-30): None means "derive from the registry's per-career
    # default" (techniques.json params.direction_by_career, keyed on
    # placement.career_stage, falling back to the technique's own flat `direction`
    # when career_stage is unset/unknown) — see `apply()`. An explicit value here
    # always wins over that derivation.
    difficulty_direction: Optional[str] = None


@dataclass(frozen=True)
class SetItem:
    position: int
    question: Question
    options: Tuple[Tuple[str, str], ...]
    correct_letter: str
    hint: str
    resource_url: Optional[str]
    resource_provider: Optional[str]
    variant_axis: Optional[str]
    variant_key: Optional[str]
    provenance_id: Optional[str]
    review_status: Optional[str]
    source: str  # original | llm | mock
    adaptable: str = ""  # effective_adaptable() from labels — carried for export.py's CSV


@dataclass(frozen=True)
class OrderedSet:
    items: Tuple[SetItem, ...]
    persona: Optional[str]
    region: str
    techniques_applied: Tuple[str, ...]
    skipped: Dict[str, str]
    # F1 (traceability, BLOCKER, 2026-09-30 fix round): qids whose cached variant
    # record was dropped at join time because its own stored qhash disagreed
    # with the bank's current qhash for that qid (a stale cache from a different
    # bank version, or a tampered/mismatched file) -- the original bank content
    # was delivered instead. Always reported, never silently swallowed; checks.py's
    # R-16 surfaces a non-empty list as a FAIL.
    qhash_mismatches: Tuple[str, ...] = ()


@dataclass
class _Working:
    eff_q: Question
    resource_url: Optional[str]
    resource_provider: Optional[str]
    variant_axis: Optional[str]
    variant_key: Optional[str]
    provenance_id: Optional[str]
    review_status: Optional[str]
    source: str


def _axis_for_question(q: Question) -> str:
    return "region" if q.dimension == "Cultures" else "persona"


def _resolve_variant(
    q: Question, placement: Placement, labels_by_qid: Dict[str, LabelRow],
    variants: Dict[Tuple[str, str, str], dict], config: BuildConfig,
) -> _Working:
    """Join step: pick variant content for this question if one applies, is reviewed
    (or --include-unreviewed / --include-revise), is not mock-sourced (unless
    --allow-mock), and its own stored qhash still agrees with the bank's qhash for
    this qid; else fall back to the original bank content. Cultures questions use
    the region axis only; every other question uses the persona axis only if
    adaptable (the two axes are kept independent per SOW R-21 note).

    Returns `(working, qhash_mismatch: bool)` — see `apply()`, which collects the
    mismatch flag per qid into `OrderedSet.qhash_mismatches` (F1, traceability,
    BLOCKER, 2026-09-30 fix round)."""
    axis = _axis_for_question(q)
    key = placement.region if axis == "region" else placement.persona
    # Draft-2 review page (2026-10-28): its persona records are keyed "<persona>-<career
    # stage>" (review.build_draft2_records, rule R1). When the placement has a career stage and
    # such a record exists it is the one used; with only bare persona keys -- everything the
    # generator writes -- nothing changes, so Amendment A's "career stage never changes
    # delivered content" still holds for every variants directory that has no staged records.
    if axis == "persona" and key and placement.career_stage:
        staged = f"{key}-{placement.career_stage}"
        if (q.qid, axis, staged) in variants:
            key = staged
    label = labels_by_qid.get(q.qid)
    eligible = (axis == "region") or (axis == "persona" and label is not None
                                        and label.effective_adaptable() == "adaptable")

    record = variants.get((q.qid, axis, key)) if (eligible and key) else None
    qhash_mismatch = False
    if record is not None:
        record_qhash = record.get("qhash")
        # R6 (round-2 fix, 2026-09-30): a record with NO qhash field at all used
        # to be accepted unconditionally (the `and` short-circuited past the
        # comparison) — the only way to reach that state is a hand-edited or
        # foreign cache file (every record the code itself writes always
        # carries a qhash), so it is exactly the unverifiable case this guard
        # exists for. Missing is now treated the same as mismatched: never
        # deliver it un-checked.
        if not record_qhash or record_qhash != q.qhash:
            # F1: this cache entry's content was generated against a DIFFERENT
            # question than the one this qid now resolves to in the loaded bank
            # (a stale cache from another bank version, a block-swapped bank, or
            # a tampered file). Never deliver it — fall through to the original.
            qhash_mismatch = True
            record = None
    if record is not None:
        # D1 (MAJOR, round-3 fix, 2026-09-30): this reads whatever
        # `review_status` is on the record passed in, so it is only as
        # trustworthy as that field's origin. The real guarantee lives in
        # variants.load_variants, the one place every caller (cmd_build,
        # cmd_review_batches, cmd_kpi, cmd_check) loads a cache record from
        # disk: it neutralizes anything other than "unreviewed"/"revise" (the
        # only two statuses the generator itself ever writes) to
        # "unreviewed" BEFORE this function ever sees it, so "approved" can
        # only arrive here via a real --review-log row through
        # join_review_status/resolve_review_status, never from a hand-edited
        # or foreign cache file on disk.
        status = record.get("review_status", "unreviewed")
        is_mock = record.get("source") == "mock"
        # F4 (traceability/correctness, MAJOR): --include-unreviewed admits ONLY
        # `unreviewed`; `rejected` is never delivered under any flag, and
        # `revise` needs its own --include-revise opt-in.
        # R3 (round-2 fix, 2026-09-30): `stale` (an approval that no longer
        # matches the regenerated text — variants.resolve_review_status) is
        # gated the same way `unreviewed` is: --include-unreviewed admits it as
        # a draft, carrying its own true "stale" status through to the CSV/HTML
        # (never silently reported as "approved").
        reviewed_ok = (
            status == "approved"
            or (status in ("unreviewed", "stale") and config.include_unreviewed)
            or (status == "revise" and config.include_revise)
        )
        mock_ok = (not is_mock) or config.allow_mock
        # F16 (traceability, MINOR): a cache record with no actual generated
        # content (refused, or a batch result that came back missing/errored)
        # must never be adopted as if it were real reviewed/unreviewed output.
        has_content = not record.get("refused") and not record.get("error")
        if reviewed_ok and mock_ok and has_content:
            eff_q = replace(
                q, stem=record.get("stem", q.stem), correct=record.get("correct", q.correct),
                distractors=tuple(record.get("distractors") or q.distractors),
                hint=record.get("hint", q.hint),
            )
            working = _Working(
                eff_q=eff_q, resource_url=None, resource_provider=None,
                variant_axis=axis, variant_key=key, provenance_id=record.get("provenance_id"),
                review_status=status, source=("mock" if is_mock else "llm"),
            )
            return working, qhash_mismatch
    working = _Working(
        eff_q=q, resource_url=None, resource_provider=None, variant_axis=None,
        variant_key=None, provenance_id=None, review_status=None, source="original",
    )
    return working, qhash_mismatch


def _best_catalog_row(rows: List[dict], qid: str, placement: Placement) -> Optional[dict]:
    candidates = [r for r in rows if r.get("qid") == qid]
    if not candidates:
        return None

    def score(r: dict) -> int:
        s = 0
        if r.get("persona") == placement.persona:
            s += 4
        if r.get("region") and r.get("region") == placement.region:
            s += 2
        if r.get("format") and r.get("format") == placement.preferred_format:
            s += 1
        return s

    best = max(candidates, key=score)
    return best if score(best) > 0 else None


def apply_resource_match(items: List[_Working], placement: Placement, catalog: List[dict]) -> None:
    """Fill resource_url/resource_provider in place: the catalog match if one exists,
    else the (possibly variant-rewritten) hint's own original link(s)."""
    from urllib.parse import urlsplit
    for w in items:
        row = _best_catalog_row(catalog, w.eff_q.qid, placement)
        if row is not None:
            w.resource_url = row.get("url") or None
            w.resource_provider = row.get("provider") or None
            continue
        if w.eff_q.links:
            w.resource_url = w.eff_q.links[0]
            host = urlsplit(w.resource_url).netloc.split(":")[0].lower()
            w.resource_provider = host[4:] if host.startswith("www.") else host
        else:
            w.resource_url = None
            w.resource_provider = None


def apply_dimension_blocks(
    items: List[_Working], placement: Placement, dimension_order: Dict[str, List[str]],
    rng: random.Random,
) -> List[_Working]:
    persona_key = placement.persona if placement.persona in dimension_order else "industry"
    order = dimension_order.get(persona_key) or list(dict.fromkeys(w.eff_q.dimension for w in items))
    by_dim: Dict[str, List[_Working]] = {}
    for w in items:
        by_dim.setdefault(w.eff_q.dimension, []).append(w)
    result: List[_Working] = []
    for dim in order:
        block = by_dim.pop(dim, [])
        rng.shuffle(block)
        result.extend(block)
    # any dimension not named in the configured order (should not happen for the six
    # canonical dimensions, but keep the set complete rather than silently dropping).
    for dim, block in by_dim.items():
        rng.shuffle(block)
        result.extend(block)
    return result


def apply_difficulty_ramp(
    items: List[_Working], labels_by_qid: Dict[str, LabelRow], direction: str,
    rng: random.Random,
) -> Tuple[List[_Working], Optional[str]]:
    rated = []
    unrated = []
    for w in items:
        label = labels_by_qid.get(w.eff_q.qid)
        diff = label.effective_difficulty() if label else ""
        if diff:
            rated.append((int(diff), w))
        else:
            unrated.append(w)
    if not rated:
        return items, "skipped: no difficulty labels"
    reverse = (direction == "hard_first")
    rated.sort(key=lambda pair: pair[0], reverse=reverse)
    rng.shuffle(unrated)
    return [w for _, w in rated] + unrated, None


def _balanced_positions(n: int, letters: Sequence[str], rng: random.Random) -> List[str]:
    """F12 (correctness, MINOR, 2026-09-30 fix round): the remainder (n not evenly
    divisible by len(letters)) used to always land on the FIRST `remainder`
    letters in alphabetical order (A, then B, then C, ...), which is a
    letter-position bias the spec's own "max share <=30% for n>=4" claim did not
    account for — measured on 2000 seeds: n=5 gave letter A a 2/5=40% share on
    every seed, because A got the extra item every single time. The remainder
    must be assigned to a seeded-random subset of letters instead."""
    base = n // len(letters)
    remainder = n - base * len(letters)
    counts = {letter: base for letter in letters}
    for letter in rng.sample(list(letters), remainder):
        counts[letter] += 1
    positions: List[str] = []
    for letter in letters:
        positions.extend([letter] * counts[letter])
    rng.shuffle(positions)
    return positions


def assign_answer_positions(
    items: List[_Working], rng: random.Random,
) -> List[Tuple[Tuple[Tuple[str, str], ...], str]]:
    """Balanced correct-letter assignment (grouped by each question's own option
    count, almost always 4) plus a per-question distractor-order shuffle (spec
    section 6, `shuffle` technique)."""
    groups: Dict[int, List[int]] = {}
    for idx, w in enumerate(items):
        n_opts = 1 + len(w.eff_q.distractors)
        groups.setdefault(n_opts, []).append(idx)

    letter_for_idx: Dict[int, str] = {}
    for n_opts, idxs in groups.items():
        letters = list(string.ascii_uppercase[:n_opts])
        positions = _balanced_positions(len(idxs), letters, rng)
        for idx, letter in zip(idxs, positions):
            letter_for_idx[idx] = letter

    results = []
    for idx, w in enumerate(items):
        q = w.eff_q
        n_opts = 1 + len(q.distractors)
        letters = list(string.ascii_uppercase[:n_opts])
        correct_letter = letter_for_idx[idx]
        distractors = list(q.distractors)
        rng.shuffle(distractors)
        d_iter = iter(distractors)
        options = []
        for letter in letters:
            if letter == correct_letter:
                options.append((letter, q.correct))
            else:
                options.append((letter, next(d_iter)))
        results.append((tuple(options), correct_letter))
    return results


def options_in_source_order(items: List[_Working]) -> List[Tuple[Tuple[Tuple[str, str], ...], str]]:
    """No `shuffle` technique: correct answer stays first (letter A), distractors in
    their original order — this is also what documents the bank's own 100%-A baseline
    (R-06 INFO row) when reproduced on the raw bank."""
    results = []
    for w in items:
        q = w.eff_q
        n_opts = 1 + len(q.distractors)
        letters = list(string.ascii_uppercase[:n_opts])
        options = [(letters[0], q.correct)] + [
            (letters[i + 1], d) for i, d in enumerate(q.distractors)
        ]
        results.append((tuple(options), letters[0]))
    return results


def apply(
    bank: Bank, labels: List[LabelRow], placement: Placement, config: BuildConfig,
    variants: Dict[Tuple[str, str, str], dict], rng: random.Random,
    *, catalog: Optional[List[dict]] = None,
) -> OrderedSet:
    labels_by_qid = {r.qid: r for r in labels}
    catalog = catalog if catalog is not None else load_catalog()
    registry = load_registry()

    working: List[_Working] = []
    qhash_mismatches: List[str] = []
    for q in bank.questions:
        w, mismatch = _resolve_variant(q, placement, labels_by_qid, variants, config)
        working.append(w)
        if mismatch:
            qhash_mismatches.append(q.qid)
    apply_resource_match(working, placement, catalog)

    applied: List[str] = ["variants_join", "resource_match"]
    skipped: Dict[str, str] = {}
    ordered = working
    order_set = False

    if "difficulty_ramp" in config.techniques:
        direction = config.difficulty_direction
        if direction is None:
            # Amendment A: derive from the per-career default when the caller did
            # not pin an explicit direction.
            by_career = registry["difficulty_ramp"]["params"].get("direction_by_career") or {}
            direction = (
                by_career.get(placement.career_stage)
                or registry["difficulty_ramp"]["params"].get("direction", "easy_first")
            )
        ordered, skip_reason = apply_difficulty_ramp(
            working, labels_by_qid, direction, rng,
        )
        if skip_reason:
            skipped["difficulty_ramp"] = skip_reason
        else:
            applied.append("difficulty_ramp")
            order_set = True
    elif "dimension_blocks" in config.techniques:
        dim_order = dict(
            config.dimension_order_override or registry["dimension_blocks"]["params"]["dimension_order"]
        )
        # Amendment A: a per-career override of one persona's block order, if the
        # registry names one for this career_stage; defaults to the unmodified
        # persona-level order (an empty/absent override is a documented no-op).
        by_career = registry["dimension_blocks"]["params"].get("dimension_order_by_career") or {}
        career_overrides = by_career.get(placement.career_stage) or {}
        persona_key = placement.persona if placement.persona in dim_order else "industry"
        if career_overrides.get(persona_key):
            dim_order[persona_key] = career_overrides[persona_key]
        ordered = apply_dimension_blocks(working, placement, dim_order, rng)
        applied.append("dimension_blocks")
        order_set = True

    if "shuffle" in config.techniques:
        if not order_set:
            ordered = list(ordered)
            rng.shuffle(ordered)
        position_results = assign_answer_positions(ordered, rng)
        applied.append("shuffle")
    else:
        position_results = options_in_source_order(ordered)

    items = []
    for i, (w, (options, correct_letter)) in enumerate(zip(ordered, position_results)):
        label = labels_by_qid.get(w.eff_q.qid)
        items.append(SetItem(
            position=i + 1, question=w.eff_q, options=options, correct_letter=correct_letter,
            hint=w.eff_q.hint, resource_url=w.resource_url, resource_provider=w.resource_provider,
            variant_axis=w.variant_axis, variant_key=w.variant_key,
            provenance_id=w.provenance_id, review_status=w.review_status, source=w.source,
            adaptable=label.effective_adaptable() if label else "",
        ))

    return OrderedSet(
        items=tuple(items), persona=placement.persona, region=placement.region,
        techniques_applied=tuple(applied), skipped=skipped,
        qhash_mismatches=tuple(qhash_mismatches),
    )
