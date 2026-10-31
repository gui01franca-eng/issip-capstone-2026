# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) - beta prototype.
# AI-generated: written with Claude (Anthropic; Claude Sonnet 5.5, a subagent of a Claude Code workflow, via
# Claude Code) on 2026-10-30 at the direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution
# record and the course GenAI-policy note.
"""beta/check_site_branches.py after its 2026-10-30 revision, on INVENTED data only (the question text below is made
up for these tests; no ISSIP question text is in this file or in the repository by way of it).

Two main fixtures (and small variations of them), written to a temporary folder and run through the script as a
subprocess, like the real checker is run:
  * beta-2 shaped, 2 branches: every branch carries the same text, source is 'original' or absent;
  * draft-2 shaped, 4 branches (2 personas x 2 regions): every branch carries different text, every question carries a
    'source' such as 'variant-sector-stage', the cultures questions have regional versions, and the one question
    above grade 12.0 sits in the THIRD branch, never the first.
They exercise the three changes: R-13 scores every branch, R-05 judges region siblings against the rule the Sponsor accepted
(region-only pairs differ exactly in the cultures questions that have regional variants: no differing question outside the
cultures set, no differing cultures question without a regional version) and counts the pairs that differ per question,
and the label "carries the Sponsor's original text only" is printed only when no question has source != 'original' (the
per-branch table gives each branch's count of rewritten questions)."""
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

import pytest

from personalize.readability import flesch_kincaid_grade

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "beta" / "check_site_branches.py"
SAMPLE_BANK = Path(__file__).resolve().parent / "sample_bank.csv"  # 12 invented questions, Q001-Q012

QIDS = [f"Q{n:03d}" for n in range(1, 13)]
# The sample bank's dimensions in order: Q003, Q004 and Q005 are its cultures questions.
DIMENSIONS = ["disciplines", "systems", "cultures", "cultures", "cultures", "technologies", "practices",
              "mindsets", "mindsets", "disciplines", "practices", "mindsets"]
PLAIN_OPTIONS = {"A": "Ask the team", "B": "Wait a week", "C": "Skip the step", "D": "Close the file"}
HARD_STEM = ("Which of the following organizational interoperability considerations demonstrates "
             "comprehensive multidisciplinary institutionalization?")
HARD_OPTIONS = {"A": "Institutionalizing interoperability mechanisms", "B": "Operationalizing multidisciplinary accountability",
                "C": "Standardizing organizational responsibilities", "D": "Centralizing administrative documentation"}
# Two items either side of the R-13 limit, so the boundary is pinned from both sides: the first grades between 12 and 13
# (about 12.6, above the limit but under 13), the second between 11 and 12 (about 11.7, under the limit).
MID_STEM = "Which of these actions is best for the team?"
OVER_12_OPTIONS = {"A": "Coordination", "B": "Standardize the responsibilities", "C": "Organize the accountability",
                   "D": "Centralize the administration"}
UNDER_12_OPTIONS = {"A": "Coordination", "B": "Standardization", "C": "Organization", "D": "Centralization"}
# The wording the report records for the R-05 change the Sponsor accepted (beta/report_content.py, TABLE1 row R-05).
R05_WORDING = "region-only pairs differ exactly in the cultures questions that have regional variants"
NO_VERSION = "  - differing cultures questions with no regional version"  # the R-05 line that starts like this


# ------------------------------------------------------------------ invented fixtures
def _grade(stem, options):
    """The primary R-13 scoring, written out independently of the script: the stem and each option as a sentence."""
    return flesch_kincaid_grade(" ".join([stem] + [o + "." for o in options.values()]))


def _question(qid, stem, options, source=None):
    q = {"id": qid, "dimension": DIMENSIONS[QIDS.index(qid)], "subtopic": "invented", "stem": stem,
         "options": options, "answer": "ABCD"[QIDS.index(qid) % 4],
         "explanation": f"Invented explanation for {qid}.", "resource_url": "https://example.org/invented"}
    if source is not None:
        q["source"] = source
    return q


