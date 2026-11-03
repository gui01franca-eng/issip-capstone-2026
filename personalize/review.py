# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""review.py — R-08 review batches, R-09 review log reader, and the KPI (Section 2.2
of the SOW: scenario personalization coverage).

Revised 2026-10-28 by Claude Sonnet 5.5 (a workflow subagent, via Claude Code) at the
direction of Guilherme Franca (Treasurer); see AI-USE.md. Added: the review-page importer
and converter in the last section of this file (draft-2 review page -> variant records ->
repo review log), and `kpi`'s optional `persona_keys` / `region_keys_by_qid`. Nothing that
existed before changed behaviour. Corrected 2026-10-29 by Claude Sonnet 5.5 (a workflow
subagent) after an independent verifier's report: rule R6 (records every voice blocks are no
longer withheld), edited-record detection, the order of `superseded`; see AI-USE.md.
Corrected 2026-10-30 by Claude Sonnet 5.5 (a workflow subagent) after a third verifier: the
import now writes a manifest (`draft2-manifest.json`: every record's variant_sha, page sha and
component shas at import time) that the converter checks every record against, because the page
sha cannot see a swapped correct answer; an approval that carries a 'yes' flag is a rejected row
(`flagged-approval`) that still withholds a clean approval of the same record, the conservative reading; reviewer names are NFKC-normalized before they are compared; see
AI-USE.md.
Revised 2026-11-03 by Claude Sonnet 5.5 (a subagent, via Claude Code) at the direction of
Guilherme Franca (Treasurer): the review page of 2026-11-03 (sponsor-content 2faab6d) has a fifth
item axis, "region+sector-stage" (the lead-in + regional version a regional branch serves: 90
items), which the importer rejected as an unknown axis and whose two-part sha the row check
rejected as malformed. It is now a first-class item type (rule R9); a page without it imports
byte for byte as before; see AI-USE.md."""
from __future__ import annotations

import csv
import datetime
import hashlib
import json
import random
import re
import string
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from personalize.bank import Bank, Question
from personalize.labels import LabelRow
from personalize.survey import CAREER_STAGE_KEYS
from personalize.variants import compute_variant_sha, resolve_review_status, variant_path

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
    *, persona_keys: Sequence[str] = PERSONA_KEYS,
    region_keys_by_qid: Optional[Mapping[str, Sequence[str]]] = None,
) -> dict:
    """`log` is the dict-of-full-rows shape `read_log` returns. `bank` is optional
    (omitting it skips the "variant text actually differs from the original"
    sub-check, for callers — tests included — that only have labels/variants in
    hand); every other F3 gate (reviewer named, no competency/answer drift,
    not refused/errored) is enforced either way.

    `persona_keys` (default PERSONA_KEYS) are the persona-axis keys a non-Cultures
    adaptable question needs ALL approved to count as covered; the draft-2 review page
    uses the nine "<sector>-<stage>" keys. `region_keys_by_qid` (default None) is how a
    Cultures question that has regional versions for only some regions is scored: None
    keeps the original rule (every Cultures qid needs all six REGION_KEYS approved);
    given, a Cultures qid needs exactly the regions listed for it approved, and a
    Cultures qid with no entry (or an empty one) counts in neither `regional_total` nor
    `regional_covered`. `review.draft2_kpi_keys` derives both from an imported draft-2
    variants dict. Callers that pass neither get the behaviour they always had."""
    persona_keys = tuple(persona_keys)
    if not persona_keys:
        raise ValueError("kpi: persona_keys must name at least one persona-axis key")
    adaptable_qids = [r.qid for r in labels
                       if r.effective_adaptable() == "adaptable" and r.dimension != "Cultures"]
    cultures_qids = [r.qid for r in labels if r.dimension == "Cultures"]
    if region_keys_by_qid is None:
        regional_qids = cultures_qids

        def regions_for(qid: str) -> Sequence[str]:
            return REGION_KEYS
    else:
        regional_qids = [qid for qid in cultures_qids if region_keys_by_qid.get(qid)]

        def regions_for(qid: str) -> Sequence[str]:
            return tuple(region_keys_by_qid[qid])
    bank_by_qid = bank.by_qid() if bank is not None else {}

    def approved(qid: str, axis: str, key: str) -> bool:
        row = log.get((qid, axis, key))
        variant_record = variants.get((qid, axis, key))
        original_stem = bank_by_qid[qid].stem if qid in bank_by_qid else None
        return _is_clean_approval(row, variant_record, original_stem)

    scenario_covered = sum(
        1 for qid in adaptable_qids if all(approved(qid, "persona", p) for p in persona_keys)
    )
    regional_covered = sum(
        1 for qid in regional_qids if all(approved(qid, "region", r) for r in regions_for(qid))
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
        "regional_total": len(regional_qids),
        "regional_coverage": (regional_covered / len(regional_qids)) if regional_qids else 0.0,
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


# =============================================================================== review page
# The team's draft-2 review page (a filled `issip-variant-review.html`) and this repo's
# review pipeline. The page shows 960 items for reviewers and exports a CSV whose columns
# are the repo's LOG_COLUMNS but whose values are the page's own (share number as batch_id,
# a 16-hex item sha, hyphenated keys, yes/no flags, no provenance_id). This section does two
# things, so that a decision the page exports can be checked against the exact text a
# candidate is served:
#
#   1. IMPORT  -- read the page's own `const DATA = [...]` and write one repo variant record
#      per reviewable thing (`build_draft2_records`, `write_draft2_variants`);
#   2. CONVERT -- read the page's exported CSV and write repo `log.csv` rows that bind to
#      those records through `variants.resolve_review_status` (`convert_page_export`).
#
# WHAT THE BINDING PROVES, AND WHAT IT DOES NOT. A log row this code writes is bound, by
# `provenance_id` and the 64-hex `variant_sha`, to a repo RECORD. `match_served_instances`
# proves ONE direction against the branch files: every served (non-composite) instance equals
# exactly one record (5,310 of 5,310 on the 2026-10-28 draft-2 page). It does not prove the
# other direction. 69 of the page's 960 records -- the 50 plain-language rewrites, the 10
# regional versions and the 9 lead-ins of Q032 -- are review-bound but equal NO served
# instance: the site serves a plain rewrite only as the tail of a lead-in, a regional version
# only inside a lead-in + regional composite (the 90 instances rule R7 leaves bound to no
# record) and Q032 only as such composites. A decision on one of those 69 is a decision on a
# part of what a candidate sees, and nobody reviewed a composite as a whole; R-21's count of
# approved regional versions counts approvals of that kind. The weak link at the OTHER end is
# the page: it stores a click under "<qid>|<key>" only, and its CSV export stamps
# the item's CURRENT sha from the page it is running, not the sha of the text the reviewer
# looked at. So the sha check (`sha-mismatch`) proves only that the export and the import come
# from the same page build; it does not prove the reviewer judged that build's text. If a page
# is rebuilt with changed wording while a reviewer's browser still holds an earlier click on
# that item, the old click is exported with the new sha and converts cleanly. Two controls
# exist here: `not_before` (CLI `--not-before DATE`, the date of the page build) rejects every
# decision dated earlier as `predates-page-build` -- the page stamps a UTC day, so this compares
# UTC days, and a click made on a US evening carries the next day's date -- and the summary
# repeats `records_fingerprint`. The real fix belongs in the page (store the sha at click time
# and export that one, or version its store key per build); until then, treat decisions made
# before a rebuild as not made.
#
# THE IMPORT MANIFEST, AND WHAT IT PROVES. The import writes `draft2-manifest.json` into the
# variants directory (`write_draft2_manifest`, read back by `read_draft2_manifest`): for every
# record its key, its 64-hex `variant_sha` (`compute_variant_sha`: stem, correct answer,
# distractors, hint), the page sha of its primary item and the sha of every component.
# `convert-review-export` checks each record file against it and treats a record that departs
# as EDITED: no log row, listed under `edited_detail` with reason 'manifest'. `kpi`, `check` and
# `build` withhold the logged decisions of such a record (`manifest_departures`). A record
# departs when its stored variant_sha is not the manifest's, when its text no longer hashes to
# the manifest's variant_sha, when its page sha or component shas differ, or when the manifest
# does not list it at all (a file left by an earlier import, or added by hand); a manifest
# entry with no record file is listed as `manifest_missing`. This is what finds a changed
# CORRECT ANSWER. The page sha covers the stem and the four options but not which letter is
# right, and `primary_text_matches_page_sha` tries all four positions for the correct text, so a
# record whose correct text was swapped with a distractor and whose variant_sha was recomputed
# passes the page-sha check (measured 2026-10-30 on a scenario, a lead-in, a region and a plain
# record: each converted as approved, with a changed answer key). The manifest sees it, and sees
# a hint edit too (the hint is part of variant_sha). What it does NOT prove: it is a plain file
# next to the records and is not signed, so a person who rewrites a record AND the manifest is
# not found by it (the control is `records_fingerprint`, which the import prints and the summary
# repeats, and the manifest's own sha256, which the import prints); it covers the four text
# fields and the shas, not `qhash` or `change_note`; it says nothing about which text a reviewer
# judged (that weakness is the page's, above); and a variants directory imported before the
# manifest existed has none, so the converter refuses to run on it unless `--no-manifest` is
# passed, and then the page-sha check is the only signal left, which cannot see a swapped answer.
# The page-sha check stays as a second signal.
#
# THE RULES (decided by the planner of this work; the docstrings below restate them and
# tests/test_review_page.py pins each one with synthetic data only):
#
#   R1  Keys. A sector-stage version (page axis "sector-stage") and a workplace lead-in
#       (page axis "sector-stage-leadin") are repo axis "persona", key "<sector>-<stage>"
#       (industry|academia|government x early|mid|late, spelled as the page spells them). A
#       plain-language rewrite is axis "plain", key "plain". A regional version is axis
#       "region", key = the region with underscores (east_asia, south_asia, middle_east,
#       africa, south_america, western), so it matches REGION_KEYS.
#   R2  Text. A record carries the text a candidate is SERVED where one exists. A persona
#       record of a scenario question is the version itself. A persona record of a lead-in
#       question has stem = lead-in + " " + plain stem, with the correct answer, the three
#       distractors (letter order) and the hint of the plain rewrite. A plain record is the
#       plain rewrite. A region record is the regional text alone (no lead-in). The correct
#       answer is the text of the answer letter; the distractors are the other three option
#       texts in letter order; every record's hint is the question's plain hint.
#   R3  Identity. provenance_id = "draft2:" + the page's 16-hex sha of the ITEM the record is
#       made from (the lead-in item for a lead-in persona record); `component_shas` lists the
#       sha of every page item the record depends on, primary item first. source =
#       "draft2-page", review_status = "unreviewed". variant_sha is `compute_variant_sha`.
#   R4  Rows. A page row is converted only if its (qid, axis, key) is an item the import
#       knows, its 16-hex sha equals that item's sha, its outcome, flags, reviewer and
#       date are well formed, and it does not approve while raising a flag (outcome approved
#       with a 'yes' flag is `flagged-approval`: the page's Approve button clears both flags,
#       so only a hand-edited export carries one, and it contradicts itself); otherwise it is
#       REJECTED with a reason, never silently converted. batch_id becomes "B-<qid>";
#       provenance_id and variant_sha become those of the matching repo RECORD (64-hex sha
#       from `compute_variant_sha`); yes/no become y/n.
#       A row rejected for `flagged-approval` ALONE (every other check passes: a known item, the
#       matching sha, a valid outcome, flags, reviewer and date, not predating the page build) is
#       never converted into a log row and stays listed under `rejected`, but it is not simply
#       dropped: it is held as a SHADOW BLOCKING VOICE (rule R6) and still withholds a co-reviewer's
#       clean approval of the records that depend on its item. That is the conservative choice. The
#       row contradicts itself, so it is no evidence that the reviewer approves; but it is no
#       evidence that the reviewer has no doubt either, and an approval it contradicts must not be
#       delivered over it. (A row with any other problem as well, such as a placeholder reviewer, is
#       a plain rejected row and holds nothing.)
#   R5  Combination. A persona record of a lead-in question depends on TWO page items (the
#       lead-in and the plain rewrite): its row is emitted only when the same reviewer has a
#       decision on both; outcome = rejected if either is rejected, else revise if either is
#       revise, else approved; flags are OR'd; notes are joined with " | "; date = the later
#       date. A scenario version, a plain record and a region record map 1:1. (A lead-in
#       question with no plain item, such as Q032 whose plain text is carried by its regional
#       versions, depends on its lead-in alone.) A reviewer who decided only SOME of a
#       record's items is PARTIAL for it: the summary always lists that reviewer and what they
#       decided (`partial`), whether or not another reviewer completed the record. A partial
#       reviewer never gets a row of their own for the record, and a part that is approved
#       decides nothing; a part that blocks is a voice on the record (rule R6).
#   R6  Voices, conflicts and blocks. The VOICES on a record are the decisions of the reviewers
#       who completed it (each one's combined decision, rule R5) and of the reviewers who
#       decided only a PART of it and blocked that part (revise or rejected, with or without a
#       raised flag; a partial approval is no voice). A SHADOW voice (see the last bullet) is not
#       one of these and is left out of everything below until that bullet. Then:
#         - no voice: the record is pending, no row;
#         - every voice approves cleanly: one row for each reviewer who completed the record;
#         - some voice approves cleanly and some voice blocks: the record is CONFLICTED. It gets
#           NO log row, so it reads 'unreviewed' and `read_log`'s latest-row-wins can never turn
#           the disagreement into an approval by file order, date or name; the summary lists it
#           (`conflicts`) with every voice. A rejected plain rewrite conflicts in this way with
#           every lead-in record that is served with it, wherever someone approved the whole;
#         - every voice blocks: NOT a conflict. Nobody approves, so the record is blocked
#           whatever the voices disagree about, and withholding it would only leave it reading
#           'unreviewed' (which `build --include-unreviewed` delivers; rejected text it never
#           delivers). If someone completed the record and the voices hold one decision, each such
#           reviewer gets a row. Otherwise (the voices differ in outcome or flags, or nobody
#           completed the record) ONE row holds every voice: outcome = the most severe (rejected,
#           then revise), both flags OR'd, notes joined with " | ", the latest date, reviewer =
#           the names joined with "+". A part-voice contributes the name of the blocked component
#           to the notes. The summary lists these rows under `blocking_disagreements` (someone
#           completed the record) and `blocked_by_component` (nobody did: a lone rejection of a
#           plain rewrite so blocks every lead-in record that embeds it), so nothing is hidden.
#           A row made of blocking voices never says 'approved'. (A guard: R4 rejects an approval
#           that raises a flag, so no converted row is one; `_compose_blocking_row` still writes
#           'revise' for a set of voices that only raised flags.)
#         - SHADOW voices. A row rejected for `flagged-approval` alone (rule R4) is a shadow
#           blocking voice on every record that depends on its item: the item's own record and,
#           when the item is a plain rewrite, every lead-in record that embeds it as a component
#           (the way the block of a part-voice propagates). It is never converted into a log row,
#           never joins a composed blocking row, never counts as agreement with the real blocking
#           voices and never changes a record whose real voices all block. It matters in ONE
#           case: where some real voice approves a record cleanly, the shadow voice counts as a
#           blocking voice against that approval, whoever the reviewers are (the shadow reviewer's
#           own clean approval included), so the record is CONFLICTED (no log row, it reads
#           'unreviewed', listed under `conflicts`) and the shadow voice is shown there with the
#           outcome 'approved', its flags and `rejected_row: true`, so a reader sees that it
#           comes from a rejected row. A record with ONLY shadow voices stays pending. The
#           summary counts the rows held this way (`shadow_voice_count`). This is the
#           conservative choice: it never lets a clean approval stand over a row that says the
#           competency or the correct answer changed, and the cost is a withheld record the
#           reviewers can free by correcting that one row and exporting again.
#       (Earlier versions: the first wrote every reviewer's row ordered by (qid, axis, key, date,
#       reviewer), so that order picked the survivor, and an approval could outlast a rejection;
#       the second called ANY difference between voices a conflict, which withheld records every
#       voice had rejected. A verifier found both.) The rows of the log are ordered by (qid,
#       axis, key, date, reviewer); where several reviewers agree they differ only in reviewer,
#       date and notes.
#   R7  Served composites. Where a regional version and a lead-in are both served together
#       (stem = lead-in + " " + regional stem), the served text is neither the regional record nor
#       the lead-in record. On a page with no composite items (the 2026-10-28 build) those
#       instances are reported as unbound, not bound to either decision. On a page that has them
#       (rule R9) each composite is a record of its own and binds to the instance it describes;
#       only a lead-in x region combination with no composite record is reported as unbound.
#   R8  Named reviewers only. The page writes "me" (an exporter with no name) and "A reviewer"
#       (every other reviewer with no profile name or label) for DIFFERENT people alike, so a
#       row carrying either is REJECTED as `placeholder-reviewer`: it is not named sign-off
#       (SOW Table A-1), and equal names would be merged into one reviewer by the rules above.
#   R9  Composites. The 2026-11-03 build of the page reviews what a regional branch actually
#       serves, a workplace lead-in in front of the region's version, as an item of its own: page
#       axis "region+sector-stage" (90 items on that page: Q032 54, Q037 18, Q038 18), page key
#       "<region>+<sector>-<stage>" as the page spells the region (east-asia+industry-early) and
#       item sha "<regional sha>+<lead-in sha>": two 16-hex page shas joined by "+" (measured on
#       all 90: the first is the sha of the question's regional item, the second the sha of the
#       lead-in). That two-part sha is NOT `page_item_sha` of the composite's own text, so it is
#       checked against its two halves instead (below), and only the composite axis may carry it:
#       a row for any other axis must still carry a 16-hex sha, and a row for this axis a two-part
#       one (rule R4's bad-sha / sha-mismatch).
#       Keys and text. Repo axis "composite", key "<region>+<sector>-<stage>" with the region
#       spelled as in rule R1 (east_asia+industry-early), so the key names the two records whose
#       text it joins: (qid, "region", east_asia) and (qid, "persona", industry-early). Text (R2):
#       stem = lead-in + " " + the regional stem, options = the regional options, hint = the
#       question's plain hint. The record also holds the lead-in text (`lead_in`), because the
#       page-sha check recovers the regional stem from it.
#       Identity (R3): the composite sha is the record's primary and only component, and
#       provenance_id = "draft2:" + that sha, so a log row carries both halves; the import
#       manifest lists them apart (`parts`: regional, lead_in).
#       What the import checks (strict, like the other items): key, region, sector and stage agree;
#       the regional half is the sha of the page's regional item for that region; the lead-in half
#       is `page_item_sha` of lead-in + " " + the plain stem with the plain options (the lead-in
#       ITEM need not be on the page: the 2026-11-03 page no longer has Q032's nine lead-ins as
#       items, yet its 54 Q032 composites still carry their sha); stem = lead-in + " " + the
#       regional stem; options = the regional options. It cannot see the lead-in half of a record
#       afterwards (the record holds no plain stem), the same limit as a lead-in record's plain
#       component.
#       Combination: rule R5 does NOT apply. A composite depends on ONE page item, its own card,
#       so it maps 1:1 like a scenario version or a regional version: a reviewer who decided the
#       composite card has decided the record, and one row is written for them. Why its own
#       record and not folded into another: (1) the page stores a click per card under
#       "<qid>|<key>" and exports it with the card's own sha, so a composite row is evidence about
#       the joined text and about nothing else; (2) folding it into the regional record would turn
#       a click on a lead-in + regional card into an approval or rejection of the regional text
#       alone, which R-21 counts, and one rejected composite would block a regional record that
#       eight other composites share; folding it into the lead-in record would do the same to
#       R-08's persona records; (3) R5 exists because a lead-in record is served as TWO cards
#       (lead-in and plain rewrite) that must both be judged; a composite is judged as one.
#       Not built, a decision for Gui: a rejected regional or lead-in record does not block the
#       composites that join it (as a rejected plain rewrite blocks the lead-in records, rule R6).
#       The record is a separate record with a separate decision; the converter reports each as
#       decided and leaves the comparison to the reader.
#
# Beyond the rules (each pinned by a test): the import also needs the question's `qhash`
# (from the bank or the served branch files) or `build` will drop its records; reviewer names
# are matched after NFKC normalization, ignoring case and spacing (the NFC and NFD spellings of
# one name are one reviewer); the same reviewer deciding the same item twice keeps
# the later date, and on the same date the more severe decision (so the choice never depends
# on file order); a blank date is accepted but an ill-formed one is rejected (only YYYY-MM-DD:
# `fromisoformat` also takes 20261029 and 2026-W44-4, which would compare wrongly as text);
# only "yes"/"no" are flags; a record whose text was edited after the import is not converted
# (the reviewers saw the imported text, not the edit) -- the manifest finds that (see THE
# IMPORT MANIFEST). Without a manifest (`convert_page_export(..., manifest=None)`, or the CLI's
# `--no-manifest`) `edit_check` finds it when the stored variant_sha no longer matches the text,
# and also when the text was edited AND the variant_sha restamped, because the record's stem
# and answer texts then no longer hash to the page sha of the item it was made from; what the
# page sha cannot see is the hint and WHICH option is the correct answer (a swap of the correct
# text with a distractor), so those edits slip through when there is no manifest (compare
# `records_fingerprint`); and nothing that is not a draft-2 import is overwritten, and no log is
# overwritten, without --force (which replaces the WHOLE log: rows already in it are lost).
# The page's reviewer names are not reconciled: one person
# exported as "Gui" and as "Guilherme Franca" is two reviewers here (an approval and a block
# from those two names is a conflict, two approvals are two rows).

DRAFT2_SOURCE = "draft2-page"
DRAFT2_PROVENANCE_PREFIX = "draft2:"

# The page's own axis names (what its export writes in the `axis` column).
PAGE_AXIS_SECTOR_STAGE = "sector-stage"
PAGE_AXIS_LEADIN = "sector-stage-leadin"
PAGE_AXIS_PLAIN = "plain-language"
PAGE_AXIS_REGION = "region"
PAGE_AXIS_COMPOSITE = "region+sector-stage"
PAGE_AXES = (PAGE_AXIS_SECTOR_STAGE, PAGE_AXIS_LEADIN, PAGE_AXIS_PLAIN, PAGE_AXIS_REGION,
             PAGE_AXIS_COMPOSITE)

# The repo axis/key a plain-language rewrite is stored under (R1).
PLAIN_AXIS = "plain"
PLAIN_KEY = "plain"
# The repo axis a composite (page axis "region+sector-stage", rule R9) is stored under; its key is
# "<region>+<sector>-<stage>" with the region spelled as in REGION_KEYS.
COMPOSITE_AXIS = "composite"

# The page writes its CSV with the repo's own column names (checked on every read).
PAGE_EXPORT_COLUMNS = LOG_COLUMNS
PAGE_OUTCOMES = ("approved", "revise", "rejected")
# What the page writes in the reviewer column when it has no name for the reviewer ("me": the
# exporter with no name; "A reviewer": every other reviewer with no profile name or label), as
# `_norm_reviewer` spells them. Rows that carry one are rejected (rule R8).
PAGE_PLACEHOLDER_REVIEWERS = ("me", "a reviewer")
_OUTCOME_SEVERITY = {"approved": 0, "revise": 1, "rejected": 2}

_DATA_RE = re.compile(r"\bconst\s+DATA\s*=\s*")
_SHA16_RE = re.compile(r"[0-9a-f]{16}")
_SHA64_RE = re.compile(r"[0-9a-f]{64}")
# A composite item's page sha: the regional item's sha, "+", the lead-in's sha (rule R9). The only
# shape a row of the composite axis may carry; every other axis carries `_SHA16_RE`.
_COMPOSITE_SHA_RE = re.compile(r"[0-9a-f]{16}\+[0-9a-f]{16}")
_ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")

# The import manifest written next to the records (see THE IMPORT MANIFEST above).
DRAFT2_MANIFEST_NAME = "draft2-manifest.json"
DRAFT2_MANIFEST_KIND = "draft2-import-manifest"
DRAFT2_MANIFEST_VERSION = 1


class ReviewPageError(ValueError):
    """A review page, a page export or an imported variants directory cannot be used as
    given. The message names the file, row or item at fault; nothing is converted past
    the point of the error."""


# --------------------------------------------------------------------------- the page sha
def page_item_sha(stem: str, options: Mapping[str, str]) -> str:
    """The review page's own 16-hex item sha: SHA-256 over the UTF-8 bytes of
    ``json.dumps({"stem": stem, "options": options}, sort_keys=True, ensure_ascii=False)``
    (default separators ", " and ": ", non-ASCII kept as is), first 16 hex digits. It covers
    the stem and the four options only -- not the hint -- which is why a converted log row
    binds to the repo record's own 64-hex ``compute_variant_sha`` (stem|correct|
    distractors|hint) and not to this value. Measured 2026-10-28: it reproduces the ``sha``
    of all 960 items of the filled draft-2 page; ``ensure_ascii=True`` reproduces only 940."""
    payload = json.dumps({"stem": stem, "options": dict(options)},
                          sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------------ read the page
def extract_page_data(html_text: str) -> List[dict]:
    """Parse the ``const DATA = [...]`` array out of a filled review page. Raises
    ReviewPageError for a page with no DATA, more than one, or the unfilled template
    (which carries ``/*DATA*/`` instead of JSON)."""
    matches = list(_DATA_RE.finditer(html_text))
    if len(matches) != 1:
        raise ReviewPageError(
            f"expected exactly one 'const DATA =' in the page, found {len(matches)}")
    try:
        data, _end = json.JSONDecoder().raw_decode(html_text, matches[0].end())
    except json.JSONDecodeError as exc:
        raise ReviewPageError(
            "the page's DATA is not JSON (is this the unfilled template, which carries "
            f"/*DATA*/?): {exc.msg} at character {exc.pos}") from exc
    if not isinstance(data, list) or not data:
        raise ReviewPageError("the page's DATA is not a non-empty list of questions")
    return data


def read_review_page(path) -> List[dict]:
    """`extract_page_data` on a page file (UTF-8, a BOM tolerated)."""
    path = Path(path)
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ReviewPageError(f"{path}: the page is not UTF-8 text ({exc})") from exc
    except OSError as exc:
        raise ReviewPageError(f"{path}: cannot read the page ({exc})") from exc
    return extract_page_data(text)


def qhashes_from_bank(bank: Bank) -> Dict[str, str]:
    """qid -> qhash from a loaded bank (the qhash `build` compares a cached record to)."""
    return {q.qid: q.qhash for q in bank.questions}


def qhashes_from_branches(branches_dir) -> Dict[str, str]:
    """qid -> qhash from the served branch files (``*.json``, each with ``questions[]``
    carrying ``id`` and ``qhash``). Raises ReviewPageError if two files disagree."""
    out: Dict[str, str] = {}
    for path in sorted(Path(branches_dir).glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for x in data.get("questions", []):
            qid, qh = x.get("id"), x.get("qhash")
            if qid and qh and out.setdefault(qid, qh) != qh:
                raise ReviewPageError(f"{path.name}: {qid} has qhash {qh}, "
                                      f"another branch file has {out[qid]}")
    return out


# ----------------------------------------------------------------------- import: records
def _split_options(options, answer, where: str) -> Tuple[str, List[str]]:
    """(correct text, three distractor texts in letter order) -- rule R2."""
    if (not isinstance(options, dict) or sorted(options) != ["A", "B", "C", "D"]
            or not all(isinstance(t, str) for t in options.values())):
        raise ReviewPageError(f"{where}: options must be the four strings A-D")
    if answer not in options:
        raise ReviewPageError(f"{where}: answer {answer!r} is not one of the letters A-D")
    return options[answer], [options[L] for L in ("A", "B", "C", "D") if L != answer]


def _split_persona_key(key, where: str) -> Tuple[str, str]:
    sector, _, stage = (key or "").partition("-")
    if sector not in PERSONA_KEYS or stage not in CAREER_STAGE_KEYS:
        raise ReviewPageError(
            f"{where}: key {key!r} is not '<sector>-<stage>' with a sector in "
            f"{PERSONA_KEYS} and a stage in {CAREER_STAGE_KEYS}")
    return sector, stage


def _make_record(qid: str, qhash: str, axis: str, key: str, stem: str, options: dict,
                 answer: str, hint: str, change_note: str, components: List[dict],
                 where: str) -> dict:
    correct, distractors = _split_options(options, answer, where)
    record = {
        "qid": qid, "qhash": qhash, "axis": axis, "key": key,
        "stem": stem, "correct": correct, "distractors": distractors, "hint": hint,
        "change_note": change_note,
        # The page's reviewers judge competency/answer drift themselves (the two flags in
        # every exported row); this importer asserts neither, so both stay None (not False:
        # `kpi` counts only an explicit False as an R-11 departure).
        "competency_unchanged": None, "correct_answer_unchanged": None,
        "source": DRAFT2_SOURCE, "review_status": "unreviewed",
        "provenance_id": DRAFT2_PROVENANCE_PREFIX + components[0]["sha"],
        "refused": False,
        "components": components,
        "component_shas": [c["sha"] for c in components],
    }
    record["variant_sha"] = compute_variant_sha(record)
    return record


def composite_sha_halves(sha, where: str) -> Tuple[str, str]:
    """(regional sha, lead-in sha) of a composite's page sha ``"<16-hex>+<16-hex>"`` (rule R9).
    Raises ReviewPageError for any other shape."""
    if not (isinstance(sha, str) and _COMPOSITE_SHA_RE.fullmatch(sha)):
        raise ReviewPageError(
            f"{where}: {sha!r} is not a composite page sha, '<regional sha>+<lead-in sha>' "
            "(two 16-hex page shas joined by '+')")
    regional, lead_in = sha.split("+")
    return regional, lead_in


def _split_composite_key(key, where: str) -> Tuple[str, str, str, str, str]:
    """(page region, repo region, persona key, sector, stage) of a composite key
    ``"<region>+<sector>-<stage>"`` (rule R9)."""
    region_page, sep, persona_key = (key or "").partition("+")
    if not sep:
        raise ReviewPageError(f"{where}: key {key!r} is not '<region>+<sector>-<stage>'")
    region = region_page.replace("-", "_")
    if region not in REGION_KEYS:
        raise ReviewPageError(f"{where}: region {region!r} is not in {REGION_KEYS}")
    sector, stage = _split_persona_key(persona_key, where)
    return region_page, region, persona_key, sector, stage


def _composite_record(qid: str, qhash: str, v: dict, by_slot: Mapping[Tuple[str, str], dict],
                      plain_stem, plain_options, answer: str, hint: str, note: str,
                      where: str) -> dict:
    """The record for one composite item of the page (rule R9), strict like the other items. The
    composite sha is checked against its two halves, since it is not `page_item_sha` of the
    composite's own text: the regional half against the page's regional item, the lead-in half
    against `page_item_sha` of lead-in + " " + the plain stem with the plain options (the
    lead-in item itself may no longer be on the page)."""
    region_page, region, persona_key, sector, stage = _split_composite_key(v["key"], where)
    for field, expected in (("region", region_page), ("sector", sector), ("stage", stage)):
        if v.get(field) is not None and v.get(field) != expected:
            raise ReviewPageError(
                f"{where}: its {field} {v.get(field)!r} is not the {expected!r} its key names")
    regional_sha, lead_in_sha = composite_sha_halves(v.get("sha"), where)
    if "parts" in v and v["parts"] != [regional_sha, lead_in_sha]:
        raise ReviewPageError(f"{where}: its parts {v['parts']!r} are not the two halves of its sha")
    reg = by_slot.get((PAGE_AXIS_REGION, region_page))
    if reg is None:
        raise ReviewPageError(
            f"{where}: the question has no regional item {region_page!r} to join a lead-in to")
    if regional_sha != reg["sha"]:
        raise ReviewPageError(
            f"{where}: the regional half of its sha ({regional_sha}) is not the sha of the "
            f"page's {region_page!r} regional item ({reg['sha']})")
    lead = v.get("leadIn")
    if not isinstance(lead, str) or not lead:
        raise ReviewPageError(f"{where}: lead-in text is missing")
    if v["stem"] != lead + " " + reg["stem"] or v["options"] != reg["options"]:
        raise ReviewPageError(
            f"{where}: the item is not 'lead-in + space + the regional stem' with the regional "
            "options, so rule R2 does not describe what is served")
    if not isinstance(plain_stem, str):
        raise ReviewPageError(f"{where}: the question has no plain stem to check the lead-in half against")
    _split_options(plain_options, answer, where)
    expected_lead = page_item_sha(lead + " " + plain_stem, plain_options)
    if lead_in_sha != expected_lead:
        raise ReviewPageError(
            f"{where}: the lead-in half of its sha ({lead_in_sha}) is not page_item_sha of the "
            f"lead-in + the plain stem ({expected_lead}); this page was not built the way the "
            "importer knows")
    comp = {"axis": PAGE_AXIS_COMPOSITE, "key": v["key"], "sha": v["sha"]}
    rec = _make_record(qid, qhash, COMPOSITE_AXIS, f"{region}+{persona_key}", v["stem"],
                       v["options"], answer, hint, note, [comp], where)
    rec["lead_in"] = lead
    return rec


def build_draft2_records(page_data: Sequence[dict],
                         qhashes: Optional[Mapping[str, str]] = None,
                         ) -> Dict[Tuple[str, str, str], dict]:
    """Turn the page's DATA into repo variant records, dict[(qid, axis, key)] -> record,
    following rules R1-R3 (see the section header). Items the page marks ``keepOriginal``
    are not reviewable and produce nothing. ``qhashes`` (qid -> qhash, from the bank or the
    served branch files) fills each record's ``qhash``, which `build` requires; a qid
    without one gets "" and `build` will treat that record as a qhash mismatch.

    Strict on purpose: it raises ReviewPageError if an item's own ``sha`` is not
    `page_item_sha` of its text, if a lead-in item's stem or options are not exactly
    ``leadIn + " " + plain stem`` and the plain options, if a key is not one the rules map,
    or if two items would land on one record -- a record must equal what is served, or the
    claim "this approval is of what the candidate sees" is false. A composite item (page axis
    "region+sector-stage", rule R9) is checked against its two halves: its sha is not the page
    sha of its own text."""
    qhashes = dict(qhashes or {})
    records: Dict[Tuple[str, str, str], dict] = {}
    seen_qids = set()
    for q in page_data:
        qid = q.get("id") if isinstance(q, dict) else None
        if not isinstance(qid, str) or not qid:
            raise ReviewPageError(f"a DATA entry has no question id: {str(q)[:60]!r}")
        if qid in seen_qids:
            raise ReviewPageError(f"{qid}: appears twice in the page's DATA")
        seen_qids.add(qid)
        answer = q.get("answer")
        plain = q.get("plain") or {}
        plain_hint = plain.get("hint")
        if not isinstance(plain_hint, str):
            raise ReviewPageError(f"{qid}: plain.hint is missing")
        items = [v for v in (q.get("variants") or []) if not v.get("keepOriginal")]
        for v in items:
            where = f"{qid} {v.get('axis')}/{v.get('key')}"
            if v.get("axis") not in PAGE_AXES:
                raise ReviewPageError(f"{where}: unknown page axis {v.get('axis')!r}")
            if not isinstance(v.get("stem"), str) or not isinstance(v.get("key"), str):
                raise ReviewPageError(f"{where}: stem or key is missing")
            _split_options(v.get("options"), answer, where)
            if v["axis"] == PAGE_AXIS_COMPOSITE:
                continue   # its sha is checked against its two halves, below (rule R9)
            if page_item_sha(v["stem"], v["options"]) != v.get("sha"):
                raise ReviewPageError(
                    f"{where}: the item's sha {v.get('sha')!r} is not page_item_sha of its "
                    f"text ({page_item_sha(v['stem'], v['options'])}); this page was not "
                    "built the way the importer knows")
        axes = {v["axis"] for v in items}
        if PAGE_AXIS_SECTOR_STAGE in axes and PAGE_AXIS_LEADIN in axes:
            raise ReviewPageError(f"{qid}: has both sector-stage versions and lead-ins")
        plain_items = [v for v in items if v["axis"] == PAGE_AXIS_PLAIN]
        if len(plain_items) > 1:
            raise ReviewPageError(f"{qid}: more than one plain-language rewrite")
        plain_item = plain_items[0] if plain_items else None
        plain_stem = plain_item["stem"] if plain_item else plain.get("stem")
        plain_options = plain_item["options"] if plain_item else plain.get("options")
        qhash = qhashes.get(qid, "")
        by_slot = {(v["axis"], v["key"]): v for v in items}

        for v in items:
            axis_p, key_p = v["axis"], v["key"]
            where = f"{qid} {axis_p}/{key_p}"
            comp = {"axis": axis_p, "key": key_p, "sha": v["sha"]}
            note = v.get("note") if isinstance(v.get("note"), str) else ""
            if axis_p == PAGE_AXIS_SECTOR_STAGE:
                _split_persona_key(key_p, where)
                rec = _make_record(qid, qhash, "persona", key_p, v["stem"], v["options"],
                                   answer, plain_hint, note, [comp], where)
            elif axis_p == PAGE_AXIS_LEADIN:
                _split_persona_key(key_p, where)
                lead = v.get("leadIn")
                if not isinstance(lead, str) or not lead or not isinstance(plain_stem, str):
                    raise ReviewPageError(f"{where}: lead-in text or plain stem is missing")
                stem = lead + " " + plain_stem
                if v["stem"] != stem or v["options"] != plain_options:
                    raise ReviewPageError(
                        f"{where}: the item is not 'lead-in + space + plain stem' with the "
                        "plain options, so rule R2 does not describe what is served")
                comps = [comp] + ([{"axis": PAGE_AXIS_PLAIN, "key": plain_item["key"],
                                    "sha": plain_item["sha"]}] if plain_item else [])
                rec = _make_record(qid, qhash, "persona", key_p, stem, v["options"],
                                   answer, plain_hint, note, comps, where)
            elif axis_p == PAGE_AXIS_PLAIN:
                if key_p != PLAIN_KEY:
                    raise ReviewPageError(f"{where}: a plain-language item's key must be 'plain'")
                rec = _make_record(qid, qhash, PLAIN_AXIS, PLAIN_KEY, v["stem"], v["options"],
                                   answer, plain_hint, note, [comp], where)
            elif axis_p == PAGE_AXIS_COMPOSITE:
                rec = _composite_record(qid, qhash, v, by_slot, plain_stem, plain_options,
                                        answer, plain_hint, note, where)
            else:  # PAGE_AXIS_REGION
                region = key_p.replace("-", "_")
                if region not in REGION_KEYS:
                    raise ReviewPageError(f"{where}: region {region!r} is not in {REGION_KEYS}")
                rec = _make_record(qid, qhash, "region", region, v["stem"], v["options"],
                                   answer, plain_hint, note, [comp], where)
            slot = (qid, rec["axis"], rec["key"])
            if slot in records:
                raise ReviewPageError(f"{where}: lands on {slot}, which another item already took")
            records[slot] = rec
    if not records:
        raise ReviewPageError("the page has no reviewable items")
    return dict(sorted(records.items()))


def write_draft2_variants(records: Mapping[Tuple[str, str, str], dict], variants_dir,
                          *, overwrite: bool = False) -> int:
    """Write each record to the cache layout `variants.load_variants` reads
    (<variants_dir>/<axis>/<key>/<qid>.json). Re-importing the same page rewrites the same
    files. A file already there that is NOT a draft-2 import (for example a generated
    variant under axis "region") is never replaced unless ``overwrite`` -- ReviewPageError
    names the clashes first and nothing is written. Files of an EARLIER import whose item
    the new page no longer has are left in place (see `orphaned_draft2_files`); they are not in
    the manifest this call writes, so the converter treats them as edited. After the record
    files it writes the import manifest, ``<variants_dir>/draft2-manifest.json``
    (`write_draft2_manifest`), which lists exactly the records of this call. Returns the number
    of record files written (the manifest is not counted)."""
    clashes = []
    for (qid, axis, key) in records:
        path = variant_path(variants_dir, axis, key, qid)
        if path.is_file() and not overwrite:
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                existing = None
            if not isinstance(existing, dict) or existing.get("source") != DRAFT2_SOURCE:
                clashes.append(str(path))
    if clashes:
        raise ReviewPageError(
            f"{len(clashes)} file(s) in {variants_dir} are not draft-2 imports and would be "
            f"replaced (pass --force to allow it): {', '.join(clashes[:5])}"
            f"{' ...' if len(clashes) > 5 else ''}")
    for (qid, axis, key), record in records.items():
        path = variant_path(variants_dir, axis, key, qid)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    write_draft2_manifest(records, variants_dir)
    return len(records)


def orphaned_draft2_files(records: Mapping[Tuple[str, str, str], dict], variants_dir) -> List[Path]:
    """Draft-2 record files in ``variants_dir`` that are not among ``records`` -- left over from
    an earlier import of a page that had an item this one does not. They stay readable (and
    their export rows would still convert), so the import reports them instead of deleting."""
    root = Path(variants_dir)
    orphans = []
    for path in sorted(root.glob("*/*/*.json")):
        axis, key = path.parent.parent.name, path.parent.name
        if (path.stem, axis, key) in records:
            continue
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(existing, dict) and existing.get("source") == DRAFT2_SOURCE:
            orphans.append(path)
    return orphans


def _draft2_records(variants: Mapping[Tuple[str, str, str], dict]) -> Dict[Tuple[str, str, str], dict]:
    return {k: r for k, r in variants.items() if r.get("source") == DRAFT2_SOURCE}


def record_components(record_key: Tuple[str, str, str], record: dict) -> List[dict]:
    """The page items a draft-2 record depends on, ``[{"axis","key","sha"}, ...]``, primary
    item first. Cross-checks the record's own fields (``component_shas`` lists exactly the
    components' shas; ``provenance_id`` is "draft2:" + the primary sha) and raises
    ReviewPageError for a record that was hand-edited into disagreement."""
    comps = record.get("components")
    ok = (isinstance(comps, list) and comps
          and all(isinstance(c, dict) and all(isinstance(c.get(f), str) and c.get(f)
                                              for f in ("axis", "key", "sha")) for c in comps))
    if not ok:
        raise ReviewPageError(f"{record_key}: a draft-2 record without a valid 'components' list")
    shas = [c["sha"] for c in comps]
    if record.get("component_shas") != shas:
        raise ReviewPageError(f"{record_key}: component_shas does not list the components' shas")
    if record.get("provenance_id") != DRAFT2_PROVENANCE_PREFIX + shas[0]:
        raise ReviewPageError(f"{record_key}: provenance_id is not 'draft2:' + the primary sha")
    return comps


def _options_match_sha(stem: str, correct: str, distractors: Sequence[str], sha) -> bool:
    """True if `page_item_sha` of ``stem`` and the four options, rebuilt with the correct text
    in each of the four positions (the distractors keep their letter order), is ``sha``."""
    for position in range(4):
        texts = list(distractors[:position]) + [correct] + list(distractors[position:])
        if page_item_sha(stem, dict(zip("ABCD", texts))) == sha:
            return True
    return False


def primary_text_matches_page_sha(record: dict) -> bool:
    """True if the record's own stem and answer texts still hash to the page sha of the item the
    record was made from (``components[0]``). The record does not store the answer LETTER, so the
    four options are rebuilt with the correct text in each of the four positions (the three
    distractors keep their letter order, rule R2); the record matches if any of the four gives
    `page_item_sha` of the primary item. That item's stem and options ARE the record's stem and
    options for every kind of record (a scenario version, a plain rewrite, a regional version,
    and a lead-in persona record, whose primary item is the lead-in), so an unedited record
    always matches. What this cannot see: the HINT (the page sha does not cover it), WHICH option
    is the correct one (all four positions are tried, so the correct text swapped with a
    distractor, the three others kept in letter order, matches too) and, for a lead-in record, the
    PLAIN item (a second component whose text the record does not hold separately). The import
    manifest sees the first two (`read_draft2_manifest`; `records_fingerprint` shows the change
    without one). False for a record whose fields cannot be read as text, so a hand edit into
    garbage counts as an edit. For a composite record (rule R9) the primary item's sha is the
    two-part ``<regional sha>+<lead-in sha>``: the regional stem is recovered from the record's
    stem and its stored ``lead_in`` text, and the regional half is what that stem and the options
    must hash to (the lead-in half cannot be checked from the record: it holds no plain stem). A
    composite record without a readable ``lead_in`` counts as an edit."""
    comps = record.get("components")
    stem, correct, distractors = record.get("stem"), record.get("correct"), record.get("distractors")
    if not (isinstance(comps, list) and comps and isinstance(comps[0], dict)
            and isinstance(stem, str) and isinstance(correct, str)
            and isinstance(distractors, list) and len(distractors) == 3
            and all(isinstance(t, str) for t in distractors)):
        return False
    if comps[0].get("axis") == PAGE_AXIS_COMPOSITE:
        lead, sha = record.get("lead_in"), comps[0].get("sha")
        if not (isinstance(lead, str) and lead and isinstance(sha, str)
                and _COMPOSITE_SHA_RE.fullmatch(sha) and stem.startswith(lead + " ")):
            return False
        return _options_match_sha(stem[len(lead) + 1:], correct, distractors, sha.split("+")[0])
    return _options_match_sha(stem, correct, distractors, comps[0].get("sha"))


def edit_check(record: dict) -> Optional[str]:
    """The checks that need nothing but the record. None if a draft-2 record passes them; else the
    name of the check that says it was edited: ``"variant_sha"`` (the stored 64-hex variant_sha is
    no longer `compute_variant_sha` of the text), ``"page_sha"`` (the text was edited and the
    variant_sha restamped to match: it no longer hashes to the page sha of its primary item, see
    `primary_text_matches_page_sha`), or ``"unreadable"`` (a field that is not text).

    These two checks are blind to some edits that restamp the variant_sha: a hint-only edit (the
    page sha does not cover the hint) and a swap of the correct text with a distractor (the page
    sha does not cover which option is the answer, and `primary_text_matches_page_sha` tries every
    position). The import manifest (`read_draft2_manifest`, checked by `convert_page_export` when
    it is given one) sees both; this function is the second signal, the one left when there is no
    manifest."""
    try:
        if record.get("variant_sha") != compute_variant_sha(record):
            return "variant_sha"
        if not primary_text_matches_page_sha(record):
            return "page_sha"
    except (TypeError, ValueError, AttributeError):
        return "unreadable"
    return None


_EDIT_CHECK_TEXT = {
    "variant_sha": "the stored variant_sha is no longer that of the record's text",
    "page_sha": ("the stem and answer texts no longer hash to the page sha of the item the record "
                 "was made from"),
    "unreadable": "a field of the record is not text, so it cannot be hashed",
}


# ----------------------------------------------------------------------- the import manifest
def _fingerprint(pairs) -> str:
    """SHA-256 (hex) over ``<qid>|<axis>|<key>|<variant_sha>`` lines, one per record, in key
    order: the formula of `records_fingerprint`, applied to any (key, variant_sha) pairs."""
    payload = "\n".join(f"{q}|{a}|{k}|{sha}" for (q, a, k), sha in sorted(pairs))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_draft2_manifest(records: Mapping[Tuple[str, str, str], dict]) -> dict:
    """The import manifest for ``records`` (what `build_draft2_records` returns): for every
    draft-2 record its key, its 64-hex ``variant_sha`` (`compute_variant_sha` of its text), the
    page sha of its primary item (``page_sha``) and the sha of every component
    (``component_shas``, primary first), plus ``record_count`` and ``records_fingerprint`` (the
    value `records_fingerprint` gives for these records). Deterministic: the same page gives the
    same bytes (no clock). A composite record's entry (rule R9) also lists the two halves of its
    page sha, ``parts``: ``{"regional": <sha>, "lead_in": <sha>}``, so that the manifest says which
    regional version and which lead-in the composite joins; no other entry has the field."""
    drafts = _draft2_records(records)
    entries = []
    for rec_key in sorted(drafts):
        rec = drafts[rec_key]
        comps = record_components(rec_key, rec)
        entry = {"qid": rec_key[0], "axis": rec_key[1], "key": rec_key[2],
                 "variant_sha": compute_variant_sha(rec), "page_sha": comps[0]["sha"],
                 "component_shas": [c["sha"] for c in comps]}
        if rec_key[1] == COMPOSITE_AXIS:
            regional, lead_in = composite_sha_halves(comps[0]["sha"], str(rec_key))
            entry["parts"] = {"regional": regional, "lead_in": lead_in}
        entries.append(entry)
    return {"kind": DRAFT2_MANIFEST_KIND, "version": DRAFT2_MANIFEST_VERSION,
            "source": DRAFT2_SOURCE, "record_count": len(entries),
            "records_fingerprint": _fingerprint(
                ((e["qid"], e["axis"], e["key"]), e["variant_sha"]) for e in entries),
            "records": entries}


def write_draft2_manifest(records: Mapping[Tuple[str, str, str], dict], variants_dir) -> Path:
    """Write `build_draft2_manifest` as ``<variants_dir>/draft2-manifest.json`` (UTF-8, LF line
    ends, whatever the platform). It sits at the top of the directory, where `load_variants` and
    `orphaned_draft2_files` (which read ``<axis>/<key>/<qid>.json``) never look. Returns its path."""
    path = Path(variants_dir) / DRAFT2_MANIFEST_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(build_draft2_manifest(records), indent=1, ensure_ascii=False)
                      + "\n").encode("utf-8"))
    return path


def _manifest_parts_ok(parts, page_sha) -> bool:
    """True if ``parts`` is a composite manifest entry's ``{"regional", "lead_in"}`` and the two
    16-hex shas in it are the halves of ``page_sha`` (rule R9)."""
    return (isinstance(parts, dict) and set(parts) == {"regional", "lead_in"}
            and all(isinstance(parts[f], str) and _SHA16_RE.fullmatch(parts[f]) for f in parts)
            and f"{parts['regional']}+{parts['lead_in']}" == page_sha)


def read_draft2_manifest(variants_dir) -> Optional[dict]:
    """The import manifest of a variants directory, or None if it has none (a directory imported
    before the manifest existed). Raises ReviewPageError for a manifest that cannot be used: not
    JSON, not this kind or version, an entry that is not well formed, a record listed twice, or
    ``record_count`` / ``records_fingerprint`` that do not agree with the entries (a hand edit
    of one entry without the other fields). Returns ``{"path", "name", "sha256" (of the file's
    bytes), "records", "records_fingerprint", "entries"}`` where ``entries`` maps
    (qid, axis, key) -> {"variant_sha", "page_sha", "component_shas"} (a composite's entry, rule
    R9, also has "parts": {"regional", "lead_in"}, and its page sha has the two-part shape; every
    other entry has a plain 16-hex page sha and no "parts")."""
    path = Path(variants_dir) / DRAFT2_MANIFEST_NAME
    if not path.is_file():
        return None
    where = str(path)
    try:
        raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ReviewPageError(
            f"{where}: cannot read the import manifest ({exc}); import the page again") from exc
    if (not isinstance(data, dict) or data.get("kind") != DRAFT2_MANIFEST_KIND
            or data.get("version") != DRAFT2_MANIFEST_VERSION
            or not isinstance(data.get("records"), list)):
        raise ReviewPageError(
            f"{where}: not a draft-2 import manifest this code reads (kind "
            f"{DRAFT2_MANIFEST_KIND!r}, version {DRAFT2_MANIFEST_VERSION}); import the page again")
    entries: Dict[Tuple[str, str, str], dict] = {}
    for i, e in enumerate(data["records"]):
        shas = e.get("component_shas") if isinstance(e, dict) else None
        is_composite = isinstance(e, dict) and e.get("axis") == COMPOSITE_AXIS
        sha_re = _COMPOSITE_SHA_RE if is_composite else _SHA16_RE
        parts = e.get("parts") if isinstance(e, dict) else None
        ok = (isinstance(e, dict)
              and all(isinstance(e.get(f), str) and e[f] for f in ("qid", "axis", "key"))
              and isinstance(e.get("variant_sha"), str) and _SHA64_RE.fullmatch(e["variant_sha"])
              and isinstance(e.get("page_sha"), str) and sha_re.fullmatch(e["page_sha"])
              and isinstance(shas, list) and shas
              and all(isinstance(s, str) and sha_re.fullmatch(s) for s in shas)
              and shas[0] == e["page_sha"]
              and (_manifest_parts_ok(parts, e["page_sha"]) if is_composite else parts is None))
        if not ok:
            raise ReviewPageError(f"{where}: entry {i} is not a well-formed manifest entry; "
                                  "import the page again")
        key = (e["qid"], e["axis"], e["key"])
        if key in entries:
            raise ReviewPageError(f"{where}: {key} is listed twice; import the page again")
        entries[key] = {"variant_sha": e["variant_sha"], "page_sha": e["page_sha"],
                        "component_shas": list(shas)}
        if is_composite:
            entries[key]["parts"] = dict(parts)
    fingerprint = _fingerprint((k, e["variant_sha"]) for k, e in entries.items())
    if data.get("record_count") != len(entries) or data.get("records_fingerprint") != fingerprint:
        raise ReviewPageError(
            f"{where}: the manifest does not agree with itself (its record_count or "
            "records_fingerprint is not that of its entries), so it was edited by hand; "
            "import the page again")
    return {"path": where, "name": path.name, "sha256": hashlib.sha256(raw).hexdigest(),
            "records": len(entries), "records_fingerprint": fingerprint, "entries": entries}


def _manifest_departure(record: dict, entry: Optional[dict]) -> Optional[str]:
    """None if a draft-2 record is what the manifest says the import wrote (``entry`` is its
    manifest entry, None if the manifest does not list it); else the text saying how it departs.
    Checked: the stored variant_sha, `compute_variant_sha` of the text as it is now (the check
    that sees a swapped correct answer or a hint edit, whether or not the stored variant_sha was
    restamped), and the record's component shas."""
    if entry is None:
        return ("the manifest does not list this record (a file left by an earlier import, or "
                "added after it)")
    problems = []
    stored = record.get("variant_sha")
    if stored != entry["variant_sha"]:
        problems.append(f"its stored variant_sha {str(stored)[:16]} is not the manifest's "
                        f"{entry['variant_sha'][:16]}")
    try:
        current = compute_variant_sha(record)
    except (TypeError, ValueError, AttributeError):
        problems.append("a text field of the record is not text, so it cannot be hashed")
    else:
        if current != entry["variant_sha"]:
            problems.append(f"its text hashes to {current[:16]}, not the manifest's "
                            f"{entry['variant_sha'][:16]} (the stem, the correct answer, the "
                            "distractors or the hint changed)")
    comps = record.get("components")
    held = ([c.get("sha") if isinstance(c, dict) else None for c in comps]
            if isinstance(comps, list) else None)
    if held != entry["component_shas"] or record.get("component_shas") != entry["component_shas"]:
        problems.append("its page sha or component shas are not the manifest's")
    return "; ".join(problems) or None


