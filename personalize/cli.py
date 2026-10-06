# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""cli.py — `python -m personalize <subcommand> ...` (spec section 13)."""
from __future__ import annotations

import argparse
import csv as _csv
import hashlib
import json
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
    PERSONA_KEYS, REGION_KEYS, kpi, kpi_markdown, make_batches, read_log, write_batches,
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
    bank = load_bank(args.bank) if getattr(args, "bank", None) else None
    result = kpi(labels, variants, log, bank=bank)
    print(kpi_markdown(result))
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

    return parser


_HANDLERS = {
    "inspect": cmd_inspect, "label": cmd_label, "generate": cmd_generate, "build": cmd_build,
    "review-batches": cmd_review_batches, "kpi": cmd_kpi, "check": cmd_check, "survey": cmd_survey,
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
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
