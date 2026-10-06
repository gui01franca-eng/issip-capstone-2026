# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
import pytest

from personalize.bank import BankError, DIMENSIONS, bank_summary, load_bank, parse_q_type


def test_sample_bank_loads_12_questions(sample_bank):
    assert len(sample_bank.questions) == 12


def test_qids_are_sequential_q001_style(sample_bank):
    assert [q.qid for q in sample_bank.questions[:3]] == ["Q001", "Q002", "Q003"]
    assert sample_bank.questions[-1].qid == "Q012"


def test_bank_sha_is_sha256_of_raw_bytes(sample_bank):
    import hashlib
    raw = sample_bank.source_path.read_bytes()
    assert sample_bank.sha == hashlib.sha256(raw).hexdigest()


def test_bom_is_stripped_from_first_field(sample_bank):
    # utf-8-sig handling: the first question's Q_Type must not carry a BOM character.
    assert sample_bank.questions[0].q_type == "T6_Disciplines_ServiceDesign"
    assert not sample_bank.questions[0].q_type.startswith("﻿")


def test_culture_singular_normalizes_to_cultures(sample_bank):
    singular = [q for q in sample_bank.questions if "LanguageNorms" in q.q_type]
    assert len(singular) == 1
    assert singular[0].dimension == "Cultures"


def test_cultures_dimension_count_is_three(sample_bank):
    assert sum(1 for q in sample_bank.questions if q.dimension == "Cultures") == 3


def test_every_dimension_represented(sample_bank):
    seen = {q.dimension for q in sample_bank.questions}
    assert seen == set(DIMENSIONS)


def test_trailing_block_with_no_blank_row_is_kept(sample_bank):
    # sample_bank.csv's last question has no trailing blank line after it.
    assert sample_bank.questions[-1].stem.startswith("A hospital intake team")


def test_parse_q_type_dimension_and_subtopic():
    dim, sub = parse_q_type("T6_Practices_ResourceMatching")
    assert dim == "Practices"
    assert sub == "ResourceMatching"


def test_parse_q_type_unknown_dimension_raises():
    with pytest.raises(BankError):
        parse_q_type("T6_Astrology_Horoscopes")


def test_parse_q_type_malformed_raises():
    with pytest.raises(BankError):
        parse_q_type("NotT6Formatted")


def test_load_bank_rejects_zero_questions(tmp_path):
    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(BankError):
        load_bank(empty)


