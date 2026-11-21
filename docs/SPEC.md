# SPEC — `personalize`: ISSIP study-guide personalization alpha prototype

**Generated with Claude (Anthropic; Claude Fable 5.1, planning) on 2026-09-30 at the
direction of Guilherme Franca (Treasurer). See `AI-USE.md` (repo root) for the full
attribution record and the course GenAI-policy note. This spec is itself AI-authored
input, not a human-written spec — it is included in the repository precisely so that fact stays visible rather than presented as a human-written
input.**

Target: the `personalize/` package (new Python package, repo root) + `tests/`. Python
3.10+ **stdlib-only core**; `anthropic` is an optional import used only by the Anthropic
provider. A venv with `anthropic 1.11.0`, `pytest 9.1.1`, `openpyxl`, `python-pptx` exists
at `.venv` (gitignored, repo root) — `.venv\Scripts\python.exe` (a fresh clone has no `.venv`: see "Run the checks" in `README.md`). Run tests with that
interpreter from the repo root.

This spec is the contract. Where it is silent, follow the SOW (extracted text at
`<scratchpad>\sources\sow-v19v4.txt`) and the sponsor's existing parser
(`01 Slack\2026-psu\csg quiz copy.py`). Do not invent requirements; if something is
unclear, implement the narrower reading and note it in `docs/OPEN-QUESTIONS.md`.

## 0. Non-negotiables

- **Never commit sponsor content.** `.gitignore` already ignores `*.csv`/`*.xlsx`; add
  `personalize/out/`, `personalize/variants/`, `out/`, `variants/`. Tests use a synthetic
  `tests/sample_bank.csv` (allowed by `!sample_*.csv`) with **neutral, invented** questions —
  never copy sponsor questions into the repo.
- **Keys by name only.** The Anthropic key is read from `os.environ["ISSIP_ANTHROPIC_API_KEY"]`
  (never `ANTHROPIC_API_KEY`, never a default-env client) — see `budget/INSTALL-api.md`. No
  key value ever appears in code, tests, logs, provenance, or output.
- **Every live API call is logged** with `budget/spend_log.py` (`log_call(resp, task=<slug>,
  run_id=...)`, `log_batch(client, batch_id, task=...)`). Task slugs are the C-1 lines in
  `budget/spend_budget.json`: `label`, `difficulty`, `regional`, `e2e`, `qa`, `tuning`,
  `baseline`, `other`. Import by `sys.path.insert(0, <repo>/budget)`; if the import fails,
  write a JSON line to `personalize/out/spend-fallback.jsonl` and warn — **never crash a run
  because logging failed** (same contract as spend_log).
- **Live calls are opt-in**: `AnthropicProvider` is only constructed when the CLI gets
  `--provider anthropic --allow-spend`. Before constructing, print the ceiling line from
  `budget/spend_budget.json` (`proposed_usd`, `escalation_trigger_text`) and, if
  `budget/ledger/purchases.jsonl` has no record with `record_type == "signoff"`, print
  `PRE-SIGNOFF: no written sign-off on the $950 ceiling is recorded (spend.py signoff).`
  Still proceed if `--allow-spend` was given — the flag is the human decision.
- **No prompt text in the spend ledger** (spend_log never stores it); prompt text *is* stored
  in the provenance log (R-10 requires it), as `prompt_sha256` + a pointer to the versioned
  template file + the per-call rendered prompt saved under `variants/prompts/<id>.txt`
  (gitignored because it embeds sponsor question text).
- **Determinism (R-20):** same bank + labels + technique config + seed + persona + region ⇒
  byte-identical CSV/HTML and identical `manifest.json` hashes. Use `random.Random(seed_int)`
  where `seed_int = int(sha256(f"{bank_sha}|{labels_sha}|{persona}|{region}|{seed}")[:16],16)`.
  Never `random` module globals, never `datetime.now()` inside content. Timestamps only in
  manifest/provenance metadata (ISO 8601 with offset).