def manifest_departures(variants: Mapping[Tuple[str, str, str], dict],
                        manifest: Mapping[str, object]) -> Dict[Tuple[str, str, str], str]:
    """The draft-2 records of ``variants`` that depart from ``manifest`` (what
    `read_draft2_manifest` returns): {(qid, axis, key): the text saying how}."""
    entries = manifest["entries"]
    out = {}
    for rec_key, rec in _draft2_records(variants).items():
        why = _manifest_departure(rec, entries.get(rec_key))
        if why is not None:
            out[rec_key] = why
    return out


def manifest_missing(variants: Mapping[Tuple[str, str, str], dict],
                     manifest: Mapping[str, object]) -> List[Tuple[str, str, str]]:
    """The records the manifest lists that ``variants`` no longer holds as draft-2 records (a
    record file deleted, or replaced by another kind of record), sorted."""
    return sorted(set(manifest["entries"]) - set(_draft2_records(variants)))


def composite_instances(variants: Mapping[Tuple[str, str, str], dict]) -> List[dict]:
    """Rule R7, derived from the records alone: for a question that has both lead-in persona
    records and region records, every (sector-stage, region) branch is served as lead-in +
    " " + regional stem. ``[{"branch_id": "<sector>_<stage>_<region-with-hyphens>", "qid"}]``,
    sorted, for the combinations that have NO composite record (rule R9): the served text equals
    no record, so no decision binds to it. On a page without composite items that is every
    combination (the 2026-10-28 page: 90); on a page that has one for each, none. A composite
    whose combination is not derivable (the question's lead-in items are no longer on the page,
    like Q032's) is never listed: it is a record, not an unbound instance."""
    leadin: Dict[str, List[str]] = {}
    region: Dict[str, List[str]] = {}
    for (qid, axis, key), rec in _draft2_records(variants).items():
        if axis == "persona" and record_components((qid, axis, key), rec)[0]["axis"] == PAGE_AXIS_LEADIN:
            leadin.setdefault(qid, []).append(key)
        elif axis == "region":
            region.setdefault(qid, []).append(key)
    bound = {k for k in _draft2_records(variants) if k[1] == COMPOSITE_AXIS}
    out = []
    for qid in sorted(set(leadin) & set(region)):
        for p in sorted(leadin[qid]):
            for r in sorted(region[qid]):
                if (qid, COMPOSITE_AXIS, f"{r}+{p}") in bound:
                    continue
                out.append({"branch_id": f"{p.replace('-', '_')}_{r.replace('_', '-')}",
                            "qid": qid})
    return sorted(out, key=lambda e: (e["branch_id"], e["qid"]))


