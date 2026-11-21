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

All commands run from the repository root:

```
python -m personalize inspect --bank <bank.csv>
python -m personalize label --bank <bank.csv> --out labels.csv
python -m personalize build --bank <bank.csv> --labels labels.csv --all --out out/
python -m personalize check --bank <bank.csv> --labels labels.csv --sets out/ --out checks/
python -m personalize review-batches --bank <bank.csv> --labels labels.csv --variants variants/ --out review/
python -m personalize kpi --labels labels.csv --variants variants/ --review-log review/log.csv
python -m personalize import-review-page --page issip-variant-review.html --variants draft2-variants/ --bank <bank.csv> --branches <served branch files>
python -m personalize convert-review-export --export decisions.csv --variants draft2-variants/ --out review/log.csv [--strict] [--not-before <date of the page build>]
python -m personalize kpi --labels labels.csv --variants draft2-variants/ --review-log review/log.csv --draft2-keys
```

With no `--variants`, `build` still produces all 54 (persona x career stage x region) sets — every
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

The generator's own check (`python -m personalize check`) still uses the Statement of Work's reading limit, grade 10 (R-13 above). The delivered sets are checked at grade 12 by `beta/check_site_branches.py`.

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

## The review page (draft-2) path

The team's review page (`issip-variant-review.html`, draft-2) lets reviewers decide 1,041 items
(441 sector-stage versions, 450 workplace lead-ins, 50 plain-language rewrites, 10 regional
versions, 90 composites; see "Composite items" below) and exports a CSV with this package's `LOG_COLUMNS` but the page's own values: the
share number as `batch_id`, a 16-hex item sha, hyphenated keys, `yes`/`no` flags, an empty
`provenance_id`. Two commands check those decisions against the exact text a candidate is served
and write them as a repo log:

1. `import-review-page` reads the page's own `const DATA` and writes one variant record per
   reviewable item (`persona/<sector>-<stage>/`, `plain/plain/`, `region/<region>/`), each with
   `provenance_id = draft2:<page sha>` and its `variant_sha`. `--bank` or `--branches` fills the
   `qhash` that `build` requires; `--branches` also checks every served instance against the
   records (a composite lead-in + regional instance is bound to its composite record on a page
   that has them, see "Composite items" below; on the 2026-10-28 page, which has none, it is
   listed as unbound, never bound to the regional or the lead-in record).
