# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""variants.py — LLM-produced variants: scenario_reset (axis="persona") and
regional_variant (axis="region"). One cached file per variant at
variants/<axis>/<key>/<qid>.json (gitignored — it embeds sponsor question text).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from personalize import provenance
from personalize.bank import Bank, Question
from personalize.labels import LabelRow
from personalize.llm import render_prompt

VARIANT_SCHEMA = {
    "type": "object",
    "properties": {
        "stem": {"type": "string"},
        "correct": {"type": "string"},
        "distractors": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 3},
        "hint": {"type": "string"},
        "change_note": {"type": "string", "maxLength": 300},
        "competency_unchanged": {"type": "boolean"},
        "correct_answer_unchanged": {"type": "boolean"},
    },
    "required": ["stem", "correct", "distractors", "hint", "change_note",
                 "competency_unchanged", "correct_answer_unchanged"],
    "additionalProperties": False,
}

_PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
_TEMPLATE_BY_AXIS = {"persona": "scenario_reset_v1.txt", "region": "regional_variant_v1.txt"}
_TASK_BY_AXIS = {"persona": "e2e", "region": "regional"}  # C-1 slugs (spend_budget.json)
# F7 (policy, MAJOR, 2026-09-30 fix round): bumped v1 -> v2 the moment
# prompts/system_v1.txt's persona descriptions were marked as a team
# placeholder (not SOW-sourced) rather than presented as given facts — a
# content change to a cached-prefix system prompt must be traceable in every
# new provenance record, even though the template's own FILENAME is a stable
# identifier and is not renamed for a content revision.
_PROMPT_VERSION = "v2"


def select_questions_for_axis(bank: Bank, labels: List[LabelRow], axis: str) -> List[Question]:
    if axis == "persona":
        # F9 (traceability, MAJOR, 2026-09-30 fix round): a Cultures question is
        # delivered on the region axis only (techniques._axis_for_question); a
        # persona-axis variant of it can never be joined in. Generating (and
        # billing) scenario_reset for it anyway was pure waste — exclude Cultures
        # here so neither `generate` nor `review-batches` ever touches it on this
        # axis. Caps the review load correctly at 19 adaptable-and-not-Cultures
        # qids x 3 personas, not 20 x 3.
        by_qid = {r.qid: r for r in labels}
        return [q for q in bank.questions
                if q.dimension != "Cultures"
                and by_qid.get(q.qid) and by_qid[q.qid].effective_adaptable() == "adaptable"]
    if axis == "region":
        return [q for q in bank.questions if q.dimension == "Cultures"]
    raise ValueError(f"unknown axis {axis!r} (expected 'persona' or 'region')")


def compute_variant_sha(record: dict) -> str:
    """R3 (round-2 fix, 2026-09-30): sha256 of stem|correct|distractors|hint —
    binds a review decision to the EXACT generated text, not just the
    (qid, axis, key) slot (F2's original fix) or even the provenance_id alone.
    A provenance_id survives a byte-for-byte re-save of the same record; this
    hash also catches a hand-edited cache file that keeps an old
    provenance_id but carries different text."""
    payload = "|".join([
        record.get("stem") or "", record.get("correct") or "",
        ",".join(record.get("distractors") or []), record.get("hint") or "",
    ])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def variant_path(variants_dir, axis: str, key: str, qid: str) -> Path:
    return Path(variants_dir) / axis / key / f"{qid}.json"


_CACHE_WRITABLE_STATUSES = ("unreviewed", "revise")


