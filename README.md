# sponsor-content — this repository only

The 54 beta branch files for the candidate site (`beta/site/data/branches/*.json`). They carry
ISSIP's 100 certification questions and the answer key verbatim, so they live on this branch of
`gui01franca-eng/issip-capstone-2026` only and are never pushed to the team repository.

To put them into a working tree of `master` (from the repository root):

    git fetch origin sponsor-content
    git restore --source=origin/sponsor-content --worktree -- beta/site/data/branches

They land ignored by `master`'s `.gitignore`, so they cannot be committed by accident.
(`git checkout -- …` would stage them; `git restore --worktree` leaves them untracked and ignored.)
Regenerate them instead with the commands in `beta/README.md` if you have the bank (`input.csv`, ISSIP Slack).

Version draft-2, built 2026-10-28 by Ittehad (`beta/draft1/make_branches.py` on `master`) over the beta-2 export of
2026-10-06 from the Sponsor's input.csv (sha256 eb08b66c980411e4…). Question IDs, order, answer letters and `key_sha`
are unchanged from beta-2. Every question is a plain-language rewrite at grade 12 or below, personalized by sector ×
career stage (and by region for the cultures questions where the answer holds). All of it is unreviewed until the
reviewers sign off (R-08/R-09).

Also on this branch, because they carry the same question text:
- `beta/draft1/issip-all-versions.csv`: every version in one sheet.
- `beta/draft1/issip-variant-review.html`: the review page, with the data filled in.

Previous version: beta-2, exported 2026-10-06 from the Sponsor's input.csv (sha256 eb08b66c980411e4…).
Each file records `generated.key_sha` (answer-key digest, dfd12834e8ea… for this export): the key comes
from the bank hash, the exporter version and the seed only, never from labels.csv, and the exporter
refuses to change it under an unchanged version.