def records_fingerprint(variants: Mapping[Tuple[str, str, str], dict]) -> str:
    """SHA-256 (hex) over the draft-2 records' keys and recomputed ``variant_sha`` values. The
    page's own item sha does not cover the hint, so an export made against one page build can
    still convert against a later import whose hints changed; the converter writes this value
    in its summary and the import prints it, so the two can be compared. It is also the manifest's
    own ``records_fingerprint``: a manifest and a variants directory that agree give one value."""
    records = _draft2_records(variants)
    return _fingerprint((key, compute_variant_sha(rec)) for key, rec in records.items())


def _text_key(stem, correct, distractors, hint) -> tuple:
    return (stem, correct, tuple(sorted(distractors)), hint)


def match_served_instances(variants: Mapping[Tuple[str, str, str], dict], branches_dir) -> dict:
    """Prove the import against what is served. Every non-composite question instance in
    every ``*.json`` branch file must equal exactly ONE draft-2 record on stem, correct
    text, distractor set (order-free) and hint; a composite instance (its ``variant_sha``
    is ``regionSha+leadinSha``) must equal exactly one COMPOSITE record (rule R9) and no other
    record. Without a composite record it is listed as unbound (``unbound_composite``, rule R7);
    one that equals a record that is not a composite is also listed under
    ``composite_matching_a_record``; one that equals a composite record is counted in
    ``composite_bound``. Also checks that a matched instance's qid and sha (16-hex, or the
    two-part sha of a composite) are the record's qid and primary component sha. Returns counts
    and the offending lists.

    This proves served -> record ONLY. It does not say that every record is served: on the
    2026-10-28 draft-2 page 69 of the 960 records (the 50 plain-language rewrites, the 10
    regional versions and the 9 lead-ins of Q032) equal no served instance, because the site
    serves them only inside lead-ins and lead-in + regional composites. See the section header."""
    index: Dict[tuple, List[Tuple[str, str, str]]] = {}
    for rec_key, rec in _draft2_records(variants).items():
        index.setdefault(_text_key(rec["stem"], rec["correct"], rec["distractors"], rec["hint"]),
                         []).append(rec_key)
    files = sorted(Path(branches_dir).glob("*.json"))
    if not files:
        raise ReviewPageError(f"no branch files (*.json) in {branches_dir}")
    result = {"branch_files": len(files), "instances": 0, "matched": 0, "unmatched": [],
              "ambiguous": [], "identity_disagreements": [], "unbound_composite": [],
              "composite_matching_a_record": [], "composite_bound": 0}
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        branch_id = data.get("branch_id") or path.stem
        for x in data.get("questions", []):
            result["instances"] += 1
            options, answer = x["options"], x["answer"]
            hits = index.get(_text_key(
                x["stem"], options[answer], [t for L, t in options.items() if L != answer],
                x.get("explanation", "")), [])
            sha = str(x.get("variant_sha") or "")
            ref = {"branch_id": branch_id, "qid": x["id"], "variant_sha": sha}
            if "+" in sha:
                comp_hits = [h for h in hits if h[1] == COMPOSITE_AXIS]
                other_hits = [h for h in hits if h[1] != COMPOSITE_AXIS]
                if other_hits:
                    result["composite_matching_a_record"].append(ref)
                if len(comp_hits) == 1 and not other_hits:
                    result["composite_bound"] += 1
                    rec = variants[comp_hits[0]]
                    if rec["qid"] != x["id"] or rec["component_shas"][0] != sha:
                        result["identity_disagreements"].append(ref)
                elif len(comp_hits) > 1 and not other_hits:
                    result["ambiguous"].append(dict(ref, records=[list(h) for h in comp_hits]))
                else:
                    result["unbound_composite"].append(ref)
            elif len(hits) == 1:
                result["matched"] += 1
                rec = variants[hits[0]]
                if rec["qid"] != x["id"] or rec["component_shas"][0] != sha:
                    result["identity_disagreements"].append(ref)
            elif hits:
                result["ambiguous"].append(dict(ref, records=[list(h) for h in hits]))
            else:
                result["unmatched"].append(ref)
    return result


