# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).

# Open questions — narrower readings taken where SPEC-personalize.md was silent

Per the spec's own instruction ("implement the narrower reading and note it here").
Each item is a place the implementer chose a specific behavior where the spec
described the shape of a thing but not every edge case.

1. **`run_checks` signature.** The spec writes `run_checks(bank, labels, sets, resources)
   -> Report`. R-20 needs a second in-memory build to compare bytes against, and that
   rebuild needs the bank/labels/variants/config the `check` CLI command loads — not
   `checks.py` itself. Implemented as `run_checks(bank, labels, sets, resources, *,
   determinism: Optional[Dict[str, bool]] = None)`; `cli.cmd_check` computes
   `determinism` by rebuilding one representative set twice and comparing CSV bytes.
   With no `determinism` argument, R-20 reports `NA`, not a guess.

2. **R-03/R-19 file-existence checks.** `checks.py`'s `run_checks` takes already-loaded
   `OrderedSet`-shaped data, not file paths, so it verifies "100 questions were built for
   each persona" from the data it was handed rather than independently re-checking that
   `questions.csv` and `study-guide.html` exist on disk for every set. `cli.cmd_build`
   always writes both together, so in practice the two never diverge, but a `sets` dict
   assembled by hand (as a test might do) would not be caught missing a file by this
   check. R-19 (opens in spreadsheet software) is not an automated check at all — it is
   satisfied structurally (UTF-8 BOM, CRLF) but verified by actually opening a file in
   Excel, not by this suite, per SPEC-personalize.md section 10's own check list, which
   does not include R-19.

3. **`resource_match` always runs.** Section 6 lists `resource_match` as a selectable
   technique, but section 6 also fixes the pipeline order as "variants join ->
   resource_match -> ...", treating it as a pipeline stage. Implemented as: resource
   resolution (catalog match, else the hint's own link) always runs for every build,
   regardless of whether `resource_match` appears in `--techniques`; it is unconditional
   infrastructure, not a toggle. With the shipped empty catalog this makes no visible
   difference to output, only to the `techniques_applied` list in `manifest.json`.

4. **`dimension_blocks` with no persona (survey routed to `needs_human`).** The
   registry's `dimension_order` is keyed by persona; `techniques.apply_dimension_blocks`
   falls back to the `"industry"` ordering when `placement.persona` is `None` or not a
   recognized key, rather than refusing to build. A `None`-persona build is not
   something the CLI's `build` command can even reach today (it takes `--persona` as a
   required string), so this only matters if `techniques.py` is called directly with a
   placement that came from `survey.place()` on a `needs_human=True` answer set.

5. **R-05's comparison basis.** "Any two question sets from different personas shall
   differ in at least 20" is computed per **region held constant** (comparing
   `industry/western` to `academia/western`, not `industry/western` to
   `academia/east_asia`), because region-driven differences (Cultures questions only)
   are a separate, independent axis from persona-driven differences (SOW's own R-21
   note: "the two axes are kept independent"). Conflating them would let region
   differences pad a persona-difference count that should reflect scenario rewriting
   alone.

6. **R-11 "departures" count is per set-occurrence, not per unique question.** If the
   same departed variant is adopted into more than one built set (e.g. the same
   persona variant appears in both `industry/western` and `industry/east_asia` because
   the question is not a Cultures question and both sets reuse the one cached persona
   variant), `checks.py`'s R-11 count increases once per set it appears in. This is
   called out explicitly in the check's own `detail` string rather than silently
   deduplicated, since an undercount here would hide exactly the kind of drift R-11
   exists to surface.

7. **`dimension_blocks`'s placeholder ordering.** `techniques.json`'s
   `dimension_order` values are exactly the three orderings
   SPEC-personalize.md section 6 wrote out, carried over verbatim and marked in the
   registry as "a placeholder ordering the team sets; not sourced from the SOW" — no
   independent ordering was invented.

8. **CallMeta carries a `flags` field beyond the spec's listed fields.** Section 7
   lists CallMeta's fields without `flags`, but also directs that a fallback-retry
   "record `flags=["fallbacks_unsupported"]`" somewhere. Added as an extra dataclass
   field (default `[]`) rather than inventing a second return value, and copied through
   to the provenance record's own `flags` field (which the spec does list).

10. **Amendment A's "Western = Europe + North America" vs. SOW R-21's "Europe, North
    America, and Oceania" (F8, 2026-09-30 fix round).** Amendment A's own wording
    narrows the Western region to two sub-regions; the SOW text R-21 quotes (and this
    package's pre-Amendment `regions.json` label) names three, including Oceania.
    `regions.json` keeps the broader SOW label rather than silently dropping Oceania
    from the Western region's scope — narrowing a delivery region is not a call this
    code should make on an ambiguous instruction. Flagging for the sponsor/team to
    resolve explicitly, not resolved here.

11. **Registry `requires_sme_review`/`c1_line` fields are not yet mechanically
    enforced by `build`/`generate` (F17, 2026-09-30 fix round).** The three `planned`
    LLM entries (`hint_personalize`, `answer_explanation`, `interview_prep_pack`) now
    correctly carry `requires_sme_review: true` and a `c1_line` in `techniques.json`,
    closing the traceability gap the finding caught. No code path reads those fields
    to gate a build, but none of the three techniques is implemented (`status:
    "planned"`) — there is no actual delivery route for their output today, so there
    is nothing live for an enforcement gate to catch. Wiring `build`/`generate` to
    read the registry generically (rather than the per-technique checks this package
    already has for `scenario_reset`/`regional_variant`) is deferred to when one of
    these techniques moves from `planned` to `alpha`.

12. **MockProvider's task-vs-schema dispatch.** `variants.py` passes the C-1 spend-task
   slug (`"e2e"` for `scenario_reset`, `"regional"` for `regional_variant` — the actual
   budget line, per `techniques.json`'s `c1_line`) as `task` to `generate_json`, not the
   technique id. `MockProvider` therefore dispatches on the JSON **schema's property
   set** first (does it ask for `adaptable`, `difficulty`, or `stem`?) and only falls
   back to literal `task` values (`"label"`, `"scenario_reset"`, `"regional_variant"`)
   for direct unit-test calls that pass an empty schema. This keeps the spend ledger's
   task slugs exactly matching `spend_budget.json`'s C-1 lines while still letting
   `MockProvider` produce the right shape of mock content.
