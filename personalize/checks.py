# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""checks.py — the R-xx verification suite. Every check is reported, never hidden —
including the ones the raw sponsor bank is expected to fail (R-04, R-13's baseline).

Deviation from the literal spec signature (documented per SPEC-personalize.md's own
instruction to note deviations): `run_checks` takes one additional keyword-only
`determinism` mapping, because R-20 needs a second in-memory build to compare against
and the CLI (not this module) owns rebuilding a set — see cli.py's `check` command.

Revised 2026-10-28 by Claude Sonnet 5.5 (a workflow subagent, via Claude Code) at the
direction of Guilherme Franca (Treasurer); see AI-USE.md. R-08 and R-21 score a variants
directory filled by `import-review-page` with that import's own key sets (and R-08's title then
names the number of persona keys it scores instead of "(3-persona)"); nothing else changed.
Corrected 2026-10-30 (Claude Sonnet 5.5, a workflow subagent): R-21's title, which still read
"all 6 approved regional variants" while scoring a draft-2 import's own region sets, now says
what is scored: each Cultures qid with regional versions, every regional version it has, and
how many of the Cultures qids that is.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from personalize.bank import Bank, DIMENSIONS, bank_summary
from personalize.labels import LabelRow
from personalize.readability import flesch_kincaid_grade
from personalize.techniques import OrderedSet

_DATE_RE = re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b")
# F11 (traceability, MAJOR, 2026-09-30 fix round): a bare "$" amount is ambiguous
# across currencies (USD/CAD/AUD/SGD/... all use "$"), and a non-metric unit is a
# region-dependent reading choice the spec never resolved — both are offenders to
# surface for human inspection, never auto-"fixed" and never folded into a blanket
# PASS/FAIL the way the old single R-12 check did.
_CURRENCY_RE = re.compile(r"\$\s?\d")
_NONMETRIC_UNIT_RE = re.compile(
    r"\b\d+(\.\d+)?\s?(miles?|mi|feet|ft|foot|inches?|in|yards?|yd|pounds?|lbs?|"
    r"ounces?|oz|gallons?|gal|fahrenheit|°f)\b",
    re.IGNORECASE,
)

# F18 (traceability, MINOR, 2026-09-30 fix round): placeholder threshold — the
# SOW gives no explicit bound on the SHARE of questions over grade 10, only the
# (too-weak) set-mean rule this replaces. Recorded in docs/OPEN-QUESTIONS.md.
R13_MAX_SHARE_OVER_10 = 0.20


@dataclass
class CheckResult:
    id: str
    requirement: str
    title: str
    status: str  # PASS | FAIL | NA | INFO
    measured: object
    threshold: object
    detail: str


@dataclass
class Report:
    checks: List[CheckResult]

    def to_dict(self) -> dict:
        return {"checks": [asdict(c) for c in self.checks]}

    def exit_code(self) -> int:
        return 1 if any(c.status == "FAIL" for c in self.checks) else 0


def _set_text(item) -> str:
    opts = " ".join(t for _, t in item.options)
    return f"{item.question.stem} {opts} {item.hint}"


_URL_RE = re.compile(r"https?://\S+")


def _strip_urls(text: str) -> str:
    """F18 (traceability, MINOR): a bare URL in hint text scores as one long
    "word" (and can even look like a "sentence" if it contains a period), which
    has nothing to do with actual reading difficulty."""
    return _URL_RE.sub("", text)


