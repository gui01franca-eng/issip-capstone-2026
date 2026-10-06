# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""export.py — CSV + HTML per question set, plus manifest.json.

The export leak rule (SOW R-06 note / spec section 11): the exported HTML never labels
which option is correct, in visible text OR in any attribute. Scoring works by hashing
the selected option's own text client-side (crypto.subtle.digest) and comparing it to a
per-question `data-key` digest — the DOM never carries anything that identifies the
answer.
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
from pathlib import Path
from typing import Dict, List, Optional

from personalize.techniques import OrderedSet, SetItem

CSV_COLUMNS = (
    "position", "qid", "qhash", "dimension", "subtopic", "adaptable", "stem",
    "option_a", "option_b", "option_c", "option_d", "correct_option", "hint",
    "resource_url", "resource_provider", "variant_axis", "variant_key",
    "provenance_id", "review_status", "source",
)


def write_csv(ordered_set: OrderedSet, path) -> bytes:
    """R-19: UTF-8 with a BOM so Excel opens it correctly, CRLF line endings,
    csv.QUOTE_MINIMAL. Returns the exact bytes written (also used for content_sha)."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(CSV_COLUMNS)
    for item in ordered_set.items:
        opts = dict(item.options)
        row = [
            item.position, item.question.qid, item.question.qhash, item.question.dimension,
            item.question.subtopic, item.adaptable, item.question.stem,
            opts.get("A", ""), opts.get("B", ""), opts.get("C", ""), opts.get("D", ""),
            item.correct_letter, item.hint, item.resource_url or "", item.resource_provider or "",
            item.variant_axis or "", item.variant_key or "", item.provenance_id or "",
            item.review_status or "", item.source,
        ]
        writer.writerow(row)
    data = buf.getvalue().encode("utf-8-sig")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


def write_answer_key(ordered_set: OrderedSet, path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\r\n")
        writer.writerow(["qid", "position", "correct_option"])
        for item in ordered_set.items:
            writer.writerow([item.question.qid, item.position, item.correct_letter])


def data_key(salt: str, qid: str, correct_text: str) -> str:
    payload = f"{salt}|{qid}|{correct_text}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_HTML_HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<style>
body {{ font-family: Arial, sans-serif; margin: 40px auto; max-width: 800px; line-height: 1.5; color: #222; }}
.banner {{ padding: 10px 16px; border-radius: 6px; font-weight: bold; margin-bottom: 16px; }}
.banner-draft {{ background: #fef7e0; color: #7a5b00; border: 1px solid #feefc3; }}
.banner-mock {{ background: #fce8e6; color: #9b1c1c; border: 1px solid #fad2cf; }}
.quiz-header {{ border-bottom: 2px solid #0056b3; padding-bottom: 10px; margin-bottom: 20px; }}
.meta-line {{ color: #555; font-size: 14px; }}
.question-block {{ background: #f9f9f9; border: 1px solid #e0e0e0; border-radius: 6px; padding: 15px 20px; margin-bottom: 20px; }}
.dimension-chip {{ display: inline-block; background: #0056b3; color: #fff; font-size: 12px; border-radius: 10px; padding: 2px 10px; margin-bottom: 6px; }}
.question-text {{ font-size: 16px; font-weight: bold; margin-bottom: 8px; }}
.hint-text {{ font-size: 13px; color: #666; font-style: italic; margin-bottom: 12px; }}
.options label {{ display: block; margin-bottom: 8px; cursor: pointer; padding: 4px 8px; border-radius: 4px; }}
.options label:hover {{ background-color: #f0f0f0; }}
button {{ background-color: #0056b3; color: white; border: none; padding: 10px 20px; font-size: 16px; border-radius: 4px; cursor: pointer; }}
#result {{ margin-top: 20px; padding: 15px; font-weight: bold; font-size: 18px; border-radius: 4px; display: none; }}
</style>
</head>
<body>
"""