def _file(persona, region, version, questions, stage="sx"):
    rewritten = sum(q.get("source", "original") != "original" for q in questions)
    return {"branch_id": f"{persona}_{stage}_{region}", "persona": persona, "career_stage": stage, "region": region,
            "version": version, "content_sha": "0" * 64,
            "generated": {"exporter": "invented fixture", "variants_used": rewritten}, "questions": questions}


def beta2_file(persona, region, *, with_source, stage="sx", stems=None):
    """Every branch carries the same text (Q010 is above grade 12.0 in all of them), except the stems in `stems`."""
    questions = []
    for n, qid in enumerate(QIDS, start=1):
        stem, options = (HARD_STEM, HARD_OPTIONS) if qid == "Q010" else (f"Which choice is best for task {n}?", PLAIN_OPTIONS)
        questions.append(_question(qid, (stems or {}).get(qid, stem), dict(options), "original" if with_source else None))
    return _file(persona, region, "beta-2", questions, stage)


def beta2_files():
    """2 branches that differ only in region (one carries source 'original', the other has no source field)."""
    return [beta2_file("pa", "r1", with_source=True), beta2_file("pa", "r2", with_source=False)]


def beta2_files_4():
    """The same original text in 4 branches (2 personas x 2 regions), so persona/stage and region pairs both exist."""
    return [beta2_file(p, r, with_source=(p == "pa")) for p in ("pa", "pb") for r in ("r1", "r2")]


LEAKS = ["stem", "options", "answer", "explanation", "resource_url"]  # what a region sibling can differ in


def draft2_file(persona, region, *, hard_q004=False, original=(), leak=None):
    """`leak` = (question ID, field): that field of that question differs in pa r2 only, with the source unchanged."""
    questions = []
    for n, qid in enumerate(QIDS, start=1):
        stem = f"A {persona} team asks which choice is best for task {n}?"
        options = {k: f"{v} ({persona})" for k, v in PLAIN_OPTIONS.items()}
        source = "variant-sector-stage"
        if qid == "Q001":
            source = "plain-rewrite"
        if qid == "Q002":
            source = "variant-leadin"
        if qid == "Q004":  # a regional version in every region
            stem, source = f"In {region}, a {persona} team asks which choice is best for task {n}?", "variant-region+leadin"
            if hard_q004:
                stem, options = HARD_STEM, dict(HARD_OPTIONS)
        if qid == "Q005" and persona == "pa" and region == "r2":  # a regional version for one persona only
            stem, source = "In r2, a pa team asks which choice is best for task 5?", "variant-region+leadin"
        if qid in original:
            stem, options, source = f"Which choice is best for task {n}?", dict(PLAIN_OPTIONS), "original"
        q = _question(qid, stem, options, source)
        if leak and leak[0] == qid and (persona, region) == ("pa", "r2"):
            how = leak[1]
            assert how in LEAKS
            if how == "stem":
                q["stem"] += " Note for r2."
            elif how == "options":
                q["options"]["A"] += " (r2)"
            elif how == "answer":
                q["answer"] = "A" if q["answer"] != "A" else "B"
            elif how == "explanation":
                q["explanation"] = f"Invented explanation for {qid}, with an r2 note."
            else:
                q["resource_url"] = "https://example.org/r2"
        questions.append(q)
    return _file(persona, region, "draft-2", questions)


def draft2_files(*, leak=None):
    """pa r1, pa r2, pb r1, pb r2 in file-name order. The only item above grade 12.0 is Q004 of pb_sx_r1, the THIRD
    branch. Both pb branches carry Q002 as the original text (so they have 11 rewritten questions, the pa ones 12)."""
    return [draft2_file("pa", "r1"), draft2_file("pa", "r2", leak=leak),
            draft2_file("pb", "r1", hard_q004=True, original=("Q002",)), draft2_file("pb", "r2", original=("Q002",))]


def write_branches(root, name, files):
    folder = root / name
    folder.mkdir()
    for f in files:
        (folder / f"{f['branch_id']}.json").write_text(json.dumps(f, indent=2, ensure_ascii=False), encoding="utf-8")
    return folder


def run_check(branches_dir, rebuild=None):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    args = [sys.executable, str(SCRIPT), str(branches_dir), str(SAMPLE_BANK)] + ([str(rebuild)] if rebuild else [])
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", env=env)
    assert result.returncode == 0, result.stderr
    return result.stdout


