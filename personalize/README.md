# personalize — ISSIP study-guide personalization (alpha prototype)

**Status: alpha.** This package implements the deterministic personalization pipeline,
the review gate, the verification suite, and the Mock/Anthropic provider interface for
the ISSIP Service Innovation Professional study-guide personalization project (Penn
State EDSGN 460W capstone, Team ISSIP, Fall 2026). See `AI-USE.md` for the attribution
record and the course GenAI-policy note — **read that before using this package's
output for anything the Sponsor will see.**

## What this is

The Sponsor supplies a 100-question multiple-choice bank (key/value CSV). This package:

1. Labels every question with its T6-Model dimension and an adaptable/fixed
   classification (`labels.py`), heuristically or via an LLM provider.
2. Optionally generates **variants** — a scenario rewritten per persona
   (`scenario_reset`) or per region (`regional_variant`) — through an LLM provider,
   cached to disk and logged to a provenance record (`variants.py`, `llm.py`,
   `provenance.py`).
3. Routes every variant through a human **review gate** before it can appear in a
   delivered set (`review.py`) — see "How the review gate works" below.
4. Builds one 100-question set per persona/region combination, applying a fixed,
   deterministic pipeline of personalization techniques (`techniques.py`,
   `techniques.json`).
5. Exports each set as CSV + a scored HTML page + an answer key + a manifest
   (`export.py`), and verifies the delivered sets against the SOW's requirements
   (`checks.py`).

## Quick start

All commands run from `09 Repo` with the project venv:

```
"09 Repo\.venv\Scripts\python.exe" -m personalize inspect --bank <bank.csv>
"...\python.exe" -m personalize label --bank <bank.csv> --out labels.csv
"...\python.exe" -m personalize build --bank <bank.csv> --labels labels.csv --all --out out/
"...\python.exe" -m personalize check --bank <bank.csv> --labels labels.csv --sets out/ --out checks/
"...\python.exe" -m personalize review-batches --bank <bank.csv> --labels labels.csv --variants variants/ --out review/
"...\python.exe" -m personalize kpi --labels labels.csv --variants variants/ --review-log review/log.csv
```

With no `--variants`, `build` still produces all 18 (persona x region) sets — every
question falls back to its original bank content, so the deterministic techniques
(shuffle, dimension ordering, resource matching) are fully exercised even with zero
LLM spend.

## The SOW requirement map

| Requirement | Where it's implemented | Where it's checked |
|---|---|---|
| R-01 (dimension label) | `bank.parse_q_type`, `labels.py` | `checks.py` R-01 |
| R-02 (adaptable/fixed) | `labels.classify_heuristic`, provider path | `checks.py` R-02 |
| R-03 (3 personas x 100Q, CSV+HTML) | `cli.cmd_build --all` | `checks.py` R-03 |
| R-04 (resource provider cap) | `techniques.apply_resource_match` | `checks.py` R-04 (FAILs on the bank as supplied — reported, not hidden) |
| R-05 (persona sets differ >=20) | `techniques.apply` (variants join) | `checks.py` R-05 |
| R-06 (answer-position cap) | `techniques.assign_answer_positions` | `checks.py` R-06 (+ R-06-bank baseline) |
| R-07 (dimension balance, desired) | n/a (bank-supplied distribution; ISSIP accepted it) | `checks.py` R-07 (always INFO) |
| R-08 (SME review batches) | `review.make_batches`, `write_batches` | manual — reviewer fills `rating-sheet.csv` / `log.csv` |
| R-09 (review outcome recorded) | `review.read_log` | `review.kpi` |
| R-10 (AI tool/model/prompt recorded) | `provenance.record_variant` | `provenance.load_log` / `summary` |
| R-11 (competency/answer drift, desired) | `variants._save_variant` sets `review_status=revise` | `checks.py` R-11 (INFO) |
| R-12 (UTF-8, unambiguous dates) | `export.write_csv` (UTF-8), regex in `checks.py` | `checks.py` R-12 |
| R-13 (reading level <= grade 10) | `readability.flesch_kincaid_grade` | `checks.py` R-13 (+ R-13-bank baseline) |
| R-14 (energy/error/ethics per technique) | `techniques.json` (`pros`/`cons`/`energy`/`error`/`ethics` left for the team — course policy) | whitepaper technique table (not this code) |
| R-15 (zero per-candidate cost) | sets are pre-generated and stored, never generated at request time | n/a |
| R-16 (qhash traceability) | `techniques.py` preserves `qhash` through variant replacement | `checks.py` R-16 |
| R-19 (opens in spreadsheet software) | `export.write_csv` (UTF-8 BOM, CRLF) | manual (Excel open test) |
| R-20 (determinism) | `techniques.seed_int`, `random.Random(seed)` everywhere | `checks.py` R-20 (rebuilds twice in memory) |
| R-21 (6 regional variants for Cultures) | `variants.py` axis="region", `regions.json` | `review.kpi` regional coverage |

## Live-generation steps (the Treasurer's rules)

Live calls are **opt-in** and never silent:

