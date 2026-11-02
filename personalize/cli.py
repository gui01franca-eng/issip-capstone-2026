# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""cli.py — `python -m personalize <subcommand> ...` (spec section 13).

Revised 2026-10-28 by Claude Sonnet 5.5 (a workflow subagent, via Claude Code) at the
direction of Guilherme Franca (Treasurer); see AI-USE.md. Added `import-review-page` and
`convert-review-export` (the draft-2 review page -> variant records -> repo review log) and
`kpi --draft2-keys`. No existing subcommand changed behaviour for a variants directory without
draft-2 records (`build` and `check` read a draft-2 import's staged persona keys and key sets).
Corrected 2026-10-29 (Claude Sonnet 5.5, a workflow subagent): `convert-review-export` refuses
a `--summary` that is the same file as `--out`, and a directory as either, before it reads or
writes anything (exit 2); it also reports the new `blocking_disagreements` and
`blocked_by_component` lists.
Corrected 2026-10-30 (Claude Sonnet 5.5, a workflow subagent): `import-review-page` writes
`draft2-manifest.json` into the variants directory; `convert-review-export` checks every record
against it and refuses to run without one unless `--no-manifest` is passed (the page-sha check
cannot see a swapped correct answer); `kpi`, `check` and `build` withhold the logged decisions of
a draft-2 record that departs from the manifest; `convert-review-export` also refuses (exit 2,
before it reads or writes anything) an `--out` or `--summary` that is one of the `--export`
files. A row rejected as a flagged approval is held as a shadow blocking voice (review.py, rule
R6): it never becomes a log row but still withholds a co-reviewer's clean approval, and the
CONFLICT line says which voice comes from such a row.
Revised 2026-11-03 (Claude Sonnet 5.5, a subagent): `import-review-page` accepts the review
page's composite items (page axis "region+sector-stage", review.py rule R9) and says how many
composite records it wrote; with `--branches` it also counts the served composites bound to a
composite record. `convert-review-export` reads their two-part shas. Nothing else changed for a
page without composites."""
from __future__ import annotations

import argparse
import csv as _csv
import hashlib
import json
import os
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from personalize import __version__
from personalize.bank import Bank, BankError, bank_summary, load_bank
from personalize.checks import run_checks, write_report
from personalize.export import build_manifest, write_answer_key, write_csv, write_html, write_manifest
from personalize.labels import (
    build_heuristic_labels, label_with_provider, load_labels_csv, summary as labels_summary,
    validate_labels_against_bank, write_labels_csv,
)
from personalize.llm import AnthropicProvider, MockProvider, ProviderError
from personalize.provenance import write_competency_map
from personalize.review import (
    COMPOSITE_AXIS, DRAFT2_MANIFEST_NAME, DRAFT2_SOURCE, PERSONA_KEYS, REGION_KEYS,
    ReviewPageError,
    build_draft2_records, composite_instances, convert_page_export, draft2_kpi_keys, kpi,
    kpi_markdown, make_batches, manifest_departures, match_served_instances,
    orphaned_draft2_files, qhashes_from_bank, qhashes_from_branches, read_draft2_manifest,
    read_log, read_page_export, read_review_page, records_fingerprint, write_batches,
    write_draft2_variants, write_review_log,
)
from personalize.survey import (
    CAREER_STAGE_KEYS, Placement, confirmation_table, load_questions, place, prompt_for_answers,
)
from personalize.techniques import BuildConfig, apply as apply_techniques, load_catalog, load_registry, seed_int
from personalize.variants import generate_variants, join_review_status, load_variants

_REPO_ROOT = Path(__file__).resolve().parent.parent


def _mark_output_dir_ignored(path) -> None:
    """F10 (policy, MINOR, 2026-09-30 fix round): the repo's top-level
    .gitignore only ever matched a handful of LITERAL directory names
    (out/, variants/, review/, checks/) at any depth — a run pointed at
    `--out smoke/out2` or `--out my-review` (exactly what the implementer's
    own smoke commands and this fix's probe scripts do) was not covered at
    all, and neither were non-CSV/XLSX files inside a covered directory
    (study-guide.html, report.md). Writing a bare "*" .gitignore into every
    output root this CLI creates makes the exclusion travel with the
    directory regardless of what the caller named it, instead of depending on
    the top-level file enumerating every name anyone might choose. Never
    raises — this is best-effort hygiene, not a correctness requirement."""
    try:
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)
        marker = path / ".gitignore"
        if not marker.is_file():
            marker.write_text("*\n", encoding="utf-8")
    except OSError:
        pass


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


# ------------------------------------------------------------------- spend guard
def _load_spend_budget() -> dict:
    path = _REPO_ROOT / "budget" / "spend_budget.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _has_signoff() -> bool:
    path = _REPO_ROOT / "budget" / "ledger" / "purchases.jsonl"
    if not path.is_file():
        return False
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if rec.get("record_type") == "signoff":
                return True
    except Exception:
        pass
    return False


def _make_anthropic_provider(args) -> AnthropicProvider:
    """The Treasurer's rule (spec section 0): live calls are opt-in, and the ceiling
    and sign-off state are always printed before the first one. Never constructs the
    provider (hence never the SDK client) without --allow-spend."""
    if not getattr(args, "allow_spend", False):
        print(
            "ERROR: --provider anthropic makes a live, metered API call against the "
            "team's $950 ceiling. Pass --allow-spend to proceed.", file=sys.stderr,
        )
        raise SystemExit(2)
    try:
        budget = _load_spend_budget()
        print(f"Ceiling: ${budget['budget']['proposed_usd']} — "
              f"escalate {budget['budget']['escalation_trigger_text']} "
              f"({budget['budget']['escalation_trigger_source']})")
    except Exception as exc:
        print(f"WARNING: could not read budget/spend_budget.json ({exc})", file=sys.stderr)
    if not _has_signoff():
        print("PRE-SIGNOFF: no written sign-off on the $950 ceiling is recorded (spend.py signoff).")
    return AnthropicProvider()


# --------------------------------------------------------------------- inspect
def cmd_inspect(args) -> int:
    bank = load_bank(args.bank)
    summary = bank_summary(bank)
    print(f"Bank: {args.bank}")
    print(f"  questions: {summary['n']}  sha256: {summary['bank_sha'][:16]}...")
    print("  dimension counts:")
    for d, c in summary["dimension_counts"].items():
        print(f"    {d:14s} {c}")
    print("  creator counts:")
    for c, n in summary["creator_counts"].items():
        print(f"    {c:10s} {n}")
    print(f"  hints with links: {summary['hints_with_links']}  total links: "
          f"{summary['hint_link_total']}  empty hints: {summary['hints_empty']}")
    print("  provider counts:")
    for p, n in sorted(summary["provider_counts"].items(), key=lambda kv: -kv[1]):
        print(f"    {p:25s} {n}")
    print(f"  max provider share: {summary['max_provider_share']:.1%}")
    print(f"  stem words: min={summary['stem_words_min']} "
          f"median={summary['stem_words_median']} max={summary['stem_words_max']}")
    print(f"  duplicate stems: {summary['duplicate_stems']}")
    print(f"  correct position (source bank): {summary['correct_position_counts']}")
    if args.labels:
        rows, labels_sha = load_labels_csv(args.labels)
        lsum = labels_summary(rows)
        print(f"Labels: {args.labels} sha256={labels_sha[:16]}...")
        print(f"  adaptable: {lsum['adaptable_count']}  fixed: {lsum['fixed_count']}  "
              f"unlabeled: {lsum['unlabeled']}")
    return 0


# ----------------------------------------------------------------------- label
def cmd_label(args) -> int:
    bank = load_bank(args.bank)
    rows = build_heuristic_labels(bank)
    if args.provider != "heuristic":
        provider = MockProvider() if args.provider == "mock" else _make_anthropic_provider(args)
        rows = label_with_provider(
            bank, rows, provider, run_id=args.run_id or "label-run",
            with_difficulty=args.difficulty, batch=args.batch,
        )
    labels_sha = write_labels_csv(rows, args.out)
    print(f"wrote {len(rows)} labels to {args.out} (labels_sha={labels_sha[:16]}...)")
    return 0


# -------------------------------------------------------------------- generate
def cmd_generate(args) -> int:
    bank = load_bank(args.bank)
    labels, _ = load_labels_csv(args.labels)
    provider = MockProvider() if args.provider == "mock" else _make_anthropic_provider(args)
    keys = list(PERSONA_KEYS) if args.axis == "persona" else list(REGION_KEYS)
    _mark_output_dir_ignored(args.variants)
    _mark_output_dir_ignored(args.provenance)
    results = generate_variants(
        bank, labels, provider, args.axis, keys, args.run_id,
        variants_dir=args.variants, provenance_path=Path(args.provenance) / "log.jsonl",
        batch=args.batch, only_missing=args.only_missing,
    )
    print(f"generated/reused {len(results)} variants for axis={args.axis}")
    return 0


# ----------------------------------------------------------------------- build
def cmd_build(args) -> int:
    bank = load_bank(args.bank)
    labels, labels_sha = load_labels_csv(args.labels)

    # F1 (traceability, BLOCKER, 2026-09-30 fix round): a labels.csv row whose
    # qhash disagrees with the loaded bank is stale or tampered — refuse rather
    # than silently drive personalization off it.
    mismatches = validate_labels_against_bank(bank, labels)
    if mismatches:
        print(f"ERROR: labels.csv disagrees with the bank's qhash for: "
              f"{', '.join(mismatches[:20])}{' ...' if len(mismatches) > 20 else ''} "
              f"(re-run `label` against this exact bank file)", file=sys.stderr)
        return 1

    variants = load_variants(args.variants) if args.variants else {}
    review_log_sha = ""
    if args.review_log:
        log = read_log(args.review_log)
        # A draft-2 record edited since the import carries no decision (see the helper).
        log = _withhold_edited_decisions(variants, log, args.variants, "build")
        variants = join_review_status(variants, log)
        review_log_path = Path(args.review_log)
        if review_log_path.is_file():
            review_log_sha = hashlib.sha256(review_log_path.read_bytes()).hexdigest()
    catalog = load_catalog(args.resources) if args.resources else load_catalog()

    # F15 (traceability, MINOR, 2026-09-30 fix round): hash the actual variants
    # cache and catalog this build read, and collect every model_served a
    # variant in use actually recorded, so the manifest's generation inputs are
    # reproducible from the manifest alone (see export.build_manifest).
    variants_sha = (
        hashlib.sha256(
            json.dumps(
                {"|".join(k): v for k, v in variants.items()}, sort_keys=True, default=str,
            ).encode("utf-8")
        ).hexdigest()
        if variants else ""
    )
    catalog_path_for_hash = Path(args.resources) if args.resources else None
    catalog_sha = (
        hashlib.sha256(catalog_path_for_hash.read_bytes()).hexdigest()
        if catalog_path_for_hash and catalog_path_for_hash.is_file() else ""
    )
    # Variant cache records don't carry model_served themselves (that lives in
    # provenance/log.jsonl, keyed by provenance_id, which `build` is not given a
    # path to); recorded here as the set of distinct `source` values in use
    # (mock | llm) — a coarser but honest substitute, never a fabricated model id.
    models_served = sorted({v.get("source") for v in variants.values() if v.get("source")})

    techniques_list = (
        tuple(t.strip() for t in args.techniques.split(",") if t.strip())
        if args.techniques else ("resource_match", "dimension_blocks", "shuffle")
    )
    config = BuildConfig(
        techniques=techniques_list, seed=args.seed, include_unreviewed=args.include_unreviewed,
        include_revise=args.include_revise, allow_mock=args.allow_mock,
    )

    # Amendment A (2026-09-30): --all is 3 personas x 3 career stages x 6 regions
    # = 54 sets, laid out <persona>/<career>/<region>/. A direct --persona/--region
    # build stays two-axis UNLESS --career-stage is also given (back-compat: every
    # pre-Amendment build command keeps working exactly as before).
    if args.all:
        targets = [(p, c, r) for p in PERSONA_KEYS for c in CAREER_STAGE_KEYS for r in REGION_KEYS]
    else:
        if not args.persona or not args.region:
            print("ERROR: --persona and --region are required unless --all is given",
                  file=sys.stderr)
            return 2
        targets = [(args.persona, args.career_stage or "", args.region)]

    out_dir = Path(args.out)
    _mark_output_dir_ignored(out_dir)
    built_at = _now_iso()
    any_mock_source = any(v.get("source") == "mock" for v in variants.values())
    provider_label = "mock" if any_mock_source else ("anthropic" if variants else "none")

    for persona, career, region in targets:
        placement = Placement(
            persona=persona, region=region, career_stage=career, preferred_format="",
            strong=(), weak=(), needs_human=False, reason="",
        )
        seed_val = seed_int(bank.sha, labels_sha, persona, region, config.seed, career=career)
        ordered = apply_techniques(
            bank, labels, placement, config, variants, random.Random(seed_val), catalog=catalog,
        )
        set_dir = out_dir / persona / career / region if career else out_dir / persona / region
        csv_bytes = write_csv(ordered, set_dir / "questions.csv")
        content_sha = hashlib.sha256(csv_bytes).hexdigest()
        write_answer_key(ordered, set_dir / "answer-key.csv")
        manifest = build_manifest(
            ordered, bank_sha=bank.sha, labels_sha=labels_sha, seed=config.seed,
            provider=provider_label, model="", built_at=built_at, content_sha=content_sha,
            files=["questions.csv", "study-guide.html", "answer-key.csv", "manifest.json"],
            include_unreviewed=config.include_unreviewed, allow_mock=config.allow_mock,
            include_revise=config.include_revise, career=career,
            variants_sha=variants_sha, review_log_sha=review_log_sha, catalog_sha=catalog_sha,
            models_served=models_served, requested_techniques=list(techniques_list),
        )
        write_html(ordered, set_dir / "study-guide.html", manifest)
        write_manifest(manifest, set_dir / "manifest.json")
        label = f"{persona}/{career}/{region}" if career else f"{persona}/{region}"
        print(f"built {label}: {len(ordered.items)} questions -> {set_dir}")
        if ordered.qhash_mismatches:
            print(f"  WARNING: {len(ordered.qhash_mismatches)} cached variant(s) dropped "
                  f"(qhash mismatch with the bank): {', '.join(ordered.qhash_mismatches)}",
                  file=sys.stderr)

    comp_map_path = out_dir / "competency_map.csv"
    write_competency_map(labels, comp_map_path)
    print(f"wrote {comp_map_path}")
    return 0


# ---------------------------------------------------------------- review-batches
def cmd_review_batches(args) -> int:
    bank = load_bank(args.bank)
    labels, _ = load_labels_csv(args.labels)
    variants = load_variants(args.variants)
    batches = make_batches(bank, labels, variants)
    _mark_output_dir_ignored(args.out)
    rows = write_batches(batches, args.out)
    print(f"wrote {len(batches)} batches ({len(rows)} rating-sheet rows) to {args.out}")
    return 0


# -------------------------------------------------------------------------- kpi
def cmd_kpi(args) -> int:
    labels, _ = load_labels_csv(args.labels)
    variants = load_variants(args.variants)
    log = read_log(args.review_log)
    log = _withhold_edited_decisions(variants, log, args.variants, "kpi")
    bank = load_bank(args.bank) if getattr(args, "bank", None) else None
    extra: dict = {}
    if getattr(args, "draft2_keys", False):
        # Draft-2 review page: nine "<sector>-<stage>" persona keys, and the regions each
        # Cultures question actually has (see review.draft2_kpi_keys).
        extra = draft2_kpi_keys(variants)
        regional = ", ".join(f"{q} ({len(r)})" for q, r in extra["region_keys_by_qid"].items())
        print(f"draft-2 keys: {len(extra['persona_keys'])} persona keys; regional questions: "
              f"{regional or 'none'}")
    result = kpi(labels, variants, log, bank=bank, **extra)
    print(kpi_markdown(result))
    return 0


# ------------------------------------------------------------------ import-review-page
def cmd_import_review_page(args) -> int:
    """Draft-2 review page -> variant records (review.build_draft2_records, rules R1-R3)."""
    page_data = read_review_page(args.page)
    qhashes: dict = {}
    if args.branches:
        qhashes.update(qhashes_from_branches(args.branches))
    if args.bank:
        qhashes.update(qhashes_from_bank(load_bank(args.bank)))
    records = build_draft2_records(page_data, qhashes)
    _mark_output_dir_ignored(args.variants)
    written = write_draft2_variants(records, args.variants, overwrite=args.force)
    by_axis: dict = {}
    for (_qid, axis, _key) in records:
        by_axis[axis] = by_axis.get(axis, 0) + 1
    print(f"imported {written} records from {len(page_data)} questions into {args.variants} "
          f"({', '.join(f'{a}: {n}' for a, n in sorted(by_axis.items()))})")
    no_qhash = sorted({qid for (qid, _a, _k), rec in records.items() if not rec["qhash"]})
    if no_qhash:
        print(f"WARNING: no qhash for {len(no_qhash)} question(s) "
              f"({', '.join(no_qhash[:8])}{' ...' if len(no_qhash) > 8 else ''}); `build` "
              "drops a record that has none -- pass --bank or --branches", file=sys.stderr)
    print(f"composite instances (lead-in + regional text, bound to no record): "
          f"{len(composite_instances(records))}")
    print(f"composite records (the lead-in + regional version a regional branch serves, one "
          f"review item each): {by_axis.get(COMPOSITE_AXIS, 0)}")
    print(f"records fingerprint: {records_fingerprint(records)[:16]} (the convert summary repeats it)")
    manifest = read_draft2_manifest(args.variants)  # read back: what convert will check against
    print(f"import manifest: {Path(manifest['path'])} ({manifest['records']} records, sha256 "
          f"{manifest['sha256'][:16]}); convert-review-export checks every record against it")
    orphans = orphaned_draft2_files(records, args.variants)
    if orphans:
        print(f"WARNING: {len(orphans)} draft-2 record file(s) in {args.variants} are not in this page "
              f"(an earlier import; left in place, delete them if the page dropped those items; "
              f"the manifest does not list them, so convert-review-export treats them as edited): "
              f"{', '.join(str(p) for p in orphans[:5])}{' ...' if len(orphans) > 5 else ''}",
              file=sys.stderr)
    if args.branches:
        report = match_served_instances(records, args.branches)
        print(f"served instances: {report['instances']} in {report['branch_files']} branch files; "
              f"matched to exactly one record: {report['matched']}; composite (unbound): "
              f"{len(report['unbound_composite'])}; unmatched: {len(report['unmatched'])}; "
              f"ambiguous: {len(report['ambiguous'])}; identity disagreements: "
              f"{len(report['identity_disagreements'])}; composite matching a record: "
              f"{len(report['composite_matching_a_record'])}; composite bound to a composite "
              f"record: {report['composite_bound']}")
        problems = (report["unmatched"] + report["ambiguous"] + report["identity_disagreements"]
                    + report["composite_matching_a_record"])
        if problems:
            for ref in problems[:10]:
                print(f"  {ref['branch_id']} {ref['qid']} {ref.get('variant_sha', '')}",
                      file=sys.stderr)
            print("ERROR: the import does not reproduce what the branch files serve",
                  file=sys.stderr)
            return 1
    return 0


# ---------------------------------------------------------------- convert-review-export
def _say(text: str, *, err: bool = False) -> None:
    """print() that survives a console or redirect whose encoding cannot hold a reviewer's name
    (cp1252 on a Windows pipe): the characters it cannot encode print as backslash escapes
    instead of raising after the log and summary were already written."""
    stream = sys.stderr if err else sys.stdout
    try:
        print(text, file=stream)
    except UnicodeEncodeError:
        print(text.encode("ascii", "backslashreplace").decode("ascii"), file=stream)


def _same_file(a: Path, b: Path) -> bool:
    """True if two paths name one file even when they are spelled differently (a `..`, letter
    case on Windows, a link)."""
    try:
        if a.exists() and b.exists():
            return os.path.samefile(a, b)
    except OSError:
        pass
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _convert_target_error(out: Path, summary_path: Path, exports=()) -> Optional[str]:
    """Why the two files `convert-review-export` would write cannot be used, or None. Checked
    before anything is read or written: the two are not one file, neither is a directory, and
    neither is one of the ``exports`` it reads (--force would overwrite the export with the log
    or the summary, and the decisions in it would be gone)."""
    if _same_file(out, summary_path):
        return (f"--summary {summary_path} is the same file as --out {out}: the JSON summary "
                "would overwrite the log. Give --summary another path (by default it is the "
                "--out path with the suffix .summary.json).")
    for flag, path in (("--out", out), ("--summary", summary_path)):
        if path.is_dir():
            return f"{flag} {path} is a directory; give the path of a file."
    for flag, path in (("--out", out), ("--summary", summary_path)):
        for export in exports:
            if _same_file(path, Path(export)):
                return (f"{flag} {path} is the same file as the export {export}: writing it "
                        "would overwrite the decisions it holds (--force does not make that "
                        "safe). Give --out and --summary paths that are not an --export (by "
                        "default --summary is the --out path with the suffix .summary.json).")
    return None


def _withhold_edited_decisions(variants: dict, log: dict, variants_dir, command: str) -> dict:
    """The review log `kpi`, `check` and `build` should use: ``log`` without the rows of any
    draft-2 record that departs from the import manifest of ``variants_dir`` (its text, its page
    sha or its component shas changed since the import, or the manifest does not list it). A
    record without a row reads 'unreviewed': it is not covered by the KPI, not resolved, and
    `build` does not deliver it as approved, so a decision cannot stand over text the reviewer
    never saw. Prints one warning naming the count. Draft-2 records but no manifest (an import
    from before the manifest existed): ``log`` is returned unchanged with a warning that edits
    cannot be seen. No draft-2 records: unchanged and silent. A manifest that cannot be read is
    a ReviewPageError (the command exits 1)."""
    if not any(v.get("source") == DRAFT2_SOURCE for v in variants.values()):
        return log
    manifest = read_draft2_manifest(variants_dir)
    if manifest is None:
        print(f"WARNING: {command}: {variants_dir} holds draft-2 records but no "
              f"{DRAFT2_MANIFEST_NAME} (import-review-page writes one): an edit to a record, a "
              "swapped correct answer with its variant_sha recomputed included, cannot be told "
              "from the import. Import the page again to get one.", file=sys.stderr)
        return log
    departed = manifest_departures(variants, manifest)
    if not departed:
        return log
    shown = ", ".join("/".join(k) for k in sorted(departed)[:5])
    print(f"WARNING: {command}: {len(departed)} draft-2 record(s) depart from the import manifest "
          f"({shown}{' ...' if len(departed) > 5 else ''}); their review decisions are not "
          "counted. Import the page again and convert the exports again.", file=sys.stderr)
    return {k: v for k, v in log.items() if k not in departed}


def _conflict_voice_text(d: dict) -> str:
    """One voice of a conflict as the console line shows it: ``name: outcome``, plus ``(part of
    the record only)`` for a voice on a part of the record. A shadow voice (a row rejected as a
    flagged approval, review.py rule R6) says so: its outcome is 'approved' and would otherwise
    read as agreement with the clean approval it holds back."""
    if d.get("rejected_row"):
        part = "" if d["complete"] else ", part of the record only"
        return f"{d['reviewer']}: {d['outcome']} (rejected row, flagged approval{part})"
    return f"{d['reviewer']}: {d['outcome']}" + ("" if d["complete"] else " (part of the record only)")


def cmd_convert_review_export(args) -> int:
    """Review-page CSV export(s) -> repo review log + summary JSON (review.convert_page_export,
    rules R4-R8). Exit 0 unless the files cannot be used; exit 2 (nothing read or written) when
    --summary is the same file as --out, either is a directory, or either is one of the --export
    files; exit 1 (nothing written) when the variants directory has no import manifest and
    --no-manifest was not given, or the manifest cannot be read; with --strict, also exit 1
    when a row was rejected, a record is conflicted (no log row is written for it), an
    imported record was edited after the import (it departs from the manifest) or a record the
    manifest lists is gone. The log is written WHOLE: with --force an existing log is replaced,
    and rows already in it are lost."""
    out = Path(args.out)
    summary_path = Path(args.summary) if args.summary else out.with_suffix(".summary.json")
    problem = _convert_target_error(out, summary_path, args.export)
    if problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 2
    variants = load_variants(args.variants)
    manifest = None
    if not args.no_manifest:
        manifest = read_draft2_manifest(args.variants)
        if manifest is None and any(v.get("source") == DRAFT2_SOURCE for v in variants.values()):
            print(f"ERROR: {args.variants} has no {DRAFT2_MANIFEST_NAME}, so no record can be "
                  "checked against what the import wrote: a record whose correct answer was "
                  "swapped with a distractor and whose variant_sha was recomputed would convert "
                  "as an approval of the swapped text (the page sha cannot see it). Run "
                  "import-review-page again (it writes the manifest), or pass --no-manifest to "
                  "convert without the check.", file=sys.stderr)
            return 1
    rows: list = []
    inputs: list = []
    for export in args.export:
        got = read_page_export(export)
        rows.extend(got)
        inputs.append({"file": Path(export).name, "rows": len(got),
                       "sha256": hashlib.sha256(Path(export).read_bytes()).hexdigest()})
    log_rows, summary = convert_page_export(rows, variants, not_before=args.not_before,
                                            manifest=manifest)
    if args.no_manifest:
        summary["manifest"]["waived"] = True  # asked for with --no-manifest, not merely absent
    summary["inputs"] = inputs
    existing = [str(p) for p in (out, summary_path) if p.exists()]
    if existing and not args.force:
        print(f"ERROR: refusing to overwrite {', '.join(existing)} (pass --force)",
              file=sys.stderr)
        return 1
    write_review_log(log_rows, out)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"read {summary['rows_read']} rows from {len(args.export)} file(s): converted "
          f"{summary['rows_converted']} log rows, rejected {summary['rows_rejected']}, "
          f"pending records {summary['records_pending']}, conflicts "
          f"{summary['conflict_count']}, unbound composite "
          f"{summary['unbound_composite_count']}, partial entries (a reviewer who decided part "
          f"of a record) {summary['partial_count']}, edited records {summary['records_edited']}, "
          f"blocking disagreements {summary['blocking_disagreement_count']}, records blocked by "
          f"a component {summary['blocked_by_component_count']}")
    for r in summary["rejected"][:5]:
        _say(f"REJECTED {r['file']} row {r['row']} ({r['qid']} {r['axis']}/{r['key']}, "
             f"{r['reviewer'] or 'no reviewer'}): {', '.join(r['reasons'])}", err=True)
    if len(summary["rejected"]) > 5:
        print(f"  ... and {len(summary['rejected']) - 5} more rejected row(s) (see the summary)",
              file=sys.stderr)
    for c in summary["conflicts"][:10]:
        voices = "; ".join(_conflict_voice_text(d) for d in c["decisions"])
        _say(f"CONFLICT {c['qid']} {c['axis']}/{c['key']}: {voices} -- no log row written",
             err=True)
    if len(summary["conflicts"]) > 10:
        print(f"  ... and {len(summary['conflicts']) - 10} more conflict(s) (see the summary)",
              file=sys.stderr)
    for label, key, shown in (("BLOCKING-DISAGREEMENT", "blocking_disagreements", 5),
                              ("BLOCKED-BY-COMPONENT", "blocked_by_component", 5)):
        for e in summary[key][:shown]:
            voices = "; ".join(f"{d['reviewer']}: {d['outcome']}"
                               + ("" if d["complete"] else " (part of the record only)")
                               for d in e["decisions"])
            blocked = (" [" + ", ".join(f"{b[1]}/{b[2]}" for b in e["blocked"]) + "]"
                       if "blocked" in e else "")
            _say(f"{label} {e['qid']} {e['axis']}/{e['key']}: {voices}{blocked} -- one log row "
                 f"written ({e['row']['outcome']})", err=True)
        if len(summary[key]) > shown:
            print(f"  ... and {len(summary[key]) - shown} more {label.lower()} record(s) (see "
                  "the summary)", file=sys.stderr)
    for warning in summary["warnings"]:
        print(f"WARNING: {warning}", file=sys.stderr)
    if manifest is not None:
        print(f"manifest: checked {manifest['records']} records against {manifest['name']} "
              f"(sha256 {manifest['sha256'][:16]}); records edited since the import: "
              f"{summary['records_edited']}")
    else:
        print("manifest: NOT checked (--no-manifest)")
    for e in summary["edited_detail"][:5]:
        _say(f"EDITED {e['qid']} {e['axis']}/{e['key']} ({e['reason']}): {e['detail']} -- no log "
             "row written", err=True)
    if len(summary["edited_detail"]) > 5:
        print(f"  ... and {len(summary['edited_detail']) - 5} more edited record(s) (see the "
              "summary)", file=sys.stderr)
    print(f"wrote {out} and {summary_path}")
    if args.strict:
        failing = [f"{n} {what}" for n, what in (
            (summary["rows_rejected"], "rejected row(s)"),
            (summary["conflict_count"], "conflicted record(s)"),
            (summary["records_edited"], "edited record(s)"),
            (summary["manifest_missing_count"], "record(s) of the manifest missing")) if n]
        if failing:
            print(f"ERROR (--strict): {', '.join(failing)}", file=sys.stderr)
            return 1
    return 0


# ------------------------------------------------------------------------ check
def _load_set_from_csv(set_dir: Path):
    # F7 (traceability, MAJOR, 2026-09-30 fix round): require ALL of the set's
    # deliverable files, not just questions.csv+manifest.json — the whole point
    # of R-03 ("CSV and HTML written") is that a set missing its study guide or
    # answer key never silently reads as "built" just because its row data
    # happened to still be loadable.
    csv_path = set_dir / "questions.csv"
    manifest_path = set_dir / "manifest.json"
    html_path = set_dir / "study-guide.html"
    answer_key_path = set_dir / "answer-key.csv"
    if not (csv_path.is_file() and manifest_path.is_file()
            and html_path.is_file() and answer_key_path.is_file()):
        return None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    class _LoadedQ:
        def __init__(self, row):
            self.qid = row["qid"]
            self.qhash = row["qhash"]
            self.dimension = row["dimension"]
            self.subtopic = row["subtopic"]
            self.stem = row["stem"]

    class _LoadedItem:
        def __init__(self, row):
            self.position = int(row["position"])
            self.question = _LoadedQ(row)
            opts = []
            for letter, col in (("A", "option_a"), ("B", "option_b"),
                                  ("C", "option_c"), ("D", "option_d")):
                if row.get(col):
                    opts.append((letter, row[col]))
            self.options = tuple(opts)
            self.correct_letter = row["correct_option"]
            self.hint = row["hint"]
            self.resource_url = row["resource_url"] or None
            self.resource_provider = row["resource_provider"] or None
            self.variant_axis = row["variant_axis"] or None
            self.variant_key = row["variant_key"] or None
            self.provenance_id = row["provenance_id"] or None
            self.review_status = row["review_status"] or None
            self.source = row["source"]
            self.adaptable = row["adaptable"]

    class _LoadedSet:
        pass

    with open(csv_path, "r", encoding="utf-8-sig", newline="") as fh:
        items = [_LoadedItem(row) for row in _csv.DictReader(fh)]

    s = _LoadedSet()
    s.items = items
    s.persona = manifest.get("persona")
    s.region = manifest.get("region")
    s.techniques_applied = tuple(manifest.get("techniques", []))
    s.skipped = manifest.get("skipped", {})
    return s


def cmd_check(args) -> int:
    bank = load_bank(args.bank)
    labels, labels_sha = load_labels_csv(args.labels)
    _mark_output_dir_ignored(args.out)
    sets_dir = Path(args.sets)
    sets = {}
    manifests = {}
    # F7 (traceability, MAJOR, 2026-09-30 fix round): walk to ANY depth under
    # sets_dir (manifest.json's own location defines a set), not just exactly
    # two levels — this is also what makes `check` work unmodified against both
    # the pre-Amendment-A <persona>/<region>/ layout and the 54-set
    # <persona>/<career>/<region>/ layout.
    if sets_dir.is_dir():
        for manifest_path in sorted(sets_dir.glob("**/manifest.json")):
            set_dir = manifest_path.parent
            loaded = _load_set_from_csv(set_dir)
            if loaded is not None:
                key = set_dir.relative_to(sets_dir).as_posix()
                sets[key] = loaded
                manifests[key] = json.loads(manifest_path.read_text(encoding="utf-8"))
    resources = load_catalog(args.resources) if args.resources else load_catalog()

    # F2 (correctness)/F6 (traceability), MAJOR, 2026-09-30 fix round: R-20 used to
    # rebuild ONE representative set TWICE IN MEMORY and compare those two copies
    # to EACH OTHER — never to the files actually on disk, and never applying
    # --review-log, so a tampered on-disk file, or content that silently drifted
    # between the original build and now (e.g. F1's wall-clock HTML bug), could
    # never be caught; it also only ever checked the first set, not the whole
    # build. Every discovered set is now independently rebuilt from its OWN
    # manifest's inputs (persona/region/career/seed/techniques/
    # include_unreviewed/include_revise/allow_mock) plus this command's own
    # --variants/--review-log, and compared on three axes: the rebuilt CSV's own
    # sha256 against manifest.content_sha, the rebuilt CSV bytes against the
    # on-disk questions.csv, and the rebuilt HTML text against the on-disk
    # study-guide.html.
    # R8 (round-2 fix, 2026-09-30): track whether --variants/--review-log were
    # actually PASSED, separately from whether the resulting dict happens to
    # be non-empty. An empty (header-only) review/log.csv or an empty
    # variants dir is real input that was supplied — run_checks must FAIL
    # the real coverage numbers (0/18, 0/10) for it, not report NA as if
    # nothing had been asked for. Collapsing an empty dict to "not supplied"
    # (via a bare `x or None`) was exactly that bug.
    variants_provided = bool(args.variants)
    review_log_provided = bool(getattr(args, "review_log", None))
    variants_raw = load_variants(args.variants) if variants_provided else {}
    review_log = read_log(args.review_log) if review_log_provided else {}
    if review_log_provided and variants_provided:
        # The same view `build` had: no decision stands over a draft-2 record edited since the import.
        review_log = _withhold_edited_decisions(variants_raw, review_log, args.variants, "check")
    variants = join_review_status(variants_raw, review_log) if review_log_provided else variants_raw

    determinism: dict = {}
    for key, manifest in manifests.items():
        set_dir = sets_dir / key
        persona = manifest.get("persona")
        region = manifest.get("region")
        career = manifest.get("career") or ""
        config = BuildConfig(
            techniques=tuple(manifest.get("techniques", [])), seed=manifest.get("seed", 0),
            include_unreviewed=manifest.get("include_unreviewed", False),
            include_revise=manifest.get("include_revise", False),
            allow_mock=manifest.get("allow_mock", False),
        )
        placement = Placement(
            persona=persona, region=region, career_stage=career, preferred_format="",
            strong=(), weak=(), needs_human=False, reason="",
        )
        seed_val = seed_int(bank.sha, labels_sha, persona, region, config.seed, career=career)
        rebuilt = apply_techniques(bank, labels, placement, config, variants,
                                     random.Random(seed_val), catalog=resources)
        tmp_csv_path = set_dir / "_r20_tmp.csv"
        tmp_html_path = set_dir / "_r20_tmp.html"
        rebuilt_csv = write_csv(rebuilt, tmp_csv_path)
        rebuilt_sha = hashlib.sha256(rebuilt_csv).hexdigest()
        on_disk_csv_path = set_dir / "questions.csv"
        on_disk_csv = on_disk_csv_path.read_bytes() if on_disk_csv_path.is_file() else b""
        rebuilt_html = write_html(rebuilt, tmp_html_path, manifest)
        on_disk_html_path = set_dir / "study-guide.html"
        on_disk_html = (
            on_disk_html_path.read_bytes().decode("utf-8") if on_disk_html_path.is_file() else ""
        )
        for p in (tmp_csv_path, tmp_html_path):
            try:
                p.unlink()
            except Exception:
                pass
        determinism[key] = (
            rebuilt_sha == manifest.get("content_sha")
            and rebuilt_csv == on_disk_csv
            and rebuilt_html == on_disk_html
        )

    # F11 (traceability, MAJOR): R-12-utf8 gets the real on-disk files this run
    # actually found, so it strict-decodes what was really delivered.
    written_files = []
    for key in sets:
        set_dir = sets_dir / key
        for name in ("questions.csv", "study-guide.html", "answer-key.csv"):
            p = set_dir / name
            if p.is_file():
                written_files.append(p)

    report = run_checks(
        bank, labels, sets, resources, determinism=(determinism or None),
        review_log=(review_log if review_log_provided else None),
        written_files=(written_files or None),
        variants=(variants_raw if variants_provided else None),
    )
    write_report(report, args.out)
    print(f"wrote {args.out}/report.json and report.md "
          f"({len(report.checks)} checks, exit={report.exit_code()})")
    return report.exit_code() if args.strict else 0


# --------------------------------------------------------------------- survey
def cmd_survey(args) -> int:
    questions = load_questions(args.questions) if args.questions else load_questions()
    if args.answers:
        answers = json.loads(Path(args.answers).read_text(encoding="utf-8"))
    else:
        answers = prompt_for_answers(questions)
    print(confirmation_table(questions, answers))
    placement = place(answers)
    print(f"placement: persona={placement.persona} region={placement.region} "
          f"needs_human={placement.needs_human}")
    if placement.needs_human:
        print(f"  reason: {placement.reason}")
    return 0


# ---------------------------------------------------------------------- main
# ------------------------------------------------------------------------ agent
def cmd_agent(args) -> int:
    """The personalization agent (personalize/agent.py): generate -> check -> critique -> fix."""
    from personalize import agent as ag
    questions = ag.load_base(args.base)
    if args.only:
        keep = {x.strip().upper() for x in args.only.split(",") if x.strip()}
        questions = [q for q in questions if q["id"] in keep]
    est = ag.estimate(questions, args.model, critic=not args.no_critic)
    print(f"Plan: {len(questions)} question(s), about {est['calls']} model calls, "
          f"~{est['input_tokens']:,} input and ~{est['output_tokens']:,} output tokens.")
    for m, usd in sorted(est["by_model"].items(), key=lambda kv: kv[1]):
        print(f"  {m:28s} ~${usd:.2f}{'   <- --model' if m == args.model else ''}")
    if args.dry_run:
        print("Dry run: nothing was called. Estimates are rough; actual spend is logged per call.")
        return 0
    if args.provider == "anthropic":
        provider = _make_anthropic_provider(args)
        provider.model = args.model
    else:
        provider = ag.AgentMockProvider()
        print("Mock provider: no API calls, $0. Output is placeholder text for testing the pipeline only.")
    agent = ag.Agent(provider, args.out, max_attempts=args.max_attempts, critic=not args.no_critic,
                     workers=args.workers, run_id=args.run_id or "", operator=args.operator or "")
    recs = agent.run(questions, redo=args.redo)
    print((Path(args.out) / "summary.md").read_text(encoding="utf-8"))
    return 0 if recs else 1


def cmd_agent_branches(args) -> int:
    from personalize import agent as ag
    n = ag.build_branches(args.versions, args.template, args.out, version=args.version_label)
    print(f"Wrote {n} branch files to {args.out}. Check them with beta/site/tools/validate-branches.mjs "
          f"and beta/check_site_branches.py before anyone sees them.")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="personalize")
    parser.add_argument("--version", action="store_true")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("inspect")
    p.add_argument("--bank", required=True)
    p.add_argument("--labels")

    p = sub.add_parser("label")
    p.add_argument("--bank", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--provider", default="heuristic", choices=["heuristic", "mock", "anthropic"])
    p.add_argument("--batch", action="store_true")
    p.add_argument("--allow-spend", action="store_true")
    p.add_argument("--difficulty", action="store_true")
    p.add_argument("--run-id")

    p = sub.add_parser("generate")
    p.add_argument("--bank", required=True)
    p.add_argument("--labels", required=True)
    p.add_argument("--axis", required=True, choices=["persona", "region"])
    p.add_argument("--provider", required=True, choices=["mock", "anthropic"])
    p.add_argument("--batch", action="store_true")
    p.add_argument("--allow-spend", action="store_true")
    # F16 (traceability, MINOR, 2026-09-30 fix round): store_true with default=True
    # could never be turned off — there was no way to force a regenerate from the
    # CLI short of deleting cache files by hand. BooleanOptionalAction adds the
    # paired --no-only-missing.
    p.add_argument("--only-missing", dest="only_missing",
                     action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--variants", required=True)
    p.add_argument("--provenance", required=True)
    p.add_argument("--run-id", required=True)

    p = sub.add_parser("build")
    p.add_argument("--bank", required=True)
    p.add_argument("--labels", required=True)
    p.add_argument("--variants")
    p.add_argument("--review-log")
    p.add_argument("--resources")
    p.add_argument("--persona")
    p.add_argument("--region")
    # Amendment A (2026-09-30): the third placement axis for a direct (non
    # --all) build. Unset (None) keeps the pre-Amendment two-axis layout.
    p.add_argument("--career-stage", choices=list(CAREER_STAGE_KEYS))
    p.add_argument("--all", action="store_true")
    p.add_argument("--techniques")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--include-unreviewed", action="store_true")
    # F4 (traceability/correctness, MAJOR): `revise` (model self-flagged
    # competency/answer departure) is opt-in separately from --include-unreviewed.
    p.add_argument("--include-revise", action="store_true")
    p.add_argument("--allow-mock", action="store_true")
    p.add_argument("--out", required=True)

    p = sub.add_parser("review-batches")
    p.add_argument("--bank", required=True)
    p.add_argument("--labels", required=True)
    p.add_argument("--variants", required=True)
    p.add_argument("--out", required=True)

    p = sub.add_parser("kpi")
    p.add_argument("--labels", required=True)
    p.add_argument("--variants", required=True)
    p.add_argument("--review-log", required=True)
    # F3 (traceability, BLOCKER): optional — when given, the KPI gate also
    # excludes an "approved" variant whose text never actually changed from the
    # bank's original stem (see review.kpi's `bank` parameter).
    p.add_argument("--bank")
    # Draft-2 review page (2026-10-28): score with the nine "<sector>-<stage>" persona
    # keys and the regions each Cultures question has (review.draft2_kpi_keys).
    p.add_argument("--draft2-keys", action="store_true")

    p = sub.add_parser("import-review-page")
    p.add_argument("--page", required=True)
    p.add_argument("--variants", required=True)
    p.add_argument("--bank")
    p.add_argument("--branches")
    p.add_argument("--force", action="store_true")

    p = sub.add_parser("convert-review-export")
    p.add_argument("--export", required=True, nargs="+",
                   help="one or more review-page CSV exports")
    p.add_argument("--variants", required=True,
                   help="the directory import-review-page filled")
    p.add_argument("--out", required=True,
                   help="the repo review log (a CSV file, never a directory) to write")
    p.add_argument("--summary",
                   help="the JSON summary to write (default: --out with the suffix "
                        ".summary.json); it must not be the same file as --out, nor one of "
                        "the --export files (exit 2, nothing read or written)")
    p.add_argument("--force", action="store_true",
                   help="replace an existing log and summary. The log is replaced WHOLE: rows "
                        "already in it (an earlier conversion, rows typed in by hand) are lost, "
                        "so convert every export you still want in one run. It never lets --out "
                        "or --summary replace one of the --export files (exit 2, nothing "
                        "written)")
    p.add_argument("--strict", action="store_true",
                     help="exit 1 if any export row was rejected, any record is conflicted "
                          "(someone approves it and someone blocks it, or a clean approval stands "
                          "against a row rejected as a flagged approval; no log row is written "
                          "for it), any imported record was edited (it departs from the import "
                          "manifest) or a record the manifest lists is gone (default: report "
                          "only, exit 0)")
    p.add_argument("--no-manifest", dest="no_manifest", action="store_true",
                     help="convert without checking the records against the import manifest "
                          "(draft2-manifest.json in --variants, written by import-review-page). "
                          "Without this flag a variants directory that has no manifest is "
                          "refused (exit 1), because the page sha cannot see a swapped correct "
                          "answer: a record whose correct text was swapped with a distractor and "
                          "whose variant_sha was recomputed would convert as an approval of the "
                          "swapped text. Meant for a directory imported before the manifest "
                          "existed; import the page again instead where you can")
    p.add_argument("--not-before", dest="not_before", metavar="DATE",
                     help="ISO date of the page build that was imported: a decision dated "
                          "earlier (or undated) is rejected, because the page stamps the "
                          "item's current sha at export time and cannot show which text a "
                          "click was made on. The page stamps dates as UTC days "
                          "(new Date().toISOString().slice(0, 10)), so this compares UTC "
                          "days: a click made on a US evening carries the next day's date "
                          "(default: no date check)")

    p = sub.add_parser("check")
    p.add_argument("--bank", required=True)
    p.add_argument("--labels", required=True)
    p.add_argument("--sets", required=True)
    p.add_argument("--resources")
    p.add_argument("--variants")
    # F6 (traceability, MAJOR): the R-20 rebuild must apply the real review
    # log, exactly like the build it is checking did, or an approved/rejected
    # join is silently ignored by the very check meant to prove it held.
    p.add_argument("--review-log")
    p.add_argument("--out", required=True)
    p.add_argument("--strict", action="store_true",
                     help="exit 1 if any check FAILs (default: report only, exit 0)")

    p = sub.add_parser("survey")
    p.add_argument("--answers")
    p.add_argument("--questions")

    p = sub.add_parser("agent", help="personalization agent: generate, check, critique and fix every version")
    p.add_argument("--base", required=True, help="one beta branch JSON file (ISSIP's text; from sponsor-content)")
    p.add_argument("--out", default="personalize/out/agent-run",
                   help="output folder; contains ISSIP text, so keep it under personalize/out/ (gitignored)")
    p.add_argument("--provider", default="mock", choices=["mock", "anthropic"])
    p.add_argument("--allow-spend", action="store_true")
    p.add_argument("--model", default="claude-fable-5-1")
    p.add_argument("--only", help="comma-separated question IDs, e.g. Q001,Q022,Q032")
    p.add_argument("--max-attempts", type=int, default=3)
    p.add_argument("--no-critic", action="store_true", help="skip the second-opinion review call")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--redo", action="store_true", help="redo questions already in --out")
    p.add_argument("--dry-run", action="store_true", help="print the plan and cost estimate only")
    p.add_argument("--run-id")
    p.add_argument("--operator", help="who ran it, for the provenance log")

    p = sub.add_parser("agent-branches", help="build the 54 site branch files from an agent run")
    p.add_argument("--versions", required=True, help="versions.json from an agent run")
    p.add_argument("--template", required=True, help="folder with the 54 beta branch files")
    p.add_argument("--out", default="personalize/out/agent-branches")
    p.add_argument("--version-label", default="agent-1")

    return parser


_HANDLERS = {
    "inspect": cmd_inspect, "label": cmd_label, "generate": cmd_generate, "build": cmd_build,
    "review-batches": cmd_review_batches, "kpi": cmd_kpi, "check": cmd_check, "survey": cmd_survey,
    "import-review-page": cmd_import_review_page, "convert-review-export": cmd_convert_review_export,
    "agent": cmd_agent, "agent-branches": cmd_agent_branches,
}


def main(argv: Optional[list] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2

    if args.version:
        print(__version__)
        return 0
    if not args.command:
        parser.print_usage(sys.stderr)
        return 2

    try:
        return _HANDLERS[args.command](args)
    except BankError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except ProviderError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except ReviewPageError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
