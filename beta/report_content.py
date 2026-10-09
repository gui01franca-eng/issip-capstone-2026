"""Text of the Beta Prototype Report (team draft V01, revised after review on 2026-10-06).

AI-generated: drafted with Claude (Anthropic): Claude Opus 5.5 and Claude Fable 5.1 in Claude Code, with
Claude Sonnet 5.5 and Claude Opus 5.5 subagents, on 2026-10-06 at the direction of Guilherme Franca, from the
team's SOW V23, VCRM V2.0, PDR materials and the beta test records in 09 Repo/beta/results. The team reviews and
edits before submission. See AI-USE.md.
Every test result below comes from beta/results/2026-10-06-*.md. Planning figures (about 276 variants,
18 adaptable scenarios) come from VCRM V2.1 and the alpha prototype. Reading-level numbers are the
PRIMARY measurement of check_site_branches.py (stem and each option scored as its own sentence).
Revised 2026-10-06 (evening): R-13 is no longer a Sponsor question. The team (Treasurer's decision) set
the target at grade 12 and rewrites the questions above it; Section 1.4 keeps the requirement as selected.
Revised 2026-10-06 (night): R-22 position changed by the team (Treasurer's decision, after a teammate noted that
ISSIP does not need candidates' results): the study guide runs without accounts by default (the routing questions
select the version; progress and scores stay on the candidate's device). Accounts, a consent statement aligned with
ISSIP's existing consent form, a consent time and a deletion path are needed only if ISSIP needs to verify a
candidate's quiz score before the interview or wants aggregate results, which the team is asking the Sponsor. The T2
test of the account-based site stays in the report as what was tested.
Revised 2026-10-06 (late night, audit B): the Sponsor question is in the present tense because the Slack post is
not sent yet (B2); R-05 joins the Sponsor-review list and R-13 is reported for information (M1, M3); R-11's history
is stated (M2); the PDR wording keeps the Sponsor as the one who was told, because he saw the PDR (Gui's ruling;
the audit's M5 premise was wrong); R-20 is reported as largely verified with two gaps, in T1 and in Table 1 (M8);
the AI statement names the models and every AI-made part (M9, M10); the status of the team site's dimension tags is
corrected (M11); the R-13 rewrites go through the R-08 review (M12); the grade-12 rationale is restated, without an
unsourced claim (M13); Section 1.2 states its key priorities (M14).
Revised 2026-10-06 (late night, audit B2): the condition for bringing accounts back reads the same everywhere: ISSIP
needs to verify a candidate's quiz score before the interview, or wants aggregate results (N1); the AI statement no
longer counts revision rounds, speaks of independent reviews and names the 2026-09-30 generator (N2, M9); "VCRM V2.0
named" the textstat package (N3); Changes to the plan records the beta-2 exporter and the re-run branch checks (N4);
routing and resume (R-20) are checked in the browser (N5); Responsibilities points to "Generative AI use, p. 13" (N7);
the plan and the R-21 paragraph no longer present AI-made work as the team's alone (M10).
Revised 2026-10-09: the Sponsor answered the requirement questions on ISSIP Slack on 2026-10-08 (Jim Spohrer,
18:24 ET): R-21/R-05 proposal accepted, R-22 accounts not needed at this stage, R-11 kept as a firm rule, a fixed
or growing bank both acceptable. The Sponsor-review paragraph, Table 1 notes and the text that asked him now report
his answers. R-13 statements are unchanged.
"""

TITLE = ("Exploring AI for Personalizing Multiple Choice Questions in the ISSIP Service Innovation "
         "Professional Certification Study Guide")
DATE = "October 11, 2026"
SPONSOR_ORG = "International Society of Service Innovation Professionals (ISSIP)"
SPONSOR_CONTACT = "Jim Spohrer"
SPONSOR_ADDRESS = "3531 Kifer Road, Santa Clara, CA 95051"
TEAM = "Samridhi Vasundhara, Michael Finn, Guilherme Franca, Ittehad Hasnat Sian"
ADVISOR = "Steven Landry"