def line_starting(out, prefix):
    """The one report line that starts with prefix."""
    found = [line for line in out.splitlines() if line.startswith(prefix)]
    assert len(found) == 1, f"{len(found)} lines start with {prefix!r}"
    return found[0]


def table_row(out, branch):
    return [c.strip() for c in line_starting(out, f"| {branch} |").strip("|").split("|")]


# ------------------------------------------------------------------ the fixtures themselves
def test_fixture_texts_have_the_grades_the_tests_assume():
    """If personalize.readability changes, fail here, not in a puzzling count further down."""
    assert _grade(HARD_STEM, HARD_OPTIONS) > 13
    assert 12 < _grade(MID_STEM, OVER_12_OPTIONS) < 13  # above the limit, under 13
    assert 11 < _grade(MID_STEM, UNDER_12_OPTIONS) < 12  # under the limit, over 11
    above =[(f["branch_id"], q["id"]) for f in draft2_files() for q in f["questions"] if _grade(q["stem"], q["options"]) > 12]
    assert above == [("pb_sx_r1", "Q004")]  # one item above 12.0 in 48, and it is not in the first branch
    above = [(f["branch_id"], q["id"]) for f in beta2_files() for q in f["questions"] if _grade(q["stem"], q["options"]) > 12]
    assert above == [("pa_sx_r1", "Q010"), ("pa_sx_r2", "Q010")]


# ------------------------------------------------------------------ beta-2 shaped input (2 branches)
def test_beta2_input_keeps_the_original_text_label_and_scores_every_branch(tmp_path):
    out = run_check(write_branches(tmp_path, "beta2", beta2_files()))
    # (3) no question has source != 'original' (one file says 'original', the other has no field): the label stays
    assert line_starting(out, "  - AI-rewritten stems present in the files:") == (
        "  - AI-rewritten stems present in the files: 0 (beta-2 carries the Sponsor's original text only)")
    # (1) R-13 scores both branches (24 instances), not just the first, against the V2.2 target
    assert line_starting(out, "- **R-13**") == (
        "- **R-13** Flesch-Kincaid grade of every question in all 2 branches (24 question instances); "
        "all branches carry the same text in beta-2 (V2.2 target: no question above grade 12.0, mean reported):")
    primary = line_starting(out, "  - PRIMARY")
    assert "above grade 12: 2 of 24 (1 distinct question ID)" in primary
    assert "(pa_sx_r1, Q010)" in primary
    assert "mean ≤ 10.0" not in out and "target exactly 10" not in out  # the stale V2.0 / pre-10/08 targets are gone
    assert line_starting(out, "  - sensitivity").endswith("above grade 12: 2 of 24")
    row = table_row(out, "pa_sx_r1")
    assert row[1] == "12" and row[2] == "0" and row[6] == "1"  # questions, rewritten (none), above 12.0
    assert table_row(out, "pa_sx_r2")[1:] == row[1:]  # the same text gives the same numbers
    # (2) R-05: the only pair is region-only, it differs in nothing, and there is no persona/stage pair
    assert line_starting(out, "- **R-05**") == (
        "- **R-05** branch pairs: 1 (0 differ in persona or stage, 1 region-only). Stems differing — persona/stage pairs: "
        "min n/a, max n/a (no such pairs) (target ≥ 20); region-only pairs: min 0, max 0 (target, as the Sponsor "
        f"accepted it on 2026-10-08: \"{R05_WORDING}\")")
    assert line_starting(out, "  - region-only pairs that differ, per cultures question (of 1 region-only pair;").endswith(
        "Q003 0, Q004 0, Q005 0")
    assert line_starting(out, NO_VERSION) == (
        NO_VERSION + " (neither sibling's source contains 'region'), counted per region-only pair and question: 0 of 0 (target 0)")
    assert line_starting(out, "  - region-only pairs that differ in a question outside") == (
        "  - region-only pairs that differ in a question outside the cultures set: 0 of 1 (target 0)")


