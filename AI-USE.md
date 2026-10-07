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
