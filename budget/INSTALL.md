> **Superseded for the team's budget ask.** This page is Gui's optional personal
> token meter, not what the SOW's $950 ceiling is tracked against. For the
> team's cash spend tracker, see `budget/INSTALL-api.md`.

# Reporting your AI usage — 20 seconds, or 1 command

Our Statement of Work commits the Treasurer to reporting what the project spends on AI.
This is how that number gets collected. **You can do it without installing anything.**

---

## What we do NOT ask for

Before anything else, because it is the fair question:

- ❌ your prompts or your conversations
- ❌ your files, your code, or anything you asked an AI to do
- ❌ your account, your password, or your billing page
- ❌ a screenshot of anything

The script reads six fields and nothing else: token counts, the model name, the working
directory, the git branch, the timestamp, and the session title. **It cannot read
conversation content, and it never sends anything anywhere** — it writes one JSON file that
you look at before you share it.

---

## Option A — 20 seconds, no install

Post one line in the team chat, or add it to `budget/ledger/self-report.md`:

```
LEDGER <your-name> <week> <tool> <tokens-or-unknown> limit:<yes/no>
```

Real examples:

```
LEDGER Michael 2026-W37 cursor+claude unknown limit:no
LEDGER Ittehad 2026-W37 claude-code 41.2M limit:yes-weekly-thursday
```

**`unknown` is a legal value.** If you have no idea how many tokens you used, say `unknown`
— that still counts as *reporting*, which is what the coverage line measures. A row you
could not fill in is infinitely better than no row.

`limit:` is the one thing **only you can report**: whether you hit a usage cap or rate limit
that week. It is not written to any file on any machine. If you do not say it, it does not
exist.

---

## Option B — one command, still no install (Claude Code users)

From this repo:

```bash
python budget/token_ledger.py init --member <your-name> --path "Capstone"
python budget/token_ledger.py report
```

The first command writes a local config. The second prints what you spent. When it looks
right, export it and commit:

```bash
python budget/token_ledger.py report --json --out budget/ledger/<your-name>.json
```

Nothing else. Requires Python 3.9+ and nothing from pip.

### If most of your sessions come out "unclassified"

That is expected — Claude Code records the folder you launched from, which is often not the
project folder. List your sessions by name and claim the ones that were capstone work:

```bash
python budget/token_ledger.py sessions --grep capstone
python budget/token_ledger.py claim --matching capstone capstone
```

Check the list first — a substring match over-matches. Wrongly caught something? Exclude it:

```bash
python budget/token_ledger.py claim <session-id> excluded
```

---

## Not on Claude Code?

Cursor, claude.ai, ChatGPT and Gemini do not publish token counts, so **nothing can measure
them automatically** — not this tool, not any tool. Use Option A and report in whatever unit
you actually have (sessions, messages, minutes). Those are recorded as *declared units* and
are never converted into tokens or dollars, because that conversion would be invented.

---

## What happens if you do nothing

You appear in the report as **`absent` for that week — not as zero.** Nobody guesses a number
on your behalf, and the weekly report says how many of us reported before it says any total.

That is the whole point of the design: a number that quietly treats "did not report" as
"spent nothing" is wrong in the direction that feels fine.

---

## Where this goes

Into the Weekly Status Update every Sunday, which the sponsor and the instructor read.

Questions → Gui (Treasurer).