def load_variants(variants_dir) -> Dict[Tuple[str, str, str], dict]:
    variants_dir = Path(variants_dir)
    out: Dict[Tuple[str, str, str], dict] = {}
    if not variants_dir.is_dir():
        return out
    for path in sorted(variants_dir.glob("*/*/*.json")):
        rel = path.relative_to(variants_dir)
        if len(rel.parts) != 3:
            continue
        axis, key, fname = rel.parts
        qid = fname[:-5] if fname.endswith(".json") else fname
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        # D1 (MAJOR, round-3 fix, 2026-09-30): review status comes ONLY from
        # the review log (join_review_status -> resolve_review_status), never
        # from a cache record's own `review_status` field on disk --
        # `_save_variant` above only ever writes "unreviewed" or "revise";
        # "approved"/"rejected"/"stale" are reviewer-decided outcomes the code
        # has no path to write into a variant record directly. Any OTHER
        # value found here (most importantly "approved") can only be a
        # hand-edited or foreign cache file, so it is neutralized to
        # "unreviewed" at load time, BEFORE it ever reaches a join or the
        # build-time delivery gate (techniques._resolve_variant) -- this is
        # the one point every loader (`cmd_build`, `cmd_review_batches`,
        # `cmd_kpi`, `cmd_check`) passes through, with or without
        # --review-log. `join_review_status`, run afterward when a log IS
        # passed, can still legitimately set "approved"/"stale"/"rejected"
        # from a real log row -- that happens strictly after this guard, on
        # the already-sanitized record, so a real approval is never clamped
        # back down by this.
        if record.get("review_status") not in _CACHE_WRITABLE_STATUSES:
            record = dict(record)
            record["review_status"] = "unreviewed"
        out[(qid, axis, key)] = record
    return out


def resolve_review_status(row, record: Optional[dict]) -> Optional[str]:
    """R3 (round-2 fix, 2026-09-30): the single place that decides what a
    (review_log row, cached variant record) pair means for delivery/KPI
    purposes. Returns the effective status, or None meaning "no applicable
    log row — leave the record's own cached review_status untouched".

    Binding rule: a log row that carries a `provenance_id` and/or a
    `variant_sha` is a SME's decision about ONE specific piece of generated
    text, not a standing approval of the (qid, axis, key) slot (F2's original
    fix, extended per R3). The outcome applies only when EVERY identifying
    field the row carries still agrees with the record under it — a
    `provenance_id` match alone is no longer sufficient, because a
    hand-edited or replayed cache file can carry a stale provenance_id next
    to different text. Any disagreement on a field the row actually carries
    downgrades the result to `"stale"`: not delivered as approved, and
    counted as PENDING (not covered) by the KPI — never silently dropped,
    never silently honored. A row with neither field (a plain outcome string,
    or a hand-built test log/older caller that predates R2/R3) keeps the
    simplest behavior: the outcome always applies, because there is nothing
    to bind it to.

    D2 (MINOR, round-3 fix, 2026-09-30): "a provenance_id match alone is no
    longer sufficient" above was documented but not enforced — a row that
    carries `provenance_id` and NOT `variant_sha` has nothing to run the sha
    comparison against, so it used to fall straight through to `return
    outcome` on a bare id match, with the record's actual TEXT never
    checked. `provenance_id` identifies which generation call produced a
    record; it survives a byte-for-byte re-save, but not a hand-edited or
    regenerated record with different text and the SAME id. Only
    `variant_sha` (recomputed from the record's own stem/correct/
    distractors/hint, never a stored field) proves the row was written
    against the EXACT text being delivered now. A `provenance_id`-only row
    is therefore an incomplete binding and resolves to `"stale"`, exactly
    like a mismatch — not `"approved"`, and not plain `"unreviewed"` either,
    because an incomplete binding is a flagged risk (something was reviewed,
    just not verifiably THIS), not an ordinary never-touched draft."""
    if row is None:
        return None
    if not isinstance(row, dict):
        return row or None  # back-compat: a bare outcome string, nothing to bind
    outcome = row.get("outcome")
    log_prov = (row.get("provenance_id") or "").strip()
    log_sha = (row.get("variant_sha") or "").strip()
    if not log_prov and not log_sha:
        return outcome or None
    if record is None:
        return "stale"
    rec_prov = (record.get("provenance_id") or "").strip()
    rec_sha = compute_variant_sha(record)
    if log_prov and log_prov != rec_prov:
        return "stale"
    if log_sha and log_sha != rec_sha:
        return "stale"
    if log_prov and not log_sha:
        # D2: an id match with no sha to verify it against is not a binding
        # proof of THIS text — never trust it into "approved".
        return "stale"
    return outcome or None