- **Unreviewed AI content is never delivered silently.** Each variant carries
  `review_status ∈ {unreviewed, approved, revise, rejected}` (from `review/log.csv`). `build`
  uses only `approved` variants unless `--include-unreviewed` is passed, in which case every
  HTML page shows a banner `DRAFT — contains AI-rewritten questions not yet SME-reviewed`
  and the CSV has `review_status` per row. `MockProvider` output is additionally
  `source=mock` and is refused by `build` unless `--allow-mock` (banner `MOCK`).
- Every source file starts with the attribution header (verbatim):
  ```
  # ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
  # Generated with Claude (Anthropic, Claude Fable 5.1 via Claude Code) on 2026-09-30 at the
  # direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
  # the course GenAI-policy note. Human review and SME sign-off are required before any
  # output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
  ```

## 1. Domain facts (measured 2026-09-30 from the sponsor's `input.csv`, n = 100)

- Format: key/value CSV, `utf-8-sig`, blank row ends a block. Keys: `Q_Type`, `Q_Creator`,
  `Q_Hint`, `Q_Question`, `Choice_Correct`, `Choice_Distractor` ×(3 non-empty + 1 empty).
  Every question has exactly 3 non-empty distractors (4 options total). 1 question has an
  empty hint. No duplicate stems. The correct answer is **always the first option** in the
  source — the SOW treats this as the first personalization opportunity (R-06).
- `Q_Type` = `T6_<Dimension>_<Subtopic>`; dimensions seen: `Disciplines`, `Systems`,
  `Cultures`, `Culture` (3 rows, singular — **normalize to `Cultures`**), `Technologies`,
  `Practices`, `Mindsets`. Subtopic may contain `/`, `&`, `(`, spaces. Distribution after
  normalization: Mindsets 41, Disciplines 18, Systems 11, Cultures 10, Technologies 10,
  Practices 10 (SOW Figure 3).
- Hints: 33 carry links (37 URLs); providers: coursera.org 32, servsig.org 1,
  pubsonline.informs.org 1, service-design-network.org 1, en.wikipedia.org 1, linkedin.com 1.
  So R-04 (≤20% from one provider) **fails on the bank as supplied** — report it, don't hide it.
- Stems: 6–101 words, median 27. Creators: APM 45, CO 34, SR 12, JS 9.

## 2. Package layout

```
09 Repo/                   # the team's local folder; in a clone this is the repository root
  personalize/
    __init__.py            # __version__ = "0.1.0-alpha"
    __main__.py            # python -m personalize
    cli.py                 # argparse subcommands (section 9)
    bank.py                # parse/normalize the sponsor CSV; Question dataclass; bank hash
    labels.py              # R-01/R-02/difficulty labels: heuristic + provider; CSV I/O
    survey.py              # survey questions (json) + deterministic placement
    techniques.py          # registry + deterministic techniques (shuffle, dimension_blocks, difficulty_ramp, resource_match)
    variants.py            # LLM-produced variants (scenario_reset, regional_variant); cache; review_status join
    llm.py                 # Provider interface, MockProvider, AnthropicProvider (+ batch), guard
    provenance.py          # R-10 log (JSONL) + competency map (R-01 CSV)
    review.py              # R-08 batches + rater sheets; R-09 log reader; KPI
    checks.py              # R-xx verification suite → report.json/.md
    export.py              # CSV + HTML per set; manifest.json
    readability.py         # Flesch-Kincaid grade (stdlib)
    prompts/
      system_v1.txt        # stable system prompt (cached prefix)
      scenario_reset_v1.txt
      regional_variant_v1.txt
      label_v1.txt
      difficulty_v1.txt
    survey/questions.json  # default survey (≤10 items, no PII)
    techniques.json        # technique registry (section 6)
    regions.json           # the six regions + labels
    personas.json          # the three personas + one-paragraph descriptions (from the SOW)
  tests/
    sample_bank.csv        # synthetic, 12 questions (≥1 per dimension, 3 Cultures, 1 "Culture" singular, 1 empty hint, 2 with coursera links, 1 with another provider, 1 with "12/05/2024" in the stem)
    test_bank.py test_labels.py test_survey.py test_techniques.py test_variants.py
    test_llm.py test_provenance.py test_review.py test_checks.py test_export.py
    test_readability.py test_cli.py
  personalize/README.md    # how to run; alpha vs planned; policy note; links
  AI-USE.md                # attribution record (section 11)
  docs/BLOCK-DIAGRAM.md    # (written by a separate agent from this spec)
  docs/PSEUDOCODE.md       # (same)
  requirements.txt         # anthropic>=1.11,<2 ; pytest ; (openpyxl optional)
```

