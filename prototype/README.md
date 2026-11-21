# ISSIP Study Guide: working prototype (draft-2.1, review fixes of 2026-11-13)

`ISSIP Study Guide (open me).html` is the whole candidate site in one file. Double-click it to open it in any browser; it needs no install and works offline (the ISSIP fonts load when online).

- **Built from:** the site code on branch `ittehad/issip-style-prototype` (commit 3fdf8d7) and the 54 draft-2.1 branch files on this branch with the ISSIP review fixes of 2026-11-13 (`beta/site/data/branches/`, byte-identical), with `node beta/site/tools/build-standalone.mjs`. Neither that branch nor that commit is in this repository. Branch `style-changes` of this repository holds an earlier version of the styling: of the 350 non-blank lines of its `beta/site/css/styles.css`, 345 appear unchanged in the CSS inside the prototype file, and 51 of the prototype's 400 non-blank CSS lines are not in it.
- **Demo mode:** accounts and answers stay in each person's own browser. Demo logins: admin `admin@demo.test` / `demo-admin`, candidate `candidate1@example.com` / `demo-candidate`.
- **Status:** draft questions; the review fixes of 2026-11-13 still need the reviewers' re-review. Q023's key is A (the Sponsor's ruling on the reviewer call of 2026-11-04) and its hint is Jim Spohrer's corrected text (his email of 2026-10-31, item 3).
- **Contains the Sponsor's questions and answer key,** so it lives only on this branch, never on master.