# ---------------------------------------------------------------------- convert: the log
def read_page_export(path) -> List[dict]:
    """Read one page export. utf-8-sig (the page writes a BOM in a plain browser) and
    CRLF tolerant. Raises ReviewPageError unless the header carries every column of
    PAGE_EXPORT_COLUMNS. Each row gets ``_file`` and ``_row`` (its spreadsheet row number,
    the header being row 1) for the rejection report."""
    path = Path(path)
    rows: List[dict] = []
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            missing = [c for c in PAGE_EXPORT_COLUMNS if c not in (reader.fieldnames or [])]
            if missing:
                raise ReviewPageError(
                    f"{path}: not a review-page export, missing column(s): {', '.join(missing)}")
            for i, raw in enumerate(reader, start=2):
                row = {c: (raw.get(c) or "") for c in PAGE_EXPORT_COLUMNS}
                row["_file"], row["_row"] = path.name, i
                rows.append(row)
    except UnicodeDecodeError as exc:
        raise ReviewPageError(f"{path}: the export is not UTF-8 text ({exc})") from exc
    except OSError as exc:
        raise ReviewPageError(f"{path}: cannot read the export ({exc})") from exc
    return rows


def _norm_reviewer(name: str) -> str:
    """The key two spellings of one reviewer's name share: NFKC-normalized (so the composed and
    decomposed forms of an accented letter, and compatibility forms such as full-width letters,
    are one name), whitespace-collapsed, case-folded."""
    return " ".join(unicodedata.normalize("NFKC", name).split()).casefold()


