# API spend logging — read this once

**If you never call the Anthropic API with the team key, you have nothing to do.**
This applies only when your code calls `client.messages.create(...)` (or a batch)
with the team's `ISSIP_ANTHROPIC_API_KEY`. Claude.ai, Claude Code, or your own
personal key need nothing from this file. One exception: if you ever pay for API
calls for this project out of your own pocket, tell Gui. That is cash spent on
the project, and it goes in the budget.

The tool tracks cash against the SOW's $950 ceiling. Every call on the team key
must be logged so Gui (Treasurer) can report actual spend weekly.

## 1. One-time setup

Clone/pull `09 Repo`, then register yourself once from `budget/`.

macOS: `cd "09 Repo/budget"` then `python3 spend.py init --member <your-roster-id>`
Windows: `cd "09 Repo\budget"` then `py spend.py init --member <your-roster-id>`

`<your-roster-id>` is one of: `samridhi`, `michael`, `ittehad` (Gui is `gui`). This
writes a gitignored `spend.local.json` next to `spend.py` — never commit it.

## 2. The team API key

Gui invites you to the team's Anthropic Console workspace once credit is bought;
create your own key there, named `issip-<your-roster-id>`. Never share it, and
never paste it into chat, email or a file in the repo.

The key lives **only** in the `ISSIP_ANTHROPIC_API_KEY` env var, set fresh **per
terminal session** — never with `setx`, never a permanent shell-profile export,
and never named `ANTHROPIC_API_KEY`. Claude Code reads `ANTHROPIC_API_KEY`
directly; naming the team key that would silently bill your coding sessions to
the team's shared credit.

macOS/Linux: `export ISSIP_ANTHROPIC_API_KEY="paste-the-team-key-here"`
Windows (PowerShell): `$env:ISSIP_ANTHROPIC_API_KEY = "paste-the-team-key-here"`

Pass it explicitly — never rely on the SDK's default env lookup:
```python
import os, anthropic
client = anthropic.Anthropic(api_key=os.environ["ISSIP_ANTHROPIC_API_KEY"])
```
Never commit the key, a `.env` file, or a notebook cell/output showing it.

## 3. Logging every call

Two lines added to what you already have. `spend_log.log_call` never raises — it
will not crash your run.

Your script can live anywhere; point Python at `budget/` once, at the top:
```python
import sys
sys.path.insert(0, r"C:\path\to\09 Repo\budget")   # macOS: "/path/to/09 Repo/budget"
import spend_log
```

**Plain create:**
```python
import spend_log
resp = client.messages.create(model="claude-fable-5-1", ...)
spend_log.log_call(resp, task="e2e", run_id="run-012")
```

**Streaming:**
```python
with client.messages.stream(model="claude-fable-5-1", ...) as stream:
    for text in stream.text_stream:
        ...
    final = stream.get_final_message()
spend_log.log_call(final, task="e2e")
```

**Tool-runner loop — log every turn, not just the last:**
```python
for turn in range(max_turns):
    resp = client.messages.create(model="claude-fable-5-1", ...)
    spend_log.log_call(resp, task="build", run_id=f"run-{n}")
    if resp.stop_reason != "tool_use":
        break
    # ... run tools, append tool_result, continue the loop ...
```

**Batches — once, after the batch finishes:**
```python
spend_log.log_batch(client, batch_id, task="qa")
```

`task` is the slug below; `run_id` is optional, for grouping retries of one run.
Any value is safe to pass — a string, an int, a notebook loop counter from
numpy, even a UUID or a timestamp: `log_call` never drops the call because of
it (a non-string/int value is simply stored as text).

## 4. Task slugs

| slug | line |
|---|---|
| `label` | Label 100 questions: T6 dimension, adaptable vs fixed |
| `difficulty` | AI difficulty rating for all 100 questions |
| `techniques` | Generate/critique 10 personalization techniques |
| `examples` | Example questions per technique |
| `tuning` | Prompt engineering/tuning for the live generator |
| `e2e` | End-to-end generation runs during build/tuning |
| `baseline` | Baseline the 3 reference persona guides |
| `qa` | QA sweeps: answer-key integrity, competency drift |
| `regional` | Regional variants of the cultures questions |
| `build` | Survey site and generator build assistance |
| `writing` | Whitepaper and Final Report drafting support |
| `other` | Anything outside the 11 lines (setup/smoke/exploration/debug) — still logged, still counts against the ceiling |

## 5. Not Python? JavaScript/TypeScript

Append the same schema to `ledger/api/<your-id>.jsonl`, from `message.usage`:
```javascript
const fs = require("fs");
const u = message.usage, cc = u.cache_creation;   // no TTL split -> price as 1h, flag it
const split = cc && (cc.ephemeral_5m_input_tokens != null || cc.ephemeral_1h_input_tokens != null);
const line = {
  schema: 1, id: message.id, ts: new Date().toISOString(),
  logged_at: new Date().toISOString(), member: "<your-roster-id>",
  provider: "anthropic", model: message.model, task: "e2e", run_id: null,
  service_tier: message.usage.service_tier ?? null,
  input_tokens: message.usage.input_tokens ?? 0,
  output_tokens: message.usage.output_tokens ?? 0,
  cache_write_5m: split ? (cc.ephemeral_5m_input_tokens ?? 0) : 0,
  cache_write_1h: split ? (cc.ephemeral_1h_input_tokens ?? 0) : (u.cache_creation_input_tokens ?? 0),
  cache_read: message.usage.cache_read_input_tokens ?? 0,
  web_search_requests: message.usage.server_tool_use?.web_search_requests ?? 0,
  stop_reason: message.stop_reason ?? null, stop_category: null,
  iterations_raw: null, source: "sdk",
  flags: (!split && u.cache_creation_input_tokens) ? ["cache_split_assumed"] : [],
};
// use the absolute path: a relative one writes wherever your script happens to run
fs.appendFileSync("/path/to/09 Repo/budget/ledger/api/<your-id>.jsonl", JSON.stringify(line) + "\n");
```

## 6. Weekly routine

Commit and push your `ledger/api/<your-id>.jsonl` by **Saturday 23:59 ET**. Gui
reports cumulative spend Sunday from what is pushed. Logged nothing that week?
Nothing to push — you show as `ABSENT`, which is expected if you made no calls.

## 7. What this tool never stores

No prompt text, no response content, no API keys — only an id, timestamp, model
name, token counts, and control-flow fields (`stop_reason`, `service_tier`,
flags). Never commit a real key, a `.env` file, or a notebook output cell that
shows one — `spend.py check` scans tracked/staged files for a key-shaped string
and fails the build if it finds one.
