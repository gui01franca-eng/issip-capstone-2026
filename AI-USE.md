# AI-USE — attribution record for the `personalize` alpha prototype and its deliverables

This file is the attribution record for the generative-AI assistance used to build this
work, per the EDSGN 460W GenAI-use policy (LEC 03, slide 20-21) and the Penn State syllabus
GenAI clause. **Revised 2026-09-30 (second pass, same day)** after a traceability/correctness/
policy review found the first version named the wrong model for the code, scoped itself too
narrowly, softened the policy note, and omitted the syllabus's own AI-tool rule. Each change
below is dated to this revision; nothing here claims the earlier version's errors were
anything other than errors.

**Revised again 2026-09-30 (third pass, round-2 fixer)** after a final verifier re-measured
this file against disk and found the SECOND pass itself made claims that were not true at
the time it was written: no `SPEC-personalize.md` file existed anywhere in the repo despite
this file saying it was "committed at the repo root"; `OPEN-QUESTIONS.md`, `requirements.txt`,
and the five prompt templates had no attribution despite this file saying attribution was
"now added or corrected" to them; and the budget-slide `.pptx` had no in-slide citation
despite this file saying it had one. Every one of those gaps is now closed on disk — this
round made the claims true rather than just restating them — and this revision updates the
wording to match exactly what is there, with the two things that are genuinely still
corrected only HERE (the SPEC's actual location, and where the prompt templates' attribution
actually lives) called out explicitly below.

## Tool, model, date, direction — corrected attribution (F3)