def _item_registry(records: Mapping[Tuple[str, str, str], dict]) -> Dict[Tuple[str, str, str], dict]:
    """(qid, page axis, page key) -> {"sha", "records": [record keys that depend on it]}."""
    registry: Dict[Tuple[str, str, str], dict] = {}
    for rec_key in sorted(records):
        for c in record_components(rec_key, records[rec_key]):
            ent = registry.setdefault((rec_key[0], c["axis"], c["key"]),
                                      {"sha": c["sha"], "records": []})
            if ent["sha"] != c["sha"]:
                raise ReviewPageError(
                    f"{rec_key}: records disagree about the sha of page item "
                    f"{(rec_key[0], c['axis'], c['key'])}")
            ent["records"].append(rec_key)
    return registry


def _cell(row: Mapping[str, object], name: str) -> str:
    """A row's cell as stripped text; a missing or None cell is ''."""
    return str(row.get(name) or "").strip()


def _check_export_row(row: Mapping[str, object], registry: Mapping[Tuple[str, str, str], dict],
                      not_before: Optional[str] = None, *, shadow: bool = False):
    """Rules R4 and R8, and the ``not_before`` control (see the section header). Returns
    (decision, []) for a good row or (None, [(code, text), ...]). The codes: unknown-item,
    bad-sha, sha-mismatch, bad-outcome, bad-flag, flagged-approval (outcome approved with a 'yes'
    flag), missing-reviewer, placeholder-reviewer, bad-date, predates-page-build.
    With ``shadow=True`` a row whose ONLY problem is flagged-approval returns (decision,
    [("flagged-approval", text)]) instead of (None, ...): the decision it would be, which
    `convert_page_export` holds as a shadow blocking voice (rule R6) and never converts. A row
    with any other problem as well still returns (None, problems)."""
    problems: List[Tuple[str, str]] = []
    qid, axis, key = _cell(row, "qid"), _cell(row, "axis"), _cell(row, "key")
    item = registry.get((qid, axis, key))
    if item is None:
        problems.append(("unknown-item", f"({qid!r}, {axis!r}, {key!r}) is not an item of the "
                         "imported page"))
    sha = _cell(row, "variant_sha").lower()
    # Exactly one shape per axis (rule R9): a composite item's sha is "<16-hex>+<16-hex>", every
    # other item's a plain 16-hex sha, and neither shape is accepted for the other kind of axis.
    if axis == PAGE_AXIS_COMPOSITE:
        sha_re, sha_shape = _COMPOSITE_SHA_RE, "'<16-hex>+<16-hex>' composite page sha"
    else:
        sha_re, sha_shape = _SHA16_RE, "16-hex page sha"
    if not sha_re.fullmatch(sha):
        problems.append(("bad-sha", f"variant_sha {_cell(row, 'variant_sha')!r} is not a "
                         f"{sha_shape}"))
    elif item is not None and sha != item["sha"]:
        problems.append(("sha-mismatch", f"variant_sha {sha} is not the imported item's "
                         f"{item['sha']}: the export was written by another page build than the "
                         "one imported, or the row was edited (a match would show only that the "
                         "two come from one build, not which text the reviewer judged)"))
    outcome = _cell(row, "outcome").lower()
    if outcome not in PAGE_OUTCOMES:
        problems.append(("bad-outcome", f"outcome {_cell(row, 'outcome')!r} is not one of "
                         f"{', '.join(PAGE_OUTCOMES)}"))
    flags = {}
    for col in ("competency_changed", "answer_changed"):
        value = _cell(row, col).lower()
        if value not in ("yes", "no"):
            problems.append(("bad-flag", f"{col} {_cell(row, col)!r} is not yes or no"))
        else:
            flags[col] = "y" if value == "yes" else "n"
    if outcome == "approved" and "y" in flags.values():
        problems.append(("flagged-approval", (
            "outcome approved with a 'yes' flag: an approval that says the competency or the "
            "correct answer changed contradicts itself (the page's Approve button clears both "
            "flags, so a hand-edited export carries it); make it revise or rejected, or clear the "
            "flag, and export again")))
    reviewer = " ".join(_cell(row, "reviewer").split())
    if not reviewer:
        problems.append(("missing-reviewer", "no reviewer name"))
    elif _norm_reviewer(reviewer) in PAGE_PLACEHOLDER_REVIEWERS:
        problems.append(("placeholder-reviewer", f"reviewer {reviewer!r} is what the page writes "
                         "for a person it has no name for, and it stands for different people "
                         "alike; give the reviewer a name on the page and export again"))
    date = _cell(row, "date")
    date_ok = True
    if date:
        try:
            if not _ISO_DATE_RE.fullmatch(date):
                raise ValueError(date)
            datetime.date.fromisoformat(date)
        except ValueError:
            date_ok = False
            problems.append(("bad-date", f"date {date!r} is not an ISO YYYY-MM-DD date"))
    if not_before is not None and date_ok and (not date or date < not_before):
        problems.append(("predates-page-build", (
            f"date {date!r} is before {not_before}, the build of the page that was imported "
            "(the page stamps the item's current sha at export time, so a click made on older "
            "text would convert as if it judged this text)") if date else (
            f"no date, so the decision cannot be shown to come after {not_before}, the build "
            "of the page that was imported")))
    if problems and not (shadow and [code for code, _ in problems] == ["flagged-approval"]):
        return None, problems
    return {
        "item": (qid, axis, key), "reviewer": reviewer, "reviewer_norm": _norm_reviewer(reviewer),
        "date": date, "outcome": outcome, "competency_changed": flags["competency_changed"],
        "answer_changed": flags["answer_changed"], "notes": _cell(row, "notes"),
        "where": f"{row.get('_file', '')} row {row.get('_row', '?')}",
    }, problems