_HTML_SCRIPT = """
<script>
async function sha256hex(str) {{
  const enc = new TextEncoder().encode(str);
  const buf = await crypto.subtle.digest('SHA-256', enc);
  return Array.from(new Uint8Array(buf)).map(b => b.toString(16).padStart(2, '0')).join('');
}}

async function calculateScore() {{
  const resultDiv = document.getElementById('result');
  resultDiv.style.display = 'block';
  if (!window.crypto || !window.crypto.subtle) {{
    resultDiv.textContent = 'Scoring needs a modern browser.';
    return;
  }}
  const salt = {salt_js};
  const blocks = document.querySelectorAll('.question-block');
  let score = 0, answered = 0;
  for (const block of blocks) {{
    const qid = block.dataset.qid;
    const key = block.dataset.key;
    const selected = block.querySelector('input[type=radio]:checked');
    if (!selected) continue;
    answered++;
    const h = await sha256hex(salt + '|' + qid + '|' + selected.value);
    if (h === key) score++;
  }}
  const total = blocks.length;
  if (answered < total) {{
    resultDiv.textContent = `Please answer all questions before submitting. (${{answered}}/${{total}} answered)`;
    return;
  }}
  const pct = Math.round((score / total) * 100);
  resultDiv.textContent = `Score: ${{score}} / ${{total}} (${{pct}}%)`;
}}
</script>
</body>
</html>
"""


