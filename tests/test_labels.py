# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
from dataclasses import replace

from personalize.bank import load_bank
from personalize.labels import (
    LABEL_COLUMNS, LabelRow, build_heuristic_labels, classify_heuristic, load_labels_csv,
    summary, validate_labels_against_bank, write_labels_csv,
)

# ---------------------------------------------------------------- heuristic branches
def test_branch1_adaptable_opener_positive():
    adaptable, conf, note = classify_heuristic("A manufacturing firm wants a new process.")
    assert adaptable == "adaptable" and conf == 0.8 and note == ""


def test_branch1_adaptable_opener_negative():
    # No workplace noun in the opener window -> falls through to later branches.
    adaptable, _, note = classify_heuristic("A red apple fell from the tree slowly.")
    assert adaptable == "fixed" and note == "needs_review"


def test_branch2_adaptable_phrase_positive():
    adaptable, conf, note = classify_heuristic(
        "Our team is experiencing a sudden spike in customer complaints this month."
    )
    assert adaptable == "adaptable" and conf == 0.65 and note == ""


def test_branch2_adaptable_phrase_negative():
    adaptable, _, _ = classify_heuristic("What is the standard definition of value co-creation?")
    assert adaptable == "fixed"


def test_branch3_fixed_start_positive():
    adaptable, conf, note = classify_heuristic("Which of the following best defines a service?")
    assert adaptable == "fixed" and conf == 0.7 and note == ""


def test_branch3_fixed_start_negative():
    adaptable, _, _ = classify_heuristic("A hospital wants to redesign patient intake.")
    assert adaptable == "adaptable"


def test_branch4_fixed_list_def_positive():
    adaptable, conf, note = classify_heuristic("List the five dimensions of the T6-Model.")
    assert adaptable == "fixed" and conf == 0.7 and note == ""


def test_branch4_fixed_list_def_negative():
    adaptable, _, note = classify_heuristic("Explain how service blueprints are drawn.")
    assert adaptable == "fixed" and note == "needs_review"


def test_default_fixed_needs_review():
    adaptable, conf, note = classify_heuristic("Service blueprints map customer journeys.")
    assert adaptable == "fixed" and conf == 0.5 and note == "needs_review"


def test_what_is_branch():
    adaptable, _, note = classify_heuristic("What is the term for joint value creation?")
    assert adaptable == "fixed" and note == ""


def test_define_branch():
    adaptable, _, note = classify_heuristic("Define service dominant logic.")
    assert adaptable == "fixed" and note == ""


def test_according_to_branch():
    adaptable, _, note = classify_heuristic("According to the T6-Model, mindsets include what?")
    assert adaptable == "fixed" and note == ""


def test_the_term_branch():
    adaptable, _, note = classify_heuristic("The term kaizen refers to what kind of change?")
    assert adaptable == "fixed" and note == ""


def test_which_statement_branch():
    adaptable, _, note = classify_heuristic("Which statement about service systems is true?")
    assert adaptable == "fixed" and note == ""


def test_you_are_a_phrase():
    adaptable, _, _ = classify_heuristic("You are a facilitator leading a workshop today.")
    assert adaptable == "adaptable"


def test_as_a_role_phrase():
    adaptable, _, _ = classify_heuristic("As a manager, you must prioritize competing requests.")
    assert adaptable == "adaptable"


def test_has_been_phrase():
    adaptable, _, _ = classify_heuristic("The support queue has been growing for three weeks.")
    assert adaptable == "adaptable"


def test_during_the_phrase():
    adaptable, _, _ = classify_heuristic("During the busiest shift, staff ran out of resources.")
    assert adaptable == "adaptable"


# -------------------------------------------------------------------- bank integration
def test_build_heuristic_labels_covers_every_question(sample_bank):
    rows = build_heuristic_labels(sample_bank)
    assert len(rows) == len(sample_bank.questions)
    assert {r.qid for r in rows} == {q.qid for q in sample_bank.questions}
    assert all(r.adaptable in ("adaptable", "fixed") for r in rows)
    assert all(r.difficulty == "" for r in rows)  # heuristic path never invents difficulty


