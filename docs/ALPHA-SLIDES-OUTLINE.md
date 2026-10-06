# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).

# Alpha Prototype — PDR slide outline (OUTLINE ONLY)

**Policy note (course GenAI policy, LEC 03 slide 20-21), corrected 2026-09-30 (F8, policy,
MAJOR fix round):** this file is headings and bullet *placeholders* only — no slide prose, no
example assertion sentences, no drawn conclusions. Per the course's permitted-use list,
outlining and formatting assistance is allowed; writing the actual slide content is **Draft
Content** ("draft initial content for... presentations"), listed Not Permitted on the same
slide — the previous version of this note mis-named this category "Code (full)" (that
category covers full code generation, which is a separate, also-Not-Permitted use this
*package* required an override for; this *outline* file is Draft Content). Neither use is
covered by an obtained Sponsor override at this time. **The team writes the prose that goes on
the slides and draws their own conclusions from the measured numbers** — this file does
neither. Every `<measured>` placeholder below must be filled from a real run of
`checks/report.json` / `review.py: kpi()` — never estimated or invented.

This outline targets 3-5 Assertion-Evidence slides for the PDR's "Alpha Prototype" section,
one assertion (a single declarative sentence, not a title) per slide, one evidence graphic per
slide. The team fills in the assertion sentence, the bullet content, and builds the graphic;
this file only names what goes where.

---

## Slide 1 — Purpose

**Assertion (team writes):** _one sentence stating what the alpha prototype proves or enables
for the personalization workstream._

- [ ] Bullet: which SOW requirements this prototype targets (R-01, R-02, R-04, R-06, R-08,
      R-09, R-10, R-20 — team confirms the final list against the current SOW)
- [ ] Bullet: what "alpha" means here vs. the planned v1 scope (point to `personalize/README.md`
      "alpha vs planned" table)
- [ ] Bullet: who this serves (the three personas) and what problem it solves for them

**Evidence graphic:** the system block diagram (`docs/block-diagram.svg`), cropped or
simplified to the main pipeline only — shows input → labeled bank → generated variants →
review gate → export, i.e. *why a pipeline, not a one-shot script, was needed.*

---

## Slide 2 — Method

**Assertion (team writes):** _one sentence stating the method's key design choice (e.g. the
review gate, or the determinism guarantee)._

- [ ] Bullet: pipeline stages in one line each (parse → label → generate → review → build →
      check), each with its owning module
- [ ] Bullet: the review gate rule — unreviewed AI content is never delivered silently
      (`review_status`, the DRAFT/MOCK banners)
- [ ] Bullet: the determinism guarantee (same bank+labels+config+seed+persona+region ⇒
      byte-identical output) and why that matters for reproducibility and grading
- [ ] Bullet: what ran live vs. mock for this alpha (team states explicitly: provider used,
      `--allow-spend` or not, cost incurred if any — pull from `budget/ledger/`)

**Evidence graphic:** a condensed version of `docs/PSEUDOCODE.md`'s review-gate rule box, or a
small flow of `original → variant (unreviewed) → SME batch → approved/revise/rejected → build`
— shows the *mechanism*, not just the claim, that nothing ships unreviewed by default.

---

## Slide 3 — Results (expected vs. actual)

**Assertion (team writes):** _one sentence stating the single most important result, chosen
and written by the team from the measured numbers below — this file names the SHAPE of that
sentence, not an example of its wording (F8, policy, MAJOR fix round: a drafted example
sentence here is Draft Content, same as writing the real one)._

- [ ] Table or paired bars, **expected vs. `<measured>`**, for each of:
  - bank answer-position distribution: 100% A (as supplied) → post-shuffle max share
    `<measured>` (expect ≤30% per R-06; n=100 case expects ~25/25/25/25)
  - dimension distribution: expected 41/18/11/10/10/10 (Mindsets/Disciplines/Systems/
    Cultures/Technologies/Practices) → measured `<measured>` (R-07, INFO status — sponsor
    already accepted this distribution 2026-09-14, not a target to hit)
  - hint-link provider share: expected 32 coursera.org / 37 total URLs / 1 each for the other
    five providers (F8, policy, MINOR fix round: corrected from "four" — `inspect`'s own output
    and spec §1 both show five other providers, 32+5=37) → measured `<measured>` (R-04 — expect
    FAIL on the bank as supplied; report the honest number, do not round it away)
  - Flesch-Kincaid grade baseline over the bank's own stem+options+hint → `<measured>` (R-13;
    expect this to exceed grade 10, i.e. the baseline itself fails the ≤10 target — that is the
    point of reporting a *baseline*)
  - R-05 differences: count of qids whose stem or resource_url differs ≥20 across persona
    pairs → `<measured>`
  - determinism: two in-memory builds of the same inputs → `<measured>` hash equality
    (expect: identical; this is a binary pass/fail, not a number to range-check)
  - variants generated vs. approved: `<measured>` generated / `<measured>` approved (pull from
    `review.py: kpi()` — expect low/zero approved if no SME review has happened yet; report
    that honestly, it is not a failure of the prototype)
  - KPI: scenario-personalization coverage `<measured>`, regional coverage `<measured>`,
    R-11 departures `<measured>` (from `review.py: kpi()` on whatever `review/log.csv` exists
    at demo time — if empty, state explicitly "0.0, review not yet started" rather than
    omitting the row)

**Evidence graphic:** one table (expected column, measured column, status PASS/FAIL/INFO
pulled verbatim from `checks/report.json`) — this is the slide where the graphic *is* the
evidence; keep it to the rows above, do not add unmeasured rows.

---

## Slide 4 — Lessons learned / future impact

**Assertion (team writes):** _one sentence on what the alpha taught the team that changes the
plan for v1 (e.g. about the bank's real distribution, about the review-gate's cost, about what
"planned" techniques turned out to need first)._

- [ ] Bullet: biggest surprise from the measured baseline, picked and written by the team from
      Slide 3's own numbers (F8, policy, MAJOR fix round: this line previously named a specific
      likely answer — "the R-04 provider concentration or the FK grade baseline" — which is a
      conclusion drawn from the data, not a placeholder; the team draws it)
- [ ] Bullet: what moved from "planned" to "needed now" because of this measurement (e.g.
      `hint_personalize`, `answer_explanation` — check `techniques.json` status field)
- [ ] Bullet: what the review-gate cost in practice (SME hours per batch, or "not yet staffed"
      if true — report honestly)
- [ ] Bullet: one concrete next step for v1, tied to a specific R-xx requirement

**Evidence graphic (optional 5th slide, or merge into slide 4):** a simple before/after or
"planned → promoted" diagram — e.g. two columns (alpha scope | v1 scope) with arrows for the
items the team is promoting, sourced from `techniques.json`'s `status` field.

---

## Per-slide "what the evidence graphic is" quick reference

| Slide | Graphic | Source |
|---|---|---|
| 1. Purpose | Simplified system block diagram | `docs/block-diagram.svg` |
| 2. Method | Review-gate mechanism flow | `docs/PSEUDOCODE.md` §11 gate rule |
| 3. Results | Expected-vs-measured table, PASS/FAIL/INFO | `checks/report.json` + `review.py: kpi()` |
| 4. Lessons learned | Planned→v1 promotion diagram (optional) | `techniques.json` status field |

**Reminder:** every `<measured>` value must come from an actual run (`python -m personalize
check`, `python -m personalize kpi`) against the sample or sponsor bank at demo time — this
outline fixes the *shape* of the evidence, not its values.