# ------------------------------------------------------------------ draft-2 shaped input (4 branches)
def test_draft2_input_scores_a_question_above_12_in_a_non_first_branch(tmp_path):
    out = run_check(write_branches(tmp_path, "draft2", draft2_files()))
    assert line_starting(out, "- **R-13**") == (
        "- **R-13** Flesch-Kincaid grade of every question in all 4 branches (48 question instances); "
        "the branches carry different text in draft-2 (V2.2 target: no question above grade 12.0, mean reported):")
    primary = line_starting(out, "  - PRIMARY")
    assert "above grade 12: 1 of 48 (1 distinct question ID)" in primary  # a first-branch-only check would say 0 of 12
    assert primary.endswith("(pb_sx_r1, Q004)")
    assert "branches with a question above grade 12: 1 of 4" in line_starting(out, "  - per branch")
    assert [table_row(out, b)[6] for b in ("pa_sx_r1", "pa_sx_r2", "pb_sx_r1", "pb_sx_r2")] == ["0", "0", "1", "0"]
    row = table_row(out, "pb_sx_r1")
    assert row[1] == "12" and float(row[5]) > 12 > float(table_row(out, "pa_sx_r1")[5])  # max column
    # per-branch mean/min/max agree with an independent computation
    for f in draft2_files():
        grades = [_grade(q["stem"], q["options"]) for q in f["questions"]]
        row = table_row(out, f["branch_id"])
        assert row[3:6] == [f"{statistics.mean(grades):.2f}", f"{min(grades):.2f}", f"{max(grades):.2f}"]


def test_r13_boundary_is_strictly_above_12_and_neither_13_nor_11(tmp_path):
    """Three branches, each above the limit through a different item: the first through the hard Q010 (above 13), the
    second through Q011 alone (between 12 and 13), the third holds only Q012 (between 11 and 12), which is under the limit.
    A limit moved to 13 would lose Q011 (in the counts, the table and the branch tally); one moved to 11 would gain Q012."""
    files = [beta2_file("pa", r, with_source=True) for r in ("r1", "r2", "r3")]

    def put(f, n, stem, options):
        f["questions"][n - 1]["stem"], f["questions"][n - 1]["options"] = stem, dict(options)

    for f in files[1:]:
        put(f, 10, "Which choice is best for task 10?", PLAIN_OPTIONS)  # only the first branch keeps the hard Q010
    put(files[1], 11, MID_STEM, OVER_12_OPTIONS)
    put(files[2], 12, MID_STEM, UNDER_12_OPTIONS)
    out = run_check(write_branches(tmp_path, "boundary", files))
    primary = line_starting(out, "  - PRIMARY")
    assert "above grade 12: 2 of 36 (2 distinct question IDs)" in primary  # Q010 in the first branch, Q011 in the second
    assert [table_row(out, b)[6] for b in ("pa_sx_r1", "pa_sx_r2", "pa_sx_r3")] == ["1", "1", "0"]
    assert "branches with a question above grade 12: 2 of 3" in line_starting(out, "  - per branch")


def test_draft2_label_counts_rewritten_questions_per_branch(tmp_path):
    out = run_check(write_branches(tmp_path, "draft2", draft2_files()))
    label = line_starting(out, "  - AI-rewritten stems present in the files:")
    assert label == (
        "  - AI-rewritten stems present in the files: 46 (draft-2 carries rewritten text; questions per branch with "
        "source != 'original': min 11, max 12 of 12; by source: original 2, plain-rewrite 4, variant-leadin 2, "
        "variant-region+leadin 5, variant-sector-stage 35)")
    assert "original text only" not in out
    # the per-branch counts are printed too: the table's "rewritten" column (the pb branches carry Q002 as the original)
    assert "| branch | questions | rewritten | mean | min | max | above 12.0 |" in out.splitlines()
    for f in draft2_files():
        assert table_row(out, f["branch_id"])[2] == str(sum(q["source"] != "original" for q in f["questions"]))
    assert [table_row(out, b)[2] for b in ("pa_sx_r1", "pa_sx_r2", "pb_sx_r1", "pb_sx_r2")] == ["12", "12", "11", "11"]