def _stance(d: Mapping[str, str]) -> Tuple[str, str, str]:
    """A decision as the rules compare it: (outcome, competency_changed, answer_changed)."""
    return (d["outcome"], d["competency_changed"], d["answer_changed"])


def _is_blocking(stance: Tuple[str, str, str]) -> bool:
    """revise or rejected, or either drift flag raised: a decision no approval can stand over."""
    return stance[0] != "approved" or stance[1] == "y" or stance[2] == "y"


def _combined_stance(decisions: Sequence[Mapping[str, str]]) -> Tuple[str, str, str]:
    """Rule R5 on stances alone: the most severe outcome, the flags OR'd."""
    return (max((d["outcome"] for d in decisions), key=_OUTCOME_SEVERITY.__getitem__),
            "y" if any(d["competency_changed"] == "y" for d in decisions) else "n",
            "y" if any(d["answer_changed"] == "y" for d in decisions) else "n")


def _decision_rank(d: Mapping[str, object]) -> tuple:
    """Orders ONE reviewer's repeated decisions on ONE item without looking at file order: the
    later date; on the same date the more severe outcome, then a raised flag, then the notes
    and the spelling of the name, and last the row's own place ("file row N", which does not
    depend on the order the files are given in). So even two otherwise equal rows are told
    apart the same way whichever file is read first, and the kept row, and the order of the
    rows dropped for it, never depend on input order."""
    return (d["date"], _OUTCOME_SEVERITY[d["outcome"]], d["competency_changed"] == "y",
            d["answer_changed"] == "y", d["notes"], d["reviewer"], d["where"])


def _combine_decisions(rec_key: Tuple[str, str, str], rec: dict, decisions: List[dict]) -> dict:
    """Rule R5 (a 1:1 record is the case of one decision)."""
    dates = [d["date"] for d in decisions if d["date"]]
    outcome, competency, answer = _combined_stance(decisions)
    return {
        "batch_id": f"B-{rec_key[0]}", "qid": rec_key[0], "axis": rec_key[1], "key": rec_key[2],
        "provenance_id": rec["provenance_id"], "variant_sha": compute_variant_sha(rec),
        "reviewer": decisions[0]["reviewer"], "date": max(dates) if dates else "",
        "outcome": outcome, "competency_changed": competency, "answer_changed": answer,
        "notes": " | ".join(d["notes"] for d in decisions if d["notes"]),
    }


def _blocked_component_note(item: Tuple[str, str, str], d: Mapping[str, str]) -> str:
    """The note text that says WHICH component of a record a reviewer blocked: ``blocked component
    <page axis>/<page key> (<outcome>[, competency changed][, answer changed])``, then the
    reviewer's own note after a colon."""
    what = [d["outcome"]] + [label for label, col in (("competency changed", "competency_changed"),
                                                      ("answer changed", "answer_changed"))
                             if d[col] == "y"]
    text = f"blocked component {item[1]}/{item[2]} ({', '.join(what)})"
    return f"{text}: {d['notes']}" if d["notes"] else text


def _voices_in_order(voices: Sequence[dict]) -> List[dict]:
    """Voices in an order that does not depend on the input: (date, reviewer name)."""
    return sorted(voices, key=lambda v: (v["date"], v["reviewer_norm"], v["reviewer"]))


def _voice_view(v: Mapping[str, object]) -> dict:
    """A voice as the summary lists it (``conflicts``, ``blocking_disagreements``,
    ``blocked_by_component``). A shadow voice (a row rejected for `flagged-approval` alone, rule
    R6) carries ``"rejected_row": True`` besides the same fields (its ``outcome`` is 'approved');
    no other voice has that field."""
    view = {"reviewer": v["reviewer"], "date": v["date"], "outcome": v["stance"][0],
            "competency_changed": v["stance"][1], "answer_changed": v["stance"][2],
            "notes": v["notes"], "complete": v["complete"],
            "decided": v["decided"], "missing": v["missing"]}
    if v.get("shadow"):
        view["rejected_row"] = True
    return view