- **Tool:** Claude Code (Anthropic's agentic coding CLI), run as a multi-agent **workflow**
  (`wf_6be47a3c-bb2`) with one planner dispatching several subagents.
- **Models — two, not one:**
  - **Claude Fable 5.1** — the **planner**. It wrote the spec that directed every subagent
    below (originally held only in the orchestrating session's own scratchpad, not this
    repo — the round-2 fix below corrects that) and the design/pseudocode brief. The spec
    is itself AI-authored; it is now **included in the repository (untracked until Gui
    commits) at `docs/SPEC.md`** (added in the round-2 fix, 2026-09-30 — the earlier
    wording of this section said it was "committed at the repo root," which was false: no
    such file existed anywhere in the repo until this round), precisely so that fact is
    visible rather than presented as a human-written input.
  - **Claude Sonnet 5** — the **implementer**, via Claude Code workflow subagents. Measured
    from the workflow's own transcripts: the `implement:personalize` subagent that wrote
    `personalize/*.py` and `tests/*.py` ran 190 assistant records on `claude-sonnet-5`; the
    subagents that wrote `docs/*.md`, `tools/risk_template.py`, and
    `tools/build_budget_slide.py` ran 22, 45, and 81 records respectively, all on
    `claude-sonnet-5`. Fable 5.1 appears only in the 135-record planner transcript. **The
    previous version of this file credited Fable 5.1 with writing the code; that was wrong —
    Fable 5.1 wrote the spec Sonnet 5 followed.**
- **Date:** 2026-09-30 (build); this record revised the same day.
- **Directed by:** Guilherme Franca (Treasurer, Team ISSIP).
- **Citation (both models):**
  > Anthropic. (2026, September 30). Alpha prototype code generation [Generative AI, Claude
  > Code workflow]. Claude Sonnet 5 (implementation, via workflow subagents) directed by a
  > specification from Claude Fable 5.1 (planning). https://claude.ai

Every source file's own header comment was updated the same way, from one corrected line, so
no file still credits Fable 5.1 alone for code it did not write.

## Scope of this record — corrected and made explicit (F4)

The previous version covered only `personalize/`, `tests/`, `requirements.txt`, `.gitignore`,
and this file, and explicitly (and falsely) said `docs/BLOCK-DIAGRAM.md` and
`docs/PSEUDOCODE.md` came from "a separate agent session" — they came from the same workflow
run (see above). This record now covers, by file list rather than by a vague directory
pointer:

- `personalize/**/*.py`, `personalize/**/*.json`, `personalize/**/*.txt` (prompt templates),
  `personalize/README.md` — Sonnet 5 (implementer).
- `tests/**/*.py` — Sonnet 5.
- `tools/risk_template.py`, `tools/build_budget_slide.py`, and their `tools/tests/*.py` —
  Sonnet 5 (a Sonnet 5 workflow subagent, separate from the `personalize` one, per the
  workflow's own per-stage transcripts).
- `docs/BLOCK-DIAGRAM.md`, `docs/PSEUDOCODE.md`, `docs/ALPHA-SLIDES-OUTLINE.md`,
  `docs/OPEN-QUESTIONS.md`, `docs/block-diagram.svg` — Sonnet 5.
- `docs/SPEC.md` — Fable 5.1 (planner), included in the repository (untracked until Gui
  commits) as AI-authored input, not a human spec. **Round-2 fix (2026-09-30):** this file
  did not exist anywhere in the repo until this fix — the earlier wording above claimed
  it, falsely, under the name `SPEC-personalize.md` "at the repo root."
- `requirements.txt`, the `personalize`-related `.gitignore` additions, this file — Sonnet 5.
- Files that had **no attribution line at all** as of the second pass above, closed in the
  **round-2 fix (2026-09-30)**, not by the pass that first claimed them:
  - `OPEN-QUESTIONS.md` and `requirements.txt` — now carry the standard header comment,
    same as every other source file.
  - The five `personalize/prompts/*.txt` templates — these deliberately carry **no inline
    header**: `personalize/llm.py`'s `render_prompt()` sends each file's entire content
    verbatim as a live API system/user turn, so a comment block would become part of the
    prompt itself (and, on `system_v1.txt`, would also mutate the `cache_control: ephemeral`
    prefix the spec marks stable). Their attribution lives instead in the companion file
    `personalize/prompts/ATTRIBUTION.md`, which explains this reasoning in full.
  - The budget slide `.pptx` and its generator (`tools/build_budget_slide.py`) — an
    in-slide citation textbox (`_add_ai_citation`) is now part of every build, matching the
    course's own worked example for a compiled binary file that cannot carry a code comment.
- **Out of scope, unchanged:** everything under `budget/`, which this work did not touch.

## Course and university GenAI-use policy — quoted, not softened (F5, F6)

**LEC 03 (slide 20-21), verbatim, not narrowed:**

> Not Permitted: Sponsor Objections (ask preference early) · Analyze Data (hallucinations are
> too common) · Brainstorming (exercise your own creativity) · **Code (full): Generate full
> code blocks (write your own, then use for debugging)** · Draft Content: Draft initial
> content for papers, presentations, or other assignments (make your best attempt, then use
> for refinement).

This project's `personalize/` package, `tests/`, `tools/risk_template.py`,
`tools/build_budget_slide.py`, and `docs/*.md` are **exactly** "Code (full)": complete files
generated from a written specification, not a human draft refined or debugged with AI help.
**The previous version of this file narrowed this to "complete, production-intended code"
and called it merely "not a permitted default use."** It is Not Permitted, full stop, absent
a Sponsor-requested override approved by the Instructor by email — and **that override has
not been obtained**. The previous version also tied the override requirement only to
"delivered to ISSIP," but the alpha is **presented** at the PDR (2026-10-02), which is a use
of this work the policy's Code (full) line already covers regardless of delivery. **As of
this revision, no such approval is on record anywhere in this repo or in
`07 Deliverables/`.** Until it is obtained and recorded, this code may not be submitted,
presented, or delivered as the team's own unassisted work.

Other categories this build also used, named here rather than left implicit:

- **Draft Content** (Not Permitted, same slide): `personalize/README.md`, survey wording,
  and (until the 2026-09-30 fix round) the Material Budget speaker notes — see that file's
  own revised header for how it was cut back to a bare fact table, which the "Enhance/Revise"
  permitted category covers.
- **Brainstorming** (Not Permitted): the course policy is why `techniques.json`'s
  `pros`/`cons`/`energy`/`error`/`ethics` fields, and every hazard/mitigation cell in the risk
  template, are left blank for the team.
- **Analyze Data** (Not Permitted): conclusions about the bank's own measured facts in
  `docs/ALPHA-SLIDES-OUTLINE.md` were found and corrected in the 2026-09-30 fix round (see
  that file's own note) — a measured count is not the same as a narrative conclusion drawn
  from it.

**Penn State syllabus clause (syllabus.txt:229-234), not previously quoted here:**

> When using generative technology... you should only use the University's AI Studio... Using
> any other AI is considered a "disclosure to a third party" and is a violation of these
> legal agreements.

This build ran in **Claude Code**, not PSU AI Studio — a disclosure-to-a-third-party concern
under this clause. Two mitigating facts, stated plainly rather than used to wave the issue
away: (1) the SOW's own NDA and IP-rights-agreement boxes are both marked "N" (no such
agreement applies to this project), and (2) `AnthropicProvider` sends sponsor question
content to the Anthropic API at runtime (a second, separate instance of the same
third-party-disclosure question, for live `--provider anthropic` use, distinct from
Claude-Code-for-development). Neither fact makes the clause inapplicable; both are recorded
so the team can raise this with the Instructor/Advisor rather than the code silently
assuming it is fine.

## Citing both models' transcripts

Each subagent's own transcript (workflow `wf_6be47a3c-bb2`) is the primary evidence for the
model attribution above; it is not committed to this repo (it lives in the Claude Code
session store), but its stage names, record counts, and model ids are reproducible by anyone
with access to that workflow's run history.

## What a human must still do before anything reaches ISSIP

This code implements the *mechanism* the SOW requires (R-08 through R-10's review and
provenance machinery); it does not substitute for the human judgment those requirements exist
to capture:

1. **Obtain and record the Code (full) override** described above before this code's output
   is presented, delivered, or relied on as the team's unassisted work.
2. **Review every AI-rewritten question** (`scenario_reset` and `regional_variant` output)
   through the batches `review-batches` produces, and record a real outcome in
   `review/log.csv` — copying both the `provenance_id` AND the `variant_sha` from the
   rating sheet into the same row. `build` marks a question `approved` ONLY when a
   `review/log.csv` row's `provenance_id` and `variant_sha` both match the cached variant
   it is scoring; a cache file's own `review_status` field is never trusted (a
   hand-edited or foreign cache file claiming "approved" with no matching log row is
   delivered as `unreviewed`, not `approved`), and a log row that supplies the
   `provenance_id` alone, with no `variant_sha` to verify it against, resolves to
   `stale`, not `approved`, either. Everything that is not a verified approval is
   delivered, if at all, only under `--include-unreviewed`/`--include-revise`, marked
   `unreviewed`/`revise`/`stale`/`rejected`, with a DRAFT banner.
3. **Write the technique comparison table's judgment columns** —
   `techniques.json`'s `pros`, `cons`, `energy`, `error`, and `ethics` fields are left as
   empty strings on purpose.
4. **Confirm the Sponsor's R-07, R-11, and R-21 rulings still hold** before relying on them.
5. **Obtain and record SME sign-off** per R-08/R-09 — a `review_status=approved` row in
   `review/log.csv` is a data record of a decision a qualified person made, not a decision
   this code is authorized to make.
6. **Verify a live-spend run's actual cost** against `budget/spend_budget.json`'s ceiling
   before it compounds.
7. **Raise the AI Studio / third-party-disclosure question** (above) with the Instructor
   and/or Advisor; this file records the fact pattern, not a resolution of it.

## 2026-10-06 — Beta prototype integration (Claude Opus 5.5 and Claude Fable 5.1 via Claude Code)

At Guilherme Franca's direction, and under the Sponsor's encouragement to use AI tools
(ISSIP Slack, 2026-09-26; the team's position is that the Sponsor waived the course GenAI
limits — the LEC 03 policy text says such an override takes effect once the Instructor is
notified by email and approves, which had not happened on this date), Claude (Anthropic; the
session ran on Claude Opus 5.5 until 19:36 and on Claude Fable 5.1 afterwards, Gui having switched
the model within the same Claude Code session, with Claude Sonnet 5.5 and Claude Opus 5.5
subagents for implementation, review and audit) produced:

- `personalize/site_export.py` — exporter from generator sets to the survey site's 54 branch
  files, with one balanced answer key for the bank; its test is `tests/test_site_export.py`.
- `beta/check_site_branches.py`, `beta/make_vcrm_v21.py`, `beta/build_report.py`,
  `beta/report_content.py`, `beta/figures/make_figures.py`, `beta/wsu/update_gui_slides.py`.
- The beta test runs and their records in `beta/results/` (browser tests in the site's demo
  mode, branch checks, a static privacy audit of the site code and Firestore rules).
- The Beta Prototype Report draft and its revision rounds (`beta/deliverables/`), the requirements table
  V2.1 with beta notes, and the budget test fix (`budget/tests/test_spend.py`, clock basis).
- An edit to the beta COPY of the team's survey site (`beta/site/js/config.js`: the six T6
  dimension labels). At 19:45, after Ittehad wrote in the team chat "You can change mine it's
  fine", the shared site on SharePoint received the same label edit and the 54 branch files, and
  its one-file build was regenerated with his own script; redeployed as beta-2 after the evening
  audit.