def test_beta2_per_branch_table_counts_rewritten_questions_per_branch(tmp_path):
    files = beta2_files()
    for q in files[1]["questions"][:3]:
        q["source"] = "plain-rewrite"  # the second file now has 3 rewritten questions, the first still none
    out = run_check(write_branches(tmp_path, "table", files))
    assert [table_row(out, b)[2] for b in ("pa_sx_r1", "pa_sx_r2")] == ["0", "3"]


def test_draft2_region_siblings_differ_exactly_in_the_cultures_questions_that_have_regional_versions(tmp_path):
    out = run_check(write_branches(tmp_path, "draft2", draft2_files()))
    # 2 region-only pairs (pa r1/r2 and pb r1/r2); 4 persona/stage pairs. Q004 has a version in every region, Q005 in
    # one region of one persona only, Q003 has none.
    assert line_starting(out, "- **R-05**").startswith("- **R-05** branch pairs: 6 (4 differ in persona or stage, 2 region-only).")
    assert f"(target, as the Sponsor accepted it on 2026-10-08: \"{R05_WORDING}\")" in line_starting(out, "- **R-05**")
    assert line_starting(out, "  - region-only pairs that differ, per cultures question").endswith("Q003 0, Q004 2, Q005 1")
    # the 3 differing cultures questions (Q004 twice, Q005 once) all have a regional version in at least one sibling
    assert line_starting(out, NO_VERSION).endswith("counted per region-only pair and question: 0 of 3 (target 0)")
    assert line_starting(out, "  - region-only pairs that differ in a question outside") == (
        "  - region-only pairs that differ in a question outside the cultures set: 0 of 2 (target 0)")


def test_the_r05_wording_the_tests_expect_is_the_one_the_report_records():
    """The tests above compare the printed target with R05_WORDING; this ties R05_WORDING to the report itself."""
    assert R05_WORDING in (REPO / "beta" / "report_content.py").read_text(encoding="utf-8")


def test_a_persona_sibling_and_a_stage_sibling_are_not_region_siblings(tmp_path):
    """Branches that differ in persona or in career stage may differ anywhere; only the pair that differs in region
    alone is judged against the rule. Here the persona sibling (pb) and the stage sibling (sy) differ from the others
    in Q008, which is not a cultures question, and nothing is flagged."""
    files = [beta2_file("pa", "r1", with_source=True),
             beta2_file("pa", "r2", with_source=True),
             beta2_file("pb", "r1", with_source=True, stems={"Q008": "A pb team asks which choice is best for task 8?"}),
             beta2_file("pa", "r1", with_source=True, stage="sy", stems={"Q008": "An sy team asks which choice is best for task 8?"})]
    out = run_check(write_branches(tmp_path, "axes", files))
    assert line_starting(out, "- **R-05**").startswith(
        "- **R-05** branch pairs: 6 (5 differ in persona or stage, 1 region-only). Stems differing — persona/stage pairs: "
        "min 1, max 1 (target ≥ 20); region-only pairs: min 0, max 0 (")
    assert line_starting(out, "  - region-only pairs that differ in a question outside") == (
        "  - region-only pairs that differ in a question outside the cultures set: 0 of 1 (target 0)")
    assert line_starting(out, NO_VERSION).endswith(": 0 of 0 (target 0)")


def test_a_question_labelled_cultures_in_either_sibling_is_exempt_as_in_the_site_validator(tmp_path):
    """beta/site/tools/validate-branches.mjs compares a question between region siblings only when neither branch
    labels it cultures; the checker follows the same rule (a dimension that differs between branches is the
    validator's separate complaint, not a second R-05 finding)."""
    files = [beta2_file("pa", "r1", with_source=True), beta2_file("pa", "r2", with_source=True)]
    task8 = files[1]["questions"][7]
    task8["dimension"], task8["stem"] = "cultures", "Which choice is best for task 8 in r2?"
    out = run_check(write_branches(tmp_path, "either", files))
    assert line_starting(out, "  - region-only pairs that differ, per cultures question").endswith("Q003 0, Q004 0, Q005 0, Q008 1")
    assert line_starting(out, "  - region-only pairs that differ in a question outside").endswith("0 of 1 (target 0)")
    # ... but it is still a differing cultures question, and both siblings say 'original': no regional version
    assert line_starting(out, NO_VERSION).endswith(": 1 of 1 (target 0); questions: Q008 1")