# Each section: list of (label, text). label None = continuation paragraph.
TECH1 = [
    ("Description", "R-20 (Reliability): “The same profile (persona, career stage, region) shall always route "
     "to the same branch with identical content; only question order shall change between attempts.”"),
    ("Justification", "The study guide prepares candidates for a professional certification, so ISSIP and the "
     "candidates must be able to trust that the questions a candidate practices are exactly the ones that were "
     "reviewed. Our design rests on that: every question set is generated once, reviewed by ISSIP subject-matter "
     "experts (R-08) and stored, and the site never calls an AI model at run time (R-15). If routing, storage or "
     "save-and-resume let a candidate see different content between sessions, unreviewed text could reach a "
     "candidate and two candidates with the same profile could be prepared unequally. The Sponsor questioned this "
     "requirement on 2026-09-18, noting that it “seems quite difficult” with probabilistic AI. The key "
     "priorities are reliability and quality."),
    ("Question or assumption", "Does the stored-branch design hold end to end, from the question generator through "
     "the candidate site's routing and save-and-resume, so that a profile always receives byte-identical content "
     "while each attempt gets a new question order? We had assumed that the generator's output could be loaded by "
     "the site without changing any answer key."),
]
TECH2 = [
    ("Description", "R-21 (Functional): “Each of the ten cultures questions shall exist in six regional "
     "variants (East Asia, South Asia, Middle East, Africa, South America, Western). A branch shall carry only the "
     "variant for its region.” It must hold together with R-11: “No personalized variant shall change "
     "the correct answer or the competency a question tests.”"),
    ("Justification", "Regional framing is one of the four personalization techniques approved at the Preliminary "
     "Design Review on 2026-10-02, and it is the only thing that distinguishes the six regional versions of each "
     "persona and career-stage pair. It also sets about 60 of the roughly 276 variants that the VCRM plans "
     "(24 adaptable scenarios × 9 persona-stage versions + 60 regional) and that ISSIP's volunteer reviewers must "
     "check, with review materials due to the Sponsor by 2026-10-17. If the cultures questions cannot be "
     "reframed without changing their answers, the region axis either delivers almost no personalization or "
     "puts the answer key, and with it the fairness of the certification preparation, at risk. The key "
     "priorities are quality (fair personalization) and the integrity of the answer key."),
    ("Question or assumption", "Can each of the ten cultures questions be reframed for six regions without changing "
     "its correct answer or the competency it tests? We had assumed that all ten were scenario questions whose "
     "setting could change."),
]
NONTECH1 = [
    ("Description", "R-22 (Public health, safety, and welfare: privacy): “The site shall store personal data "
     "only with recorded consent and only in the listed account fields. Each record shall be visible only to that "
     "candidate and administrators, and shall be deletable on request.”"),
    ("Justification", "ISSIP's community spans more than 70 countries, and the certification pilot planned for "
     "February 2027 will draw its candidates from that community. The candidate site in the team's PDR folder "
     "(version of 2026-10-02) creates an account with name, email, organization and country, and links every "
     "practice attempt to it. The team told the Sponsor at the Preliminary Design Review that the survey collects "
     "nothing that identifies a person; the site extends that survey and does collect personal data, so the "
     "requirement and the commitment to the Sponsor have to be reconciled before any real candidate signs up "
     "(the beta tested the account-based version; after the beta the team chose to run the study guide without "
     "accounts, see Results). Holding personal data without recorded consent "
     "or a way to delete it would expose candidates and ISSIP, a volunteer-run nonprofit whose reputation rests "
     "on trust, and privacy rules such as the EU General Data Protection Regulation may apply to some "
     "candidates. The NSPE Code of Ethics asks engineers to “hold paramount the safety, health, and welfare of "
     "the public” (Fundamental Canon 1). The key priorities are security and safety."),
    ("Question or assumption", "Does the account-based site store personal data only after consent is given, only "
     "in the listed fields, and can a candidate's data be isolated from other candidates and deleted on request?"),
]
NONTECH2 = [
    ("Description", "R-13 (Cultural, social): “Question and resource text shall be readable at a US grade 10 "
     "reading level or below.”"),
    ("Justification", "Many ISSIP members work outside English-speaking countries. A question that is harder to "
     "read than to answer tests English proficiency rather than service-innovation competency, which is unfair "
     "across cultures and weakens what the certification measures. The SOW set grade 10 to support non-native "
     "readers. On 2026-09-11 the Sponsor called reading-level adaptation “a good example of how AI can be used "
     "for personalization to grade-level”. The key priority is quality, meaning fairness to candidates. After the "
     "beta, the team set the target at grade 12 (see Results)."),
    ("Question or assumption", "We assumed that the Sponsor's question bank is already close to grade 10, so that "
     "only the rewritten variants would need attention. Is that true?"),
]
CONCEPT = [
    ("Description", "The simplest prototype that tests both selected requirements is an integration of the two "
     "parts the team built separately before the PDR: the question generator (the personalize package in the "
     "team repository) and the candidate site in the team's PDR folder (version of 2026-10-02), which extends the "
     "intake survey shown at the PDR with account sign-up, practice attempts and an administrator view. A new "
     "exporter writes the generator's output as the 54 branch files the site expects "
     "(3 personas × 3 career stages × 6 regions, 100 questions each). Because the site requires every "
     "question to keep the same correct letter in all branches, the exporter builds one balanced answer key for "
     "the whole bank instead of one per branch. The site then routes a candidate to a branch from the three "
     "routing questions, serves it in a new random order for each attempt and saves progress."),
    (None, "The beta uses the Sponsor's original question text in every branch and makes no AI calls, so it costs "
     "nothing and isolates the delivery path (R-20, R-22) from the generation step that comes next. The same build "
     "provides the measurements for R-13 and the inspection for R-21. The technical requirement tested is R-20 "
     "(with R-11); the non-technical requirement tested is R-22."),
    ("Method", "Software (digital) prototype, run locally in the site's demo mode, plus inspection and analysis of "
     "the generated branch files."),
    ("Visualization", "Figure 1 shows the beta's data flow and where each test applies."),
]
FIG1 = "Figure 1.  Beta prototype: from the Sponsor's question bank to a candidate's attempt, with the test points."
PLAN = [
    ("Setup", "Label the Sponsor's 100-question bank and build all 54 sets with the generator; export them as site "
     "branch files with one balanced answer key; copy the candidate site into a separate beta folder (the team's "
     "shared copy was not modified during the tests), replace its placeholder dimension tags with the six T6 dimensions, load the 54 "
     "files and serve the site on the local machine in demo mode."),
    ("Procedure", "T1, Reliability (R-20, R-11): (1) run the site's branch validator in full mode; (2) rebuild "
     "the generator and exporter from scratch into a second folder and compare the files byte by byte; (3) with "
     "one profile, start ten attempts and record each attempt's branch ID, version and question order; fetch the "
     "branch file twice and hash it; (4) answer five questions, flag one, use Save & exit, reload the page, resume "
     "and compare the restored state; (5) create a second profile and confirm it routes to its own branch."),
    (None, "T2, Privacy (R-22): (1) list every field the sign-up form collects and every field stored in the "
     "account and attempt records; (2) submit the sign-up form with all fields filled and the consent box "
     "unchecked; (3) submit it again with consent and inspect the stored record; (4) review the Firestore security "
     "rules for six properties: consent required to create an account, candidates cannot read each other's "
     "records, non-administrators cannot read administrator data, the consent record cannot be edited, submitted "
     "attempts are locked, and nobody can make themselves an administrator; (5) look for a deletion path."),
    (None, "Supporting analysis (R-13, R-21): compute the Flesch-Kincaid grade of each question with the project's "
     "implementation of the formula (the personalize package), twice: with the stem and each answer option scored "
     "as its own sentence (primary), and with the stem and options scored as one passage; read each cultures "
     "question and classify whether its correct answer depends on a named organization or a specific country."),
    ("Data", "Validator output; SHA-256 hashes of every branch file from both builds; for each attempt the branch "
     "ID, version, question order, answers, flags and position; the list of collected and stored fields; the "
     "message shown when consent is missing; the rule lines for each property; the grade of each question under "
     "both scorings; the classification of each cultures question."),
    ("Analysis", "Compare hashes and branch IDs for equality; count distinct question orders and confirm each is a "
     "permutation of the same 100 questions; compare the restored attempt with the saved one; "
     "compare stored fields with the fields listed in R-22; count the rule properties present; summarise the "
     "grades (mean, median, share above grades 10 and 12); count the cultures questions that can be reframed "
     "without changing their answer."),
    ("Success criteria", "T1: 0 validator errors; 54 of 54 files identical across the two builds; 0 answer "
     "mismatches across branches; 10 of 10 attempts on the same branch and version with differing question orders; "
     "the resumed attempt restores answers, flags, order and position exactly. T2: sign-up without consent is "
     "refused and stores nothing; only listed fields are stored; the consent record carries its version and time; "
     "all six rule properties are present; a documented deletion path exists. R-13: mean grade at most 10.0 and no "
     "question above 12.0. R-21: 10 of 10 cultures questions can be reframed without changing the answer."),
    ("Resources", "The Sponsor's question bank (input.csv); the generator (Python 3.12, standard library only); "
     "Node.js 18 or later for the site's validator; the candidate site and its Firestore rules; a local web server "
     "and a Chromium browser; the team's requirements table (VCRM V2.0). Cost: $0; no AI spending. Not used yet: a "
     "Firebase project and the Firebase emulator, which needs Java and the Firebase command-line tools."),
    ("Responsibilities", "Guilherme built the integration and ran the tests and analyses in this report, with "
     "Claude (see Generative AI use, p. 13). Next steps: Ittehad (site owner) — the no-account flow (progress kept in "
     "the browser); consent text, consent time, deletion path and Firestore emulator tests only if ISSIP needs to "
     "verify a candidate's quiz score before the interview or wants aggregate results; Samridhi — Sponsor review of "
     "the requirement changes; Michael — schedule "
     "and the Critical Design Review (CDR) demonstration; Guilherme — generator, exporter and checks."),
]
RESULTS = [
    ("Description", "T1, Reliability (R-20): largely verified in demo mode (two gaps noted below); R-11 (answer key): partly verified. The "
     "validator checked 54 of 54 branch files with 0 errors and 54 warnings, all for Q069, which has no hint in "
     "the Sponsor's bank. Two from-scratch builds produced 54 of 54 byte-identical files. Answer letters and "
     "option texts matched in all 54 branches (0 mismatches), and the single key places exactly 25 correct "
     "answers on each of A, B, C and D (R-06 allows at most 30; the bank as supplied lists the correct choice "
     "first for all 100 questions). Every branch carries the Sponsor's original text, so no personalized variant "
     "exists yet and R-11's competency clause is untested. Ten attempts on one profile all recorded branch ID "
     "industry_mid_south-asia at version beta-1, with 10 different question orders, each a permutation of the same "
     "100 questions; the branch file hashed identically on two fetches (the hash was taken twice, not once per "
     "attempt). After five answers, one flag, Save & exit and a full page reload, the attempt resumed at question "
     "6 with the same answers and flag, and the first six positions of the stored order matched. A second profile "
     "(Academia, Late career, Western) routed to its own branch. Firebase mode was not tested."),
    (None, "T2, Privacy (R-22): partly verified. Sign-up with consent unchecked was refused (“Please agree to the "
     "data notice to create your account.”) and no account was written (7 accounts before, 7 after), so the "
     "client-side consent gate works. With consent, the account record held exactly the 10 fields the rules "
     "allow. Not met: attempt records store 9 further fields (order, answers, flags, timestamps and similar) not "
     "named in the consent text; demo mode stores the consent version but no consent time; Firebase login "
     "accounts and attempts are not consent-gated on the server; in demo mode any signed-in user can read any "
     "profile; there is no deletion path for a candidate or an administrator other than the Firebase console; "
     "and the consent text is still marked as a draft for ISSIP and the Advisor to confirm. The Firestore rules "
     "were reviewed, not executed, because no Firebase project or emulator is set up yet; in that static review "
     "all six properties tested are present in the rules. After the beta, the team decided to run the study "
     "guide without accounts by default: the three routing questions select the version and progress and scores "
     "stay on the candidate's device, as ISSIP's own HTML quiz does; the site then collects nothing personal, "
     "which is what the team told the Sponsor at the PDR. "
     "Accounts, the consent statement and a deletion path are needed only if ISSIP needs to verify a candidate's "
     "quiz score before the interview or wants aggregate results; the Sponsor answered that ISSIP needs neither "
     "at this stage (ISSIP Slack, 2026-10-08)."),
    (None, "R-13, Readability: not met by the Sponsor's bank itself. The project's Flesch-Kincaid implementation "
     "(AI-written, in the personalize package), not the textstat package that VCRM V2.0 named, scores the stem and "
     "each answer option as its own sentence: mean grade 14.8 (median 14.6, range 7.2 to 24.4); 92 of 100 questions are above "
     "grade 10 and 80 are above grade 12. Only 20 of 100 questions are at grade 12 or below. The result is "
     "sensitive to how the options are segmented: if the stem and options are scored as one passage, the mean is "
     "16.1 (97 above grade 10, 91 above grade 12). The target is not met under either scoring. The team changed "
     "R-13 to grade 12 or below and will rewrite the questions above it (about 80), each rewrite reviewed by "
     "ISSIP's subject-matter experts (R-08) with the correct answer and the competency unchanged (R-11); the "
     "Sponsor allowed the team to change any question (2026-09-13)."),
    (None, "R-21, Regional variants: the team, with AI assistance, read all ten cultures questions "
     "(beta/results/2026-10-06-r21-cultures-inspection.md). 4 of the 10 (Q030 Fraunhofer, Q031 JST, Q033 and Q034 "
     "El Sistema) ask for a named organization and cannot be reframed without changing the answer. 5 (Q035–Q039) "
     "teach a concept through one country's example; they may be reframable if a subject-matter reviewer confirms "
     "the answer still holds in the target region (for example, QR payments also fit India's UPI or Brazil's Pix). "
     "Q032 is a scenario that can be reframed. The classification is the team's reading and goes to ISSIP's "
     "reviewers."),
    (None, "Changes to the plan. The assumption that the generator's output could be loaded without changing any "
     "answer key was false: the generator balanced answer letters separately for each set, which the site's "
     "validator rejects, so the exporter now builds one key for the whole bank. The site's dimension tags were "
     "placeholders and were replaced in the beta copy and, with Ittehad's agreement, in the PDR-folder copy of the "
     "site on 2026-10-06; the older General/Survey Site copy still uses placeholders. The R-22 "
     "test was changed from the VCRM's Firestore emulator tests to a static review of the rules, so the V2.0 R-22 "
     "criterion (4 of 4 rule tests pass; deletion leaves no user or attempt documents) is not yet met. The "
     "emulator tests were deferred. After the tests, the exporter's answer-key derivation was corrected (the key is "
     "now derived from the bank and the exporter version only, and recorded in each file); the deployed build is "
     "beta-2, whose letters differ from the tested beta-1 build in 78 of 100 questions. The branch checks were "
     "re-run on beta-2 and hold (beta/results/2026-10-06-branch-checks-beta2.md); the browser tests were not "
     "repeated."),
    (None, "Competing priorities. (1) Personalization against answer integrity: the Sponsor wants regional framing, "
     "while a certification study guide needs the same correct answers for every candidate. Haroon Abbu's "
     "guidance at the PDR, as recorded in the team's notes of 2026-10-03, is that regional framing be geographic "
     "rather than cultural. If only the cultures questions whose answer holds in the target region receive "
     "variants (1 to 6 of the 10), region-only branches would differ in only 1 to 6 of 100 questions. The team "
     "proposed to the Sponsor that regional variants cover only cultures questions whose correct answer holds "
     "in the target region, confirmed in subject-matter review; that named-organization questions stay identical "
     "in every branch; and that R-05 be changed to match. The Sponsor accepted the proposal (ISSIP Slack, 2026-10-08). "
     "The alternatives were geographic framing of adaptable scenarios, or region-specific questions supplied "
     "by ISSIP."),
    (None, "(2) Accounts against privacy: accounts give cross-device resume and would let ISSIP see results, but "
     "the team told the Sponsor at the PDR that no personal data would be collected, and the Sponsor frames the quiz as a "
     "candidate's self-check (ISSIP's own quiz shows the score on screen and sends nothing). The team chose no "
     "accounts by default and asked the Sponsor whether ISSIP wants anything beyond a candidate's own feedback; "
     "he answered that ISSIP needs neither score verification nor aggregate results at this stage "
     "(ISSIP Slack, 2026-10-08). If that changes, accounts return with a consent statement aligned with ISSIP's existing consent form, a "
     "recorded consent time and a deletion path."),
    (None, "(3) Readability against reviewer capacity and answer-key risk: a grade-10 target would mean rewriting "
     "92 of 100 questions and a grade-12 target 80; the team chose grade 12 because every rewrite risks the answer "
     "key (R-11) and costs reviewer time (R-08), so the smaller set is the smaller exposure. As a result, about 80 "
     "questions still need rewriting, each under subject-matter review with the answer unchanged. Grade-level adaptation "
     "below grade 12 remains available as a personalization for one persona, as the Sponsor suggested on "
     "2026-09-11."),
    ("Visualization", "Figure 2 shows the beta running with the Sponsor's questions; Figures 3 and 4 show the "
     "measurements behind R-13 and R-06."),
]
FIG2 = ("Figure 2.  The beta candidate site in demo mode: (a) the three routing questions, (b) a Sponsor question "
        "served from its branch, (c) sign-up refused without consent.")