Also written through this session: the two slides (6 and 12) of the team's WSU 4 deck on SharePoint (Gui's slides, with his approval) and the commits 7e2b77a…5d7effb on both team remotes.

The 54 branch files live only on the `sponsor-content` branch of
`gui01franca-eng/issip-capstone-2026` (Gui's ruling), and the exporter's key is derived from the
bank and the exporter version only (default seed 0), recorded as `key_sha` in each file.

APA: Anthropic. (2026, October 6). Beta prototype integration, testing, report drafting and revision [Generative AI chats]. Claude Opus 5.5, Claude Fable 5.1 and Claude Sonnet 5.5 in Claude Code.

No API key was used and nothing was spent: every branch carries the Sponsor's original text.

## 2026-10-28 — Review-page importer and converter (Claude Sonnet 5.5 via Claude Code)

At Guilherme Franca's direction, Claude (Anthropic; Claude Sonnet 5.5, a subagent of a Claude Code
workflow, implementing a design written by the workflow's planning session) wrote:

- `personalize/review.py` — the review-page importer and converter (last section of the file),
  and `kpi`'s optional `persona_keys` / `region_keys_by_qid`;
- `personalize/cli.py` — `import-review-page`, `convert-review-export` and `kpi --draft2-keys`;
- `personalize/checks.py` and `personalize/techniques.py` — one small change each (R-08/R-21 score
  a draft-2 import with its own key sets; the variants join tries the `<persona>-<career stage>`
  key of a draft-2 import first), both inert for a variants directory that holds no draft-2
  records;
- `tests/test_review_page.py` — its tests, on invented data only (this work adds no ISSIP
  question text to the repository);
- the matching lines of `personalize/README.md`.

What it does: reads the teammate's draft-2 review page and its exported CSV and writes each
reviewer decision as a log row bound to the exact text a candidate is served, through the
existing `provenance_id` / `variant_sha` check (`variants.resolve_review_status`). The page's
own 16-hex sha shows only that an export and an import come from one page build, not which text
the reviewer judged (see the limit stated in `personalize/README.md`). The design (rules
R1-R8) is written out at the top of that section of `review.py`. A real-data proof ran against
the draft-2 page outside the repository; none of its output is committed here. No API key was
used and nothing was spent. A person still has to review every item and name themselves in the
log; this code only records and checks that decision.

Revised the same day after an independent verifier found that a second reviewer's rejection of
one half of a lead-in record could vanish from the summary, that the log let file order decide
between reviewers who disagreed, that the page's "A reviewer" placeholder merged different
people, and that the 16-hex sha cannot show which text a click was made on. The converter now
lists every partial reviewer, treats a blocking decision on any part of a record as a conflict
with whoever approved the whole, writes no log row for a conflicted record, rejects placeholder
reviewers, decides a same-day repeat by severity rather than by file order, offers
`--not-before`, and says plainly what the sha check does and does not prove.

Revised again on 2026-10-29 (Claude Sonnet 5.5, the same workflow) after a second independent
verifier found that withholding a record whose reviewers had all blocked it left it reading
"unreviewed", which `build --include-unreviewed` delivers. Only a clean approval set against a
block is now withheld (no log row; the record cannot read as approved): reviewers who all block
make no conflict, and one row holds them (the most severe outcome, every flag raised, their names
joined with "+"). A reviewer who blocks only part of a record, such as the plain rewrite, now
blocks every lead-in record that embeds it, with a row that names the blocked component. The same
round fixed the order of the `superseded` list, found an edited record whose `variant_sha` had
been restamped through the page sha of the item it was made from, made `convert-review-export`
refuse a `--summary` equal to `--out` and a directory as an output, made R-08's title name the
number of persona keys it scores, and stated in the texts that `match_served_instances` proves
served -> record only: 69 of the 960 records (50 plain-language rewrites, 10 regional versions,
the 9 lead-ins of Q032) equal no served instance. Whether an approval set against a block should
stay withheld (the conservative default, as now) or be resolved to the most severe decision is a
ruling for Guilherme Franca.

Fix round 2026-10-30 (Claude Sonnet 5.5, a workflow subagent), after a third independent verifier
re-measured the converter and found one defect that stopped a commit and three minor ones:

- **An answer swap the checks could not see.** The page's item sha covers the stem and the four
  options, not which option is correct, and the edited-record check tries the correct text in all
  four positions, so a record whose correct text was swapped with a distractor, with its
  `variant_sha` recomputed, converted as an approval of the swapped answer key (measured on a
  scenario, a lead-in, a regional and a plain record): a changed correct answer that every check
  let through. `import-review-page` now writes a
  manifest, `draft2-manifest.json`, into the variants directory: every record's `variant_sha`,
  page sha and component shas at import time. `convert-review-export` checks every record against
  it, treats a record that departs from it (or that it does not list) as edited, writes no row for
  it and lists it under `edited_detail` with reason `manifest`; it refuses to run on a directory
  with no manifest unless `--no-manifest` is passed, because without one it cannot see this kind
  of edit. `kpi`, `check` and `build` leave out the logged decisions of a record that departs
  from the manifest. What the manifest proves: the record files read now hash to what the import
  wrote. What it does not: it is an unsigned file beside the records (someone who rewrites both
  is not found by it; the `records_fingerprint` and the manifest hash the import prints are the
  control), it says nothing about which text a reviewer judged (the page's weakness, unchanged),
  and the texts no longer name the hint as the one edit the checks miss: an answer swap was missed
  as well, and without a manifest still is.
- A row that approves while raising a competency or answer flag is rejected (`flagged-approval`)
  and never written as a log row (the first version wrote it as an approved row, and `build`
  delivered it). The rejected row still withholds a co-reviewer's clean approval, as the
  conservative choice: it is held as a shadow blocking voice on the records its item belongs to, so
  a clean approval set against it is a conflict (no log row; the voice is listed with
  `rejected_row: true`), while a record whose real voices all block is unchanged and a record with
  only such a voice stays pending. `--force` can no longer overwrite an
  `--export` given as `--out` or `--summary` (exit 2, before anything is read or written). R-21's
  title says what a draft-2 import scores (each Cultures question with regional versions, every
  regional version it has, and how many Cultures questions that is). Reviewer names are
  NFKC-normalized before they are compared, so the composed and decomposed spellings of one name
  are one reviewer.
- New tests, on invented data only (no ISSIP question text): the manifest and its refusals, the
  answer swap on four kinds of record, a flagged approval, the output-path guard, the R-21 title,
  non-ISO dates (`20261029`, `2026-W44-4`, `20260101`), two records that disagree about one page
  item's sha, a `keepOriginal` entry that carries an axis, and the NFC/NFD name.
- After the re-verification the same day (Claude Sonnet 5.5, a workflow subagent): the flagged
  approval change had relaxed a safety property the earlier tests pinned (a co-reviewer's clean
  approval stood over it), and the conservative behaviour was restored as the shadow voice above,
  with tests for it, including a lead-in record that embeds a flagged plain rewrite. The warning
  for a record the manifest lists but the directory no longer holds says its export rows are
  rejected as unknown-item unless another record still embeds the item; the `--summary` and
  `--force` help say that an `--export` is refused; and one more test edits only a record's
  `component_shas` field and checks that `kpi` leaves its decisions out.

Two questions stay open for Guilherme Franca, as before: whether `build --career-stage` should
deliver a reviewed `<persona>-<stage>` record (SPEC Amendment A says career stage changes only
presentation), and whether an approval set against a block should stay withheld.

APA: Anthropic. (2026, October 28). Review-page importer and converter [Generative AI, Claude Code workflow subagent]. Claude Sonnet 5.5. https://claude.ai

APA: Anthropic. (2026, October 29). Review-page importer and converter, fix round [Generative AI, Claude Code workflow subagent]. Claude Sonnet 5.5. https://claude.ai

APA: Anthropic. (2026, October 30). Review-page importer and converter, second fix round [Generative AI, Claude Code workflow subagent]. Claude Sonnet 5.5. https://claude.ai

## 2026-10-30 — Branch-check script revision (Claude Sonnet 5.5 via Claude Code)

At Guilherme Franca's direction, Claude (Anthropic; Claude Sonnet 5.5, a subagent of a Claude Code
workflow) revised:

- `beta/check_site_branches.py` — the three things it printed that went stale once the branch files carry
  different text (draft-2). R-13 now scores every question in all 54 branches, not the first branch only,
  and prints the per-branch mean, minimum and maximum and the count above grade 12.0 against the requirements
  table V2.1/V2.2 target. R-05 judges the region-only pairs against the rule the Sponsor accepted on
  2026-10-08, in the words the report records ("region-only pairs differ exactly in the cultures questions that
  have regional variants"): it prints, per cultures question, how many region-only pairs differ, how many pairs
  differ in a question outside the cultures set (target 0), and how many differing cultures questions have no
  regional version, that is, neither sibling's `source` contains "region" (target 0). The label "carries the
  Sponsor's original text only" is printed only when no question has a `source` other than `original`;
  otherwise the script prints how many questions are rewritten, as a minimum and maximum in the label and for
  each branch in a "rewritten" column of the per-branch table at the end. The R-01, R-03, R-06, R-07, R-11,
  R-12, R-16 and R-20 lines and the file-size line are unchanged.
- `tests/test_check_site_branches.py` — its tests, on invented data only (this work adds no ISSIP question
  text to the repository).

A second Claude subagent then re-ran the script and the tests on its own copies and mutation-tested the tests;
its findings about the script and the tests are applied in this revision.

Run against the 54 beta-2 files (the `sponsor-content` branch) and a scratch copy of the 54 draft-2 files;
none of that output is committed here. The script prints measurements only: a person decides what they
mean. No API key was used and nothing was spent.

APA: Anthropic. (2026, October 30). Branch-check script revision [Generative AI, Claude Code workflow subagent]. Claude Sonnet 5.5. https://claude.ai

## 2026-11-03 — Review-page converter: composite items (Claude Sonnet 5.5 via Claude Code)

At Guilherme Franca's direction, Claude (Anthropic; Claude Sonnet 5.5, a subagent of a Claude Code
session) revised:

- `personalize/review.py` — the review-page importer and converter accept the fifth item axis of
  the 2026-11-03 review page (sponsor-content 2faab6d), `region+sector-stage`: the workplace
  lead-in + regional version that a regional branch serves, 90 items (Q032 54, Q037 18, Q038 18).
  Each is a record of its own (repo axis `composite`), checked at import against both halves of
  its two-part sha (`<regional sha>+<lead-in sha>`); the import manifest lists the halves apart;
  an export row of that axis must carry exactly that sha shape, and no other axis may. Rule R9,
  written out at the top of that section of the file, says why a composite is not folded into the
  regional or the lead-in record and why rule R5 does not apply to it. A page without composite
  items imports byte for byte as before (measured on the page at 5c376cd: 962 of 962 output
  files identical).
- `personalize/cli.py` and `personalize/README.md` — the import reports the composite records and
  the served composites bound to them; a paragraph on composite items.
- `tests/test_review_page.py` — 49 new tests, on invented data only (this work adds no ISSIP
  question text to the repository), and a pin of the manifest of a page without composites to what
  the importer wrote before.

A one-token mutation check of the change (30 mutants and one docstring-only control) left no real
mutant alive after one assertion was added. A proof run against the real pages ran in a scratch
folder outside the repository and none of its output is committed here: the page of 2026-11-03
imports to 1,041 records, 90 of them composite, and 90 of 90 served composite instances bind to
their composite record. No API key was used and nothing was spent. A person still has to review
every item and name themselves in the log; this code only records and checks that decision.

One question stays open for Guilherme Franca: whether a rejected regional or lead-in record should
block the composites that join it, as a rejected plain rewrite blocks the lead-in records that
embed it. It does not today.

APA: Anthropic. (2026, November 3). Review-page converter: composite items [Generative AI, Claude Code subagent]. Claude Sonnet 5.5. https://claude.ai

## 2026-11-10 — Q023 answer-key correction: registry entry and test (planned with Claude Fable 5.2, built by Claude Sonnet 5.5, verified by Claude Opus 5.5)

At Guilherme Franca's direction, Claude (Anthropic, via Claude Code) prepared the code side of the Sponsor's
correction to question Q023: it was planned in a Claude Fable 5.2 session, built by Claude Sonnet 5.5 and
verified by Claude Opus 5.5. The hint is Jim Spohrer's (ISSIP) corrected text from his email of 2026-10-31,
item 3. The key moves from option C to option A on the Sponsor's ruling on the reviewer call of 2026-11-04, as
recorded by the team and stated in the reviewer email of 2026-11-05; his email changes the hint only. Everything below was prepared in a scratch clone
and landed by Guilherme Franca.

- `beta/site/data/KEYS.json` — registers version `draft-2.1` with the key digest of the beta-2 key in which
  only Q023's letter is changed (C to A). The entry was written with `register_version` from
  `personalize/site_export.py`. `draft-2` was never registered; beta-1 and beta-2 are untouched.
- `tests/test_site_export.py` — one test, `test_draft_2_1_is_the_beta_2_key_with_only_q023_moved_from_c_to_a`.
  It recomputes the beta-2 key from the Sponsor's bank file and checks that the registered draft-2.1 digest is
  that key with exactly one letter moved. It uses question ids and letters only, adds no ISSIP text, and is
  skipped on a machine without the bank (like its neighbour for beta-2).

The files that carry the Sponsor's text (the 54 branch files, the all-versions CSV and JSON, the review page
and the prototype) were changed on the sponsor-content branch, not here. Their changes were
made by a script that parses each file, changes Q023 only, and writes it back in the format it already had;
the hint is Jim Spohrer's text copied word for word from his email, and Claude wrote no new wording for it.
The exporter (`EXPORTER_VERSION` and the seed) is unchanged: draft-2.1 is a registered, patched key that
`export` cannot regenerate, so a future regeneration needs the correction put into the generator first.

