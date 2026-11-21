# Personalized question set, draft-2 (2026-10-28; review items updated 2026-11-03; ISSIP review fixes applied 2026-11-13; Q023 corrected 2026-11-20 as draft-2.1)

Prepared by Ittehad Hasnat Sian with Claude (Anthropic). Configured model claude-opus-5-5, drafted in conversation, no API calls, $0.
**Status: draft (R-08, R-09).** Five ISSIP reviewers decided on all 1,041 items (the counts are under "ISSIP review fixes"). Afterwards 277 versions were rewritten and 14 withdrawn; no second-review decision is recorded for the 277 (in `re-review-2026-11-13.xlsx` on `sponsor-content` the decision column is empty for those 277 rows; the 14 withdrawn rows read "n/a (withdrawn)"). Every question in the 54 files still carries `review_status: "unreviewed"`.

## What changed from beta-2
- All 100 questions have a plain-language rewrite at US grade 12 or below (R-13). Meaning, names and answer letters are unchanged.
- All 100 questions are now personalized by sector × career stage, so any two personas see 100 differently worded questions:
  - The 49 workplace-scenario questions have 9 rewritten versions each (441).
  - The other 51 (the 45 fact questions, Q032 and Q035–Q039) have 9 workplace lead-ins each (459). A lead-in is a role and task for that sector and stage, placed before the plain-language question. Options, answer and hint are unchanged (`leadins.py`, prompt record #leadin).
  - Q030, Q031, Q033 and Q034 are among them: besides the corrections Jim approved on 2026-10-31 (spellings in Q030 and Q034, the paraphrased mission in Q033, Q031 simplified), they now carry sector and stage lead-ins, which Jim has not seen yet.
  - In regional sets, Q032, Q037 and Q038 serve the lead-in in front of the region's version: 81 served versions (Q032 in 54 files, Q037 in the 9 Africa files, Q038 in 18 files), each its own review item, CSV row and provenance record. Q032's nine lead-ins over the plain question are never served, so they are not review items.
- Q032 has 6 regional versions. Q035–Q039 have a regional version only where a well-known local example keeps the answer true (R-21, ISSIP ruling of 2026-10-08), which gives 10 regional versions in total.
- 99 of the 100 hints have a link (the corrected hint of Q023 has none). ISSIP's 37 links (in 33 questions) are kept, and 68 questions gained a Coursera link.
- Sector-specific wrong options appear in Q009, Q010, Q064, Q067 and Q090. The correct option has the same wording in all 54 branches (R-11). In Q022 and Q064 the correct option was made sector-neutral on 2026-10-28, and the sector detail stays in the question and the wrong options.

## Files
In this folder, on `master` (no ISSIP text):

| File | What it is |
|---|---|
| `make_branches.py` | Builds the 54 draft-2 branch files from the beta-2 files and `issip-all-versions.json` (see below). |
| `leadins.py` | The sector × career-stage lead-ins: 9 role sentences and 153 task sentences. |
| `review-template.html` | The review page without its data. |
| `issip-provenance.jsonl` | R-10: 1,344 records, 1,041 for the review items and 303 for the changes of 2026-11-13 (date, prompt anchor, operator, and a variant hash for each version). No question text. |
| `issip-prompt-record.md` | The requests and rules for each step, which the provenance records point to. |
| `check-report.md` | Output of `beta/check_site_branches.py` (master at ccd7e05) on the draft-2 files, not draft-2.1. On the draft-2.1 files the same script gives R-06 max 26%, min 26% (A 26, B 25, C 24, D 25 in `academia_early_africa`); its other lines are the same apart from the version label, the branch folder and the file sizes. |

On the `sponsor-content` branch only (they carry ISSIP's questions; `beta/.gitignore` keeps them off master):

| File | What it is |
|---|---|
| `beta/site/data/branches/*.json` | The 54 site branch files, version `draft-2.1`: draft-2 with the Q023 correction of 2026-11-20. |
| `beta/draft1/issip-all-versions.json` | Every question and version with ISSIP's original text: the input to `make_branches.py`. |
| `beta/draft1/issip-all-versions.csv` | The same in one sheet (1,117 rows), with R-13 grades and notes for reviewers; each item's exact text, keyed by `variant_sha`. |
| `beta/draft1/issip-variant-review.html` | The review page with its data (1,041 items). |

## ISSIP review fixes (2026-11-13)
Five ISSIP reviewers returned decisions on all 1,041 items (2026-11-05 to 11-09): 837 approved, 152 revise, 52 rejected. The fixes are applied in `issip-all-versions.json` on `sponsor-content`, and the 54 files are rebuilt:
- 277 versions changed and 14 withdrawn, each following a reviewer's note; 12 hints made plainer. The reasons and the reviewer behind each change are in `issip-provenance.jsonl` (records dated 2026-11-13) and `issip-prompt-record.md#review-fixes`.
- `leadins.py`: early-career lead-ins say "your co-workers" or "your collaborators"; Q002 (government), Q031 and Q058 (academia, early and late) reworded; Q059 late-career lead-ins withdrawn.
- `make_branches.py` never serves a version marked `"withdrawn"`; those sets get the shared version.
- Every changed version needs ISSIP re-review (list of 2026-11-13 on `sponsor-content`). Q023 was corrected on 2026-11-20 (draft-2.1): the key is A and the hint is Jim Spohrer's own text.
- Checks on the rebuilt files: validator 0 errors; R-11 the correct option identical in all 54 sets; R-13 0 of 5,400 questions above grade 12, and 99 of 100 hints at or below grade 12 (scored with links removed; since the correction of 2026-11-20 the exception is Q023's hint, Jim Spohrer's own wording, at grade 20.2); R-05 sector or stage pairs differ in at least 99 of 100 questions. Full output: `check-report.md`.

## Check results before the review fixes (2026-11-03, `beta/check_site_branches.py` at ccd7e05)
- `beta/site/tools/validate-branches.mjs`: 54 of 54 files, no errors and no warnings.
- R-01 5400/5400; R-03 and R-16 54/54; R-06 25/25/25/25; R-12 clean.
- R-11: 0 answer-letter mismatches; the correct option has the same text in all 54 branches. The 180 option-text differences are sector-specific wrong options in Q009, Q010, Q064, Q067 and Q090.
- R-05: persona or stage pairs differ in all 100 stems; region-only pairs differ only in Q032, Q037 and Q038, the cultures questions with regional versions (the rule ISSIP accepted on 2026-10-08).
- R-13: 0 of 5,400 questions above grade 12.0 (stem and each option scored as its own sentence); branch means 9.50 to 9.97, highest 11.99.
- Not blocking: the correct option is the longest one in 79 or 80 of the 100 questions per file (80 or 81 on the draft-2.1 files; 67 in ISSIP's bank). The review page tells reviewers to watch for it.

## Rebuild the 54 files
`make_branches.py` turns the **beta-2** files into draft-2, the state before the Q023 correction. Its inputs are the beta-2 files (`sponsor-content` at 823ab3f) and the draft-2 versions file (`sponsor-content` at 9e7e883), not the files now on `sponsor-content`; given draft-2 files it stops with a message.

1. Get beta-2: `git restore --source=823ab3f --worktree -- beta/site/data/branches`, or regenerate them with the commands in `beta/README.md`.
2. Get the draft-2 versions file: `git show 9e7e883:beta/draft1/issip-all-versions.json > beta/draft1/issip-all-versions.json` (ignored on master).
3. `python beta/draft1/make_branches.py beta/site/data/branches <out_dir> beta/draft1/issip-all-versions.json`

The 54 files it writes are byte-identical to the ones on `sponsor-content` at 9e7e883, on Windows too (UTF-8, LF). The files now on `sponsor-content` are draft-2.1: those 54 files with the Q023 correction applied on top (key A, Jim Spohrer's hint). The script does not rebuild draft-2.1: given the current versions file it stops with an assertion on Q023, because the beta-2 files still carry key C. Then check them with `node tools/validate-branches.mjs` from `beta/site` and `beta/check_site_branches.py`.

## The review page
Open `issip-variant-review.html` from `sponsor-content` in a browser: decisions then stay in that browser, and "Download all decisions (CSV)" gives the file that `python -m personalize convert-review-export` reads.