- The Anthropic key is read **only** from the `ISSIP_ANTHROPIC_API_KEY` environment
  variable, by name, never `ANTHROPIC_API_KEY` and never a default-env client. See
  `budget/INSTALL-api.md`.
- `AnthropicProvider` is only constructed when the CLI is given `--provider anthropic
  --allow-spend`. Without `--allow-spend` the command exits 2 naming the flag — no
  client is ever constructed.
- Before the first live call, the CLI prints the SOW's $950 ceiling and escalation
  trigger from `budget/spend_budget.json`, and a `PRE-SIGNOFF:` line if
  `budget/ledger/purchases.jsonl` has no recorded sign-off — but still proceeds, because
  the `--allow-spend` flag **is** the human decision.
- Every live call is logged via `budget/spend_log.py` (`log_call`/`log_batch`), with a
  task slug matching a C-1 line in `budget/spend_budget.json`. If the import fails, the
  call is still logged to `personalize/out/spend-fallback.jsonl` with a warning — a
  logging failure never crashes a run.
- No prompt or response text ever reaches the spend ledger or the provenance log.
  Rendered prompts are saved under `variants/prompts/<id>.txt` (gitignored).

## What is alpha vs planned

**Alpha (implemented):** `shuffle`, `dimension_blocks`, `difficulty_ramp`,
`resource_match`, `scenario_reset`, `regional_variant`, `reviewer_batching`,
`answer_key_separation` — see `techniques.json`.

**Planned (registry entries only, not implemented):** `hint_personalize`,
`answer_explanation` (the R-07 v1-table item), `interview_prep_pack`.

## How determinism works (R-20)

`seed_int(bank_sha, labels_sha, persona, region, seed)` derives a single integer from
every input that can change a set's content, via
`sha256(f"{bank_sha}|{labels_sha}|{persona}|{region}|{seed}")`. Every randomized step
(question order, answer-position balancing, distractor shuffling) draws from one
`random.Random(seed_int(...))` instance — never the `random` module's global state, and
never `datetime.now()` inside content. The same five inputs therefore always produce
byte-identical CSV output and an identical `manifest.content_sha`. `checks.py`'s R-20
check proves this by rebuilding one set twice in memory and comparing bytes.

## How the review gate works (R-08/R-09)

A variant is only used in a delivered set when **both** are true:

1. Its `review_status` (from `review/log.csv`, joined via
   `variants.join_review_status`) is `approved` — or `build` was given
   `--include-unreviewed`, in which case every HTML page carries a
   `DRAFT — contains AI-rewritten questions not yet SME-reviewed` banner and every CSV
   row carries its real `review_status`.
2. It is not `source=mock` — or `build` was given `--allow-mock`, in which case the
   HTML page also carries a `MOCK` banner. `MockProvider` output is for development
   only and must never reach a delivery without that flag.

A question whose variant fails either gate falls back to its **original** bank content
— never silently dropped, and never delivered unreviewed by default.

## Outputs layout

```
<out>/<persona>/<region>/questions.csv       # R-03, R-19
<out>/<persona>/<region>/study-guide.html    # R-03, scored client-side (see leak note below)
<out>/<persona>/<region>/answer-key.csv      # separate artifact, per export.py
<out>/<persona>/<region>/manifest.json       # R-10 build metadata, R-20 content_sha
<out>/competency_map.csv                     # R-01 deliverable
variants/<axis>/<key>/<qid>.json             # gitignored — embeds sponsor text
variants/<axis>/<key>/<qid>.prompt.txt       # the exact rendered prompt, gitignored
provenance/log.jsonl                         # R-10 — no content text
review/batches/<qid>.md + .key.json          # R-08
review/rating-sheet.csv, review/log.csv      # R-08, R-09
checks/report.json, checks/report.md         # the verification suite
```

## Policy note

Course policy (LEC 03, slide 20-21) treats "Code (full)" as a GenAI use that is **not
permitted** absent a Sponsor override approved by the Instructor by email. See
`AI-USE.md` for the full attribution record, the APA citation line, and what human
review this code's output still requires before anything reaches ISSIP.

## Scoring is obfuscation, not a leak-proof design (F9, policy, MAJOR, 2026-09-30 fix round)

The HTML page never puts the correct option in an attribute or in visible text — that part
of the design is real, and `tests/test_export.py`'s structural leak test (hardened in this
fix round to parse the DOM rather than grep four literal strings) verifies it. But the page
**does** ship the per-question `data-key` (`sha256(salt|qid|correct_text)`) and the `salt`
(the manifest's own `content_sha`, also embedded in the page) side by side in the same HTML
file — so anyone who opens the page's source can hash each visible option's text against
that same salt and recover the full answer key without ever submitting the form. A previous
version of this README claimed "no answer leak"; that claim is false for anyone willing to
read page source, and is corrected here. This is standard **client-side obfuscation**
(matches the sponsor's own original `quiz_output.html` design pattern, which the SOW itself
criticizes on the same grounds), not a cryptographic guarantee. For any graded or otherwise
assessed use, score against the separate `answer-key.csv` artifact server-side or off-page —
never trust this page's own in-browser score for anything that matters.
