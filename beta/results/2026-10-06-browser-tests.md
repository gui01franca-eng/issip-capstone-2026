# Beta browser tests — 2026-10-06, ~19:15–19:45 ET

AI-assisted: tests designed and executed with Claude (Anthropic, Claude Opus 5.5 via Claude Code) at the
direction of Guilherme Franca. See 09 Repo/AI-USE.md.

Environment: beta copy of the team's survey site (`09 Repo/beta/site`, copied from SharePoint
`General/PDR/Survey Site`, 10/2 version) served at http://localhost:8765 (python http.server), demo
backend (browser localStorage key `issip-demo-db-v1`), the 54 branch files from
`personalize.site_export` (version `beta-1`). Browser: Claude desktop built-in browser (Chromium).
Clicks driven through the site's own buttons; state read from localStorage.

## T1 — R-20 Reliability (and R-11 answer integrity at the site)

Profile: Industry · Mid career · South Asia (demo account candidate1@example.com).

| Check | Result |
|---|---|
| Attempts started (1 + 9 restarts via "Start a new set instead") | 10 |
| Distinct branch IDs across the 10 attempts | 1 (`industry_mid_south-asia`) |
| Distinct branch versions | 1 (`beta-1`) |
| Distinct question orders | 10 of 10 |
| Each order is a permutation of the branch's 100 IDs | 10 of 10 |
| First question of each attempt | Q058, Q079, Q018, Q009, Q096, Q035, Q006, Q073, Q002, Q080 |
| Branch file fetched twice, SHA-256 (first 16 hex) | 0ed13430a004d7f8 = 0ed13430a004d7f8 |
| Save-and-resume: answered 5 (B, D, A, C, B), flagged 1 (Q075), stopped on Q6, Save & exit, full page reload, Resume | Restored at "Question 6 of 100", "5 answered · 1 flagged"; stored order prefix Q080,Q012,Q075,Q015,Q047,Q077 identical; answers {Q080:B, Q012:D, Q075:A, Q015:C, Q047:B} identical; flags {Q075:true} identical |
| Second profile (new account: Academia · Late · Western) | routed to `academia_late_western@beta-1` |

Verdict against VCRM V2.0 R-20 success criteria ("10 of 10 attempts show the same branch and hash with
differing orders; the resumed attempt restores answers and order exactly"): **PASS** (demo mode).
Not covered: Firebase mode (no Firebase project configured).

## T2 — R-22 Privacy (consent gate, stored fields)

| Check | Result |
|---|---|
| Sign-up with every field filled, consent box unchecked | Blocked: "Please agree to the data notice to create your account." Users before 7, after 7 |
| Same form, consent checked | Account created |
| Stored user record keys | career_stage, consent, country, createdAt, email, name, organization, persona, region, updatedAt (10) |
| Stored consent | {accepted: true, version: "draft-2026-09"} — **no timestamp** (demo backend) |
| Password at rest (demo) | 64-hex-char SHA-256 digest, unsalted (Firebase mode: never stored by the site) |
| Attempt record keys | answers, branch_id, branch_version, career_stage, current, flags, order, persona, region, startedAt, status, submittedAt, uid, updatedAt |

Static audit of the code and Firestore rules: `privacy-audit.md` (same folder as the session notes;
key lines re-checked: app.js:502 consent gate, firestore.rules:36-39 users create requires
consent.accepted == true, backend-demo.js:134 stores no consent time).

Test values used: a throwaway demo account on localhost only (beta.tester1@example.test); its
password was generated in the page and never written down. Nothing left this machine.

Verdict revised 2026-10-06 23:37 after audit (T1, R-20): PARTIAL (the resume comparison covered the first six positions of the order; the file hash was taken on two fetches, not once per attempt).
