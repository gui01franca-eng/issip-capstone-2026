# The personalization agent

`python -m personalize agent` uses Claude to personalize every question in the study guide. It drafts
each version, checks it, has a second Claude call review it, and fixes what fails. Everything it
writes is a draft: an ISSIP expert still reviews it (R-08, R-09).

## What it does for each question

| Step | What happens | Model call? |
|---|---|---|
| 1. Plain | Rewrites the question, options and hint at grade 12 or below, keeping the links and the correct letter. Classifies the question as **scenario** (the setting can change) or **fact** (the answer is a fact). | Yes |
| 2. Versions | **Scenario**: 9 rewrites, one per sector (industry, academia, government) × career stage (early, mid, late). **Fact**: 9 workplace lead-ins placed before the unchanged question. **Cultures** questions also get regional versions, but only where a real local example keeps the answer true. | Yes |
| 3. Check | Script checks on every draft, with no AI involved: the correct option is word for word the same (R-11); grade 12 or below by all three of the team's methods (R-13); links kept; the question actually changed; the answer is not given away; a lead-in uses no words from the correct option. | No |
| 4. Critique | A second Claude call reviews each draft the way a strict expert would: is the marked answer still the only right one, does it test the same skill, is the setting realistic? Turn it off with `--no-critic`. | Yes |
| 5. Fix | Drafts that fail step 3 or 4 go back to Claude with the exact reasons. This repeats up to `--max-attempts` times (default 3). | Yes |

Anything still failing after that is left out of the branches (the plain version is used instead) and
listed under "Needs a human" in `summary.md`.

## Outputs (in `--out`, default `personalize/out/agent-run`, which git ignores)

| File | What it is | Contains ISSIP text? |
|---|---|---|
| `versions.json` | Every question and version, in the same format as the draft-2 `issip-all-versions.json`, so the review page and the branch builder can read it | Yes, keep it out of git |
| `questions/QNNN.json` | One result per question. A rerun skips these, so an interrupted run picks up where it stopped (`--redo` to start over) | Yes |
| `provenance.jsonl` | R-10 record for each drafted item: question, version, text fingerprint, model, prompt version, attempts, critic verdict, operator, review status | No |
| `calls.jsonl` | One line per model call: step, tokens, estimated cost | No |
| `summary.md` | Counts, the questions that need a human, tokens and estimated cost | No |

## How to run it (Windows, from the repo folder)

1. **Install once:** `.venv\Scripts\python.exe -m pip install -r requirements.txt`
2. **See the plan and the cost first.** Nothing is called:
   ```
   .venv\Scripts\python.exe -m personalize agent --base <one beta branch file> --dry-run
   ```
   `--base` is any one of the 54 beta-2 branch files from the `sponsor-content` branch, e.g.
   `beta\site\data\branches\industry_mid_western.json`. In beta-2, every branch holds ISSIP's original text.
3. **Test the whole pipeline for free** with the mock provider. Its text is placeholder only:
   ```
   .venv\Scripts\python.exe -m personalize agent --base <file> --only Q001,Q022,Q032
   ```
4. **Run it for real with the team key.** Follow `budget/INSTALL-api.md`: run `spend.py init` once, then
   set the key in this terminal only (`$env:ISSIP_ANTHROPIC_API_KEY = "..."` in PowerShell). Start
   with the three pilot questions:
   ```
   .venv\Scripts\python.exe -m personalize agent --base <file> --provider anthropic --allow-spend --only Q001,Q022,Q032 --operator "Your Name"
   ```
   Read `summary.md` and the versions. Then drop `--only` to run all 100.
5. **Build the 54 site files** from the run, then check them with Gui's scripts:
   ```
   .venv\Scripts\python.exe -m personalize agent-branches --versions personalize\out\agent-run\versions.json --template beta\site\data\branches
   node beta\site\tools\validate-branches.mjs        (from beta\site, after copying the files into data\branches)
   .venv\Scripts\python.exe beta\check_site_branches.py personalize\out\agent-branches <bank.csv>
   ```

## Cost

`--dry-run` estimates the cost from `budget/prices.json`. For all 100 questions with the critic on, it
estimates about 400 calls. At list prices that comes to roughly $24 on Claude Fable 5.1 (the default),
$9.50 on Opus 5.5, $4.70 on Sonnet 5 and $2.40 on Haiku 4.5. These are estimates; the real spend is
logged per call in the Treasurer's ledger. Choose the model with `--model`. The three pilot questions
cost about a dollar on Fable 5.1.

## Settings

`--model` · `--max-attempts N` · `--no-critic` · `--workers N` (parallel questions, default 4) · `--only Q001,Q002` ·
`--redo` · `--run-id` · `--operator`

## Known limits

- The agent cannot browse the web. Every regional example carries a "Fact-check" note, and a reviewer must confirm it.
- It does not add new Coursera links. The 69 links added in draft-2 were chosen by hand (see `beta/draft1/`).
- Checks catch measurable problems. Whether the answer is still the only right one is judged by the critic and then by the human expert; the agent never marks anything reviewed.