def join_review_status(
    variants: Dict[Tuple[str, str, str], dict],
    review_log: Dict[Tuple[str, str, str], object],
) -> Dict[Tuple[str, str, str], dict]:
    """Join an R-09 review-log outcome onto a cached variant record, via
    `resolve_review_status` (the one place the binding rule lives — `review.kpi`
    uses the same function so build-time delivery and the KPI can never read
    the same (row, record) pair two different ways)."""
    out = {}
    for k, v in variants.items():
        v2 = dict(v)
        row = review_log.get(k)
        status = resolve_review_status(row, v)
        if status is not None:
            v2["review_status"] = status
            if status == "stale":
                v2["review_stale"] = True
        out[k] = v2
    return out


def _user_prompt(template_name: str, axis: str, key: str, q: Question) -> str:
    kwargs = dict(dimension=q.dimension, stem=q.stem, correct=q.correct,
                  distractors=" | ".join(q.distractors), hint=q.hint)
    if axis == "persona":
        kwargs["persona"] = key
    else:
        kwargs["region"] = key
    return render_prompt(template_name, **kwargs)


def _save_variant(*, variants_dir, provenance_path, axis, key, q: Question,
                   data: Optional[dict], meta, provider_name: str, template_name: str,
                   system_sha256: str, rendered_prompt: str) -> dict:
    path = variant_path(variants_dir, axis, key, q.qid)
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered_path = path.with_suffix("").with_suffix(".prompt.txt")
    rendered_path.write_text(rendered_prompt, encoding="utf-8")
    # F12 (policy, MINOR, 2026-09-30 fix round): record the R-10 provenance
    # log's `rendered_prompt_path` RELATIVE to variants_dir, not absolute. The
    # absolute form embedded this machine's full local path (including the
    # Windows username) in every one of the 120 smoke-run provenance records —
    # ISSIP cannot resolve an absolute local path anyway, so there was nothing
    # gained for the information disclosed.
    try:
        rendered_path_for_log = str(rendered_path.relative_to(Path(variants_dir)))
    except ValueError:
        rendered_path_for_log = str(rendered_path)

    if meta is None:
        record = {
            "qid": q.qid, "qhash": q.qhash, "axis": axis, "key": key,
            "stem": q.stem, "correct": q.correct, "distractors": list(q.distractors),
            "hint": q.hint, "change_note": "", "competency_unchanged": None,
            "correct_answer_unchanged": None, "source": provider_name,
            "review_status": "unreviewed", "provenance_id": None,
            "refused": None, "error": "batch_result_missing_or_errored",
        }
        record["variant_sha"] = compute_variant_sha(record)
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
        return record

    refused = bool(meta.refused) or not data
    prov = provenance.record_variant(
        provenance_path, qid=q.qid, qhash=q.qhash, axis=axis, key=key,
        tool=("mock" if provider_name == "mock" else "anthropic-messages-api"),
        meta=meta, prompt_template=template_name, prompt_version=_PROMPT_VERSION,
        system_sha256=system_sha256, rendered_prompt_path=rendered_path_for_log,
    )
    if refused:
        record = {
            "qid": q.qid, "qhash": q.qhash, "axis": axis, "key": key,
            "stem": q.stem, "correct": q.correct, "distractors": list(q.distractors),
            "hint": q.hint, "change_note": "", "competency_unchanged": None,
            "correct_answer_unchanged": None, "source": provider_name,
            "review_status": "unreviewed", "provenance_id": prov["provenance_id"],
            "refused": True, "refusal_category": meta.refusal_category,
        }
    else:
        # R-11 departures are recorded, not blocked (spec section 7 / SOW R-11).
        departed = (data.get("competency_unchanged") is False
                    or data.get("correct_answer_unchanged") is False)
        review_status = "revise" if departed else "unreviewed"
        record = {
            "qid": q.qid, "qhash": q.qhash, "axis": axis, "key": key,
            "stem": data.get("stem", q.stem), "correct": data.get("correct", q.correct),
            "distractors": list(data.get("distractors") or q.distractors),
            "hint": data.get("hint", q.hint), "change_note": data.get("change_note", ""),
            "competency_unchanged": data.get("competency_unchanged"),
            "correct_answer_unchanged": data.get("correct_answer_unchanged"),
            "source": provider_name, "review_status": review_status,
            "provenance_id": prov["provenance_id"], "refused": False,
        }
    # R3 (round-2 fix, 2026-09-30): stamp the record's own variant_sha at save
    # time so a reviewer sees it in the batch (review.write_batches) and can
    # copy it into review/log.csv — the binding join (resolve_review_status)
    # recomputes this hash independently from the record's own text, so a
    # tampered `variant_sha` field cannot itself fake a match (the recompute
    # always wins); storing it here is purely for the human-facing paper
    # trail, not trusted as an input to the join.
    record["variant_sha"] = compute_variant_sha(record)
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return record


