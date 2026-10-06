#!/usr/bin/env python
"""test_budget_slide.py - verifies the Treasurer's Material Budget slide build.

Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the direction of
Guilherme Franca (Treasurer). Regenerates the slide into a temp directory (never
touches the real deliverable under `07 Deliverables/`) and asserts every number
in the table equals `budget/reports/2026-10-04-wsu5-pdr.md`, section 1, plus the
structural rules the Treasurer specified (slide count, no screenshot placeholder,
no leftover instruction bullets, table shape, footer text).

Run from `09 Repo` with the project venv:
    .venv\\Scripts\\python.exe -m pytest tools/tests/test_budget_slide.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pptx import Presentation

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))

import build_budget_slide as bbs  # noqa: E402  (path insert must come first)

# The exact section-1 table in budget/reports/2026-10-04-wsu5-pdr.md, as of
# this slide's PDR snapshot. If that report's section 1 ever changes, this
# list (and DEFAULT_ROWS in build_budget_slide.py) must change with it —
# this test does not parse the report; it pins the agreed values.
EXPECTED_ROWS = [
    ("1", "AI / LLM token usage (Fable 5.1, build and testing)",
     "$950.00", "$0.00", "$950.00", "Model (App. C)"),
    ("2", "Software, web hosting and domain (free tier)",
     "$0.00", "$0.00", "$0.00", "Comparable"),
    ("3", "Travel", "$0.00", "$0.00", "$0.00", "Calculation"),
    ("", "TOTAL PROPOSED", "$950.00", "$0.00", "$950.00", "Allowable $1,250"),
    ("", "RESERVE", "$300.00", "$0.00", "$300.00", ""),
]

REMOVED_SHAPE_NAMES = {
    "Picture 2",
    "Text Placeholder 2",
    "Speech Bubble: Rectangle 7",
    "Speech Bubble: Rectangle 8",
    "Speech Bubble: Rectangle 9",
}


@pytest.fixture(scope="module")
def built_slide_path(tmp_path_factory) -> Path:
    out_dir = tmp_path_factory.mktemp("budget_slide_build")
    out_path = out_dir / "test-build.pptx"
    return bbs.build_slide(out_path)


@pytest.fixture(scope="module")
def presentation(built_slide_path: Path) -> Presentation:
    return Presentation(str(built_slide_path))


def test_template_exists():
    assert bbs.TEMPLATE_PATH.exists(), (
        f"WSU template not found at {bbs.TEMPLATE_PATH}; cannot build the slide"
    )


def test_output_file_written(built_slide_path: Path):
    assert built_slide_path.exists()
    assert built_slide_path.stat().st_size > 0


def test_exactly_one_slide(presentation: Presentation):
    assert len(presentation.slides) == 1


def test_title_line_present(presentation: Presentation):
    slide = presentation.slides[0]
    title_ph = next(
        sh for sh in slide.shapes
        if sh.is_placeholder and sh.placeholder_format.idx == 0
    )
    assert "Material Budget" in title_ph.text_frame.text


def test_subtitle_has_project_and_company(presentation: Presentation):
    slide = presentation.slides[0]
    subtitle_candidates = [
        sh for sh in slide.shapes
        if sh.has_text_frame and bbs.PROJECT_TITLE in sh.text_frame.text
    ]
    assert len(subtitle_candidates) == 1
    assert bbs.COMPANY_NAME in subtitle_candidates[0].text_frame.text


def test_wsu_label_replaced(presentation: Presentation):
    slide = presentation.slides[0]
    label_box = next(
        sh for sh in slide.shapes
        if sh.name == "Title 1" and not sh.is_placeholder
    )
    paras = label_box.text_frame.paragraphs
    assert paras[0].text == "Preliminary Design Review"
    assert paras[1].text == "2026-10-02"
    assert "Weekly Status Update" not in label_box.text_frame.text
    assert "YYYY-MM-DD" not in label_box.text_frame.text


def test_screenshot_placeholder_and_instructions_removed(presentation: Presentation):
    slide = presentation.slides[0]
    names = {sh.name for sh in slide.shapes}
    assert names.isdisjoint(REMOVED_SHAPE_NAMES), (
        f"leftover template shapes were not removed: {names & REMOVED_SHAPE_NAMES}"
    )
    all_text = "\n".join(
        sh.text_frame.text for sh in slide.shapes if sh.has_text_frame
    )
    assert "Insert an updated screen shot" not in all_text
    assert "Add new expenses or purchases" not in all_text
    assert "Update actual costs based on spending" not in all_text
    assert "Monitor remaining funds and adjust spending" not in all_text


def test_table_present_with_six_columns(presentation: Presentation):
    slide = presentation.slides[0]
    table_shapes = [sh for sh in slide.shapes if sh.has_table]
    assert len(table_shapes) == 1
    table = table_shapes[0].table
    assert len(table.columns) == 6
    assert len(table.rows) == 1 + len(EXPECTED_ROWS)


def test_table_header_row(presentation: Presentation):
    slide = presentation.slides[0]
    table = next(sh for sh in slide.shapes if sh.has_table).table
    header = [table.cell(0, c).text for c in range(6)]
    assert header == ["#", "Budget Item", "Proposed", "Actual", "Remainder", "Basis"]


@pytest.mark.parametrize("row_index,expected", list(enumerate(EXPECTED_ROWS, start=1)))
def test_table_row_matches_report(presentation: Presentation, row_index, expected):
    slide = presentation.slides[0]
    table = next(sh for sh in slide.shapes if sh.has_table).table
    actual_row = tuple(table.cell(row_index, c).text for c in range(6))
    assert actual_row == expected, (
        f"row {row_index} does not match the spend report's section 1: "
        f"{actual_row} != {expected}"
    )


def test_every_number_in_report_appears_in_table(presentation: Presentation):
    """Belt-and-suspenders check requested by the brief: every dollar figure
    from the report's section-1 table must equal the corresponding table
    cell, not just be present somewhere in the deck."""
    slide = presentation.slides[0]
    table = next(sh for sh in slide.shapes if sh.has_table).table
    for row_index, expected in enumerate(EXPECTED_ROWS, start=1):
        for col_index, expected_value in enumerate(expected):
            if expected_value == "":
                continue
            actual_value = table.cell(row_index, col_index).text
            assert actual_value == expected_value


def test_footer_text(presentation: Presentation):
    slide = presentation.slides[0]
    footer_candidates = [
        sh for sh in slide.shapes
        if sh.has_text_frame and "Allowable $1,250.00" in sh.text_frame.text
    ]
    assert len(footer_candidates) == 1
    text = footer_candidates[0].text_frame.text
    assert "Reserve $300.00" in text
    assert "Status: UNDER" in text
    assert "$0.00 spent" in text
    assert "sign-off on the $950 ceiling pending" in text


# ----------------------------------------------------- R1/policy F4 (round-2, 2026-09-30)
def test_ai_citation_present_on_slide(presentation: Presentation):
    """R1/policy F4: the deliverable had NO in-slide AI citation at all
    (confirmed by the final verifier). This asserts a visible citation line
    naming Anthropic/Claude is present somewhere on the built slide."""
    slide = presentation.slides[0]
    citation_candidates = [
        sh for sh in slide.shapes
        if sh.has_text_frame and "Anthropic" in sh.text_frame.text
    ]
    assert len(citation_candidates) == 1
    text = citation_candidates[0].text_frame.text
    assert "Claude" in text
    assert "AI-USE.md" in text


def test_no_graded_sponsor_content_leaked():
    """Non-negotiable from the sibling SPEC-personalize.md non-negotiables
    section (never commit sponsor content): this slide is built from the
    Treasurer's own budget report, never from the sponsor's item bank, so
    nothing from `01 Slack/2026-psu/input.csv` should ever appear here. This
    test asserts the build module never reads that path."""
    import inspect
    source = inspect.getsource(bbs)
    assert "input.csv" not in source
    assert "01 Slack" not in source


def test_determinism_rebuild_is_identical(tmp_path):
    """Rebuilding from the same inputs gives the same table content and
    shape set (content determinism, same spirit as the personalize
    package's R-20, applied here to this slide builder)."""
    out1 = bbs.build_slide(tmp_path / "a" / "slide.pptx")
    out2 = bbs.build_slide(tmp_path / "b" / "slide.pptx")
    p1, p2 = Presentation(str(out1)), Presentation(str(out2))
    s1, s2 = p1.slides[0], p2.slides[0]
    t1 = next(sh for sh in s1.shapes if sh.has_table).table
    t2 = next(sh for sh in s2.shapes if sh.has_table).table
    for r in range(len(t1.rows)):
        for c in range(len(t1.columns)):
            assert t1.cell(r, c).text == t2.cell(r, c).text