def write_html(ordered_set: OrderedSet, path, meta: dict) -> str:
    salt = (meta.get("content_sha") or "")[:12]
    # R10 NIT (round-2 fix, 2026-09-30): the title omitted career stage, so
    # Amendment A's three career-stage pages for the same persona/region
    # shared one <title> (and one browser-tab/bookmark label) with no way to
    # tell them apart.
    _career = meta.get("career")
    title = (
        f"ISSIP Study Guide — {meta.get('persona')} / {_career} / {meta.get('region')}"
        if _career else f"ISSIP Study Guide — {meta.get('persona')} / {meta.get('region')}"
    )
    parts = [_HTML_HEAD.format(title=html.escape(title))]

    # R4 (round-2 fix, 2026-09-30): the banner used to key SOLELY on
    # `meta.get("include_unreviewed")` — a build run with `--include-revise`
    # alone (include_unreviewed left False) could deliver a model-flagged
    # `revise` item, or (after R3) a `stale` one, with NO banner at all, even
    # though spec section 0 requires one for any delivered content that is
    # not `approved`. The banner is now driven by what is ACTUALLY in the
    # delivered set, not by which CLI flag happened to admit it — a set that
    # truly contains nothing but `approved`/original content never shows a
    # banner even if a permissive flag was passed for nothing in this
    # particular set.
    _non_approved_statuses = {"unreviewed", "revise", "stale", "rejected"}
    has_draft_content = any(
        i.review_status in _non_approved_statuses for i in ordered_set.items
    )
    has_mock_content = any(i.source == "mock" for i in ordered_set.items)
    if has_draft_content:
        parts.append(
            '<div class="banner banner-draft">DRAFT — contains AI-rewritten questions '
            'not yet SME-reviewed</div>'
        )
    if has_mock_content:
        parts.append('<div class="banner banner-mock">MOCK — contains MockProvider '
                      'placeholder content, never for delivery</div>')

    # F4 (traceability/correctness, MAJOR, 2026-09-30 fix round): report every
    # review_status bucket separately. Folding `rejected` and `revise` into the
    # same "unreviewed" count the header showed made a delivered `rejected` row
    # (only reachable under --include-revise, after the F4 join-time fix) look
    # like an ordinary not-yet-reviewed draft instead of SME-rejected content.
    approved_count = sum(1 for i in ordered_set.items if i.review_status == "approved")
    unreviewed_count = sum(1 for i in ordered_set.items if i.review_status == "unreviewed")
    revise_count = sum(1 for i in ordered_set.items if i.review_status == "revise")
    rejected_count = sum(1 for i in ordered_set.items if i.review_status == "rejected")
    # D6 (MINOR, round-3 fix, 2026-09-30): `stale` (R3's own status for an
    # approval that no longer matches the regenerated text) is delivered
    # under --include-unreviewed and shows the DRAFT banner, but had no
    # bucket of its own here — it silently vanished from the header's own
    # breakdown instead of landing in any count, even though every stale
    # item IS present in the delivered set.
    stale_count = sum(1 for i in ordered_set.items if i.review_status == "stale")
    status_line = f"{approved_count} approved / {unreviewed_count} unreviewed"
    if stale_count:
        status_line += f" / {stale_count} stale"
    if revise_count:
        status_line += f" / {revise_count} flagged-for-revision"
    if rejected_count:
        status_line += f" / {rejected_count} REJECTED"
    # F1 (correctness, BLOCKER, 2026-09-30 fix round): the wall-clock `built_at`
    # timestamp used to be embedded directly in this page, so R-20 ("rebuilding
    # the same inputs gives byte-identical output") could never actually pass —
    # two builds a second apart differed only in this one millisecond-precision
    # string, and `check` never compared the delivered HTML at all, so the
    # tautological failure went unnoticed (see also F2/F6, correctness). Spec
    # section 0 is explicit that timestamps belong in manifest/provenance
    # metadata only, never in content. This page shows a fully input-derived
    # build id instead; `built_at` stays in manifest.json only.
    build_id = f"{(meta.get('bank_sha') or '')[:8]}-seed{meta.get('seed', '')}-{(meta.get('content_sha') or '')[:12]}"
    parts.append('<div class="quiz-header">')
    parts.append(f"<h2>{html.escape(title)}</h2>")
    parts.append(
        f'<div class="meta-line">Build: {html.escape(build_id)} '
        f'&middot; Techniques: {html.escape(", ".join(meta.get("techniques", [])))}'
        f'<br>Review status: {html.escape(status_line)}'
        f'</div>'
    )
    parts.append("</div>")

    parts.append('<form id="quizForm">')
    for item in ordered_set.items:
        q = item.question
        key = data_key(salt, q.qid, _correct_text(item))
        parts.append(
            f'<div class="question-block" id="block-{item.position}" '
            f'data-qid="{html.escape(q.qid)}" data-key="{key}">'
        )
        parts.append(f'<div class="dimension-chip">{html.escape(q.dimension)}</div>')
        parts.append(f'<div class="question-text">{item.position}. {html.escape(q.stem)}</div>')
        if item.hint:
            parts.append(f'<div class="hint-text">Hint: {html.escape(item.hint)}</div>')
        parts.append('<div class="options">')
        for letter, text in item.options:
            opt_id = f"q{item.position}_{letter}"
            # value is the option's own text — never "correct"/"wrong": that is exactly
            # the leak the sponsor's original quiz_output.html had (R-06 note).
            parts.append(
                f'<label for="{opt_id}"><input type="radio" id="{opt_id}" '
                f'name="q{item.position}" value="{html.escape(text)}"> {html.escape(text)}</label>'
            )
        parts.append("</div></div>")
    parts.append('<button type="button" onclick="calculateScore()">Submit</button>')
    parts.append("</form>")
    parts.append('<div id="result"></div>')

    # F13 (policy, MINOR, 2026-09-30 fix round): once every delivered variant is
    # `approved`, the DRAFT/MOCK banners (the only AI-use notice this page ever
    # showed) stop rendering — the page then disclosed nothing at all about the
    # AI-rewritten content it still contains, although LEC 03 p.21 requires
    # attribution for incorporated GenAI material regardless of review status.
    variants_used = sum(1 for i in ordered_set.items if i.source in ("llm", "mock"))
    if variants_used > 0:
        provider_label = html.escape(str(meta.get("provider") or "unknown"))
        models = meta.get("models_served") or []
        models_label = html.escape(", ".join(models)) if models else "not recorded"
        parts.append(
            '<div class="meta-line" style="margin-top:20px;border-top:1px solid #ddd;'
            'padding-top:10px;">'
            f'AI-use notice: {variants_used} question(s) in this set were rewritten by an '
            f'AI tool (provider: {provider_label}; model(s): {models_label}) under the '
            f"team's AI-USE.md record. Review status for each item is in the data above "
            f"and in questions.csv's review_status column; SME sign-off (where "
            f'review_status=approved) is recorded in review/log.csv, not reproduced here.'
            '</div>'
        )

    parts.append(_HTML_SCRIPT.format(salt_js=json.dumps(salt)))

    text = "".join(parts)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # F13 (correctness, MINOR, 2026-09-30 fix round): Path.write_text's default
    # newline=None translates every '\n' in `text` to os.linesep on write — LF on
    # Linux/macOS, CRLF on Windows. That made the delivered HTML's bytes differ
    # by platform even for byte-for-byte identical input, breaking R-20 across
    # machines (the CSV path already used write_bytes/explicit CRLF and was
    # unaffected). write_bytes bypasses that translation entirely.
    path.write_bytes(text.encode("utf-8"))
    return text