# ------------------------------------------------------------------------------ I/O
def test_write_and_load_labels_csv_round_trips(sample_labels, tmp_path):
    path = tmp_path / "labels.csv"
    labels_sha = write_labels_csv(sample_labels, path)
    rows, loaded_sha = load_labels_csv(path)
    assert loaded_sha == labels_sha
    assert len(rows) == len(sample_labels)
    assert rows[0].qid == sample_labels[0].qid
    assert rows[0].adaptable == sample_labels[0].adaptable


def test_labels_sha_changes_with_content(sample_labels, tmp_path):
    sha1 = write_labels_csv(sample_labels, tmp_path / "a.csv")
    mutated = list(sample_labels)
    mutated[0] = replace(mutated[0], notes="changed")
    sha2 = write_labels_csv(mutated, tmp_path / "b.csv")
    assert sha1 != sha2


# --------------------------------------------------------------- human override wins
def test_human_override_adaptable_wins():
    row = LabelRow(qid="Q001", qhash="x", dimension="Mindsets", subtopic="",
                     adaptable="fixed", human_override_adaptable="adaptable")
    assert row.effective_adaptable() == "adaptable"


def test_human_override_difficulty_wins():
    row = LabelRow(qid="Q001", qhash="x", dimension="Mindsets", subtopic="",
                     difficulty="2", human_override_difficulty="5")
    assert row.effective_difficulty() == "5"


def test_no_override_falls_back_to_raw_value():
    row = LabelRow(qid="Q001", qhash="x", dimension="Mindsets", subtopic="", adaptable="adaptable")
    assert row.effective_adaptable() == "adaptable"


# ------------------------------------------------------------------------- summary()
def test_summary_counts(sample_labels):
    s = summary(sample_labels)
    assert s["total"] == 12
    assert s["unlabeled"] == 0
    assert s["adaptable_count"] + s["fixed_count"] == 12
    assert sum(s["dimension_counts"].values()) == 12


# ------------------------------------------------------------- F10 (traceability, 2026-09-30)
def test_fixed_opener_beats_during_the_phrase():
    # "What is the term ... during a service interaction?" must classify fixed
    # (definitional opener), not adaptable via the broader "during (a|the)" phrase
    # match — the regression this finding caught.
    adaptable, _, note = classify_heuristic(
        "What is the term for coordinated activity during a service interaction?"
    )
    assert adaptable == "fixed" and note == ""


def test_the_term_beats_has_been_phrase():
    adaptable, _, _ = classify_heuristic(
        "The term backlog has been used in service design for decades."
    )
    assert adaptable == "fixed"


# -------------------------------------------------------- F5 (correctness, 2026-09-30)
def test_load_labels_csv_handles_bom_prefixed_file(tmp_path, sample_labels):
    # Simulates Excel's "CSV UTF-8" export (adds a BOM) — decoding must not glue
    # the BOM onto the header so every row's first field is lost.
    path = tmp_path / "bom_labels.csv"
    write_labels_csv(sample_labels, path)
    raw = path.read_bytes()
    path.write_bytes(b"\xef\xbb\xbf" + raw)
    rows, _ = load_labels_csv(path)
    assert len(rows) == len(sample_labels)
    assert rows[0].qid == sample_labels[0].qid
    assert rows[0].adaptable == sample_labels[0].adaptable


# -------------------------------------------------------- F1 (traceability, 2026-09-30)
def test_validate_labels_against_bank_no_mismatch(sample_bank, sample_labels):
    assert validate_labels_against_bank(sample_bank, sample_labels) == []


def test_validate_labels_against_bank_detects_mismatch(sample_bank, sample_labels):
    tampered = list(sample_labels)
    tampered[0] = replace(tampered[0], qhash="deadbeefdeadbeef")
    mismatches = validate_labels_against_bank(sample_bank, tampered)
    assert mismatches == [tampered[0].qid]


def test_validate_labels_against_bank_detects_unknown_qid(sample_bank, sample_labels):
    tampered = list(sample_labels)
    tampered[0] = replace(tampered[0], qid="Q999")
    mismatches = validate_labels_against_bank(sample_bank, tampered)
    assert mismatches == ["Q999 (not in bank)"]