def generate_variants(
    bank: Bank, labels: List[LabelRow], provider, axis: str, keys: List[str], run_id: str,
    *, variants_dir, provenance_path, batch: bool = False, only_missing: bool = True,
) -> List[dict]:
    """Generate (or reuse cached) variants for every selected question x key pair on
    `axis` ("persona" selects adaptable questions, scenario_reset; "region" selects
    Cultures questions, regional_variant). Returns the list of variant records written
    or reused this call."""
    template_name = _TEMPLATE_BY_AXIS[axis]
    task_slug = _TASK_BY_AXIS[axis]
    system = (_PROMPTS_DIR / "system_v1.txt").read_text(encoding="utf-8")
    system_sha256 = hashlib.sha256(system.encode("utf-8")).hexdigest()

    questions = select_questions_for_axis(bank, labels, axis)
    pending: List[Tuple[Question, str]] = []
    results: List[dict] = []
    for q in questions:
        for key in keys:
            path = variant_path(variants_dir, axis, key, q.qid)
            if only_missing and path.is_file():
                cached = json.loads(path.read_text(encoding="utf-8"))
                # F16 (traceability, MINOR, 2026-09-30 fix round): a cached record
                # with no actual generated content (a refused call, or a batch
                # result that came back missing/errored — _save_variant's
                # meta-is-None branch) is not "already generated" in any useful
                # sense; treat it as missing so --only-missing's default (never
                # able to be turned off before this fix) does not leave a dead
                # record stuck forever. A clean approved/unreviewed record with
                # real text is still reused.
                if cached.get("refused") or cached.get("error"):
                    pending.append((q, key))
                    continue
                results.append(cached)
                continue
            pending.append((q, key))

    if not pending:
        return results

    if batch:
        requests = []
        lookup = {}
        for q, key in pending:
            custom_id = f"{axis}-{key}-{q.qid}"
            user = _user_prompt(template_name, axis, key, q)
            requests.append((custom_id, system, user, VARIANT_SCHEMA))
            lookup[custom_id] = (q, key, user)
        batch_results = provider.generate_batch(requests, task=task_slug)
        for custom_id, (q, key, user) in lookup.items():
            data, meta = batch_results.get(custom_id, (None, None))
            results.append(_save_variant(
                variants_dir=variants_dir, provenance_path=provenance_path, axis=axis,
                key=key, q=q, data=data, meta=meta, provider_name=provider.name,
                template_name=template_name, system_sha256=system_sha256, rendered_prompt=user,
            ))
    else:
        for q, key in pending:
            user = _user_prompt(template_name, axis, key, q)
            data, meta = provider.generate_json(
                system=system, user=user, schema=VARIANT_SCHEMA, task=task_slug, run_id=run_id,
            )
            results.append(_save_variant(
                variants_dir=variants_dir, provenance_path=provenance_path, axis=axis,
                key=key, q=q, data=data, meta=meta, provider_name=provider.name,
                template_name=template_name, system_sha256=system_sha256, rendered_prompt=user,
            ))

    return results
