# sponsor-content — this repository only

The 54 branch files for the candidate site (`beta/site/data/branches/*.json`), version draft-2.1. Every
stem is rewritten, but they carry ISSIP's 100 certification questions and the answer key, and the files in
`beta/draft1/` carry ISSIP's original wording; so they live on this branch of
`gui01franca-eng/issip-capstone-2026` only and are never pushed to the team repository.

To put them into a working tree of `master` (from the repository root):

    git fetch origin sponsor-content
    git restore --source=origin/sponsor-content --worktree -- beta/site/data/branches

They land ignored by `master`'s `.gitignore`, so they cannot be committed by accident.
(`git checkout -- …` would stage them; `git restore --worktree` leaves them untracked and ignored.)
To regenerate them instead: regenerate beta-2 with the commands in `beta/README.md` (you need the bank,
`input.csv`, ISSIP Slack), then run `beta/draft1/make_branches.py` over the beta-2 files with
`beta/draft1/issip-all-versions.json` from this branch (steps in `beta/draft1/README.md` on `master`).

Version draft-2.1: draft-2 as built 2026-10-28 by Ittehad (`beta/draft1/make_branches.py`, on `master`) over the beta-2 export of
2026-10-06 from the Sponsor's input.csv (sha256 eb08b66c980411e4…), plus the Q023 correction below. Question IDs and order are unchanged from beta-2, and so are the
answer letters and `key_sha`, except Q023: its key moved from C to A (the Sponsor's ruling on the reviewer call of 2026-11-04) and its hint is Jim Spohrer's corrected text (his email of 2026-10-31, item 3). Every question is a plain-language rewrite at grade 12 or below, personalized by sector ×
career stage (and by region for the cultures questions where the answer holds). All of it is unreviewed until the
reviewers sign off (R-08/R-09).

Also on this branch, because they carry the same question text:
- `beta/draft1/issip-all-versions.json`: every question and version with ISSIP's original text; the input to `make_branches.py`.
- `beta/draft1/issip-all-versions.csv`: the same in one sheet (1,117 rows, R-13 grades); the exact text of each item, by `variant_sha`.
- `beta/draft1/issip-variant-review.html`: the review page with its data (1,041 items, including the 90 lead-in + regional
  versions; 81 served questions carry a regional version: Q032 in 54 files, Q037 in the 9 Africa files, Q038 in 18 files).
- `beta/draft1/sets/`: the 54 question sets as CSV and HTML; see `beta/draft1/sets/README.md`.

## ISSIP review fixes (2026-11-13)

After the ISSIP reviewers' sheets (Jim Spohrer, Saichand Raghupatrini, Antonio Pérez Márquez, Christine Ouyang, Andrew Spanyi; Nov 5–9), the branch files were
rebuilt with 291 changed versions (277 rewritten, 14 withdrawn) and 12 plainer hints. Changes, reasons and who asked are in
`beta/draft1/re-review-2026-11-13.xlsx` (sheets "Changed versions" and "Changed hints", with a decision column for the
re-review) and in `issip-provenance.jsonl` on `master`. Checks on the rebuilt files: 5,400/5,400 questions,
at most 26% per answer letter (A 26, B 25, C 24, D 25 in each file), correct-option text identical in all 54 sets, questions 0/5,400 above grade 12, hints 99/100 at grade 12 or below (links removed; question 23's hint is at 20.2).
The figures above are measured on the draft-2.1 files. Q023 now carries the correction: its key is A (the Sponsor's ruling on the reviewer call of 2026-11-04) and its hint is
Jim Spohrer's corrected text (his email of 2026-10-31, item 3), version draft-2.1; each file now has 26 A, 25 B, 24 C and 25 D instead of 25 of each,
and the hint is Jim's own words, not simplified.

In `issip-all-versions.csv`, `review_status` now reads `changed - needs re-review` (277 rows), `withdrawn - not served`
(14 rows), `n/a` (76 rows) or, as before, `draft - not reviewed` (750 rows); the reason is added to `note_for_reviewers`. `issip-variant-review.html`
was rebuilt on 2026-11-20 from `issip-all-versions.json` and carries the 2026-11-13 review fixes; the re-review uses the xlsx.

Previous version: beta-2, exported 2026-10-06 from the Sponsor's input.csv (sha256 eb08b66c980411e4…).
Each file records `generated.key_sha` (answer-key digest, dfd12834e8ea… for this export; 126b48708262… in draft-2.1, the same key with Q023 moved to A, recorded in `generated.key_corrections`): the key comes
from the bank hash, the exporter version and the seed only, never from labels.csv, and the exporter
refuses to change it under an unchanged version.
