# ISSIP study guide: prompt record for AI-drafted versions (R-10)

Tool: Claude (Anthropic), in a Claude Code cloud session, drafting in conversation. Configured model: claude-opus-5-5. No API calls, so nothing was charged and the spend ledger is unchanged.
Operator: Ittehad Hasnat Sian (Team ISSIP, Penn State EDSGN 460W). Every item below is a draft until an ISSIP reviewer approves it (R-08, R-09).
Each record in `issip-provenance.jsonl` points to one section of this file by its anchor. The exact text of every item is in `beta/draft1/issip-all-versions.csv` (and `.json`) on the `sponsor-content` branch, in the row with the same `variant_sha`. The working files the drafts were written in during the Claude sessions are not in git.

## scenario

**Requests from the operator**
- 2026-10-15: "lets work on the workplace scenario questions and lets make all the permuation and combinations that will give me the sets". Pilot of 3 questions first; "stem plus options if needed".
- 2026-10-27: "pull the last file from github we have to personalise all the questions now". Scope chosen: sector × career stage, 9 versions for each of the 49 scenario questions (441).

**Rules applied to every version**
1. Keep the competency the question tests and keep the correct answer letter (R-11).
2. Rewrite the question for one sector (industry, academia, government) and one career stage:
   - early: analyst or coordinator
   - mid: manager or director
   - late: executive
3. Change an answer option only where it names the original workplace. Each such change is listed as a sector-specific option and flagged for reviewers. Never reword the correct option by sector. It stays word-for-word the same in all 54 branches (R-11, a firm rule for ISSIP). On 2026-10-28 the correct options of Q022 and Q064 were made sector-neutral after Gui's check.
4. Where the options depend on a domain (healthcare, airlines, hotels), keep that domain and change only who owns the setting.
5. Leave hints unchanged in wording, apart from the plain-language pass.

## regional

**Request from the operator**
- 2026-10-27: draft regional versions of Q035–Q039 for reviewers to accept or reject, and keep the six Q032 versions.

**Rules applied**
1. Give a region a version only where a well-known local example keeps the correct answer true (R-21, as accepted by ISSIP on 2026-10-08). Every other region keeps the question, and the reason is recorded.
2. Check each example on the web before use. The checks were Paytm Mini App Store (2020), Safaricom M-PESA Super App with mini apps (2021), UPI QR payments and Pix QR payments.
3. Keep all four options unchanged.

## plain

**Request from the operator**
- 2026-10-27: "make sure everyhting is a 12t grade english level", with the Common Core ELA standards attached.

**Rules applied to all 100 questions and every version**
1. Readability:
   - Flesch-Kincaid grade 12.0 or below by the VCRM V2.2 method (the question and each option scored as their own sentences).
   - Also 12.0 or below by `personalize/checks.py` (question, options and hint scored as one text, links removed).
2. Language:
   - Follow the Common Core grade 11–12 language standards: concise wording, no wordiness, parallel options and clear pronouns.
   - Aim for sentences of about 15 words or fewer, and use the shorter common word where the meaning allows.
3. Meaning:
   - The meaning and the correct letter stay the same.
   - Proper names, acronyms and terms of art stay as they are.
   - Coursera and other reference links are kept.
4. Where a fix goes beyond wording (a pasted answer, a misspelled name, a possible answer-key error, a paraphrased quotation), it is written as a note for reviewers on the question.

## links

**Request from the operator**
- 2026-10-27: "Add the Coursera links to all the questions too".

**Rules applied**
1. Keep every link that ISSIP already put in a hint.
2. For the 69 questions with no Coursera link, add one Coursera course or article that matches the question's topic. These are listed in `links.py`.
3. Where a link ISSIP already chose fits the topic, reuse it. Otherwise use a course found in Coursera's own pages by web search on 2026-10-27.
4. Swap out a course when its page shows it is a poor fit. "Introduction to Service Innovation and Management" turned out to be about healthcare process improvement, so it was replaced.
5. Hints must still read at grade 12 or below.

## leadin

**Request from the operator**
- 2026-10-28: "We need to make the personalised version of all these questions not just simple". The operator chose a workplace lead-in for each sector × career stage before the fact questions, and sector × stage personalization for the cultures questions too.

**Rules applied to the 51 questions whose answer is a fact (45 knowledge questions, Q032 and Q035–Q039)**
1. Build each version as the sector and stage's role sentence, then one task sentence for that sector and the question, then the plain-language question.
   - The roles: analyst, product manager or executive at a technology services company; graduate assistant, research center director or dean at a university; policy analyst, program manager or head of a public agency.
   - The task sentence names who the reader works with at that stage: manager, team or board; advisor, faculty or provost; supervisor, staff or elected officials.
2. Never change the options, the correct answer or the hint (R-11).
3. A lead-in sets the scene only. It must not hint at the answer, rule out an option, or add a fact the question depends on.
4. In regional sets, the lead-in goes before that region's version, so the cultures questions vary by sector, stage and region.
   These combinations (90: Q032 ×54, Q037 ×18, Q038 ×18) are what regional branches serve, so each is its own review item, CSV row and provenance record (`variant_sha` = regional version + lead-in), added 2026-11-03 at Gui's request. Q032's nine lead-ins over the plain question are never served and are not review items.
5. Each version must read at grade 12 or below by every method the team uses. The source is `leadins.py`.

## review-fixes

**Request from the operator**
- 2026-11-13: after the ISSIP review (five reviewers, 2026-11-05 to 11-09), "do all fixes now": apply every change the reviewers asked for, put back ISSIP's wording where they rejected a rewrite, and simplify the hints that score above grade 12.

**Rules applied**
1. Each change follows a reviewer's note, named in the record (`requested_by`, `reasons`). Nothing else was reworded.
2. The correct answer letter never changes, and the correct option stays word-for-word the same in all 54 sets (R-11). Where a reviewer asked for different wording of a correct option, it changed in every version of that question at once.
3. Early-career lead-ins say "your co-workers" or "your collaborators", not "your manager", "your advisor" or "your supervisor". Jim Spohrer marked this on 108 items; it was applied to all 168 early-career lead-ins so they read the same way.
4. Where a reviewer rejected a rewritten correct option (Q053, Q066), ISSIP's original wording came back. For Q063 ISSIP's terms came back in two sentences, because the original sentence scores above grade 12.
5. Rejected versions that cannot be fixed from the note are withdrawn (`"withdrawn"` in the all-versions file): the South Asia versions of Q037 (Jim Spohrer gave no reason; he has been asked) and the late-career lead-ins of Q059 (Christine Ouyang: "remove this scenario"). make_branches.py never serves a withdrawn version; those sets get the shared version.
6. Every changed version is checked again: grade 12 or below by the R-13 method, the correct option identical in all sets, and the 54 sets rebuilt with 0 validator errors. Every changed version goes back to ISSIP's reviewers (re-review list of 2026-11-13).
7. Q023 waits for the corrected hint in Jim Spohrer's ruling (correct choice A) and is not changed here.