def run_checks(
    bank: Bank, labels: List[LabelRow], sets: Dict[str, OrderedSet],
    resources: Optional[List[dict]] = None, *,
    determinism: Optional[Dict[str, bool]] = None,
    review_log: Optional[Dict[Tuple[str, str, str], dict]] = None,
    written_files: Optional[List[Path]] = None,
    variants: Optional[Dict[Tuple[str, str, str], dict]] = None,
) -> Report:
    """`review_log` (F5, traceability, MAJOR, 2026-09-30 fix round): the real R-09
    log rows (`review.read_log`'s shape — dict-of-full-rows), used to compute R-11
    from the actual reviewer-recorded competency/answer-changed flags rather than
    from which items happened to reach a delivered set (which only ever happens
    under --include-unreviewed/--include-revise and silently undercounts
    everything a stricter build excluded). `written_files` (F11, traceability,
    MAJOR): the actual file paths `cli.cmd_check` wrote/found on disk this run,
    for R-12-utf8's strict decode — `checks.py` itself otherwise only ever sees
    in-memory `OrderedSet` data, so this one check needs an explicit external
    input (same pattern as `determinism`); omitting it reports NA, never a guess.
    """
    checks: List[CheckResult] = []
    summary = bank_summary(bank)
    labels_by_qid = {r.qid: r for r in labels}
    bank_qids = {q.qid for q in bank.questions}

    # ---------------------------------------------------------------- R-01
    # F14 (traceability, MINOR, 2026-09-30 fix round): the old check only tested
    # membership in DIMENSIONS, which `load_bank`/`parse_q_type` already enforces
    # at parse time (a Question can never carry an unrecognized dimension) — it
    # was tautological. Also compare each item's dimension against labels.csv's
    # own recorded dimension for that qid (the coverage check the SOW's Table A-1
    # asks for), catching the two independently-derived values ever disagreeing.
    bad = sum(1 for s in sets.values() for i in s.items if i.question.dimension not in DIMENSIONS)
    label_disagreements = sum(
        1 for s in sets.values() for i in s.items
        if labels_by_qid.get(i.question.qid) is not None
        and labels_by_qid[i.question.qid].dimension != i.question.dimension
    )
    r01_bad = bad + label_disagreements
    checks.append(CheckResult(
        "R-01", "R-01", "Every question carries one of the six T6-Model dimensions",
        "PASS" if r01_bad == 0 else "FAIL",
        {"unrecognized": bad, "label_csv_disagreements": label_disagreements}, 0,
        "unrecognized = item dimension not in DIMENSIONS (parse-time invariant, kept "
        "as a regression guard); label_csv_disagreements = item dimension vs. the "
        "qid's own labels.csv dimension (the actual coverage check)",
    ))

    # ---------------------------------------------------------------- R-02
    # F10 (traceability, MAJOR, 2026-09-30 fix round): PASS used to mean only
    # "no row is blank" — 76/100 real-bank rows being the bare 0.5-confidence
    # heuristic default (notes="needs_review", never a provider classification or
    # a human override) still PASSed. PASS now requires every classified row to
    # carry either a non-default source/confidence or a human override; any
    # unclassified row is still a FAIL, and "classified, but only by the bare
    # default guess" is reported as INFO — visible, never silently green.
    if not labels:
        checks.append(CheckResult(
            "R-02", "R-02", "Every question is classified adaptable or fixed",
            "NA", None, 0, "no labels.csv was provided",
        ))
    else:
        unlabeled = sum(1 for r in labels if not r.effective_adaptable())
        heuristic_default_only = sum(
            1 for r in labels
            if r.effective_adaptable()
            and not r.human_override_adaptable
            and r.adaptable_source == "heuristic"
            and "needs_review" in (r.notes or "")
        )
        if unlabeled:
            status = "FAIL"
        elif heuristic_default_only:
            status = "INFO"
        else:
            status = "PASS"
        checks.append(CheckResult(
            "R-02", "R-02", "Every question is classified adaptable or fixed",
            status, {"unlabeled": unlabeled, "heuristic_default_only": heuristic_default_only}, 0,
            "unlabeled = no adaptable/fixed value at all (always a FAIL); "
            "heuristic_default_only = classified, but only by the heuristic's bare "
            "0.5-confidence needs_review default, with no provider classification "
            "and no human override (never a blanket PASS)",
        ))

    # ---------------------------------------------------------------- R-03
    # F7 (traceability, MAJOR, 2026-09-30 fix round): a set with 100 ITEM ROWS
    # used to PASS even if study-guide.html/answer-key.csv were missing from disk
    # (the deliverable's own CSV+HTML existence was never independently checked)
    # and even if those 100 rows were not 100 DISTINCT questions (F19, NIT — a set
    # of 100 copies of one qid would have passed this and R-16 alike). Both are
    # closed together: cli.cmd_check's `_load_set_from_csv` now refuses to load a
    # set directory missing study-guide.html or answer-key.csv (so a set missing
    # either file simply never reaches `sets` here and reads as "no built set" for
    # its persona, the correct failure mode for an in-memory-only test harness
    # too, which never writes those files and is expected to treat R-03 as
    # "nothing built" rather than guessing); and the row check below now also
    # requires the delivered qids to be the full, UNIQUE 100-question bank set.
    by_persona: Dict[str, List[OrderedSet]] = {}
    for s in sets.values():
        by_persona.setdefault(s.persona, []).append(s)

    def _is_complete_100(s: OrderedSet) -> bool:
        qids = [i.question.qid for i in s.items]
        return len(qids) == 100 and len(set(qids)) == 100 and set(qids) == bank_qids

    missing_personas = [p for p in ("industry", "academia", "government")
                         if not any(_is_complete_100(s) for s in by_persona.get(p, []))]
    checks.append(CheckResult(
        "R-03", "R-03", "One 100-question set (100 distinct bank qids, CSV+HTML on disk) "
        "is built for each of the three personas",
        "PASS" if not missing_personas else "FAIL", {"missing": missing_personas}, 100,
        "personas with no built set of exactly the bank's 100 distinct qids "
        "(file-existence is enforced by the loader, not re-checked here)",
    ))

    # ---------------------------------------------------------------- R-04
    # R5 (round-2 fix, 2026-09-30): the F13 fix (below, kept for the record)
    # still measured the BANK's own hint-link providers (`question.providers`)
    # — it never looked at what `resource_match` actually attached to the
    # delivered item (`i.resource_provider`), and never consulted the
    # `resources` catalog argument at all. A spread-out catalog could never
    # move this number, and the "fixed" R-04 was really just the bank's own
    # concentration restated. This now counts each item's own DELIVERED
    # `resource_provider` (set by `techniques.apply_resource_match`: a catalog
    # match when one exists, else the question's own hint link as a fallback)
    # — the actual "resources attached in the delivered set" the SOW's R-04
    # requirement is about. `i.resource_provider` is carried by both an
    # in-memory `SetItem` and `cli.cmd_check`'s on-disk `_LoadedItem` proxy, so
    # this works identically for either caller.
    #
    # F13 (traceability, MINOR, superseded by R5): the OLD measure counted
    # only each item's single assigned `resource_provider` effectively by the
    # hint's FIRST link only and silently reported 0.0 for a set with zero
    # resources — R5 is a correction of a DIFFERENT regression introduced
    # while "fixing" that (see above), not a revert of F13's own NA-on-zero
    # behavior, which is kept.
    catalog_empty = not resources
    provider_shares: Dict[str, object] = {}
    for key, s in sets.items():
        counts: Dict[str, int] = {}
        total_resources = 0
        for i in s.items:
            provider = getattr(i, "resource_provider", None)
            if provider:
                counts[provider] = counts.get(provider, 0) + 1
                total_resources += 1
        if total_resources == 0:
            provider_shares[key] = "NA (zero resources)"
            continue
        provider_shares[key] = max(counts.values()) / total_resources
    numeric_shares = [v for v in provider_shares.values() if isinstance(v, (int, float))]
    worst = max(numeric_shares) if numeric_shares else summary["max_provider_share"]
    r04_detail = (
        "max single-provider share across each item's own DELIVERED resource "
        "(resource_provider, set by resource_match: a catalog match, else the "
        "question's own hint link as a fallback), per built set; "
        "bank_baseline (BANK INFO line, kept for comparison) is the raw bank's "
        "own hint-link provider concentration, which this check no longer "
        "measures directly."
    )
    if catalog_empty:
        r04_detail += (
            " catalog empty: resource_match fell back to each question's own "
            "hint link for every item, so this run's delivered-provider share "
            "reduces to (approximately) the bank's own concentration — this is "
            "the honest, undiluted FAIL the SOW's bank-as-supplied reproduction "
            "case expects, not a defect."
        )
    checks.append(CheckResult(
        "R-04", "R-04", "No single resource provider exceeds 20% of a set's resources",
        "PASS" if worst <= 0.20 else "FAIL", {"per_set": provider_shares,
                                                  "bank_baseline": summary["max_provider_share"]},
        0.20, r04_detail,
    ))

    # ---------------------------------------------------------------- R-05
    # R7 (round-2 fix, 2026-09-30): Amendment A's 54-set layout means each
    # (persona, region) combination now has up to 3 sets, one per career
    # stage — `by_persona` (grouped on `s.persona`/`s.region` alone, which
    # Amendment A never added a `career` field for on `OrderedSet` itself)
    # used to pick the FIRST set at a region found in iteration order,
    # regardless of which career stage it happened to be. That was only ever
    # numerically harmless because career stage never changes content — but
    # it meant R-05 was silently comparing whichever set order.json/glob
    # happened to yield, not a well-defined (career, region) slice. `key` (the
    # dict key `cmd_check` builds from the set's own directory path) is
    # parsed for the career segment when present (3-part key:
    # "<persona>/<career>/<region>"; a 2-part pre-Amendment key carries no
    # career and compares at a bare "no career" slice, exactly as before).
    def _parse_career(key: str) -> str:
        parts = key.split("/")
        return parts[1] if len(parts) == 3 else ""

    by_pcr: Dict[Tuple[str, str, str], object] = {}
    for key, s in sets.items():
        by_pcr[(s.persona, _parse_career(key), s.region)] = s

    careers_present = sorted({c for (_, c, _) in by_pcr})
    regions_present = sorted({r for (_, _, r) in by_pcr})
    personas_present = sorted(by_persona)
    pair_diffs = {}
    for career in careers_present:
        for region in regions_present:
            for i, p1 in enumerate(personas_present):
                for p2 in personas_present[i + 1:]:
                    s1 = by_pcr.get((p1, career, region))
                    s2 = by_pcr.get((p2, career, region))
                    if s1 is None or s2 is None:
                        continue
                    by_qid1 = {i.question.qid: i for i in s1.items}
                    by_qid2 = {i.question.qid: i for i in s2.items}
                    diff = sum(
                        1 for qid in by_qid1
                        if qid in by_qid2 and (
                            by_qid1[qid].question.stem != by_qid2[qid].question.stem
                            or by_qid1[qid].resource_url != by_qid2[qid].resource_url
                        )
                    )
                    label = f"{p1}/{p2}@{career}/{region}" if career else f"{p1}/{p2}@{region}"
                    pair_diffs[label] = diff
    worst_pair = min(pair_diffs.values()) if pair_diffs else 0
    checks.append(CheckResult(
        "R-05", "R-05", "Any two persona sets differ in at least 20 scenarios/resources",
        "PASS" if pair_diffs and worst_pair >= 20 else ("NA" if not pair_diffs else "FAIL"),
        pair_diffs, 20, "count of differing (stem or resource_url) qids per persona pair, "
        "compared at a FIXED career stage and region (Amendment A: a (persona, region) "
        "combination can have up to 3 sets, one per career stage — these must never be "
        "compared across different career stages)",
    ))

    # R7 (round-2 fix, 2026-09-30): Amendment A's own INFO line, missing until
    # now — how many of the built sets differ from each other by content at
    # all. A content signature over each delivered item's own
    # (position, qid, stem, option texts in position order, correct letter,
    # hint, resource_url) catches any real content difference, including ones
    # R-05's qid-keyed stem/resource_url-only diff would miss (e.g. an answer
    # position or option-order difference) — career stage is EXPECTED to
    # leave this number at `total_sets` of `total_sets` today (it changes
    # order/presentation only, never content, per Amendment A's own
    # instruction), so this line's job is just to make that measured and
    # visible rather than assumed.
    def _content_signature(s: OrderedSet) -> str:
        import hashlib
        payload = "\x1e".join(
            f"{i.position}|{i.question.qid}|{i.question.stem}|"
            f"{'|'.join(t for _, t in i.options)}|{i.correct_letter}|{i.hint}|"
            f"{i.resource_url or ''}"
            for i in s.items
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    distinct_hashes = len({_content_signature(s) for s in sets.values()}) if sets else 0
    checks.append(CheckResult(
        "R-05-hashes", "R-05", "Amendment A: how many of the built sets differ from "
        "each other by content hash",
        "INFO", {"distinct": distinct_hashes, "total_sets": len(sets)}, None,
        "a lower distinct count than total_sets is EXPECTED when career stage changes "
        "only order/presentation, never content (Amendment A) — this is informational, "
        "not a FAIL condition",
    ))

    # ---------------------------------------------------------------- R-06 (+ bank baseline)
    letter_shares = {}
    for key, s in sets.items():
        if not s.items:
            continue
        counts: Dict[str, int] = {}
        for i in s.items:
            counts[i.correct_letter] = counts.get(i.correct_letter, 0) + 1
        letter_shares[key] = max(counts.values()) / len(s.items)
    worst_letter = max(letter_shares.values()) if letter_shares else 0.0
    checks.append(CheckResult(
        "R-06", "R-06", "No answer position holds the correct answer >30% of a set",
        "PASS" if worst_letter <= 0.30 else "FAIL", letter_shares, 0.30,
        "max correct-letter share, per built set",
    ))
    bank_a_share = (summary["correct_position_counts"].get("A", 0) / summary["n"]) if summary["n"] else 0.0
    checks.append(CheckResult(
        "R-06-bank", "R-06", "Baseline: the raw bank's own correct-answer position",
        "INFO", {"A": bank_a_share}, None,
        "the sponsor bank, as supplied, holds the correct answer in position A for "
        "100% of questions — this is the 'before' measurement shuffle fixes",
    ))

    # ---------------------------------------------------------------- R-07
    max_dim_share = max(summary["dimension_counts"].values()) / summary["n"] if summary["n"] else 0.0
    checks.append(CheckResult(
        "R-07", "R-07", "No T6-Model dimension should exceed 30% of a guide (desired outcome)",
        "INFO", max_dim_share, 0.30,
        "ISSIP accepted the supplied distribution 2026-09-14 (SOW section on R-07); "
        "this is a desired outcome, not a delivery constraint",
    ))

    # ---------------------------------------------------------------- R-11
    # F5 (traceability, MAJOR, 2026-09-30 fix round): a `revise` set item only
    # ever reaches a delivered set under --include-unreviewed/--include-revise
    # (techniques._resolve_variant) — so for a normal, review-gated deliverable
    # build this count was structurally always 0, even with real R-09 drift on
    # record. Compute it from the review LOG's own competency_changed/
    # answer_changed columns (per unique (qid,axis,key)) when a log is given,
    # independent of set membership; keep the model's own self-flag count
    # (the OLD measure) as a separate line rather than discarding it.
    model_self_flagged = sum(1 for s in sets.values() for i in s.items if i.review_status == "revise")
    if review_log is not None:
        log_departures = sum(
            1 for row in review_log.values()
            if (row.get("competency_changed") or "").strip().lower() == "y"
            or (row.get("answer_changed") or "").strip().lower() == "y"
        )
        checks.append(CheckResult(
            "R-11", "R-11", "Variants that changed competency or the correct answer are flagged",
            "INFO", {"log_departures": log_departures, "model_self_flagged": model_self_flagged},
            None,
            "log_departures = unique (qid,axis,key) review/log.csv rows with "
            "competency_changed=y or answer_changed=y (independent of delivery — "
            "the real R-09 measure); model_self_flagged = set items carrying "
            "review_status=revise (only ever reachable under --include-revise; kept "
            "for comparison, not the primary number) "
            "(R-11 departures are recorded, not blocked, per the Sponsor's own ruling)",
        ))
    else:
        checks.append(CheckResult(
            "R-11", "R-11", "Variants that changed competency or the correct answer are flagged",
            "INFO", {"log_departures": None, "model_self_flagged": model_self_flagged}, None,
            "no review_log was supplied to run_checks — log_departures is NA; "
            "model_self_flagged is reported as before but is NOT the real R-09 "
            "measure (see F5, 2026-09-30 fix round)",
        ))

    # ---------------------------------------------------------------- R-12
    # F11 (traceability, MAJOR, 2026-09-30 fix round): split into three
    # independent checks per the fix's own instruction — a blanket "R-12 PASS"
    # used to mean only "no ambiguous date regex hit", silently standing in for
    # currency/unit ambiguity (never checked at all) and a UTF-8 file-decode
    # check (also never checked — no written file was ever opened and decoded).
    offenders = []
    currency_unit_offenders = []
    for key, s in sets.items():
        for i in s.items:
            for field_name, text in (("stem", i.question.stem), ("hint", i.hint),
                                       *[(f"option_{l}", t) for l, t in i.options]):
                text = text or ""
                if _DATE_RE.search(text):
                    offenders.append({"set": key, "qid": i.question.qid, "field": field_name})
                if _CURRENCY_RE.search(text) or _NONMETRIC_UNIT_RE.search(text):
                    currency_unit_offenders.append(
                        {"set": key, "qid": i.question.qid, "field": field_name}
                    )
    checks.append(CheckResult(
        "R-12-dates", "R-12", "No ambiguous numeric dates (e.g. 12/05/2024) in delivered text",
        "PASS" if not offenders else "FAIL", len(offenders), 0,
        json.dumps(offenders[:50]),
    ))
    if written_files is None:
        checks.append(CheckResult(
            "R-12-utf8", "R-12", "Every written CSV/HTML file decodes as strict UTF-8",
            "NA", None, 0, "no `written_files` list was supplied to run_checks this run",
        ))
    else:
        decode_failures = []
        for path in written_files:
            try:
                Path(path).read_bytes().decode("utf-8")
            except UnicodeDecodeError as exc:
                decode_failures.append({"file": str(path), "error": str(exc)})
            except OSError as exc:
                decode_failures.append({"file": str(path), "error": f"unreadable: {exc}"})
        checks.append(CheckResult(
            "R-12-utf8", "R-12", "Every written CSV/HTML file decodes as strict UTF-8",
            "PASS" if not decode_failures else "FAIL", decode_failures, 0,
            json.dumps(decode_failures[:20]),
        ))
    checks.append(CheckResult(
        "R-12-currency-units", "R-12",
        "Ambiguous currency symbols and non-metric units, flagged for human inspection",
        "INFO", len(currency_unit_offenders), None,
        "offender list (set/qid/field) for a human to read and judge in context — "
        "never auto-resolved, never folded into a PASS/FAIL: "
        + json.dumps(currency_unit_offenders[:50]),
    ))

    # ---------------------------------------------------------------- R-13 (+ bank baseline)
    # F18 (traceability, MINOR, 2026-09-30 fix round): a set mean could PASS
    # (<=10) with 40% of its individual questions over grade 10 — the SOW's own
    # unit is "questions" at or below grade 10, not a set-wide average that a few
    # easy items can drag down. PASS is now based on `share_over_10` against a
    # documented placeholder threshold (the SOW gives no explicit share bound;
    # recorded in docs/OPEN-QUESTIONS.md), with the mean kept as an INFO figure.
    # URLs are also stripped before scoring — a hint's bare link was being scored
    # as "words"/"sentences" by the formula, inflating the grade for no reason
    # related to actual reading difficulty.
    fk_stats = {}
    for key, s in sets.items():
        if not s.items:
            continue
        grades = [flesch_kincaid_grade(_strip_urls(_set_text(i))) for i in s.items]
        mean_grade = sum(grades) / len(grades)
        over10 = sum(1 for g in grades if g > 10) / len(grades)
        fk_stats[key] = {"mean": mean_grade, "share_over_10": over10}
    worst_share = max((v["share_over_10"] for v in fk_stats.values()), default=0.0)
    checks.append(CheckResult(
        "R-13", "R-13", "Reading level at or below US grade 10 (Flesch-Kincaid)",
        "PASS" if worst_share <= R13_MAX_SHARE_OVER_10 else "FAIL", fk_stats,
        {"max_share_over_10": R13_MAX_SHARE_OVER_10},
        "status is based on share_over_10 (fraction of a set's own questions above "
        "grade 10), not the set mean (kept here as an INFO figure alongside it); "
        "URLs are stripped from hint text before scoring",
    ))
    bank_texts = [f"{q.stem} {q.correct} {' '.join(q.distractors)} {q.hint}" for q in bank.questions]
    bank_grades = [flesch_kincaid_grade(_strip_urls(t)) for t in bank_texts]
    bank_mean = sum(bank_grades) / len(bank_grades) if bank_grades else 0.0
    checks.append(CheckResult(
        "R-13-bank", "R-13", "Baseline: the raw bank's own reading level",
        "INFO", bank_mean, 10,
        "expect the raw bank to exceed grade 10 — this is the 'before' measurement",
    ))

    # ---------------------------------------------------------------- R-16
    # F1 (traceability, BLOCKER, 2026-09-30 fix round): the old check only ever
    # compared `item.question.qhash` to the bank's own qhash set — and
    # `replace()` (techniques._resolve_variant) always keeps the ORIGINAL bank
    # qhash on a variant's effective Question even when a mismatched/stale
    # cached variant's wrong CONTENT was delivered in its place, so this check
    # alone could never catch a qhash-mismatched variant (that is `apply()`'s
    # own join-time guard's job now — see techniques.py). This check adds a
    # second, independent measure: did `apply()` itself report any
    # `qhash_mismatches` for this set (a dropped record, already excluded from
    # delivery) — surfaced here as a FAIL so a mismatch is never silently
    # invisible to the one report a human actually reads.
    bank_hashes = {q.qhash for q in bank.questions}
    mismatches = sum(1 for s in sets.values() for i in s.items if i.question.qhash not in bank_hashes)
    qhash_mismatch_sets = {key: list(s.qhash_mismatches) for key, s in sets.items()
                             if getattr(s, "qhash_mismatches", ())}
    r16_status = "FAIL" if (mismatches or qhash_mismatch_sets) else "PASS"
    checks.append(CheckResult(
        "R-16", "R-16", "Every set item's qhash traces back to the bank (variants included)",
        r16_status, {"item_qhash_not_in_bank": mismatches,
                      "dropped_variant_qhash_mismatches": qhash_mismatch_sets},
        0, "item_qhash_not_in_bank = set items whose own qhash is not in the loaded "
        "bank (should be structurally impossible — a regression guard); "
        "dropped_variant_qhash_mismatches = per-set qids where apply() itself "
        "dropped a cached variant for disagreeing with the bank's qhash (the real "
        "defect this check exists to catch — see techniques.py's join-time guard)",
    ))

    # ---------------------------------------------------- R-08 / R-09 / R-10 / R-21
    # F12 (traceability, MINOR, 2026-09-30 fix round): the review instruments had
    # NO corresponding checks at all. This adds the four the SOW names, reusing
    # `review.kpi`'s own (F3-fixed) gating logic rather than duplicating it, so a
    # fix to what counts as a clean approval only has to happen in one place.
    # Each is NA (not a silent PASS) when its required input was not supplied.
    if review_log is None:
        checks.append(CheckResult(
            "R-08", "R-08", "Scenario-personalization review batches reach full "
            "(3-persona) SME coverage",
            "NA", None, None, "no review_log was supplied to run_checks this run",
        ))
        checks.append(CheckResult(
            "R-09", "R-09", "Every review/log.csv row names a reviewer",
            "NA", None, None, "no review_log was supplied to run_checks this run",
        ))
        checks.append(CheckResult(
            "R-21", "R-21", "Each Cultures qid reaches all 6 approved regional variants",
            "NA", None, None, "no review_log was supplied to run_checks this run",
        ))
    else:
        from personalize.review import DRAFT2_SOURCE, draft2_kpi_keys, kpi as _review_kpi
        # A variants directory filled by `import-review-page` (2026-10-28) holds nine
        # "<sector>-<stage>" persona keys and, for some Cultures questions, only some
        # regions; `kpi`'s defaults would score it as nothing, so it is scored with its own
        # key sets (`kpi --draft2-keys` does the same). A directory without draft-2 persona
        # records is scored exactly as before.
        draft2_keys = (
            draft2_kpi_keys(variants)
            if any(v.get("source") == DRAFT2_SOURCE and axis == "persona"
                   for (_qid, axis, _key), v in (variants or {}).items()) else {})
        n_keys = len(draft2_keys["persona_keys"]) if draft2_keys else 0
        keys_note = (f" -- scored with the draft-2 key sets ({n_keys} <sector>-<stage> persona "
                     "keys; the regions each Cultures question has)" if draft2_keys else "")
        # The title says what is scored: three bare personas by default, but a draft-2 import
        # scores each question on every "<sector>-<stage>" persona key it has (nine on the real
        # page), so it must not read "(3-persona)" then.
        r08_scope = (f"SME coverage ({n_keys} <sector>-<stage> persona keys per question)"
                     if draft2_keys else "(3-persona) SME coverage")
        kpi_result = _review_kpi(labels, variants or {}, review_log, bank=bank, **draft2_keys)
        checks.append(CheckResult(
            "R-08", "R-08", "Scenario-personalization review batches reach full " + r08_scope,
            "PASS" if kpi_result["scenario_covered"] == kpi_result["scenario_total"]
            and kpi_result["scenario_total"] > 0 else "FAIL",
            {"covered": kpi_result["scenario_covered"], "total": kpi_result["scenario_total"]},
            None, "reuses review.kpi's clean-approval gate (F3) — a non-empty "
            "reviewer, no competency/answer drift, not refused" + keys_note,
        ))
        no_reviewer = sum(1 for row in review_log.values() if not (row.get("reviewer") or "").strip())
        checks.append(CheckResult(
            "R-09", "R-09", "Every review/log.csv row names a reviewer",
            "PASS" if no_reviewer == 0 else "FAIL", no_reviewer, 0,
            "count of review_log rows with no reviewer name (SOW Table A-1: "
            "named-reviewer sign-off on 100%)",
        ))
        # Likewise R-21: "all 6 approved regional variants" is the default rule. A draft-2 import
        # scores only the Cultures qids that have regional versions (the real page: 3 of 10), each
        # on exactly the regions it has, so the title must say that and how many are scored.
        r21_title = (
            "Each Cultures qid with regional versions reaches approval of every regional version "
            f"it has ({kpi_result['regional_total']} of "
            f"{sum(1 for r in labels if r.dimension == 'Cultures')} Cultures qids scored)"
            if draft2_keys else "Each Cultures qid reaches all 6 approved regional variants")
        checks.append(CheckResult(
            "R-21", "R-21", r21_title,
            "PASS" if kpi_result["regional_covered"] == kpi_result["regional_total"]
            and kpi_result["regional_total"] > 0 else "FAIL",
            {"covered": kpi_result["regional_covered"], "total": kpi_result["regional_total"]},
            None, "reuses review.kpi's clean-approval gate (F3)" + keys_note,
        ))
    if variants is None:
        checks.append(CheckResult(
            "R-10", "R-10", "Every delivered LLM-sourced item carries provenance",
            "NA", None, 0, "no variants dict was supplied to run_checks this run",
        ))
    else:
        delivered_llm_qids = {
            i.question.qid for s in sets.values() for i in s.items if i.source == "llm"
        }
        no_provenance = sum(
            1 for (qid, axis, key), v in variants.items()
            if qid in delivered_llm_qids and not v.get("provenance_id")
        )
        checks.append(CheckResult(
            "R-10", "R-10", "Every delivered LLM-sourced item carries provenance",
            "PASS" if no_provenance == 0 else "FAIL", no_provenance, 0,
            "count of variant records for a delivered (source=llm) qid with no "
            "provenance_id",
        ))

    # ---------------------------------------------------------------- R-20
    if determinism is None:
        checks.append(CheckResult(
            "R-20", "R-20", "Rebuilding the same inputs gives byte-identical output",
            "NA", None, None, "not evaluated this run (no rebuild was performed)",
        ))
    else:
        all_match = all(determinism.values()) if determinism else False
        checks.append(CheckResult(
            "R-20", "R-20", "Rebuilding the same inputs gives byte-identical output",
            "PASS" if all_match else "FAIL", determinism, True,
            # R10 NIT (round-2 fix, 2026-09-30): this text still described the
            # pre-F6/F2 behavior (two in-memory builds compared to each
            # other) after cli.cmd_check was rewritten to rebuild from each
            # set's own manifest and compare against the real on-disk files.
            "per-set boolean: the rebuilt content_sha matches manifest.content_sha, the "
            "rebuilt CSV bytes match the on-disk questions.csv, and the rebuilt HTML text "
            "matches the on-disk study-guide.html (cli.cmd_check rebuilds from each set's "
            "own manifest and compares against disk, not two in-memory builds)",
        ))

    # ---------------------------------------------------------------- BANK (INFO baseline)
    checks.append(CheckResult(
        "BANK", None, "Raw bank facts (the 'expected vs actual' baseline for the PDR)",
        "INFO", summary, None,
        "dimension distribution, answer-position distribution, provider shares, "
        "FK baseline — measured directly from the loaded bank CSV",
    ))

    return Report(checks=checks)


def write_report(report: Report, out_dir) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(
        json.dumps(report.to_dict(), indent=2, ensure_ascii=False, default=str), encoding="utf-8",
    )
    lines = ["# personalize checks report", "", "| ID | Requirement | Status | Measured | Threshold |",
              "|---|---|---|---|---|"]
    for c in report.checks:
        measured = c.measured
        if isinstance(measured, (dict, list)):
            measured = json.dumps(measured, default=str)[:200]
        lines.append(f"| {c.id} | {c.requirement or ''} | {c.status} | {measured} | {c.threshold} |")
    lines.append("")
    lines.append("## Detail")
    for c in report.checks:
        lines.append(f"### {c.id} — {c.title}")
        lines.append(c.detail)
        lines.append("")
    (out_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