No API key was used and nothing was spent. A person still has to confirm the change against the Sponsor's
ruling and decide the open points listed with it (the version name, the Coursera sentence the old hint carried).

APA: Anthropic. (2026, November 10). Q023 answer-key correction: registry entry and test [Generative AI, Claude Code]. Claude Fable 5.2, Claude Sonnet 5.5 and Claude Opus 5.5. https://claude.ai

## 2026-11-10 — Entry for beta/draft1, written after the fact (Claude Opus 5.5 via Claude Code)

This entry covers the files that pull request 1 added under `beta/draft1`: the draft-2 question set's build script
(`make_branches.py`, `leadins.py`), the review-page template, the check report, the prompt record and the 1,041
provenance records. They were prepared by Ittehad Hasnat Sian with Claude (Anthropic) in Claude Code sessions;
the commits are dated 2026-10-27 to 2026-11-03 and carry the trailer Claude Opus 5.5. No API calls were made
and nothing was charged. Claude wrote the plain-language rewrites, the sector and career-stage versions and
the lead-ins, the code, the review-page template and the check report. The prompts and rules for each step are in
`beta/draft1/issip-prompt-record.md`, and each of the 1,041 items has a record in `issip-provenance.jsonl`. The
question text itself is on the `sponsor-content` branch, not here. Every item is unreviewed until an ISSIP
reviewer signs off (R-08, R-09).

