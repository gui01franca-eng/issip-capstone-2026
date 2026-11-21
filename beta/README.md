# Beta prototype — generator + candidate site (2026-10-06)

The beta connects the question-set generator (`personalize/`) to the candidate site Ittehad built
for the PDR (`site/`, a copy of SharePoint `General/PDR/Survey Site`, 2026-10-02 version). A new
exporter (`personalize/site_export.py`) writes the generator's 54 sets as the site's branch files
with one balanced answer key for the whole bank, so every branch keeps the same correct letters.

AI-assisted: built and tested with Claude at Guilherme Franca's direction. See `../AI-USE.md`.

## What is here

| Folder / file | What it is |
|---|---|
| `site/` | the candidate site (demo backend). `js/config.js` carries the six T6 dimension labels instead of the placeholder tags. `data/branches/` is empty in git: see below. |
| `results/` | the test records the Beta report cites: browser tests (R-20, R-22), branch checks (R-01, R-03, R-05, R-06, R-11, R-12, R-13, R-16, R-20), validator output, the privacy audit, the R-21 cultures-question inspection, and the independent review ledger with its dispositions. |
| `deliverables/` | the Beta Prototype Report draft (docx + pdf) and the requirements table V2.1 (beta results, proposed test owners, proposed changes to R-05, R-11, R-21, R-22; R-13 changed by the team to grade 12 or below). |
| `figures/`, `screens/` | the report's figures and site screenshots (`make_figures.py` regenerates the charts). |
| `check_site_branches.py` | the branch checks; prints a markdown report. |
| `make_vcrm_v21.py`, `build_report.py`, `report_content.py` | build the requirements table and the report from the CoE template. |
| `wsu/update_gui_slides.py` | the WSU #6 slide 6 and 12 update (budget / program summary). |

## Get the 54 branch files

They carry the Sponsor's questions and answer key, so they are not on `master`. Two ways:

**Draft-2.1.** `sponsor-content` holds draft-2.1, the personalized set, not beta-2. Fetching (A) gives draft-2.1; regenerating (B) gives beta-2, and `beta/draft1/make_branches.py` turns beta-2 into draft-2 (see `beta/draft1/README.md`).

**A. Fetch them (collaborators of `gui01franca-eng/issip-capstone-2026` only).** The branch
`sponsor-content` of that repository holds the 54 files and a short README. From the repository root:

```
git fetch origin sponsor-content
git restore --source=origin/sponsor-content --worktree -- beta/site/data/branches
```

They land ignored by `.gitignore`, so they cannot be committed or pushed by accident.
(`git checkout -- …` would stage them; `git restore --worktree` leaves them untracked and ignored.)

**B. Regenerate them (about 30 seconds).** Download `input.csv` from the ISSIP Slack channel
`#2026-psu` (posted 2026-09-04), then from the repository root with Python 3.12 or later (standard library only):

```
python -m personalize label --bank <path>\input.csv --out beta\gen\labels.csv
python -m personalize build --bank <path>\input.csv --labels beta\gen\labels.csv --all --out beta\gen\sets
python -m personalize.site_export --sets beta\gen\sets --bank <path>\input.csv --labels beta\gen\labels.csv --out beta\site\data\branches --version beta-2
```

Each branch file records `generated.key_sha` (a digest of the answer key) and
`generated.key_inputs` (the bank file's hash, the exporter version and the seed). The key depends on
those three only, never on `labels.csv`, so the same bank file gives the same key (a re-saved
`input.csv` is a different file). The site ties a saved attempt to the `version` field, so the
exporter refuses to change the key under an unchanged `--version`: bump `--version`
(`--allow-key-change` only overrides the check against files already in `--out`).
`beta/site/data/KEYS.json` (tracked) registers the `key_sha` of every version exported so far
(beta-1, beta-2): the exporter refuses any other key under a registered version, whatever the output
folder, and registers a new version on its first export (`--no-register` skips that).

Then check and run the site:

```
cd beta\site
node tools\validate-branches.mjs        (Node 18+; expect 54 of 54 and 0 errors: no warnings on the draft-2.1 files from (A), 54 warnings for Q069 on the beta-2 files from (B))
python -m http.server 8765              then open http://localhost:8765
```

Demo logins are printed on the sign-in page. Nothing calls an AI model; nothing is spent.

## Re-run the checks

```
$env:PYTHONUTF8 = "1"      (Windows PowerShell; without it the script exits 1 with UnicodeEncodeError when its output is piped or redirected)
python beta\check_site_branches.py beta\site\data\branches <path>\input.csv
```