FIG3 = ("Figure 3.  Reading level of the Sponsor's 100 questions (Flesch-Kincaid grade; the stem and each option "
        "scored as sentences).")
FIG4 = "Figure 4.  Correct-answer positions: the bank as supplied and the beta branch files."
IMPACT = [
    ("Impact", "The delivery path works end to end in demo mode. The site validator (R-03, R-11 answer key, region "
     "rule) and the check script (R-01, R-06, R-16, rebuild determinism) can be re-run on every rebuild; routing and "
     "resume (R-20) are checked in the browser, not by these scripts, and Firebase mode is untested. AI-generated "
     "variants can be added "
     "in the next prototype and checked by the same scripts."),
    (None, "Generation work narrows, because the Sponsor accepted the R-21 change (ISSIP Slack, 2026-10-08). The "
     "VCRM plans about 276 variants (24 adaptable scenarios × 9 persona-stage versions + 60 regional). The "
     "heuristic labels 18 adaptable scenarios outside the cultures set, which gives 222 (162 + 60). If regional "
     "variants cover only the cultures questions whose answer holds (1 to 6 of 10), the regional share falls from "
     "60 to 6–36, so about 168–198 variants in total. The R-13 rewrites add about 80 base-question revisions to "
     "the review load; because every branch shares the base text, each is reviewed once. The first labeling run "
     "must confirm the number of adaptable "
     "scenarios: R-05 needs at least 20 adaptable scenarios or attached resources per persona or stage pair, and "
     "can also be met with persona-matched resources."),
    (None, "The next prototype drops accounts: progress and scores stay in the candidate's browser, so the "
     "consent time, deletion path, server-side consent checks and Firebase emulator tests are needed only if "
     "ISSIP needs to verify a candidate's quiz score before the interview or wants aggregate results. One design "
     "decision is open: the site re-randomizes question order on every attempt, so the generator's "
     "persona-specific question ordering never reaches a candidate; the team will either drop that technique or "
     "have the site keep the stored order."),
    ("Validated or modified requirements", "Table 1 lists the requirements verified or changed by the beta "
     "(R-01, R-03, R-05, R-06, R-11, R-12, R-13, R-16, R-20, R-21 and R-22). The full table is "
     "ISSIP_Requirements_VCRM_V2.1.xlsx, which also records the beta result and status of each row."),
]
TABLE1_CAPTION = "Table 1.  Updated requirements table (beta results and proposed changes)."
TABLE1 = [
    ("R-01", "Every question in every branch shall carry exactly one of the six T6-Model dimension labels: disciplines, systems, cultures, technologies, practices, mindsets.", "Functional",
     "Verified by test: 5,400 of 5,400 questions in the 54 beta branches carry a valid label; placeholder tags replaced in the beta copy and, with Ittehad's agreement, in the PDR-folder copy of the site on 2026-10-06; the older General/Survey Site copy still uses placeholders."),
    ("R-03", "Fifty-four branch question sets (3 personas × 3 career stages × 6 regions) shall be delivered, each containing exactly 100 questions, in JSON, CSV and HTML form.", "Functional",
     "Partly verified: validator in full mode, 54 of 54 JSON files with 100 questions each, 0 errors. CSV and HTML exports are not yet counted as site deliverables."),
    ("R-05", "Any two branches that differ in persona or in career stage shall differ in at least 20 rewritten scenarios or attached resources. Any two branches that differ only in region shall differ in all ten cultures questions and in nothing else.", "Performance",
     "Not met, as expected: 0 differing stems in all 1,431 branch pairs, because no rewritten variant exists yet. Change accepted by the Sponsor (ISSIP Slack, 2026-10-08): region-only pairs differ exactly in the cultures questions that have regional variants. Open: whether 20 adaptable scenarios or resources exist (the heuristic finds 18 scenarios outside the cultures set)."),
    ("R-06", "No single answer position (A–D) shall hold the correct answer for more than 30% of the questions in any branch.", "Performance",
     "Verified by test: 25% for each letter in all 54 branches (bank as supplied: correct choice listed first for 100 of 100)."),
    ("R-11", "No personalized variant shall change the correct answer or the competency a question tests. The correct answer for each question ID shall be identical in all 54 branches.", "Public health, safety, and welfare",
     "V2.0 raised R-11 from a desired outcome ('should') to a requirement ('shall'); the SOW had kept it as desired at the Sponsor's request on 2026-09-14. The Sponsor confirmed the firm rule (ISSIP Slack, 2026-10-08). Partly verified: the single answer key is identical in all 54 branches (0 mismatches). No personalized variant exists yet, so the competency clause is untested."),
    ("R-12", "Branch files shall be UTF-8 encoded. Dates, currency and units shall be written in internationally unambiguous form. Non-Latin and right-to-left text shall display correctly.", "Global",
     "Partly verified: 54 of 54 files decode as strict UTF-8 and the bank has 0 replacement characters. Rendering in three browsers and on a phone has not been run."),
    ("R-13", "Question and resource text shall be readable at a US grade 12 reading level or below.", "Cultural, social",
     "Changed by the team from grade 10 to grade 12 after the beta. Not met yet: mean grade 14.8; 80 of 100 questions above grade 12 (stem and each option scored as sentences; mean 16.1 if scored as one passage). The team rewrites the questions above 12, SME-reviewed (R-08), answers unchanged (R-11). These base-question rewrites go through the R-08 review as further batches."),
    ("R-16", "Branches shall contain only questions supplied by ISSIP.", "Constraint",
     "Verified by test: 54 of 54 branches hold exactly Q001–Q100."),
    ("R-20", "The same profile (persona, career stage, region) shall always route to the same branch with identical content; only question order shall change between attempts.", "Reliability",
     "Largely verified by test in demo mode: 10 of 10 attempts recorded the same branch ID and version with 10 distinct orders; resume restored answers, flag and the first six order positions; branch file hashed identically on two fetches; 54 of 54 files identical across two from-scratch builds. Firebase mode not tested. Two gaps remain: resume was compared on the first six positions of the order, and the file hash was taken on two fetches rather than once per attempt."),
    ("R-21", "Each of the ten cultures questions shall exist in six regional variants (East Asia, South Asia, Middle East, Africa, South America, Western). A branch shall carry only the variant for its region.", "Functional",
     "Not met as written: 4 of 10 questions (Q030, Q031, Q033, Q034) ask for a named organization and cannot be reframed; 5 (Q035–Q039) may be reframable if a subject-matter reviewer confirms the answer holds in the target region; Q032 is a scenario that can be reframed. Change accepted by the Sponsor (ISSIP Slack, 2026-10-08): regional variants only for cultures questions whose correct answer holds in the target region, confirmed in SME review; named-organization questions stay identical in every branch. Open: the site's Africa card includes North Africa, while the Sponsor's examples put Egypt under the Middle East."),
    ("R-22", "The site shall store personal data only with recorded consent and only in the listed account fields. Each record shall be visible only to that candidate and administrators, and shall be deletable on request.", "Public health, safety, and welfare (privacy)",
     "Partly verified: the client-side consent gate works and the account record holds the 10 fields the rules allow. Not met: attempt records store 9 further fields not named in the consent text; demo mode stores no consent time; Firebase login accounts and attempts are not consent-gated on the server; in demo mode any signed-in user can read any profile; there is no deletion path; rules reviewed, not executed. Change accepted by the Sponsor (ISSIP Slack, 2026-10-08): the site shall store no personal data: the routing answers select the version and progress and scores stay on the candidate's device (the PDR rule). Accounts and a consent statement aligned with ISSIP's existing consent form only if ISSIP needs to verify a candidate's quiz score before the interview or wants aggregate results; the Sponsor answered that ISSIP needs neither at this stage."),
]
TABLE1_FOOTER = "Version 2.1, Last Modified 2026-10-06"
SPONSOR_REVIEW = ("The Sponsor reviewed the requirement changes on ISSIP Slack on 2026-10-08 (Jim Spohrer, 18:24 ET), "
                  "asking the team to keep the design simple so that it finishes on time. R-21 and R-05 (regional "
                  "variants only for cultures questions whose answer holds in the target region): accepted. R-22 (no "
                  "personal data; accounts only if ISSIP needs to verify quiz scores or wants aggregate results): ISSIP "
                  "needs neither at this stage. R-11: kept as a firm rule. He added that the design may assume a "
                  "growing question bank if that is easier, and that a fixed bank is fine. R-13 was changed by the team "
                  "(target grade 12) and was not among the questions sent to the Sponsor.")