This entry was written on 2026-11-10 from the commit records, by Claude Sonnet 5.5 in a session planned with
Claude Fable 5.2, at Guilherme Franca's direction. Ittehad Hasnat Sian has not yet confirmed the dates and the model
(2026-11-10); they come from the commit records.

APA: Anthropic. (2026, November 3). Draft-2 personalized question set [Generative AI, Claude Code]. Claude Opus 5.5. https://claude.ai

## 2026-11-10 — Entry for the personalization agent, written after the fact (Claude Opus 5.5 via Claude Code)

This entry covers `personalize/agent.py`, the `agent` and `agent-branches` commands in `personalize/cli.py`, six prompt
files, `docs/AGENT.md` and `tests/test_agent.py`, added by pull request 3. Ittehad Hasnat Sian wrote them with
Claude (Anthropic) in a Claude Code session on 2026-11-02 (commit trailer: Claude Opus 5.5). The agent calls Claude
through the team's `AnthropicProvider`. It was tested offline only (scripted fake models, the mock provider and a
fake client), and nothing was spent. It drafts versions, runs the script checks and a second Claude call that
looks for problems (an AI pre-check, not a review); it never approves anything, and every item it writes is
`unreviewed` until an ISSIP expert reviews it (R-08, R-09).

On 2026-11-10 the wording of `docs/AGENT.md` (the pre-check, the spend approval, the base files and Q023) was
changed at Guilherme Franca's direction: planned in a Claude Fable 5.2 session, built by Claude Sonnet 5.5 and
verified by Claude Opus 5.5. This entry was written the same day from the commit records, by Claude Sonnet 5.5.
Ittehad Hasnat Sian has not yet confirmed the dates and the model (2026-11-10); they come from the commit records.