def _correct_text(item: SetItem) -> str:
    for letter, text in item.options:
        if letter == item.correct_letter:
            return text
    return ""


def build_manifest(
    ordered_set: OrderedSet, *, bank_sha: str, labels_sha: str, seed, provider: str,
    model: str, built_at: str, content_sha: str, files: List[str],
    include_unreviewed: bool = False, allow_mock: bool = False, include_revise: bool = False,
    career: str = "", variants_sha: str = "", review_log_sha: str = "", catalog_sha: str = "",
    models_served: Optional[List[str]] = None, requested_techniques: Optional[List[str]] = None,
) -> dict:
    # F4 (traceability, MAJOR, 2026-09-30 fix round): report unreviewed/rejected/revise
    # counts SEPARATELY — see also export.py's write_html header and checks.py's R-02 —
    # instead of folding every non-approved status into one "unreviewed" bucket, which
    # made a delivered `rejected` row invisible in both the HTML header and this count.
    variants_used = sum(1 for i in ordered_set.items if i.source in ("llm", "mock"))
    approved = sum(1 for i in ordered_set.items if i.review_status == "approved")
    unreviewed = sum(1 for i in ordered_set.items if i.review_status == "unreviewed")
    revise = sum(1 for i in ordered_set.items if i.review_status == "revise")
    rejected = sum(1 for i in ordered_set.items if i.review_status == "rejected")
    # D6 (MINOR, round-3 fix, 2026-09-30): see the matching note in
    # write_html above -- `stale` had no bucket in these counts either, so
    # manifest.counts could not account for every delivered item's status.
    stale = sum(1 for i in ordered_set.items if i.review_status == "stale")
    mock = sum(1 for i in ordered_set.items if i.source == "mock")
    return {
        "built_at": built_at,
        "persona": ordered_set.persona,
        "region": ordered_set.region,
        # Amendment A (2026-09-30): the third placement axis. "" (not present)
        # for every pre-Amendment two-axis build.
        "career": career,
        "bank_sha": bank_sha,
        "labels_sha": labels_sha,
        # F15 (traceability, MINOR, 2026-09-30 fix round): the manifest used to
        # record bank_sha/labels_sha/seed but NOT variants_sha/review_log_sha/
        # catalog_sha, so two builds with identical recorded inputs could still
        # produce different CSV content if the variants cache or review log
        # changed underneath — the generation inputs were not actually
        # reproducible from the manifest alone. "" when the caller has nothing
        # to hash (e.g. no --variants/--review-log/--resources given).
        "variants_sha": variants_sha,
        "review_log_sha": review_log_sha,
        "catalog_sha": catalog_sha,
        "models_served": sorted(set(models_served or [])),
        "requested_techniques": list(requested_techniques or []),
        "techniques": list(ordered_set.techniques_applied),
        "skipped": dict(ordered_set.skipped),
        "seed": seed,
        "provider": provider,
        "model": model,
        "counts": {
            "total": len(ordered_set.items), "variants_used": variants_used,
            "approved": approved, "unreviewed": unreviewed, "revise": revise,
            "stale": stale, "rejected": rejected, "mock": mock,
        },
        "content_sha": content_sha,
        "files": files,
        "include_unreviewed": include_unreviewed,
        "include_revise": include_revise,
        "allow_mock": allow_mock,
        "qhash_mismatches": list(ordered_set.qhash_mismatches),
    }


def write_manifest(manifest: dict, path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # F13 (correctness, MINOR): write_bytes, not write_text — see write_html's
    # comment above for why (cross-platform newline translation otherwise).
    text = json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True)
    path.write_bytes(text.encode("utf-8"))