def _shadow_voice(items: Sequence[Tuple[str, str, str]], rn: str,
                  by_item: Mapping[Tuple[str, str, str], Mapping[str, List[dict]]]) -> Optional[dict]:
    """The shadow blocking voice (rule R6) of the reviewer ``rn`` (a `_norm_reviewer` key) on a
    record whose page items are ``items``: built from that reviewer's rows rejected for
    `flagged-approval` alone (``by_item``: item -> reviewer key -> those rows), or None if they
    have none on these items. Stance = approved with the flags OR'd across the rows (every such
    row raises at least one, so the stance always blocks); date = the latest; notes = the rows'
    notes joined with " | " in `_decision_rank` order; reviewer = the spelling of the highest
    ranked row, so none of it depends on the order the rows arrive in. ``decided`` / ``missing``
    are the items the reviewer has such a row on / has none on; ``complete`` says they cover them
    all (it does not make the voice a decision: it never gets a log row)."""
    mine = [(it, by_item[it][rn]) for it in items if rn in by_item.get(it, {})]
    if not mine:
        return None
    rows = sorted((d for _, ds in mine for d in ds), key=_decision_rank)
    dates = [d["date"] for d in rows if d["date"]]
    notes = " | ".join(d["notes"] for d in rows if d["notes"])
    return {"reviewer": rows[-1]["reviewer"], "reviewer_norm": rn,
            "date": max(dates) if dates else "", "notes": notes, "row_notes": notes,
            "stance": ("approved",
                       "y" if any(d["competency_changed"] == "y" for d in rows) else "n",
                       "y" if any(d["answer_changed"] == "y" for d in rows) else "n"),
            "complete": len(mine) == len(items),
            "decided": [list(it) for it, _ in mine],
            "missing": [list(it) for it in items if rn not in by_item.get(it, {})],
            "blocked": [], "shadow": True}


def _compose_blocking_row(rec_key: Tuple[str, str, str], rec: dict, voices: Sequence[dict]) -> dict:
    """Rule R6, the row for a record whose voices ALL block: ONE row that holds every voice at
    once. outcome = the most severe outcome among the voices (rejected, then revise); both flags =
    OR'd across the voices; notes = the voices' notes joined with " | " in (date, name) order, a
    voice that decided only part of the record contributing the blocked component's name; date =
    the latest date; reviewer = the voices' names joined with "+" in name order (a single name
    when there is one voice). A row made of blocking voices never reads as approved: if the most
    severe outcome is "approved" (every voice only raised a flag), the row says "revise"."""
    ordered = _voices_in_order(voices)
    outcome = max((v["stance"][0] for v in ordered), key=_OUTCOME_SEVERITY.__getitem__)
    if outcome == "approved":
        outcome = "revise"
    dates = [v["date"] for v in ordered if v["date"]]
    names = [v["reviewer"] for v in sorted(voices, key=lambda v: (v["reviewer_norm"], v["reviewer"]))]
    return {
        "batch_id": f"B-{rec_key[0]}", "qid": rec_key[0], "axis": rec_key[1], "key": rec_key[2],
        "provenance_id": rec["provenance_id"], "variant_sha": compute_variant_sha(rec),
        "reviewer": "+".join(names), "date": max(dates) if dates else "",
        "outcome": outcome,
        "competency_changed": "y" if any(v["stance"][1] == "y" for v in ordered) else "n",
        "answer_changed": "y" if any(v["stance"][2] == "y" for v in ordered) else "n",
        "notes": " | ".join(v["row_notes"] for v in ordered if v["row_notes"]),
    }


