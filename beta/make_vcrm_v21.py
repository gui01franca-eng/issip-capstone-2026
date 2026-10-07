"""Make ISSIP_Requirements_VCRM_V2.1.xlsx from Ittehad's V2.0: beta notes, results, status + proposed changes.

AI-generated: written with Claude (Anthropic): Claude Opus 5.5 and Claude Fable 5.1 in Claude Code, with Claude
Sonnet 5.5 and Claude Opus 5.5 subagents, on 2026-10-06 at the direction of Guilherme Franca. See 09 Repo/AI-USE.md.
Existing notes are kept; beta text is appended.
One V2.0 note is corrected (R-13: the Slack record does not show a grade-12 cap from the Sponsor).
R-13 itself is changed (2026-10-06, team decision): the description now reads grade 12 or below; the change is
recorded in the Notes, not in the description.
R-22 position (2026-10-06 night, team decision): no accounts by default, back to the PDR rule that the site stores no
personal data; accounts, a consent statement, consent time and a deletion path only if ISSIP needs to verify a
candidate's quiz score before the interview or wants aggregate results. The R-22 note, Status and open item (1) carry
it; the V2.0 R-22 note is kept as written.
Audit B (2026-10-06, late night): R-05 joins the Sponsor-review list in the footer and R-13 is reported for information
(M1); the kept V2.0 R-22 note is labeled as V2.0 history and the beta note as superseding it (M6); R-13's procedure,
resources and success criterion now match the grade-12 target and the tool actually used (M7); R-20 is PARTIAL with its
two gaps noted (M8); the R-08 note records the about 80 base-question rewrites (M12); the status of the team site's
dimension tags is corrected in the R-01 note and open item 7 (M11).
Audit B2 (2026-10-06, late night): the condition for bringing accounts back reads the same in the R-22 note and open
items (1) and (12) (N1); "honor" (N6); the R-13 note keeps the V2.0 criterion as history (M7); G9 adds the R-13
base-question rewrites as further review batches (M12).
Usage: python make_vcrm_v21.py <V2.0.xlsx> <out.xlsx>
"""
import shutil
import sys
from copy import copy
from pathlib import Path

import openpyxl
from openpyxl.styles import PatternFill

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
shutil.copyfile(src, dst)
wb = openpyxl.load_workbook(dst)
ws = wb["VCRM"]

