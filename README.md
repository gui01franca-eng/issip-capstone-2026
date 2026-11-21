# ISSIP study-guide personalization

Penn State EDSGN 460W capstone, Fall 2026, Team ISSIP, for the International Society of Service Innovation Professionals (ISSIP).

This repository holds the software and the records behind a personalized version of ISSIP's 100-question certification study guide: every question rewritten in plain language and adapted to the candidate's sector (industry, academia, government), career stage (early, mid, late) and, for the cultures questions, region. A small candidate site asks three questions and serves the matching set of 100.

**Status on 2026-11-20.** The personalized versions are drafts. Five ISSIP reviewers decided all 1,041 review items (837 approved, 152 revise, 52 rejected). The team then rewrote 277 versions, withdrew 14 and made 12 hints plainer; those changed versions have not had a second review. No AI runs when a candidate uses the site.

## Two branches, on purpose

| Branch | Holds | ISSIP's question text |
|---|---|---|
| `master` | code, checks, documents | none |
| `sponsor-content` | the 54 question files, the table of every version, the review page, the one-file study guide | yes: it stays on this private repository only |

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

## Not done

- ISSIP's second look at the changed versions. The list, with a column for the decision, is `beta/draft1/re-review-2026-11-13.xlsx` on `sponsor-content`.
- Hosting. The site runs from a file or a local server; nothing is deployed.
- The personalization agent has not been run on the live model. Its own estimate is about $24 for all 100 questions.

## Team

Samridhi Vasundhara (Team Lead), Michael Finn (Program Manager), Guilherme Franca (Treasurer), Ittehad Hasnat Sian (Systems Engineer). Faculty advisor: Steven Landry. ISSIP: Jim Spohrer (Sponsor), Haroon Abbu (Mentor).