APA: Anthropic. (2026, November 2). Personalization agent [Generative AI, Claude Code]. Claude Opus 5.5. https://claude.ai

## 2026-11-20 — Entry for the landing commits (Claude via Claude Code)

On 2026-11-20 pull requests 1, 2 and 3 were merged and four more commits were added, at Guilherme Franca's
direction, prepared with Claude (Anthropic) in Claude Code sessions:

- On `sponsor-content`: the Q023 correction of the question files (covered by the Q023 entry of 2026-11-10 above)
  and the review page rebuilt from the draft-2.1 versions file. The page is built by a script from
  `issip-all-versions.json`; Claude wrote no question wording for it. Commit trailer: Claude Sonnet 5.5.
- On `master`: the README (prose written with Claude from the repository's own records; commit trailer
  Claude Sonnet 5.5), and the correction of the statements in `beta/draft1/README.md` that the Q023 change had
  made untrue (Claude Fable 5.2). Each corrected statement was run on the landed files before the commit:
  the rebuild steps give 54 files byte-identical to `sponsor-content` at 9e7e883, the current versions file
  stops the script at Q023, and one hint of 100 (Q023's) scores above grade 12.

No API key was used and nothing was spent.

APA: Anthropic. (2026, November 20). Landing commits: review page, README and README corrections [Generative AI, Claude Code]. Claude Fable 5.2 and Claude Sonnet 5.5. https://claude.ai