BETA = "Beta 2026-10-06: "
BETA_R22 = "Beta 2026-10-06 (supersedes the V2.0 direction): "  # M6: the V2.0 R-22 note below it is history
V20_R22 = "V2.0 note (10/5): "
notes = {
    "R-01": BETA + "verified by test on the 54 beta branch files: 5,400 of 5,400 questions carry one of the six T6 labels. "
            "The placeholder tags were replaced with the six T6 labels in the beta copy and, with Ittehad's agreement, in the "
            "PDR-folder copy of the site on 2026-10-06; the older General/Survey Site copy still uses placeholders, "
            "so open item 7 stays open.",
    "R-03": BETA + "partially verified. Validator in full mode: 54 of 54 JSON branch files, 100 questions each, 0 errors (54 warnings, all for Q069, "
            "which has no hint in the Sponsor's bank). "
            "CSV and HTML per branch are produced by the generator but were not counted as site deliverables yet.",
    "R-05": BETA + "NOT met yet, as expected: 0 differing stems across all 1,431 branch pairs because no AI-rewritten variant exists. "
            "Key question for the first labeling run: are there at least 20 adaptable scenarios or attached resources per pair? "
            "The heuristic finds 18 adaptable scenarios outside the cultures set; R-05 can also be met with persona-matched resources. "
            "PROPOSED CHANGE for Sponsor review (follows the R-21 change): region-only pairs differ exactly in the cultures questions that have regional variants.",
    "R-06": BETA + "verified by test: one balanced key gives 25/25/25/25 in every branch (max share 25% <= 30%). "
            "The bank as supplied lists the correct choice first for 100 of 100 questions.",
    "R-08": BETA + "about 80 base-question rewrites for R-13 are added to the review load as further batches.",
    "R-11": BETA + "PARTLY verified: the single answer key is identical in all 54 branches (0 answer-letter and 0 option-text mismatches; the exporter builds one key for the bank). "
            "No personalized variant exists yet (0 differing stems in 1,431 pairs), so the competency clause, which the V2.0 procedure tests by inspecting the R-09 log, is untested.",
    "R-12": BETA + "partially verified: 54 of 54 files decode as strict UTF-8; 0 replacement characters in the bank. Multi-browser and phone rendering not yet run.",
    "R-13": BETA + "changed by the team from grade 10 to grade 12 or below (the Sponsor allowed changing any question, 2026-09-13). "
            "Not met yet on the bank: mean grade 14.8, 80 of 100 above grade 12 (primary scoring; 16.1 / 91 if scored as one passage); "
            "20 of 100 at or below 12. The team rewrites the questions above 12, each SME-reviewed (R-08) with the answer unchanged (R-11). "
            "Previous criterion (V2.0): mean ≤ 10.0, no item above 12.0.",
    "R-16": BETA + "verified by test: 54 of 54 branches contain exactly the bank's Q001-Q100.",
    "R-20": BETA + "largely verified by test in the site (demo mode): 10 of 10 attempts on one profile recorded the same branch ID and version, with 10 distinct orders; "
            "the branch file hashed identically on two fetches (the hash was not taken once per attempt); save, full page reload and resume restored "
            "answers, flag and the first six positions of the stored order. "
            "Two from-scratch generator+exporter builds: 54 of 54 files byte-identical. Firebase mode not tested. "
            "Two gaps remain: resume was compared on the first six positions of the order, and the file hash was taken on two fetches "
            "rather than once per attempt.",
    "R-21": BETA + "NOT met as written. The team's reading of the ten cultures questions (results/2026-10-06-r21-cultures-inspection.md; goes to ISSIP's reviewers): "
            "4 of 10 (Q030 Fraunhofer, Q031 JST, Q033 and Q034 El Sistema) ask for a named organization and cannot be reframed without changing the answer; "
            "5 (Q035-Q039) teach a concept through one country's example and may be reframable if a subject-matter reviewer confirms the answer still holds "
            "in the target region (for example, QR payments also fit India's UPI or Brazil's Pix); Q032 is a scenario that can be reframed. "
            "PROPOSED CHANGE for Sponsor review: regional variants only for cultures questions whose correct answer holds in the target region, confirmed in SME review; "
            "named-organization questions stay identical in every branch. "
            "Open item: the site's Africa card includes North Africa, while the Sponsor's examples put Egypt under the Middle East.",
    "R-22": BETA_R22 + "PARTLY verified. Consent gate verified in the site: sign-up without consent is blocked and creates no account; with consent, the account record holds the 10 fields the rules allow. "
            "Not met: attempt records store 9 further fields (order, answers, flags, timestamps and similar) not named in the consent text; the demo backend stores no consent time; "
            "Firebase login accounts and attempts are not consent-gated on the server; in demo mode any signed-in user can read any profile; there is no deletion path "
            "except the Firebase console; the consent text is still a draft. "
            "Static rules review: all six properties are present in the rules (users create requires consent.accepted == true). Rules reviewed, not executed. "
            "The test was changed from the V2.0 emulator tests to a static review, so the V2.0 criterion (4 of 4 rule tests pass; deletion leaves no user or attempt documents) is not yet met. "
            "PROPOSED CHANGE: the site shall store no personal data: the routing answers select the version and progress and scores stay on the candidate's device (the PDR rule). "
            "Accounts and a consent statement aligned with ISSIP's existing consent form only if ISSIP needs to verify a candidate's quiz score before the interview or wants aggregate results; Sponsor to confirm.",
}
# Results (column H) and Status (column I) for the rows tested in the beta; the other rows stay "Pending".
GREEN, YELLOW, RED = "C6EFCE", "FFEB9C", "FFC7CE"
results = {
    "R-01": ("5,400 of 5,400 questions carry a valid label", "PASS (beta)", GREEN),
    "R-03": ("54 of 54 JSON files, 0 errors; CSV and HTML not yet counted", "PARTIAL (beta)", YELLOW),
    "R-05": ("0 differing stems in 1,431 pairs (no variants yet)", "FAIL (beta)", RED),
    "R-06": ("25/25/25/25 in all 54 branches", "PASS (beta)", GREEN),
    "R-11": ("0 answer mismatches in 54 branches; no personalized variant to test", "PARTIAL (beta)", YELLOW),
    "R-12": ("54 of 54 files strict UTF-8; rendering not yet run", "PARTIAL (beta)", YELLOW),
    "R-13": ("Mean grade 14.8; 92 of 100 above 10; 80 above 12", "FAIL (beta)", RED),
    "R-16": ("54 of 54 branches hold exactly Q001-Q100", "PASS (beta)", GREEN),
    "R-20": ("10 of 10 attempts same branch and version; resume restored (demo mode)", "PARTIAL (beta)", YELLOW),
    "R-21": ("4 of 10 name an organization; 5 need SME review; 1 reframable", "FAIL (beta)", RED),
    "R-22": ("Consent gate works; 9 further attempt fields; no deletion path", "PARTIAL (beta)", YELLOW),
}
yellow = PatternFill("solid", fgColor="FFF2CC")
FLAG_WORDS = ("PROPOSED CHANGE", "NOT met", "Not met", "FAILS")  # notes that carry a change or an unmet result get the yellow fill
# R-13 (decision of the team Treasurer, 2026-10-06): the target is grade 12, set by the team, not a Sponsor question.
R13_OLD_DESC = "Question and resource text shall be readable at a US grade 10 reading level or below."
R13_NEW_DESC = "Question and resource text shall be readable at a US grade 12 reading level or below."
# M7 (audit B): the R-13 procedure, resources and success criterion follow the grade-12 target and the tool the beta used
R13_OLD_E = "Compute the Flesch-Kincaid grade of every stem plus options, per branch."
R13_OLD_F = "Python textstat"
R13_OLD_G = "Mean grade ≤ 10.0 in every branch; no item above 12.0"
R13_NEW_E = "Compute the Flesch-Kincaid grade of every question per branch, scoring the stem and each answer option as its own sentence."
R13_NEW_F = "Python; personalize.readability (project Flesch-Kincaid implementation)"
R13_NEW_G = "No question above grade 12.0 and mean reported (stem and each answer option scored as its own sentence)"
# M12 (audit B): R-08 gets a note only (no beta result or status: the row stays Pending)
NOTE_ONLY = {"R-08"}
# M12 (audit B2): its success criterion (G9) also counts the R-13 base-question rewrites as further review batches
R08_OLD_G = "100% of variants (≈ 276 in 34 batches) carry a named reviewer's sign-off before handover"
R08_G_SUFFIX = " plus the R-13 base-question rewrites (about 80) as further batches"
hit = set()
for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
    rid = str(row[0].value or "").strip()
    if rid in notes:
        cell = row[9]
        old = (cell.value or "").strip()
        if rid == "R-13":
            # V2.0 attributed a grade-12 cap to the Sponsor; the record does not show it
            fixed = old.replace("The Sponsor endorsed a grade-12 cap (9/11). ", "")
            if fixed == old:
                raise SystemExit("R-13 V2.0 note changed: check the correction")
            old = fixed
            if str(row[1].value or "").strip() != R13_OLD_DESC:
                raise SystemExit("R-13 V2.0 description changed: check the new text")
            row[1].value = R13_NEW_DESC  # value only; the cell keeps its V2.0 style
            for col, old_v, new_v in ((4, R13_OLD_E, R13_NEW_E), (5, R13_OLD_F, R13_NEW_F), (6, R13_OLD_G, R13_NEW_G)):
                if str(row[col].value or "").strip() != old_v:
                    raise SystemExit(f"R-13 V2.0 {row[col].coordinate} changed: check the new text")
                row[col].value = new_v  # value only; the cell keeps its V2.0 style
        if rid == "R-08":
            if str(row[6].value or "").strip() != R08_OLD_G:
                raise SystemExit("R-08 V2.0 success criterion (G9) changed: check the appended text")
            row[6].value = R08_OLD_G + R08_G_SUFFIX  # value only; the cell keeps its V2.0 style
        if rid == "R-22":
            # M6: the kept V2.0 note opens with "Reverses V1.2 R-22 ..."; label it as V2.0 history
            if not old.startswith("Reverses V1.2 R-22"):
                raise SystemExit("R-22 V2.0 note changed: check the V2.0 label")
            old = V20_R22 + old
        cell.value = (old + "\n" if old else "") + notes[rid]
        if any(w in notes[rid] for w in FLAG_WORDS):
            cell.fill = yellow
        if rid in results:
            text, status, color = results[rid]
            row[7].value = text
            row[8].value = status
            row[8].fill = PatternFill("solid", fgColor=color)
        hit.add(rid)