@pytest.mark.parametrize("how", LEAKS)
def test_draft2_region_siblings_that_differ_in_a_non_cultures_question_are_flagged(tmp_path, how):
    """Every field a reader could see change counts: stem, options, answer letter, explanation, resource link."""
    out = run_check(write_branches(tmp_path, "leak", draft2_files(leak=("Q008", how))))
    flagged = line_starting(out, "  - region-only pairs that differ in a question outside")
    assert flagged == ("  - region-only pairs that differ in a question outside the cultures set: 1 of 2 (target 0); "
                       "questions: Q008 1")
    # the cultures counts are not disturbed by it
    assert line_starting(out, "  - region-only pairs that differ, per cultures question").endswith("Q003 0, Q004 2, Q005 1")
    assert line_starting(out, NO_VERSION).endswith(": 0 of 3 (target 0)")


@pytest.mark.parametrize("how", LEAKS)
def test_draft2_region_siblings_that_differ_in_a_cultures_question_without_a_regional_version_are_flagged(tmp_path, how):
    """Q003 is a cultures question that has no regional version (its source says 'variant-sector-stage' in both
    siblings), so a difference in any visible field is counted against the accepted rule even though the question is a
    cultures one. The per-question count and the outside-the-set count are not disturbed."""
    out = run_check(write_branches(tmp_path, "culture-leak", draft2_files(leak=("Q003", how))))
    assert line_starting(out, NO_VERSION).endswith(": 1 of 4 (target 0); questions: Q003 1")
    assert line_starting(out, "  - region-only pairs that differ, per cultures question").endswith("Q003 1, Q004 2, Q005 1")
    assert line_starting(out, "  - region-only pairs that differ in a question outside") == (
        "  - region-only pairs that differ in a question outside the cultures set: 0 of 2 (target 0)")


@pytest.mark.parametrize("source_r1, source_r2, flagged", [
    ("original", "variant-region+leadin", False),       # the second sibling carries the regional version
    ("variant-region", "original", False),              # the first sibling does
    ("variant-region", "variant-region+leadin", False),  # both do
    ("original", "original", True),                     # neither: nothing explains the difference
    (None, None, True),                                 # no source field at all
    ("variant-leadin", "variant-sector-stage", True),   # rewritten, but not for the region
])
def test_a_regional_source_in_either_sibling_explains_a_differing_cultures_question(tmp_path, source_r1, source_r2, flagged):
    files = [beta2_file("pa", "r1", with_source=True), beta2_file("pa", "r2", with_source=True)]
    files[1]["questions"][2]["stem"] = "Which choice is best for task 3 in r2?"  # Q003, a cultures question, differs
    for f, source in zip(files, (source_r1, source_r2)):
        if source is None:
            f["questions"][2].pop("source")
        else:
            f["questions"][2]["source"] = source
    out = run_check(write_branches(tmp_path, "regional-source", files))
    assert line_starting(out, "  - region-only pairs that differ, per cultures question").endswith("Q003 1, Q004 0, Q005 0")
    want = ": 1 of 1 (target 0); questions: Q003 1" if flagged else ": 0 of 1 (target 0)"
    assert line_starting(out, NO_VERSION).endswith(want)


# ------------------------------------------------------------------ the label follows the files
def test_label_is_not_the_original_text_label_when_any_question_is_rewritten(tmp_path):
    files = beta2_files()
    files[1]["questions"][0]["source"] = "plain-rewrite"  # the file that had no source field now has one rewritten question
    out = run_check(write_branches(tmp_path, "one-rewrite", files))
    label = line_starting(out, "  - AI-rewritten stems present in the files:")
    assert label == (
        "  - AI-rewritten stems present in the files: 1 (beta-2 carries rewritten text; questions per branch with "
        "source != 'original': min 0, max 1 of 12; by source: (no source field) 11, original 12, plain-rewrite 1; "
        "generated.variants_used totals 0, which differs from the source fields)")
    assert "original text only" not in out


