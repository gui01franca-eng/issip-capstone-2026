# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).

# System Block Diagram — `personalize`

This diagram is the system-level view of the alpha prototype: the sponsor's item bank goes
in on the left, a study-guide set (CSV + HTML, review-gated) comes out on the right. The
survey/placement path and the Treasurer's spend tracker are drawn as side blocks because they
feed or watch the main pipeline without being part of it.

Read alongside `docs/PSEUDOCODE.md` (module-by-module detail) and the SOW requirement map in
`personalize/README.md`.

## Main pipeline + side blocks

```mermaid
flowchart LR
    subgraph INPUT["Sponsor input"]
        CSV["input.csv\n(sponsor item bank,\nREAD-ONLY, never committed)"]
    end

    CSV -- "raw CSV bytes" --> PARSER["bank.py\nparse + normalize\n(Culture→Cultures,\nblank-row blocks)"]
    PARSER -- "Bank\n(Question tuple, bank_sha)" --> LABELS["labels.py\nR-01 dimension map\nR-02 adaptable/difficulty\n(heuristic | LLM provider)"]

    LABELS -- "labels.csv\n(labels_sha)" --> GEN["variants.py + llm.py\nvariants generator (LLM)\nscenario_reset: persona reset\nregional_variant: 6 regions\nspend_log.log_call on every call"]
    PARSER -- "Bank" --> GEN
    GEN -- "variant JSON\n+ prompt_sha256" --> PROV["provenance.py\nR-10 log.jsonl\n(prompt template, model,\ntokens — no content text)"]
    GEN -- "variants/<axis>/<key>/<qid>.json" --> BATCH["review.py\nR-08 batches\n(original + variants,\nreview/batches/<qid>.md)"]

    BATCH -- "rating-sheet.csv" --> RLOG["review/log.csv\nR-09 SME outcomes\n(approved|revise|rejected)"]
    RLOG -- "review_status per\n(qid,axis,key)" --> GATE{{"Review gate\nbuild uses only\napproved variants\nunless --include-unreviewed"}}
    PROV -. "provenance_id join" .-> GATE

    GATE -- "approved OrderedSet\n(or DRAFT-banner set)" --> TECH["techniques.py\nresource_match (R-04)\ndimension_blocks | difficulty_ramp\nshuffle: answer-position\nbalance (R-06)"]
    LABELS -- "labels" --> TECH

    TECH -- "OrderedSet\n(SetItem per question,\nposition, letter map)" --> EXPORT["export.py\nwrite_csv + write_html\nanswer-key.csv separated\nmanifest.json (R-20 content_sha)"]

    EXPORT -- "questions.csv,\nstudy-guide.html,\nanswer-key.csv,\nmanifest.json" --> OUT["out/<persona>/<career>/<region>/\n(54 sets for --all, Amendment A)"]

    OUT -- "sets dict\nkeyed by placement_key" --> CHECKS["checks.py\nR-05/06/07/12/13/16/20\nverification suite"]
    LABELS -- "labels" --> CHECKS
    PARSER -- "Bank" --> CHECKS
    CHECKS -- "report.json / report.md" --> KPIOUT["PDR evidence:\nexpected vs <measured>"]
    RLOG -- "log" --> KPI["review.py: kpi()\nscenario + regional\ncoverage, R-11 departures"]
    GEN -- "variants" --> KPI
    KPI --> KPIOUT

    subgraph SURVEY["Placement path (side block)"]
        SQ["survey/questions.json\n(≤10 items, no PII)"] --> PLACE["survey.py\ndeterministic placement:\npersona = f(s1,s2),\nregion = s3"]
        PLACE -- "Placement\n(persona, region,\nneeds_human?)" --> SETSEL["build --persona X\n--region Y\n(set selection)"]
    end
    SETSEL -. "placement_key()" .-> GATE

    subgraph TREASURER["Treasurer's spend tracker (side block)"]
        BUDGET["budget/spend_budget.json\n(ceiling, task slugs)"] -. "ceiling line +\nPRE-SIGNOFF check" .-> GEN
        SLOG["budget/spend_log.py\nlog_call / log_batch"] 
        LEDGER["budget/ledger/\npurchases.jsonl\n(signoff record)"] -. "signoff check" .-> BUDGET
    end
    GEN -- "every live call" --> SLOG
    GEN -- "CallMeta\n(no prompt text)" --> SLOG

    style GATE fill:#fff3cd,stroke:#b8860b,stroke-width:2px
    style CSV fill:#f8d7da,stroke:#842029,stroke-width:2px
    style OUT fill:#d1e7dd,stroke:#0f5132,stroke-width:2px
```

## Reading notes

- **Arrows carry the artifact**, not a generic "data flows here" — e.g. `bank_sha`,
  `labels.csv`, `variants/<axis>/<key>/<qid>.json`, `manifest.json`. Anyone re-implementing
  one module can see exactly what file or object the next module expects.
- **The review gate (diamond, amber)** is the one place unreviewed AI content is stopped by
  default. `build` reads past it only with `--include-unreviewed` (banner) or never for
  `source=mock` without `--allow-mock` (banner `MOCK`) — see spec section 0.
- **The sponsor's CSV (red block)** is read-only input; nothing downstream ever writes back
  to it, and no sponsor question text crosses into the repo, the report, or this diagram.
- **The output sets (green block)** are the deliverable: CSV + HTML + separated answer key +
  manifest, per persona x career-stage x region, 54 sets when `--all` is used (Amendment A,
  2026-09-30: this file previously said 18, from the pre-Amendment two-axis layout; corrected
  as part of the F14 policy fix round, same day as the amendment itself).
- **The survey/placement path** is drawn as a side block because it determines *which*
  `persona/region` cell of the output grid a given person is routed to — it does not touch
  bank parsing, labeling, generation, or review.
- **The Treasurer's spend tracker** is a side block that the generator calls into (every live
  API call, success or refusal) and that is PRINTED before a live call starts -- it does not gate or block the call
  (F14, policy, MINOR, 2026-09-30 fix round: this file previously said the tracker "gates
  whether a live call is allowed to start at all"; `cli._make_anthropic_provider` prints the
  ceiling line and the PRE-SIGNOFF line when no sign-off is on record, then PROCEEDS to
  construct `AnthropicProvider` regardless -- `--allow-spend` is the only gate, and it is the
  human decision per spec section 0. The tracker is a disclosure, not an enforcement point).
- **The checks block** reads from three places (bank, labels, output sets) rather than from
  one, because several checks (R-01, R-16) need to verify the output against the original
  bank/labels, not just inspect the output in isolation.