missing = set(notes) - hit
if missing:
    raise SystemExit(f"rows not found: {sorted(missing)}")
assert set(results) | NOTE_ONLY == set(notes) and not (set(results) & NOTE_ONLY)
ws.column_dimensions["H"].width = 30
ws.column_dimensions["I"].width = 16

# Proposed single test owner per requirement (VCRM Part 1 asks for one). Split by area:
# Gui = generator, data checks, budget; Ittehad = site and requirements; Samridhi = Sponsor,
# SME review, whitepaper, schedule commitments; Michael = provenance, analysis checks, cost.
OWNERS = {
    "Guilherme": ["R-01", "R-03", "R-05", "R-06", "R-16", "R-17"],
    "Ittehad": ["R-12", "R-19", "R-20", "R-21", "R-22", "R-23"],
    "Samridhi": ["R-02", "R-08", "R-09", "R-14", "R-18"],
    "Michael": ["R-04", "R-07", "R-10", "R-11", "R-13", "R-15"],
}
owner_of = {rid: who for who, ids in OWNERS.items() for rid in ids}
hdr = ws.cell(row=1, column=11)
hdr.value = "Test owner (proposed)"
src_hdr = ws.cell(row=1, column=10)
hdr.font = copy(src_hdr.font); hdr.fill = copy(src_hdr.fill); hdr.alignment = copy(src_hdr.alignment); hdr.border = copy(src_hdr.border)
ws.column_dimensions["K"].width = 16
assigned = 0
for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
    rid = str(row[0].value or "").strip()
    if rid in owner_of:
        c = ws.cell(row=row[0].row, column=11, value=owner_of[rid])
        ref = row[9]
        c.font = copy(ref.font); c.alignment = copy(ref.alignment); c.border = copy(ref.border)
        assigned += 1