Keep `budget/` untouched except nothing — do **not** edit anything under `budget/`.

## 3. `bank.py`

```python
@dataclass(frozen=True)
class Question:
    qid: str            # "Q001".."Q100" by file order (stable for this bank version)
    qhash: str          # sha256(stem + "\x1f" + correct + "\x1f" + "\x1e".join(distractors))[:16]
    q_type: str         # raw Q_Type
    dimension: str      # one of DIMENSIONS; "Culture" -> "Cultures"
    subtopic: str       # text after the dimension, "" if none
    creator: str
    stem: str
    correct: str
    distractors: tuple[str, ...]   # exactly 3 in this bank; accept 1..5
    hint: str
    links: tuple[str, ...]         # URLs found in hint (regex https?://[^\s)\]]+)
    providers: tuple[str, ...]     # registrable host of each link, "www." stripped
DIMENSIONS = ("Disciplines","Systems","Cultures","Technologies","Practices","Mindsets")
def load_bank(path) -> Bank          # Bank(questions: tuple[Question,...], sha256 of file bytes, source_path)
def parse_q_type(q_type) -> (dimension, subtopic)   # raises BankError on unknown dimension
```
Parsing mirrors the sponsor's parser exactly (blank row = block end; trailing block kept;
`utf-8-sig`). Reject a file with 0 questions or a question missing stem/correct
(`BankError` with the block index). `Bank.sha` is the sha256 hex of the raw bytes.

## 4. `labels.py` — competency map and classification

CSV `labels.csv` columns: `qid,qhash,dimension,subtopic,adaptable,adaptable_confidence,
adaptable_source,difficulty,difficulty_source,human_override_adaptable,human_override_difficulty,notes`.
- `dimension` is deterministic from `Q_Type` (R-01). Source `q_type`.
- `adaptable` ∈ {`adaptable`,`fixed`} (R-02). **Heuristic** (source `heuristic`, confidence
  0.5–0.8): adaptable if the stem matches a scenario opener — regex over the first 120 chars for
  patterns like `^(A|An|The)\s+[\w\- ]{0,40}(department|team|company|firm|clinic|hospital|
  agency|university|startup|bank|retailer|manufacturer|organization|ministry|city|lab|
  provider|platform|school|store)\b`, or contains ` wants to | is experiencing | has been |
  during (a|the) | you are (a|the|an) | as (a|the) (manager|facilitator|lead|analyst|…)`;
  fixed if it starts with `Which of the following`, `What is`, `Define`, `According to`,
  `The term`, `Which statement`, or asks for a list/definition. Otherwise `fixed` with
  confidence 0.5 and a note `needs_review`. Keep the regexes in one place with a unit test per
  branch. **Provider path** (`--provider mock|anthropic`): structured output per question with
  schema `{adaptable: enum[adaptable,fixed], rationale: string(<=240), confidence: number}`,
  task slug `label`, batch-eligible. `human_override_*` wins when non-empty.
- `difficulty` 1–5 or empty. Heuristic path leaves it **empty** (do not invent a proxy).
  Provider path: schema `{difficulty: integer 1..5, rationale}`, slug `difficulty`.
- `labels_sha` = sha256 of the CSV bytes; it is part of the determinism seed.
- Summary stats function used by `inspect`: counts per dimension, adaptable count, unlabeled.

## 5. `survey.py`

