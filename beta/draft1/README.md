# Personalized question set, draft-2 (2026-10-28)

Prepared by Ittehad Hasnat Sian with Claude (Anthropic). Configured model claude-opus-5-5, drafted in conversation, no API calls, $0.
**Status: draft. Nothing here is SME-approved yet (R-08, R-09).** Every question carries `review_status: "unreviewed"`.

## What changed from beta-2
- All 100 questions have a plain-language rewrite at US grade 12 or below (R-13). Meaning, names and answer letters are unchanged.
- All 100 questions are now personalized by sector × career stage, so any two personas see 100 differently worded questions:
  - The 49 workplace-scenario questions have 9 rewritten versions each (441).
  - The other 51 (the 45 fact questions, Q032 and Q035–Q039) have 9 workplace lead-ins each (459). A lead-in is a role and task for that sector and stage, placed before the plain-language question. Options, answer and hint are unchanged (`leadins.py`, prompt record #leadin).
- Q032 has 6 regional versions. Q035–Q039 have a regional version only where a well-known local example keeps the answer true (R-21, ISSIP ruling of 2026-10-08), which gives 10 regional versions in total.
- Every hint has a Coursera link. ISSIP's 33 original links are kept, and 69 questions gained one.
- Sector-specific wrong options appear in Q009, Q010, Q064, Q067 and Q090. The correct option has the same wording in all 54 branches (R-11). In Q022 and Q064 the correct option was made sector-neutral on 2026-10-28, and the sector detail stays in the question and the wrong options.

## Files
| File | What it is |
|---|---|
| `issip-branches-draft-2.zip` | The 54 site branch files (`site/data/branches/*.json`, same schema as beta-2, version `draft-2`), plus `check-report.md` and `make_branches.py`. |
| `issip-variant-review.html` | Review page for Jim and the reviewers. It exports a review log in the team's LOG_COLUMNS. |
| `issip-all-versions.csv` | Every version in one sheet (1,036 rows), with reading grades and notes for reviewers. |
| `issip-provenance.jsonl` | One record per AI-drafted version (R-10): variant hash, date, prompt anchor and operator. |
| `issip-prompt-record.md` | The requests and rules used for each step, which the provenance records point to. |
| `check-report.md` | Output of `beta/check_site_branches.py` on draft-2. |

## Check results (run 2026-10-28)
- `beta/site/tools/validate-branches.mjs`: 54 of 54 files, no errors and no warnings.
- `beta/check_site_branches.py`:
  - R-01: 5400/5400.
  - R-03 and R-16: 54/54.
  - R-06: 25/25/25/25.
  - R-12: clean.
  - R-11: 0 answer-letter mismatches.
  - R-05: persona or stage pairs differ in all 100 stems.
  - R-13: 0 questions above grade 12 by both the primary method and the one-passage method; branch means 9.5 to 10.0 across all 54 (primary method).
- Expected deviations:
  - **R-11** reports 180 option-text mismatches. These are the sector-specific wrong options listed above; no correct option differs.
  - **R-05**: region-only pairs differ in 1–3 questions, not 10, because of the R-21 ruling.
  - **R-13**: the script's "mean ≤ 10.0" text is the V2.0 criterion. V2.2 requires no question above 12.0, with the mean reported.

## To use on the site
Unzip the archive and copy `site/data/branches/*.json` into `beta/site/data/branches/`. Then run `node tools/validate-branches.mjs` from `beta/site`, and rebuild the one-file guide with `node tools/build-standalone.mjs`.

## What is in git
This folder (on `ittehad/personalized-draft-1`) holds only files without ISSIP's question text: this README, the check report, the build script, the prompt record, the provenance log the lead-in source (`leadins.py`) and the empty review-page template. The 54 branch files and `issip-all-versions.csv` carry the Sponsor's questions, so following Gui's 2026-10-06 ruling they are on the separate branch `sponsor-content-draft-2`, together with the filled review page `issip-variant-review.html`, ready to merge into `sponsor-content`. They are also in Teams under `Survey Site/Personalized Draft-1 (2026-10-27)`.