AI_STATEMENT = [
    ("Generative AI use", "ISSIP places no restrictions on AI use (Sponsor, ISSIP Slack, 2026-09-11) and "
     "encouraged the team to use AI tools (ISSIP Slack, 2026-09-26). The exporter, the check scripts, the beta test "
     "runs and their records, the privacy review, the classification of the cultures questions, the figures, the "
     "requirements table V2.1, and the drafting and revisions of this report were produced with "
     "Claude (Anthropic) — Claude Opus 5.5 and Claude Fable 5.1 in Claude Code, with Claude Sonnet 5.5 and "
     "Claude Opus 5.5 subagents — at Guilherme Franca's direction; independent AI reviews of the drafts were also "
     "run. The generator itself (the personalize package) was written on 2026-09-30 with Claude Sonnet 5 from a "
     "Claude Fable 5.1 specification (see AI-USE.md). The team is responsible for the final content. Every test result in this "
     "report comes from the saved test records in the team repository (beta/results); planning figures (about 276 "
     "variants, 18 adaptable scenarios) come from VCRM V2.1 and the alpha prototype."),
    ("Reference", "Anthropic. (2026, October 6). Beta prototype integration, testing, report drafting and revision "
     "[Generative AI chats]. Claude Opus 5.5, Claude Fable 5.1 and Claude Sonnet 5.5 in Claude Code."),
]