2. `convert-review-export` reads one or more page exports and writes a repo `log.csv` plus a
   `.summary.json` next to it. A row converts only if its `(qid, axis, key)` and 16-hex sha match
   an imported item, its flags are `yes`/`no`, it names a reviewer and it does not approve while
   raising a flag (`flagged-approval`: the page's Approve button clears both flags, so only a
   hand-edited export says approved with a `yes` flag); anything else is rejected with a reason.
   A row rejected for `flagged-approval` alone is never written to the log, but it is not simply
   dropped either: it is held as a *shadow blocking voice* and still withholds a co-reviewer's
   clean approval of the records its item belongs to (the conservative choice; see the conflict
   rules below).
   Reviewer names are compared after Unicode (NFKC) normalization, ignoring case and spacing, so
   the composed and decomposed spellings of an accented name are one reviewer. The names the page writes when it has none ("me" for an exporter, "A reviewer"
   for everyone else) stand for *different* people, so rows carrying them are rejected too
   (`placeholder-reviewer`): name yourself on the page and export again.
   A lead-in's record depends on the lead-in AND the plain rewrite, so its row needs both
   decisions from the same reviewer (rejected beats revise beats approved).
   **A disagreement is a conflict only when someone approves.** The *voices* on a record are the
   reviewers who decided all of it and the reviewers who decided only part of it (say the plain
   rewrite) and *blocked* that part (revise, rejected, or a raised flag; approving a part
   decides nothing).
   - Someone approves it cleanly and someone blocks it: the record is *conflicted*. It gets **no
     row in the log**, so it reads `unreviewed` and cannot read as approved however rows would
     have sorted; the summary lists it with every voice (`conflicts`) and the command prints it.
     A rejected plain rewrite conflicts this way with every lead-in record it is served with,
     wherever someone approved the whole.
   - A row rejected for `flagged-approval` alone is a *shadow* blocking voice on the records its
     item belongs to (the item's own record and, for a plain rewrite, every lead-in record that
     embeds it). It is never a log row. Set against a clean approval it makes the record
     *conflicted*, whoever the reviewers are (the same reviewer's own clean approval included): no
     row in the log, `unreviewed`, listed under `conflicts` with the shadow voice shown as
     `approved` with its flags and `"rejected_row": true`, and the command prints it as a rejected
     row. **This is the conservative choice**: a clean approval never stands over a row that says
     the competency or the correct answer changed, even though that row contradicts itself and
     is not converted. It never joins a composed row, never counts as agreement and changes
     nothing for a record whose real voices all block; a record with only such a voice stays
     pending. A later decision by the same reviewer does not replace it: to release the record,
     correct that row on the page (revise, rejected, or clear the flag) and convert the new
     export without the old one. The summary counts these rows in `shadow_voice_count`.
   - Every voice blocks: **not a conflict**. Nobody approves, so the record is blocked however
     the voices differ, and withholding it would only leave it `unreviewed` (which
     `build --include-unreviewed` delivers; rejected text it never delivers). If the voices hold
     one decision, each reviewer who completed the record gets a row. Otherwise (they differ in
     outcome or flags, or nobody completed the record) **one row** holds them all: the most severe
     outcome (rejected over revise), every flag raised, the notes joined, the latest date, the
     reviewers' names joined with `+`. The summary lists these under `blocking_disagreements`, or
     `blocked_by_component` when nobody completed the record: a reviewer who rejects the plain
     rewrite and decides nothing else gets a rejected row for the plain record **and for each of
     the 9 lead-in records that embed it**, each note naming the blocked component. The command
     prints them. A row made of blocking voices never says `approved`.

   The summary also lists every *partial* reviewer (someone who decided some, not all, of a
   record's items), whether or not another reviewer completed the record. To settle a
   conflict, one reviewer changes their decision on the page and the team exports again (the
   same reviewer's later decision replaces the earlier one; on the same date the more severe
   one wins, never the later file; the `superseded` list is ordered by item, reviewer and then
   the oldest dropped row first, whatever the order of the files).
   It refuses to overwrite an existing log or summary without `--force`, and **`--force` replaces
   the whole log**: rows already in it (an earlier conversion, rows typed in by hand) are lost, so
   convert every export you still want in one run or give `--out` a new file. It exits 2, before
   reading or writing anything, when `--summary` is the same file as `--out`, when either one is a
   directory, or when either one is one of the `--export` files (with `--force` that would have
   replaced the reviewers' export with the log). `--strict` turns a rejected row, a conflicted
   record, an imported record edited after the import or a record of the import manifest that is
   gone into exit code 1.

   **The import manifest.** `import-review-page` also writes `draft2-manifest.json` into the
   variants directory: for every record its `variant_sha` (stem, correct answer, distractors and
   hint), its page sha and its component shas, as they were at import. `convert-review-export`
   checks every record file against it and **refuses to run when the directory has none** (exit 1)
   unless you pass `--no-manifest`. A record counts as edited when it departs from the manifest:
   its stored `variant_sha` or the `variant_sha` of its text is not the manifest's, its page sha or
   component shas differ, or the manifest does not list it (a file left by an earlier import, or
   added by hand). An edited record gets no log row and is listed under `edited_detail` with reason
   `manifest`; a manifest entry whose record file is gone is listed as `manifest_missing`. `kpi`,
   `check` and `build` apply the same check and leave out the logged decisions of a record that
   departs (a warning says how many), so a log row that binds to edited text is never counted as an
   approval; a directory imported before the manifest existed gets a warning there instead of a
   refusal. Why it exists: the page sha covers the stem and the four options but not which option
   is the correct one, and the check that needs no manifest tries the correct text in every
   position, so a record whose correct text was swapped with a distractor and whose `variant_sha`
   was recomputed passed every check and converted as an approval of the swapped answer key
   (measured on 2026-10-30 on a scenario, a lead-in, a regional and a plain record). Without the
   manifest the second signal is the page sha: a stem or option edit with a restamped `variant_sha`
   no longer hashes to the page sha of the item the record was made from, but an answer swap or a
   hint edit does not change it. **What the manifest does not prove.** It is a plain, unsigned file
   next to the records, so someone who rewrites a record and the manifest together is not found by
   it (compare the summary's `records_fingerprint`, and the manifest's sha256, with what the import
   printed). It covers the four text fields and the shas, not `qhash` or `change_note`. It says
   nothing about which text a reviewer judged (below). And `--no-manifest` gives up the check,
   leaving only the page sha, which cannot see a swapped answer.
   The summary repeats the import's `records_fingerprint` (it is also the manifest's): compare the
   two to be sure a log was converted against the records you imported.

What the binding proves, and what it does not. A converted log row is bound by `provenance_id`
and the 64-hex `variant_sha` to an imported record. `import-review-page --branches` checks one
direction (`match_served_instances`: every served instance equals exactly one record, 5,310 of
5,310 on the 2026-10-28 page, the 90 composite instances aside; served -> record). It does not
check the other: **69 of the 960 records — the 50 plain-language rewrites, the 10 regional
versions and the 9 lead-ins of Q032 — are review-bound but equal no served instance.** The site
serves a plain rewrite only as the tail of a lead-in, a regional version only inside a lead-in +
regional composite (the 90 unbound instances) and Q032 only as such composites, so a decision on
one of those 69 is a decision on part of what a candidate sees, and nobody reviewed a composite
as a whole; R-21's count of approved regional versions counts approvals of that kind. The page
itself stores a click under `<qid>|<key>` only and stamps the item's *current* sha when it
exports, so the 16-hex check shows that an export and an import come from the same page build,
not which text the reviewer judged: a click made before the page was rebuilt with new wording
converts as if it judged the new wording. Pass `--not-before <date of the page build>` to
`convert-review-export` and every decision dated earlier (or undated) is rejected as
`predates-page-build`. The page stamps dates as UTC days
(`new Date().toISOString().slice(0, 10)`), so `--not-before` compares UTC days: a click made on
a US evening carries the next day's date. The real fix is in the page (store the sha at click
time and export that one, or version its store key per build).

**Composite items (the page of 2026-11-03).** That build of the page (1,041 items) reviews what a
regional branch serves, a workplace lead-in in front of the region's version, as an item of its
own: 90 items of axis `region+sector-stage` (Q032 54, Q037 18, Q038 18), each with a two-part sha
`<regional sha>+<lead-in sha>`. `import-review-page` writes each as a record
`composite/<region>+<sector>-<stage>/<qid>.json` (for example
`composite/east_asia+industry-early/Q032.json`) with the served text, `provenance_id =
draft2:<regional sha>+<lead-in sha>` (so a log row says which regional version and which lead-in it
joins) and the `lead_in` text; the manifest lists the two halves apart (`parts`). The import checks
both halves against the page (the regional half against the page's regional item, the lead-in half
against lead-in + plain stem; the lead-in item itself need not be on the page, Q032's nine are not)
and the stem against lead-in + regional stem. A composite row must carry exactly the two-part sha: a
composite row with a 16-hex sha, or any other axis with a two-part one, is rejected as `bad-sha`.
A composite is **one record from one card**. Rule R5 (a lead-in record needs one reviewer's
decisions on two items) does not apply: a reviewer who decided the composite card has decided the
record, and the row is its own, not merged into the regional or the lead-in record. Neither blocks
the other: a rejected regional version does not block the composites that join it, as a rejected
plain rewrite blocks the lead-in records (a decision for Gui, written out as rule R9 in
`review.py`). `--branches` then binds each served composite instance to its composite record (81 of
81 on the real page of draft-2.1); only a lead-in x region combination with no composite record is listed as
unbound. Import a new page into a fresh `--variants` directory: the record files of items an
earlier page had and the new one dropped (Q032's nine lead-ins) are left in place and reported as
orphans.

`kpi --draft2-keys` scores with the nine `<sector>-<stage>` persona keys and the regions each
Cultures question actually has, and `check`'s R-08/R-21 do the same on their own when the
variants directory holds draft-2 records (R-21's title then reads "Each Cultures qid with
regional versions reaches approval of every regional version it has (N of M Cultures qids
scored)", because most Cultures questions have no regional version and are not scored). `build` tries the `<persona>-<career stage>` record
before the bare persona one, so a build with `--career-stage` (or `--all`) delivers the
reviewed staged text; without staged records nothing changes (Amendment A: career stage never
changes delivered content still holds for every directory the generator filled). The rules
(R1-R8) are written out above the importer in `review.py`. Limits: a Cultures question is still
delivered on the region axis only, so `build` delivers a regional version's text alone where the
survey site serves lead-in + regional text (`build` has no code for composite records; the 81 served composite instances are bound to the page's 90 composite records only by `import-review-page --branches`), and the
lead-ins of the other Cultures questions are not delivered by `build`. The page's reviewer names
are not reconciled: one person exported under two spellings is two reviewers.

## Outputs layout

```
<out>/<persona>/<region>/questions.csv       # R-03, R-19
<out>/<persona>/<region>/study-guide.html    # R-03, scored client-side (see leak note below)
<out>/<persona>/<region>/answer-key.csv      # separate artifact, per export.py
<out>/<persona>/<region>/manifest.json       # R-10 build metadata, R-20 content_sha
<out>/competency_map.csv                     # R-01 deliverable
variants/<axis>/<key>/<qid>.json             # gitignored — embeds sponsor text
variants/<axis>/<key>/<qid>.prompt.txt       # the exact rendered prompt, gitignored
variants/draft2-manifest.json                # import-review-page: hashes of what it wrote (no text)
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
