# Attribution for the prompt templates in this directory

**Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from
a spec written by Claude Fable 5.1) on 2026-09-30 at the direction of Guilherme Franca
(Treasurer). See `AI-USE.md` (repo root) for the full attribution record and the course
GenAI-policy note.**

## Why these five files carry NO inline attribution comment

Every other source file in this repo opens with the standard attribution header (see
`AI-USE.md` section 0 for the exact wording). The five files in this directory do not,
and that is deliberate, not an oversight:

- `system_v1.txt`, `scenario_reset_v1.txt`, `regional_variant_v1.txt`, `label_v1.txt`,
  `difficulty_v1.txt`

are not source code read by a developer — `personalize/llm.py`'s `render_prompt()` reads
each file's **entire byte content, verbatim**, and sends it as the literal system or user
turn of a live Anthropic API call (`personalize/variants.py`, `personalize/labels.py`). A
`#`-style comment block prepended to any of these would not document the file — it would
become part of the actual prompt text sent to the model on every single call, for as long
as the file exists:

- On `system_v1.txt` specifically, it would also change the content of the
  `cache_control: ephemeral` prefix the spec marks as stable — altering it on every edit
  defeats the point of marking it cacheable, and silently changes what the model is told
  on every call without a corresponding `_PROMPT_VERSION` bump being obviously motivated
  by the change (the version bump mechanism exists precisely so a REAL content change is
  traceable in provenance; a header comment is not that kind of change and should not
  consume it).
- A reviewer reading `review/batches/<qid>.md` would also see the attribution text itself
  quoted back as part of "what the model was told," which is confusing noise in a document
  whose whole job is showing a SME the model's actual input/output.

So the attribution for these five files lives here, in this companion file, instead of
inline. This file is **not** read by `render_prompt()` and is never sent to the model —
confirmed by grep: nothing in `personalize/*.py` references `ATTRIBUTION.md`.

## Prior fix-round defect (R2, policy, 2026-09-30, round-2)

The first `AI-USE.md` revision claimed attribution "now added or corrected" to "the five
`personalize/prompts/*.txt` templates" without actually adding anything, and without this
file existing yet — a verifier's re-measurement found 0 hits for "Anthropic" or "AI-USE" in
any of the five files, which was true and remains true (by design, per above). This file
is the correction: the claim in `AI-USE.md` now points here instead of asserting an inline
header that would have been the wrong fix.