def convert_page_export(rows: Sequence[dict], variants: Mapping[Tuple[str, str, str], dict],
                        *, not_before: Optional[str] = None,
                        manifest: Optional[Mapping[str, object]] = None,
                        ) -> Tuple[List[dict], dict]:
    """Convert page-export rows (from `read_page_export`, any number of files concatenated)
    into repo review-log rows, following rules R4-R8 (see the section header). ``variants``
    is what `load_variants` returns for a directory `write_draft2_variants` filled.
    ``manifest`` (what `read_draft2_manifest` returns for that directory; default None) is the
    import manifest every draft-2 record is checked against: a record that departs from it, or
    that it does not list, is EDITED (no log row; reason 'manifest' in ``edited_detail``), and
    a record it lists that ``variants`` no longer holds is listed as ``manifest_missing``.
    Without a manifest only `edit_check` runs, which cannot see a swapped correct answer or a
    hint edit, and the summary and its warnings say that the manifest was not checked (the CLI
    refuses to get here without one unless ``--no-manifest`` is given).
    ``not_before`` (an ISO date; default None) rejects every row dated earlier than it, or
    undated, as ``predates-page-build``: the page's sha does not say which text a click was
    made on, so the date of the page build is the one other handle there is. The page stamps
    a row's date as ``new Date().toISOString().slice(0, 10)``, which is a UTC day, so the
    comparison is between UTC days: a click made on a US evening carries the NEXT day's date,
    and a click before a same-day rebuild can carry the rebuild's date and pass.

    Returns ``(log_rows, summary)``. ``log_rows`` are dicts with exactly LOG_COLUMNS, ordered
    by (qid, axis, key, date, reviewer). A conflicted record (rule R6: someone approves it and
    someone blocks it) has NO row. The summary:

    * ``rows_read``; ``rows_accepted`` (page rows that passed validation); ``rows_rejected``
      and ``rejected`` (each with row, file, qid/axis/key, reviewer, reason codes and text);
      ``placeholder_reviewer_rows`` (how many of those carry the code ``placeholder-reviewer``);
      ``shadow_voice_count`` (how many of the rejected rows have the one reason
      ``flagged-approval``: each is held as a shadow blocking voice, rule R6, and is never a log
      row; it is already counted in ``rows_rejected``);
    * ``rows_converted`` (log rows written -- one per record and reviewer, so a lead-in and
      its plain rewrite make ONE row; a record held by several blocking voices that differ
      makes ONE row for them all);
    * ``superseded_rows`` (the same reviewer deciding the same item again: the later date
      wins; on the same date the more severe decision, never file order) and ``superseded``
      (those that changed the outcome or a flag, with ``same_date``; listed by item, then
      reviewer, then the oldest dropped row first -- an order that does not depend on the order
      the rows arrive in);
    * ``items_total/_decided/_pending``;
    * ``records_total`` = ``records_converted`` + ``records_pending`` + ``records_conflicted``
      + ``records_edited``; ``pending`` (records nobody decided in full and nobody blocked; a
      record held only by shadow voices is pending too);
    * ``partial`` / ``partial_count``: EVERY reviewer who decided some but not all of a
      record's items, whether or not another reviewer completed the record, with what they
      decided (``decisions``: outcome, both flags, date, note) and ``blocking`` (any of it
      revise, rejected or flagged);
    * ``conflict_count`` (= ``records_conflicted``) and ``conflicts`` (rule R6: each with
      every voice -- the reviewers who completed the record, the partial reviewers whose
      decision blocks it and the shadow voices of rows rejected for ``flagged-approval``, each
      of those with ``"rejected_row": true`` and the outcome 'approved' -- and
      ``"log": "withheld"``);
    * ``blocking_disagreement_count`` / ``blocking_disagreements`` (rule R6: every voice
      blocks but they differ in outcome or flags, and someone completed the record: ONE row was
      written, ``"log": "merged"``, ``row`` showing it, ``decisions`` every voice) and
      ``blocked_by_component_count`` / ``blocked_by_component`` (rule R6: nobody completed the
      record, but a reviewer blocked a part of it, say the plain rewrite it is served with: a row
      was written, ``"log": "written"``, ``blocked`` naming the blocked items). Neither is a
      conflict, both are listed in full so that nothing is hidden;
    * ``records_edited`` / ``edited`` / ``edited_detail`` (a record that departs from the import
      manifest, or whose text no longer matches the variant_sha stamped at import, or was edited
      and restamped but no longer hashes to the page sha of its primary item -- see
      `edit_check`: nothing is converted for it). Each ``edited_detail`` entry has ``qid``,
      ``axis``, ``key``, ``reason`` (the first check that found it: ``"manifest"`` first, then
      ``"variant_sha"``, ``"page_sha"``, ``"unreadable"``; ``check`` holds the same value, the
      earlier name of the field) and ``detail`` (every check that found it, each with its text);
    * ``manifest``: ``{"checked": False}`` without a manifest, else ``{"checked": True, "file",
      "sha256", "records", "records_fingerprint"}``; ``manifest_missing_count`` /
      ``manifest_missing`` (manifest entries with no draft-2 record in ``variants``);
    * ``unbound_composite_count`` / ``unbound_composite`` (rule R7: the lead-in x region
      combinations served with no composite record; none on a page that has them all) and
      ``composite_records`` (rule R9: how many composite records the import holds); ``warnings``;
      ``records_fingerprint`` (see `records_fingerprint`); ``not_before``."""
    records = _draft2_records(variants)
    if not records:
        raise ReviewPageError("no draft-2 records in the variants directory "
                              "(run import-review-page first)")
    if not_before is not None:
        try:
            if not (isinstance(not_before, str) and _ISO_DATE_RE.fullmatch(not_before)):
                raise ValueError(not_before)
            datetime.date.fromisoformat(not_before)
        except ValueError:
            raise ReviewPageError(
                f"not_before {not_before!r} is not an ISO YYYY-MM-DD date") from None
    registry = _item_registry(records)

    # Records that changed since the import. The manifest is the control that sees every change to
    # the four text fields (a swapped correct answer and a hint edit included, restamped or not).
    # `edit_check` runs as well, whether or not there is a manifest: the stored variant_sha no
    # longer matches the text, or the text was edited AND the variant_sha restamped, which the page
    # sha of the record's primary item still catches (unless only the hint or the answer letter
    # moved: the cases the manifest exists for).
    edited_by: Dict[Tuple[str, str, str], List[Tuple[str, str]]] = {}
    for rec_key, rec in records.items():
        found: List[Tuple[str, str]] = []
        if manifest is not None:
            why = _manifest_departure(rec, manifest["entries"].get(rec_key))
            if why is not None:
                found.append(("manifest", why))
        code = edit_check(rec)
        if code is not None:
            found.append((code, _EDIT_CHECK_TEXT[code]))
        if found:
            edited_by[rec_key] = found
    edited = set(edited_by)
    missing_in_variants = manifest_missing(records, manifest) if manifest is not None else []

    rejected: List[dict] = []
    accepted: List[dict] = []
    shadow_rows: List[dict] = []   # rejected for `flagged-approval` ALONE: shadow blocking voices
    for idx, row in enumerate(rows):
        decision, problems = _check_export_row(row, registry, not_before, shadow=True)
        if problems:
            rejected.append({
                "row": row.get("_row", idx + 2), "file": row.get("_file", ""),
                "qid": _cell(row, "qid"), "axis": _cell(row, "axis"), "key": _cell(row, "key"),
                "reviewer": _cell(row, "reviewer"),
                "reasons": [c for c, _ in problems], "reason": "; ".join(t for _, t in problems),
            })
            if decision is not None:
                shadow_rows.append(decision)   # never a log row; a voice against a clean approval
        else:
            accepted.append(decision)
    shadow_by_item: Dict[tuple, Dict[str, List[dict]]] = {}
    for d in shadow_rows:
        shadow_by_item.setdefault(d["item"], {}).setdefault(d["reviewer_norm"], []).append(d)

    # One reviewer deciding one item more than once (their own export and a teammate's both
    # carry it; or they changed their mind): the later date wins, on the same date the more
    # severe decision -- chosen from the whole group, so file order never decides.
    groups: Dict[Tuple[tuple, str], List[dict]] = {}
    for d in accepted:
        groups.setdefault((d["item"], d["reviewer_norm"]), []).append(d)
    decided: Dict[tuple, Dict[str, dict]] = {}
    superseded: List[dict] = []
    superseded_rows = 0
    for (item, rn), ds in sorted(groups.items(), key=lambda kv: kv[0]):
        keep = max(ds, key=_decision_rank)
        decided.setdefault(item, {})[rn] = keep
        # The dropped rows are visited in rank order (oldest first), never in input order, so the
        # `superseded` list reads the same whichever way the rows arrive.
        for drop in sorted((d for d in ds if d is not keep), key=_decision_rank):
            superseded_rows += 1
            if _stance(drop) != _stance(keep):
                superseded.append({"qid": item[0], "axis": item[1], "key": item[2],
                                   "reviewer": keep["reviewer"], "kept": keep["where"],
                                   "dropped": drop["where"], "same_date": drop["date"] == keep["date"]})

    log_rows: List[dict] = []
    pending: List[Tuple[str, str, str]] = []
    partial: List[dict] = []
    conflicts: List[dict] = []
    blocking_disagreements: List[dict] = []
    blocked_by_component: List[dict] = []
    conflicts_real = conflicts_shadow = 0   # conflicts with a real blocking voice / a shadow voice
    for rec_key in sorted(records):
        if rec_key in edited:
            continue
        rec = records[rec_key]
        items = [(rec_key[0], c["axis"], c["key"]) for c in record_components(rec_key, rec)]
        per_item = [decided.get(it, {}) for it in items]
        complete = set.intersection(*(set(p) for p in per_item))
        voices: List[dict] = []   # the views of this record that count: see rules R5 and R6

        # Rule R5: every reviewer who decided SOME of the record's items but not all is listed
        # (`partial`), whatever the others did. One whose decided part blocks (revise,
        # rejected, a raised flag) is also a voice on the whole record: a rejected plain
        # rewrite blocks every lead-in record that is served with it.
        for rn in sorted(set().union(*(set(p) for p in per_item)) - complete):
            mine = [(it, p[rn]) for it, p in zip(items, per_item) if rn in p]
            stance = _combined_stance([d for _, d in mine])
            entry = {
                "qid": rec_key[0], "axis": rec_key[1], "key": rec_key[2],
                "reviewer": mine[0][1]["reviewer"],
                "decided": [list(it) for it, _ in mine],
                "missing": [list(it) for it, p in zip(items, per_item) if rn not in p],
                "decisions": [{"item": list(it), "date": d["date"], "outcome": d["outcome"],
                               "competency_changed": d["competency_changed"],
                               "answer_changed": d["answer_changed"], "notes": d["notes"]}
                              for it, d in mine],
                "blocking": _is_blocking(stance)}
            partial.append(entry)
            if entry["blocking"]:
                blocked = [(it, d) for it, d in mine if _is_blocking(_stance(d))]
                voices.append({"reviewer": entry["reviewer"], "reviewer_norm": rn,
                               "date": max((d["date"] for _, d in mine), default=""),
                               "notes": " | ".join(d["notes"] for _, d in mine if d["notes"]),
                               "row_notes": " | ".join(_blocked_component_note(it, d)
                                                       for it, d in blocked),
                               "stance": stance, "complete": False,
                               "decided": entry["decided"], "missing": entry["missing"],
                               "blocked": [list(it) for it, _ in blocked]})

        agreed = []
        for rn in sorted(complete):
            row = _combine_decisions(rec_key, rec, [p[rn] for p in per_item])
            agreed.append(row)
            voices.append({"reviewer": row["reviewer"], "reviewer_norm": rn, "date": row["date"],
                           "notes": row["notes"], "row_notes": row["notes"],
                           "stance": _stance(row), "complete": True,
                           "decided": [list(it) for it in items], "missing": [], "blocked": []})
        if not voices:
            pending.append(rec_key)   # nobody decided all of it, and nobody blocked a part of it
            continue                  # (shadow voices alone leave a record pending too)

        # Rule R6. Voices that all approve cleanly hold one decision: a row for each reviewer who
        # completed the record. A clean approval against any blocking voice is a CONFLICT: no row,
        # so it reads 'unreviewed' and cannot be taken for approved. Voices that ALL block are not
        # a conflict to settle before delivery, whatever their outcomes and flags: nobody approves,
        # so the record is blocked either way. Where they hold one decision and someone completed
        # the record, each such reviewer gets a row; otherwise ONE row holds every voice.
        # SHADOW voices (rows rejected for `flagged-approval` alone) count as blocking voices in ONE
        # place only: against a clean approval, which they turn into a conflict. Everywhere else
        # `voices` is what decides, so a shadow voice never joins a composed row, never counts as
        # agreement and never changes a record whose real voices all block.
        shadows = [s for s in (_shadow_voice(items, rn, shadow_by_item)
                               for rn in sorted(set().union(*(set(shadow_by_item.get(it, {}))
                                                              for it in items))))
                   if s is not None]
        blocks = [_is_blocking(v["stance"]) for v in voices]
        if not all(blocks):
            if any(blocks) or shadows:
                conflicts_real += any(blocks)
                conflicts_shadow += bool(shadows)
                conflicts.append({
                    "qid": rec_key[0], "axis": rec_key[1], "key": rec_key[2],
                    "decisions": [_voice_view(v) for v in sorted(
                        voices + shadows,
                        key=lambda v: (v["date"], v["reviewer"], bool(v.get("shadow"))))],
                    "log": "withheld"})
            else:
                log_rows.extend(agreed)
            continue
        if complete and len({v["stance"] for v in voices}) == 1:
            log_rows.extend(agreed)
            continue
        row = _compose_blocking_row(rec_key, rec, voices)
        log_rows.append(row)
        entry = {"qid": rec_key[0], "axis": rec_key[1], "key": rec_key[2],
                 "decisions": [_voice_view(v) for v in _voices_in_order(voices)],
                 "row": {col: row[col] for col in ("reviewer", "date", "outcome",
                                                   "competency_changed", "answer_changed", "notes")}}
        if complete:
            blocking_disagreements.append(dict(entry, log="merged"))
        else:
            blocked_by_component.append(dict(
                entry, log="written",
                blocked=[list(b) for b in sorted({tuple(b) for v in voices for b in v["blocked"]})]))
    log_rows.sort(key=lambda r: (r["qid"], r["axis"], r["key"], r["date"], r["reviewer"]))

    records_converted = len({(r["qid"], r["axis"], r["key"]) for r in log_rows})
    composites = composite_instances(records)
    placeholder_rows = sum(1 for r in rejected if "placeholder-reviewer" in r["reasons"])
    warnings = []
    if conflicts_real:
        warnings.append(
            f"{conflicts_real} record(s) have a reviewer who approves them and a reviewer who "
            "rejected or asked to revise them (or a part of them): no log row was written for "
            "them, so none can read as approved; settle it on the page and export again")
    if conflicts_shadow:
        warnings.append(
            f"{conflicts_shadow} record(s) are withheld because a reviewer's clean approval "
            "stands against a row that was rejected as a flagged approval (approved, with the "
            "competency or the correct answer marked as changed): the row is never converted, but "
            "as the conservative choice it still holds back every clean approval of the records "
            "it depends on, so none can read as approved; correct that row on the page (revise or "
            "rejected, or clear the flag) and export again")
    if blocking_disagreements:
        warnings.append(
            f"{len(blocking_disagreements)} record(s) are blocked by reviewers who block them "
            "in different ways (rejected against revise, or different flags): one log row was "
            "written for each, with the most severe outcome and every flag raised, so none can "
            "read as approved or as unreviewed")
    if blocked_by_component:
        warnings.append(
            f"{len(blocked_by_component)} record(s) are blocked by a reviewer who decided only "
            "part of them (for example the plain rewrite a lead-in is served with) and that "
            "nobody approved: a log row naming the blocked component was written for each, so "
            "none can be delivered as unreviewed text")
    if edited:
        warnings.append(
            f"{len(edited)} imported record(s) were edited after the import (they depart from "
            "the import manifest, or their text no longer matches the variant_sha stamped at "
            "import, or no longer hashes to the page sha of the item it was made from) or are "
            "not in the manifest: no log row was written for them; import the page again")
    if missing_in_variants:
        warnings.append(
            f"{len(missing_in_variants)} record(s) the import manifest lists are no longer in "
            "the variants directory (a file deleted, or replaced by another kind of record): "
            "export rows for them are rejected as unknown-item unless another record still "
            "embeds the item; import the page again")
    if manifest is None:
        warnings.append(
            "the import manifest was NOT checked: a record whose correct answer was swapped with "
            "a distractor, or whose hint was changed, and whose variant_sha was recomputed, "
            "converts as an approval of the changed text (the page-sha check cannot see either)")
    summary = {
        "rows_read": len(rows), "rows_accepted": len(accepted),
        "rows_converted": len(log_rows), "rows_rejected": len(rejected), "rejected": rejected,
        "placeholder_reviewer_rows": placeholder_rows, "shadow_voice_count": len(shadow_rows),
        "superseded_rows": superseded_rows, "superseded": superseded,
        "items_total": len(registry),
        "items_decided": sum(1 for it in registry if decided.get(it)),
        "items_pending": sum(1 for it in registry if not decided.get(it)),
        "records_total": len(records), "records_converted": records_converted,
        "records_pending": len(pending), "pending": [list(k) for k in pending],
        "partial_count": len(partial), "partial": partial,
        "records_edited": len(edited), "edited": [list(k) for k in sorted(edited)],
        "edited_detail": [{"qid": k[0], "axis": k[1], "key": k[2], "check": edited_by[k][0][0],
                           "reason": edited_by[k][0][0],
                           "detail": "; ".join(f"{code}: {text}" for code, text in edited_by[k])}
                          for k in sorted(edited)],
        "manifest": ({"checked": False} if manifest is None else
                     {"checked": True, "file": manifest["name"], "sha256": manifest["sha256"],
                      "records": manifest["records"],
                      "records_fingerprint": manifest["records_fingerprint"]}),
        "manifest_missing_count": len(missing_in_variants),
        "manifest_missing": [list(k) for k in missing_in_variants],
        "records_conflicted": len(conflicts), "conflict_count": len(conflicts),
        "conflicts": conflicts,
        "blocking_disagreement_count": len(blocking_disagreements),
        "blocking_disagreements": blocking_disagreements,
        "blocked_by_component_count": len(blocked_by_component),
        "blocked_by_component": blocked_by_component,
        "unbound_composite_count": len(composites), "unbound_composite": composites,
        "composite_records": sum(1 for k in records if k[1] == COMPOSITE_AXIS),
        "warnings": warnings, "not_before": not_before,
        "records_fingerprint": records_fingerprint(records),
    }
    return log_rows, summary


def write_review_log(rows: Sequence[dict], path) -> None:
    """Write ``rows`` as a repo review log: the LOG_COLUMNS header, then one row each,
    UTF-8, CRLF line ends (what `ensure_log_header` and `read_log` already use)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=LOG_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in LOG_COLUMNS})


def draft2_kpi_keys(variants: Mapping[Tuple[str, str, str], dict]) -> dict:
    """The two `kpi` arguments that describe a draft-2 import: ``persona_keys`` (the
    "<sector>-<stage>" keys present, in industry/academia/government x early/mid/late order)
    and ``region_keys_by_qid`` (for each question that has regional versions, the regions it
    has). Use as ``kpi(labels, variants, log, **draft2_kpi_keys(variants))``. Only draft-2
    records count. Raises ReviewPageError if there are none."""
    persona, regions = set(), {}
    for (qid, axis, key) in _draft2_records(variants):
        if axis == "persona":
            persona.add(key)
        elif axis == "region":
            regions.setdefault(qid, set()).add(key)
    if not persona:
        raise ReviewPageError("no draft-2 persona records in the variants directory "
                              "(run import-review-page first)")
    canonical = [f"{s}-{st}" for s in PERSONA_KEYS for st in CAREER_STAGE_KEYS]
    persona_keys = tuple(k for k in canonical if k in persona) + tuple(sorted(persona - set(canonical)))
    region_keys_by_qid = {
        qid: tuple(r for r in REGION_KEYS if r in rs) + tuple(sorted(rs - set(REGION_KEYS)))
        for qid, rs in sorted(regions.items())}
    return {"persona_keys": persona_keys, "region_keys_by_qid": region_keys_by_qid}