def test_load_bank_rejects_missing_stem(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text(
        "Q_Type,T6_Mindsets_Foo\nQ_Creator,T\nQ_Hint,\nChoice_Correct,X\n"
        "Choice_Distractor,Y\nChoice_Distractor,Z\nChoice_Distractor,W\n",
        encoding="utf-8",
    )
    with pytest.raises(BankError, match="block 0"):
        load_bank(bad)


def test_load_bank_rejects_missing_correct(tmp_path):
    bad = tmp_path / "bad2.csv"
    bad.write_text(
        "Q_Type,T6_Mindsets_Foo\nQ_Creator,T\nQ_Hint,\nQ_Question,Some stem?\n"
        "Choice_Distractor,Y\nChoice_Distractor,Z\nChoice_Distractor,W\n",
        encoding="utf-8",
    )
    with pytest.raises(BankError, match="block 0"):
        load_bank(bad)


def test_qhash_is_stable_across_reloads(sample_bank, tmp_path):
    reloaded = load_bank(sample_bank.source_path)
    assert [q.qhash for q in sample_bank.questions] == [q.qhash for q in reloaded.questions]


def test_qhash_changes_if_stem_changes(tmp_path):
    def make(stem):
        return tmp_path / f"b_{stem[:3]}.csv"
    p1 = tmp_path / "b1.csv"
    p1.write_text(
        "Q_Type,T6_Mindsets_Foo\nQ_Creator,T\nQ_Hint,h\nQ_Question,Stem one?\n"
        "Choice_Correct,A\nChoice_Distractor,B\nChoice_Distractor,C\nChoice_Distractor,D\n",
        encoding="utf-8",
    )
    p2 = tmp_path / "b2.csv"
    p2.write_text(
        "Q_Type,T6_Mindsets_Foo\nQ_Creator,T\nQ_Hint,h\nQ_Question,Stem two?\n"
        "Choice_Correct,A\nChoice_Distractor,B\nChoice_Distractor,C\nChoice_Distractor,D\n",
        encoding="utf-8",
    )
    b1 = load_bank(p1)
    b2 = load_bank(p2)
    assert b1.questions[0].qhash != b2.questions[0].qhash


def test_links_and_providers_extracted(sample_bank):
    q1 = sample_bank.questions[0]
    assert q1.links == ("https://www.coursera.org/learn/service-design",)
    assert q1.providers == ("coursera.org",)


def test_hints_empty_count_is_one(sample_bank):
    summary = bank_summary(sample_bank)
    assert summary["hints_empty"] == 1


def test_provider_counts_two_coursera_one_other(sample_bank):
    summary = bank_summary(sample_bank)
    assert summary["provider_counts"].get("coursera.org") == 2
    assert summary["provider_counts"].get("service-design-network.org") == 1


def test_bank_summary_max_provider_share(sample_bank):
    summary = bank_summary(sample_bank)
    assert summary["max_provider_share"] == pytest.approx(2 / 3)


def test_correct_is_always_position_a_in_source(sample_bank):
    summary = bank_summary(sample_bank)
    assert summary["correct_position_counts"]["A"] == 12


# ---------------------------------------------------------------- F8 (correctness, 2026-09-30)
def test_multiline_quoted_cell_preserves_embedded_newline(tmp_path):
    # csv-quoted cell spanning two physical lines must keep the embedded '\n',
    # not collapse to "Line oneline two" (the sponsor parser's own behavior:
    # csv.reader over the raw file object, newlines preserved inside quotes).
    p = tmp_path / "multiline.csv"
    p.write_text(
        'Q_Type,T6_Mindsets_Foo\nQ_Creator,T\nQ_Hint,h\n'
        'Q_Question,"Line one\nline two"\n'
        "Choice_Correct,A\nChoice_Distractor,B\nChoice_Distractor,C\nChoice_Distractor,D\n",
        encoding="utf-8", newline="",
    )
    bank = load_bank(p)
    assert bank.questions[0].stem == "Line one\nline two"


def test_line_separator_u2028_does_not_truncate_cell(tmp_path):
    # str.splitlines() treats U+2028 as a line break; io.StringIO iteration must
    # not, so text after it in the same CSV field/line survives.
    p = tmp_path / "u2028.csv"
    text = (
        "Q_Type,T6_Mindsets_Foo\nQ_Creator,T\nQ_Hint,h\n"
        "Q_Question,Before After?\n"
        "Choice_Correct,A\nChoice_Distractor,B\nChoice_Distractor,C\nChoice_Distractor,D\n"
    )
    p.write_bytes(text.encode("utf-8"))
    bank = load_bank(p)
    assert "After" in bank.questions[0].stem
    assert bank.questions[0].stem == "Before After?"


def test_nel_u0085_does_not_truncate_cell(tmp_path):
    p = tmp_path / "u0085.csv"
    text = (
        "Q_Type,T6_Mindsets_Foo\nQ_Creator,T\nQ_Hint,h\n"
        "Q_Question,Before\u0085After?\n"
        "Choice_Correct,A\nChoice_Distractor,B\nChoice_Distractor,C\nChoice_Distractor,D\n"
    )
    p.write_bytes(text.encode("utf-8"))
    bank = load_bank(p)
    assert bank.questions[0].stem == "Before\u0085After?"


def test_whitespace_only_row_does_not_end_block(tmp_path):
    # A row of only whitespace (e.g. a stray " ," ) is truthy per-cell and must
    # NOT be treated as the blank-row block terminator (sponsor parity).
    p = tmp_path / "ws_row.csv"
    p.write_text(
        "Q_Type,T6_Mindsets_Foo\n \nQ_Creator,T\nQ_Hint,h\nQ_Question,Stem?\n"
        "Choice_Correct,A\nChoice_Distractor,B\nChoice_Distractor,C\nChoice_Distractor,D\n",
        encoding="utf-8",
    )
    bank = load_bank(p)
    assert len(bank.questions) == 1
    assert bank.questions[0].stem == "Stem?"