def test_label_is_not_the_original_text_label_when_the_files_declare_variants_but_no_source_says_so(tmp_path):
    files = beta2_files()
    files[0]["generated"]["variants_used"] = 5
    out = run_check(write_branches(tmp_path, "declared", files))
    label = line_starting(out, "  - AI-rewritten stems present in the files:")
    assert label == ("  - AI-rewritten stems present in the files: 0 (not labelled as the Sponsor's original text only: "
                     "generated.variants_used totals 5 but no question has source != 'original')")
    assert "original text only)" not in out


def test_label_names_the_version_of_the_files(tmp_path):
    files = beta2_files()
    for f in files:
        f["version"] = "draft-7"  # no rewritten question, so the original-text label is true and carries the new name
    out = run_check(write_branches(tmp_path, "renamed", files))
    assert "(draft-7 carries the Sponsor's original text only)" in out
    assert "carry the same text in draft-7" in out
    assert "beta-2" not in "\n".join(line for line in out.splitlines() if not line.startswith("Branch files:"))


# ------------------------------------------------------------------ R-01, R-03, R-06, R-07, R-11, R-12, R-16, R-20, file size unchanged
def test_the_other_checks_print_exactly_what_they_printed_before(tmp_path):
    """Golden lines, taken from the previous version of the script on this same invented input (4 branches that carry
    the same text, so both pair kinds exist and the previous version could run). The file-size line is computed here
    from the files' own bytes in the format the previous version printed."""
    folder = write_branches(tmp_path, "beta2-4", beta2_files_4())
    sizes = [p.stat().st_size for p in folder.glob("*.json")]
    rebuild = tmp_path / "rebuild"
    shutil.copytree(folder, rebuild)
    changed = rebuild / "pb_sx_r2.json"
    changed.write_bytes(changed.read_bytes() + b"\n")  # one rebuilt file is not byte-identical
    out = run_check(folder, rebuild)
    lines = out.splitlines()
    assert lines[:2] == ["# Beta checks on the site branch files", ""]
    bank_sha = hashlib.sha256(SAMPLE_BANK.read_bytes()).hexdigest()[:16]
    assert lines[2] == f"Branch files: 4 in `{folder}`  ·  bank sha256 {bank_sha}…"
    expected = [
        "- **R-03** files: 4 of 54; questions per file: {12: 4}",
        "- **R-01** questions with a valid T6 label: 48 of 48",
        "- **R-16** branches whose IDs are exactly the bank's Q001–Q100: 4 of 4",
        "- **R-06** largest single-letter share per branch: max 25%, min 25% (bank as supplied: correct answer first for 100 of 100)",
        "  - letter counts in `pa_sx_r1`: {'A': 3, 'B': 3, 'C': 3, 'D': 3}",
        "- **R-11** answer-letter mismatches across all branches: 0; option-text mismatches: 0",
        "- **R-12** files that decode as strict UTF-8: 4 of 4; U+FFFD replacement characters inherited from the bank: 0 in 0 questions ()",
        "- **R-07** (desired outcome) dimension counts per branch: {'cultures': 3, 'disciplines': 2, 'mindsets': 3, "
        "'practices': 2, 'systems': 1, 'technologies': 1}",
        "- **R-20** generator → exporter rebuilt from scratch: 3 of 4 files byte-identical",
        f"- file size per branch: {min(sizes):,}–{max(sizes):,} bytes; total {sum(sizes):,} bytes",
    ]
    for want in expected:
        assert want in lines
    assert [lines.index(w) for w in expected] == sorted(lines.index(w) for w in expected)  # same order as before


def test_r11_still_compares_every_branch_with_the_first_one_on_draft2_input(tmp_path):
    out = run_check(write_branches(tmp_path, "draft2", draft2_files()))
    # The answer letters never differ. The two pb branches carry persona-specific options in all 12 questions (the
    # original Q002 and the hard Q004 included, as neither has pa's options), so 2 branches x 12 = 24 option texts differ
    # from the first branch; pa_sx_r2 has the first branch's options.
    assert line_starting(out, "- **R-11**") == (
        "- **R-11** answer-letter mismatches across all branches: 0; option-text mismatches: 24")
