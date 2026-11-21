# ISSIP study-guide personalization

Penn State EDSGN 460W capstone, Fall 2026, Team ISSIP, for the International Society of Service Innovation Professionals (ISSIP).

This repository holds the software and the records behind a personalized version of ISSIP's 100-question certification study guide: every question rewritten in plain language and adapted to the candidate's sector (industry, academia, government), career stage (early, mid, late) and, for the cultures questions, region. A small candidate site asks three questions and serves the matching set of 100.

**Status on 2026-11-20.** The personalized versions are drafts. Five ISSIP reviewers decided all 1,041 review items (837 approved, 152 revise, 52 rejected). The team then rewrote 277 versions, withdrew 14 and made 12 hints plainer; those changed versions have not had a second review. No AI runs when a candidate uses the site.

## Two branches, on purpose

| Branch | Holds | ISSIP's question text |
|---|---|---|
| `master` | code, checks, documents | in four files: two screenshots and the two files of the Beta Prototype Report V01 (see below) |
| `sponsor-content` | the 54 question files, the 54 sets as CSV and HTML with their README and generator (`beta/draft1/sets/`), the table of every version, the review page, the list for ISSIP's second review (`beta/draft1/re-review-2026-11-13.xlsx`), the one-file study guide | yes: it stays on this private repository only |

Never merge `sponsor-content` into `master`, and never open a pull request from it.

The text and Office files on `master` share no run of eight words with ISSIP's question bank. Four files do show one question and its four options: `beta/screens/screen3-question-screen.png`, `beta/screens/fig2-beta-site-screens.png`, and both files of the Beta Prototype Report V01 in `beta/deliverables/`. The `.docx` embeds `fig2-beta-site-screens.png` as `word/media/image2.png` (same sha256); the `.pdf` shows the same screenshot, rescaled, as an image on page 9. The history also holds ISSIP's text: commit 7e2b77a added two records under `beta/results/` with ISSIP's original wording of questions 30 to 39, and a later commit (aa65331) trimmed them. The repository must stay private.

## Try the study guide

On `sponsor-content`: `prototype/ISSIP Study Guide (open me).html`. Save it and open it in a browser. It needs no install; accounts and answers stay in that browser.

## Where things are on `master`

| Path | What it is |
|---|---|
| `personalize/` | the question-set generator: labels, techniques, the review gate, checks, exports, and the personalization agent (`docs/AGENT.md`) |
| `beta/site/` | the candidate site: static pages, a demo mode that keeps data in the browser, and a Firebase option that is included but not configured |
| `beta/draft1/` | how the personalized set was built: the build script, the lead-ins, the provenance log (1,344 records: which tool, model, prompt and operator produced each version), the prompt record and the check report |
| `beta/results/`, `beta/deliverables/` | the beta test records, the Beta Prototype Report and the requirements table |
| `docs/` | the agent's description, the specification and the block diagram |
| `budget/` | the spend tracker behind the budget requirement (nothing was spent) |
| `tests/` | the test suite |
| `AI-USE.md` | what was made with AI assistance, with which tool, by whom and when |

## Run the checks

On Windows, from the repository root:

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pytest -q
```

On `master` alone this gives 868 passed, 3 skipped. The three skipped tests need the 54 branch files or ISSIP's `input.csv`.

To fetch the 54 files from `sponsor-content` (collaborators only):

```
git fetch origin sponsor-content
git restore --source=origin/sponsor-content --worktree -- beta/site/data/branches
```

They land in ignored paths (`beta/.gitignore`), so `git status` stays clean. The tests that need ISSIP's `input.csv` read its path from the environment variable `ISSIP_BANK` (`tests/test_site_export.py`). With the 54 files restored and `ISSIP_BANK` set, all 871 tests pass.

`beta/check_site_branches.py` needs `PYTHONUTF8=1` on Windows. Without it the script stops with a `UnicodeEncodeError` when its output is piped or redirected.

```
$env:PYTHONUTF8 = "1"
$env:ISSIP_BANK = "<path>\input.csv"
.venv\Scripts\python.exe beta\check_site_branches.py beta\site\data\branches $env:ISSIP_BANK
```

## Not done

- ISSIP's second look at the changed versions. The list, with a column for the decision, is `beta/draft1/re-review-2026-11-13.xlsx` on `sponsor-content`.
- Hosting. The site runs from a file or a local server; nothing is deployed.
- The limit of 20 percent of links from one website (R-04) is not met: in each of the 54 sets, 100 of the 105 links in the hints are on Coursera.
- Reading level (R-13). The Statement of Work's figure is grade 10 and the generator's own check uses it; the delivered sets are checked against grade 12. 3,077 of the 5,400 served questions are above grade 10; none is above grade 12 by the check script's scoring. With links removed, one hint, question 23's, is above grade 12 (20.2); with links left in, the hints of 23 questions are above grade 12.
- The final version of the styling code behind `prototype/ISSIP Study Guide (open me).html` is not in this repository. Branch `style-changes` (commit 857a7f8, 2026-10-27) holds an earlier version: 345 of the 350 non-blank lines of its stylesheet `beta/site/css/styles.css` appear as lines in the prototype's CSS. The README beside the prototype file names commit 3fdf8d7 on branch `ittehad/issip-style-prototype`; that commit is not in this repository's history.
- The personalization agent has not been run on the live model. Its own estimate is about $24 for all 100 questions.

## Team

Samridhi Vasundhara (Team Lead), Michael Finn (Program Manager), Guilherme Franca (Treasurer), Ittehad Hasnat Sian (Systems Engineer). Faculty advisor: Steven Landry. ISSIP: Jim Spohrer (Sponsor), Haroon Abbu (Mentor).