if assigned != 23:
    raise SystemExit(f"expected 23 owners, assigned {assigned}")

OLD_TAIL = "Results and Status will be filled in after testing."
# R-22 (team decision, 2026-10-06 night): no accounts by default, so V2.0's open item (1) is restated.
OLD_ITEM1 = "(1) R-22 privacy: the account-based site reverses the earlier no-personal-data requirement."
NEW_ITEM1 = ("(1) R-22: after the beta the team returns to the no-personal-data rule (no accounts) unless ISSIP needs to "
             "verify a candidate's quiz score before the interview or wants aggregate results; Sponsor to confirm.")
# M11 (audit B): the PDR-folder copy of the team site got the six T6 labels on 2026-10-06; only the older copy still has placeholders
OLD_ITEM7 = "(7) R-01 survey-site dimension tags are still placeholders."
NEW_ITEM7 = ("(7) R-01 survey-site dimension tags: replaced in the beta copy and, with Ittehad's agreement, in the PDR-folder copy "
             "of the site on 2026-10-06; the older General/Survey Site copy still uses placeholders.")
for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
    v = str(row[0].value or "")
    if v.startswith("Open items"):
        if OLD_TAIL not in v:
            raise SystemExit("Open items row changed: check the tail sentence")
        if OLD_ITEM1 not in v:
            raise SystemExit("Open items row changed: check item (1)")
        if OLD_ITEM7 not in v:
            raise SystemExit("Open items row changed: check item (7)")
        v = v.replace(OLD_ITEM1, NEW_ITEM1)
        v = v.replace(OLD_ITEM7, NEW_ITEM7)
        v = v.replace(OLD_TAIL,"Results and Status are filled in for the rows tested in the beta (PASS, PARTIAL or FAIL (beta)); untested rows stay Pending.")
        row[0].value = v + (" Added by the beta (2026-10-06): (9) R-21 conflicts with R-11 for the 4 cultures questions that ask for a named organization "
                            "and is uncertain for 5 more (SME review); only Q032 is clearly reframable. "
                            "(10) R-13: the team changed the target from grade 10 to grade 12 (2026-10-06); the bank as supplied does not meet it "
                            "(80 of 100 questions above grade 12), and about 80 rewrites are planned, each SME-reviewed (R-08) with the answer unchanged (R-11). "
                            "(11) The site reshuffles every attempt, so the generator's "
                            "persona-specific question ordering (dimension blocks) never reaches a candidate: keep the shuffle or honor the file order? "
                            "(12) R-22, only if ISSIP needs to verify a candidate's quiz score before the interview or wants aggregate results (accounts return): record consent time in every backend, define the field list and the deletion-request path, and add server-side consent checks for attempts and login accounts. "
                            "(13) R-21 region groupings: the site's Africa card includes North Africa, while the Sponsor's examples put Egypt under the Middle East.")
    if v.startswith("Team ISSIP"):
        row[0].value = ("Team ISSIP | EDSGN 460W-013 | Fall 2026 | Version 2.1 | Last modified 2026-10-06 | "
                        "Verification plan approved: pending (Sponsor review of R-05, R-11, R-21, R-22 pending; "
                        "R-13 changed by the team (grade 12), reported for information) | Requirements owner: Ittehad Hasnat Sian")
wb.save(dst)
print("updated", sorted(hit), "->", dst)