`survey/questions.json`: ≤10 items, no name/email/identifier (privacy), each
`{id, prompt, type: single|multi, options:[{key,label}]}`. Default set (team edits freely):
`s1 current_sector` (industry|academia|government|other), `s2 target_sector` (same + `same`),
`s3 region` (the six regions), `s4 career_stage` (entry|mid|senior|executive),
`s5 preferred_format` (video|article|course|mixed), `s6 strongest_dimensions` (multi over the
six), `s7 weakest_dimensions` (multi), `s8 time_per_week` (<2h|2-5h|>5h), `s9 goal`
(pass_exam|deepen_practice|both). Placement rule (deterministic, unit-tested):
`persona = s2 if s2 != same and s2 != other else (s1 if s1 != other else "industry")` —
wait: `other` must not silently become industry; return `persona=None, needs_human=True`
with reason. `region = s3`. Return `Placement(persona, region, career_stage, preferred_format,
strong, weak, needs_human, reason)`. Also `placement_key()` = `f"{persona}/{region}"`.
Editing answers before submission is a UI concern; the CLI `survey` command re-asks on
invalid input and prints a confirmation table before placing.

## 6. `techniques.json` registry and `techniques.py`

Registry entry fields (mechanism facts only — **leave `pros`, `cons`, `energy`, `error`,
`ethics` as empty strings with the comment "team writes; course policy forbids AI
brainstorming"):
```
{id, name, serves: [candidate|generator|reviewer|interviewer], requires_llm: bool,
 changes_graded_content: bool, requires_sme_review: bool (== changes_graded_content),
 c1_line: slug|null, status: alpha|planned, params: {...defaults...},
 pros: "", cons: "", energy: "", error: "", ethics: ""}
```
Techniques (ids are stable strings):
- `shuffle` (alpha, deterministic, serves generator+candidate, no graded change). Random
  question order and **balanced** correct-answer positions: build a list of positions with
  exactly ⌊n/4⌋ of each A–D plus the remainder spread, shuffle it with the seeded RNG, assign
  per question; shuffle the distractors' relative order too. Guarantees R-06 (max share ≤ 30%)
  for n ≥ 4. Unit test: n=100 → 25/25/25/25; n=10 → max 3.
- `dimension_blocks` (alpha, deterministic). Order questions by dimension blocks; the block
  order per persona comes from `techniques.json.params.dimension_order[persona]` (defaults:
  industry = Practices, Systems, Technologies, Disciplines, Mindsets, Cultures; academia =
  Disciplines, Mindsets, Technologies, Systems, Practices, Cultures; government = Systems,
  Cultures, Practices, Disciplines, Technologies, Mindsets — **documented as a placeholder the
  team sets**). Within a block, seeded shuffle. Composable with `shuffle` for answer
  positions.
- `difficulty_ramp` (alpha, deterministic, needs `difficulty` labels): sort ascending
  (`easy_first`) or descending; questions without a rating go last in seeded order; if
  **no** question has a rating the technique reports `skipped: no difficulty labels` and
  leaves order unchanged (recorded in manifest).
- `resource_match` (alpha, deterministic): for each question, pick the resource row from
  `resources/catalog.csv` (`qid,persona,region,url,provider,format,note`; may be empty) that
  matches persona (and region if set, and preferred_format if given), else keep the hint's
  original link(s). Report provider shares (R-04). The alpha ships an **empty catalog with
  a header row** and the honest R-04 result.
- `scenario_reset` (alpha via provider; LLM; changes graded content; SME review required;
  c1 `e2e`): for each `adaptable` question × persona, produce a variant (section 7).
- `regional_variant` (alpha via provider; LLM; graded; review; c1 `regional`): for each
  Cultures question × 6 regions.
- `hint_personalize` (planned), `answer_explanation` (planned — v1-table R-07),
  `interview_prep_pack` (planned, serves interviewer), `reviewer_batching` (alpha — it is
  `review.py`, listed because it serves the reviewer role).
- `answer_key_separation` (alpha, deterministic, serves generator): the HTML never labels the
  correct option; see export.

`apply(bank, labels, placement, config, variants, rng) -> OrderedSet` where `OrderedSet` holds
`SetItem(position, question: Question, options: [(letter, text)], correct_letter, hint,
resource_url, resource_provider, variant_axis|None, variant_key|None, provenance_id|None,
review_status|None, source: original|llm|mock)`. Technique order is fixed:
variants join → resource_match → (difficulty_ramp | dimension_blocks) → shuffle positions.

## 7. `llm.py` and `variants.py`

```python
class Provider(Protocol):
    name: str
    def generate_json(self, *, system: str, user: str, schema: dict, task: str,
                      run_id: str, max_tokens: int = 4096) -> tuple[dict, CallMeta]
@dataclass class CallMeta: provider, model_requested, model_served, response_id, stop_reason,
    input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, refused: bool,
    refusal_category: str|None, prompt_sha256, ts
```
- `MockProvider`: deterministic; for scenario_reset returns the same stem prefixed with
  `[{persona} context] `, same correct/distractors, hint unchanged, `change_note="mock"`; for
  labels returns the heuristic result; `model_served="mock"`.
- `AnthropicProvider(model="claude-fable-5-1", effort="medium", fallbacks=True)`:
  `import anthropic` lazily; `client = anthropic.Anthropic(api_key=os.environ["ISSIP_ANTHROPIC_API_KEY"])`.
  Call shape (from the Claude API reference, 2026-06):
  ```python
  kwargs = dict(model=self.model, max_tokens=max_tokens,
      system=[{"type":"text","text":system,"cache_control":{"type":"ephemeral"}}],
      messages=[{"role":"user","content":user}],
      output_config={"effort": self.effort,
                     "format": {"type":"json_schema","schema": schema}})
  # Fable 5.1: do NOT send `thinking` (always on); do NOT use tool_choice any/tool; no prefill.
  if self.fallbacks:
      resp = client.beta.messages.create(betas=["server-side-fallback-2026-06-01"],
                                         fallbacks=[{"model":"claude-opus-4-8"}], **kwargs)
  else:
      resp = client.messages.create(**kwargs)
  ```
  On `anthropic.BadRequestError` whose message mentions `fallbacks` or `betas`, retry once
  with `fallbacks=False` and record `flags=["fallbacks_unsupported"]`. Error chain, most
  specific first: `NotFoundError` (bad model id → raise `ProviderError`), `RateLimitError`
  (let the SDK's retries work; after that raise), `APIStatusError`, `APIConnectionError`.
  After **every** response (including refusals) call `spend_log.log_call(resp, task=task,
  run_id=run_id)`. If `resp.stop_reason == "refusal"`: `refused=True`, category from
  `resp.stop_details.category` when present, return `({}, meta)` — the caller records a
  `refused` variant and continues. Else take the first `text` block and `json.loads` it;
  on JSON error raise `ProviderError` (schema-constrained output should never fail; if it
  does, the record says so). Schema dicts must have `additionalProperties: false` and
  `required`.
  `generate_batch(requests: list[(custom_id, system, user, schema)], task) -> dict[custom_id, (dict|None, CallMeta)]`
  using `client.messages.batches.create(requests=[Request(custom_id=..., params=
  MessageCreateParamsNonStreaming(...))])`, poll `retrieve(id).processing_status == "ended"`
  (sleep 30 s, max 24 h, print progress), iterate `results(id)`, key by `custom_id`, then
  `spend_log.log_batch(client, batch_id, task=task)` once. Fallbacks are rejected on Batches —
  never pass them there. Used by `label`, `difficulty`, `regional_variant` when `--batch`.
- Prompts: `prompts/system_v1.txt` (stable; the three persona descriptions, the six regions,
  the rules: keep the tested competency and the correct answer; change only workplace
  context; keep ≤ grade-10 reading level; keep every option about the same length; no new
  facts; no country-specific law/currency unless the question is a Cultures question; output
  JSON only). `scenario_reset_v1.txt` and `regional_variant_v1.txt` are user-turn templates
  with `{persona}`/`{region}`, `{dimension}`, `{stem}`, `{correct}`, `{distractors}`,
  `{hint}` placeholders. Variant schema:
  `{stem: str, correct: str, distractors: [str]×3, hint: str, change_note: str(<=300),
    competency_unchanged: bool, correct_answer_unchanged: bool}`.
  If the model returns `competency_unchanged=false` or `correct_answer_unchanged=false`, keep
  the variant but set `review_status=revise` and flag it (R-11 departures are recorded, not
  blocked).
- `variants.py`: cache at `variants/<axis>/<key>/<qid>.json` (one file per variant, gitignored),
  `generate_variants(bank, labels, provider, axis, keys, run_id, batch=False, only_missing=True)`;
  provenance entry per variant (section 8); `load_variants(dir) -> dict[(qid,axis,key)]`;
  `join_review_status(variants, review_log)`.

## 8. `provenance.py` (R-10) and competency map (R-01)

`provenance/log.jsonl` — one record per generated/rewritten item:
`{provenance_id (uuid4 from a seeded-ok uuid.uuid4()), ts, qid, qhash, axis, key, tool:
"anthropic-messages-api"|"mock", model_requested, model_served, response_id, prompt_template,
prompt_version, prompt_sha256, system_sha256, rendered_prompt_path, input_tokens,
output_tokens, cache_read_tokens, stop_reason, refused, flags, reviewer: null, review_outcome:
null, review_date: null}`. Content text is **not** in the log (it is in `variants/`).
`competency_map.csv` = `qid,qhash,dimension,subtopic,adaptable` (from labels) — the R-01
deliverable. `provenance.summary()` → counts by model, axis, refused.

## 9. `review.py` (R-08, R-09, KPI)

- `make_batches(bank, labels, variants) -> list[Batch]`: one batch per question that has
  variants; Batch = original + all variants of that question (3 for persona axis, 6 for
  region axis, up to 9 if both). Write `review/batches/<qid>.md` (original first, variants
  labelled A, B, C… in a seeded random order with the mapping saved in
  `review/batches/<qid>.key.json`) and one `review/rating-sheet.csv` with rows per
  (qid, variant_label) and the columns from the sponsor-facing rater instructions:
  `batch_id,qid,variant_label,q1_relevance_1_3,q2_hint_usefulness_1_3,q3_more_relevant
  (A|B|…|none),q4_comment,reviewer,date`. Plus `review/log.csv` header if absent:
  `batch_id,qid,axis,key,reviewer,date,outcome(approved|revise|rejected),competency_changed(y|n),answer_changed(y|n),notes`.
- `read_log(path)` → dict[(qid,axis,key)] → outcome (latest row wins, by file order).
- `kpi(labels, variants, log)`: scenario personalization coverage =
  `#adaptable qids with an approved variant for ALL three personas / #adaptable qids` (R-08
  batches count; also report regional coverage = Cultures qids with 6 approved / 10, and
  the R-11 departures count). Return numbers + a markdown table. With an empty log the KPI is
  0.0 and `batches_pending` = number of batches — report, never hide.

## 10. `checks.py` — verification suite

`run_checks(bank, labels, sets: dict[placement_key, OrderedSet], resources) -> Report`. Each
check: `{id, requirement, title, status: PASS|FAIL|NA|INFO, measured, threshold, detail}`.
- `R-01` every question in every set has one of the six dimensions.
- `R-02` share labelled; NA if labels missing (measured = unlabeled count).
- `R-03` for each persona at least one set with 100 questions and both CSV+HTML written.
- `R-04` max provider share ≤ 20% (over questions that have a resource).
- `R-05` for each persona pair: count of qids whose (stem or resource_url) differ ≥ 20.
- `R-06` max correct-letter share ≤ 30% per set; also report the bank's original (100% A).
- `R-07` max dimension share ≤ 30% — status `INFO` with the measured 41% and the note
  "desired outcome; sponsor accepted the supplied distribution 2026-09-14".
- `R-11` INFO: number of variants flagged competency/answer changed.
- `R-12` all text UTF-8 encodable (always true for str — check the written files decode as
  UTF-8) and no ambiguous numeric dates (`\b\d{1,2}/\d{1,2}/\d{2,4}\b`) in stem/options/hint;
  list offenders.
- `R-13` Flesch-Kincaid grade per set over stem+options+hint joined; report mean, share of
  questions > 10; PASS if mean ≤ 10 (expect the bank itself to fail — report the baseline).
- `R-16` every set item `qhash` ∈ bank; variants carry the original qhash.
- `R-20` rebuilding the same inputs gives the same `manifest.content_sha` (the check runs
  the build twice in memory).
- `BANK` INFO: dimension distribution, answer-position distribution, provider shares, FK
  baseline — the "expected vs actual" baseline for the PDR.
Write `checks/report.json` and `checks/report.md` (table + offenders).

## 11. `export.py`

- `write_csv(set, path)` columns: `position,qid,qhash,dimension,subtopic,adaptable,stem,
  option_a,option_b,option_c,option_d,correct_option,hint,resource_url,resource_provider,
  variant_axis,variant_key,provenance_id,review_status,source`. UTF-8 with BOM (so Excel opens
  it correctly — R-19), `\r\n` line endings, `csv.QUOTE_MINIMAL`.
- `write_html(set, path, meta)`: standalone page modelled on the sponsor's `quiz_output.html`
  (same visual structure), with: header (title, persona, region, build date, technique list,
  `review status: n approved / m unreviewed`), per question: position, dimension chip, stem,
  hint (italic), 4 radio options, **no `value="correct"` or any attribute that identifies the
  answer**. Scoring: embed `data-key` = SHA-256 hex of `f"{salt}|{qid}|{correct_text}"` per
  question where `salt` = first 12 hex of `manifest.content_sha`; on Submit, compute the hash
  of the selected option text with `crypto.subtle.digest` and compare; show score only (as
  the sponsor's page does). If `crypto.subtle` is unavailable, show "Scoring needs a modern
  browser". Banner rules from section 0. Add an `answer-key.csv` next to the HTML
  (`qid,position,correct_option`) so the key is a separate artifact.
- `manifest.json`: `{built_at, persona, region, bank_sha, labels_sha, techniques, seed,
  provider, model, counts{total, variants_used, unreviewed, mock}, content_sha (sha256 over
  the CSV bytes), files}`.

## 12. `readability.py`

Flesch-Kincaid grade = 0.39·(words/sentences) + 11.8·(syllables/words) − 15.59. Sentences:
split on `[.!?]+` (min 1). Words: `\b[\w'-]+\b`. Syllables: count vowel groups
(`[aeiouy]+`), subtract a trailing silent `e` (not `le`), min 1 per word. Unit tests on
"The cat sat on the mat." (grade ≈ −1.4 → clamp display at 0 but return raw) and a known
two-sentence paragraph; property: adding a long word raises the grade.

## 13. CLI (`python -m personalize ...`)

- `inspect --bank <csv> [--labels <csv>]` → prints the BANK facts (section 1) and writes
  nothing.
- `label --bank <csv> --out <labels.csv> [--provider heuristic|mock|anthropic] [--batch]
  [--allow-spend] [--difficulty]` — heuristic is the default; provider paths fill
  `adaptable`/`difficulty` with `_source` set.
- `generate --bank --labels --axis persona|region --provider mock|anthropic [--batch]
  [--allow-spend] [--only-missing] --variants <dir> --provenance <dir> --run-id <id>`.
- `build --bank --labels [--variants <dir>] [--review-log <csv>] [--resources <csv>]
  --persona X --region Y | --all [--techniques a,b,c] [--seed N] [--include-unreviewed]
  [--allow-mock] --out <dir>` → `<out>/<persona>/<region>/{questions.csv,study-guide.html,
  answer-key.csv,manifest.json}`; `--all` = 3 personas × 6 regions (18 sets before Amendment A, 54 after it; deterministic
  so it is fast).
- `review-batches --bank --labels --variants <dir> --out review/`.
- `kpi --labels --variants <dir> --review-log review/log.csv`.
- `check --bank --labels --sets <out dir> [--resources] --out checks/`.
- `survey [--answers answers.json] [--questions survey/questions.json]`.
- Global: `--version`; exit code 0 on success, 2 on usage error, 1 on BankError/ProviderError
  with a one-line message. No tracebacks for expected errors.

## 14. Tests — what must exist (pytest, run from the repository root with python)

Cover every bullet above that states a number or a rule. Specifically: parser (BOM, blank
row, trailing block, `Culture`→`Cultures`, unknown dimension error, missing stem error);
qhash stability; heuristic branches (one test per regex branch, both positive and negative);
survey placement incl. `other` → needs_human; balanced positions (n=100 → 25 each,
n=10 → max 3, n=3 → each letter ≤1); R-20 identical bytes on rebuild and different bytes on a
different seed; dimension_blocks order; difficulty_ramp skip; resource_match provider
shares; FK formula; R-12 date regex (`12/05/2024` flagged, `2024-12-05` not); checks statuses
on the sample bank (R-04 FAIL by design, R-06 PASS after shuffle, R-06 bank 100% A INFO);
export CSV columns + BOM, HTML contains no `value="correct"` and no correct text in any
attribute, data-key present and correct per question (recompute in test), banner rules;
review batches (3 per adaptable question with persona variants, 6 per Cultures question
with regional variants, key.json mapping round-trips); KPI arithmetic with a hand-built log;
provenance record fields and no content text; MockProvider end-to-end (`generate` then
`build --allow-mock --include-unreviewed`); AnthropicProvider with a **fake client object**
(duck-typed `beta.messages.create` returning an object with `.content=[Text(json)]`,
`.stop_reason`, `.usage`, `.model`, `.id`) asserting: key read from `ISSIP_ANTHROPIC_API_KEY`
only (monkeypatch env; absence raises `ProviderError` naming the variable), `spend_log.log_call`
called once per call with the right task slug (monkeypatch the module), refusal path returns
`{}` + `refused=True`, `BadRequestError` on fallbacks retries once without them; the
`--allow-spend` guard (CLI with `--provider anthropic` and no flag exits 2 with a message that
names `--allow-spend`; no client constructed). The sample bank must make every dimension
appear. Aim for ≥ 120 tests; run `pytest -q` and `pytest budget/tests -q` (the existing
budget suite must still pass — do not modify it).

## 15. README.md (personalize) and AI-USE.md

README: what this is (alpha), the SOW requirement map (table R-xx → module/check), quick
start (inspect → label → build → check → review-batches → kpi), live-generation steps with
the Treasurer's rules (key by name, `--allow-spend`, logging, PRE-SIGNOFF), what is alpha vs
planned, how determinism works, how the review gate works, outputs layout, and the policy
note (below). AI-USE.md: the attribution record — tool, model, date, who directed it, what
the humans did/must do (review every output, write techniques' pros/cons, write hazards,
SME review), the LEC 03 slide 20–21 note that "Code (full)" is not a permitted use absent a
Sponsor override approved by the Instructor by email, and the APA-style citation line:
`Anthropic. (2026, September 30). Alpha prototype code generation [Generative AI, Claude Code]. Claude Fable 5.1. https://claude.ai`.

## 16. Return

Write a build report to `<scratchpad>/returns/implementer.md`: file list with line counts,
test counts (collected/passed/failed) for both suites, the exact commands run, every
deviation from this spec with the reason, open questions. Return a ≤15-line summary.

## Amendment A (added 2026-09-30 21:30 ET, after reading the team's 9/25 meeting notes)

The team's 9/25 meeting notes (Samridhi → Haroon and Jim, 9/26) set the delivery architecture
at **54 pre-generated branches = 3 personas × 3 career stages × 6 regions**. Therefore:

- `Placement` carries `career_stage ∈ {early, mid, late}` (the team's three; map the survey's
  entry→early, mid→mid, senior/executive→late, and record the mapping in `survey.py`).
- The placement key and output layout become `<persona>/<career>/<region>/` and `build --all`
  produces **54** sets. `manifest.json` records all three axes.
- LLM variants stay on the **persona** and **region** axes only (the SOW: deeper branches such as
  career stage are demonstrated in the whitepaper, not generated and reviewed). Career stage
  therefore changes only deterministic presentation: `dimension_blocks` may take a per-career
  block order (`techniques.json.params.dimension_order_by_career`, default = the persona order
  unchanged), `difficulty_ramp` direction may depend on career stage (`easy_first` for early,
  `hard_first` for late — a documented placeholder the team sets), and `resource_match` may filter
  the catalog by `career_stage` when the catalog has that column.
- The six regions are now sponsor-confirmed (Slack, 9/26) with example countries that
  `regions.json` must carry: East Asia (Japan), South Asia (India), Middle East (Egypt), Africa
  (Nigeria), South America (Brazil), Western = Europe + North America (USA).
- `checks.py` R-05 still compares persona pairs at a fixed (career, region); add an INFO line
  counting how many of the 54 sets differ from each other by content hash.
- Tests: `build --all` writes 54 manifests; a career-stage change alters order (or is a no-op when
  the per-career params equal the defaults) but never changes content hashes of variants.
