#!/usr/bin/env python
"""build_budget_slide.py - builds the Treasurer's Material Budget slide (PDR / WSU #5).

Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the direction of
Guilherme Franca (Treasurer), from the WSU template (slide 7, "Material Budget")
and the spend report `budget/reports/2026-10-04-wsu5-pdr.md`, section 1. Human
review is required before this slide is presented or delivered (SOW R-08/R-09/R-10;
same AI-use policy as the `personalize` package — see its AI-USE.md).

This module is import-safe for tests: `build_slide()` takes the budget rows and
an output path and does not hardcode where the final deliverable goes. The
Treasurer's actual build (the real output path, under `07 Deliverables/`) is
run via the `__main__` block below, not during import or testing.

Never edit anything under `budget/`; this script only reads
`budget/reports/*.md` sections through the `BudgetRow` values the caller
supplies — it does not parse the report itself, to keep the parsing logic
(and any future report-format change) in one place rather than duplicated here.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Emu, Pt

TEMPLATE_PATH = Path(
    r"C:\Users\gui01\Capstone Project Fall 2026 (ISSIP)\05 Course Materials"
    r"\YYYY-MM-DD PSU IE sponsor - Weekly Status Update #n - V08.pptx"
)

# The slide we keep is the 7th (1-indexed) slide of the template, "Material Budget".
KEEP_SLIDE_INDEX = 6  # 0-indexed

MAJOR_FONT = "+mj-lt"  # theme major Latin font (Franklin Gothic Medium); minor font
# (Franklin Gothic Book) is the default and is left unset so cells inherit it.

TABLE_STYLE_ID = "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"  # same style the template's
# own slide-1 action-item table uses (firstRow=1, bandRow=1): reuse it so the new
# table reads as native to this deck rather than an inserted foreign object.

HEADER_FONT_SIZE = Pt(16)
BODY_FONT_SIZE = Pt(16)

STATUS_GREEN = RGBColor(0x00, 0xB0, 0x50)   # "Under" — matches the template's own
STATUS_AMBER = RGBColor(0xFF, 0xC0, 0x00)   # Program Summary color convention
STATUS_RED = RGBColor(0xFF, 0x00, 0x00)     # (slide 2, Budget: Under/On-track/Over)

COLUMN_HEADERS = ["#", "Budget Item", "Proposed", "Actual", "Remainder", "Basis"]

# Column widths in EMU; sum must equal the content width used elsewhere in this
# template (10,515,600 EMU = the same left margin/width as the title placeholder).
COLUMN_WIDTHS = [600000, 3200000, 1600000, 1600000, 1600000, 1915600]
assert sum(COLUMN_WIDTHS) == 10515600, "column widths must match the template's content width"

TABLE_LEFT = Emu(838200)
TABLE_TOP = Emu(1600000)
HEADER_ROW_HEIGHT = Emu(420000)
DATA_ROW_HEIGHT = Emu(500000)

SUBTITLE_TOP = Emu(1270000)
SUBTITLE_HEIGHT = Emu(260000)

FOOTER_TOP = Emu(4750000)
FOOTER_HEIGHT = Emu(700000)

# R1/policy F4 (round-2 fix, 2026-09-30): the verifier measured no in-slide AI
# citation anywhere on the deliverable or in this generator — a verbal
# attribution note (AI-USE.md) is not the same as the slide itself disclosing
# the tool that generated it, which the course's own worked example (and
# policy F3-F6's corrected AI-USE.md) both call for. Small, non-intrusive,
# placed below the footer where nothing else sits.
AI_CITATION_TOP = Emu(5500000)
AI_CITATION_HEIGHT = Emu(220000)
AI_CITATION_TEXT = (
    "Generated with Claude (Anthropic, 2026), Claude Fable 5.1 (planning) / "
    "Claude Sonnet 5 (implementation) — see AI-USE.md"
)


@dataclass(frozen=True)
class BudgetRow:
    """One row of the Material Budget slide table.

    `number` and `basis` are "" for the TOTAL PROPOSED and RESERVE summary rows,
    matching the spend report's own section-1 table (it leaves those cells blank
    too). `bold` marks the two summary rows so they read as totals, not line items.
    """

    number: str
    item: str
    proposed: str
    actual: str
    remainder: str
    basis: str
    bold: bool = False


# Exactly section 1 of budget/reports/2026-10-04-wsu5-pdr.md (never edit that
# report from here — these are the values it already reports, carried over).
DEFAULT_ROWS: tuple[BudgetRow, ...] = (
    BudgetRow("1", "AI / LLM token usage (Fable 5.1, build and testing)",
              "$950.00", "$0.00", "$950.00", "Model (App. C)"),
    BudgetRow("2", "Software, web hosting and domain (free tier)",
              "$0.00", "$0.00", "$0.00", "Comparable"),
    BudgetRow("3", "Travel", "$0.00", "$0.00", "$0.00", "Calculation"),
    BudgetRow("", "TOTAL PROPOSED", "$950.00", "$0.00", "$950.00",
              "Allowable $1,250", bold=True),
    BudgetRow("", "RESERVE", "$300.00", "$0.00", "$300.00", "", bold=True),
)

FOOTER_TEXT = (
    "Allowable $1,250.00  |  Reserve $300.00  |  Status: UNDER \u2014 $0.00 spent; "
    "sign-off on the $950 ceiling pending"
)

TITLE_SLIDE_LABEL_LINE1 = "Preliminary Design Review"
TITLE_SLIDE_LABEL_LINE2 = "2026-10-02"
PROJECT_TITLE = "AI-Personalized Study Guides for the ISSIP Service Innovation Professional Certification"
# F17 (policy, NIT, 2026-09-30 fix round): corrected from "...ISSIP Certification" -- the SOW's
# own title line (sow-v19v4.txt / sow-v04-teams-live-0906.txt) is the full phrase above.
COMPANY_NAME = "ISSIP"


def _keep_only_slide(prs: Presentation, keep_index: int) -> None:
    """Delete every slide-id entry except `keep_index` (template slides stay
    in the package as unused parts; only the id list that controls what shows
    in the deck is edited, per the Treasurer's instruction)."""
    xml_slides = prs.slides._sldIdLst
    slide_ids = list(xml_slides)
    for i, slide_id_elem in enumerate(slide_ids):
        if i != keep_index:
            xml_slides.remove(slide_id_elem)


def _set_top_right_label(slide) -> None:
    """The small top-right "Weekly Status Update <#> / <YYYY-MM-DD>" textbox."""
    for shape in slide.shapes:
        if shape.name == "Title 1" and not shape.is_placeholder and shape.has_text_frame:
            paras = shape.text_frame.paragraphs
            if len(paras) >= 2 and "Weekly Status Update" in paras[0].text:
                paras[0].runs[0].text = TITLE_SLIDE_LABEL_LINE1
                paras[1].runs[0].text = TITLE_SLIDE_LABEL_LINE2
                return
    raise RuntimeError("top-right WSU label textbox not found on the kept slide")


def _set_title(slide) -> None:
    """The title placeholder itself is left as the template has it
    ("Material Budget" - this slide's own topic, which still needs to be
    said on a one-slide deck) because its box overlaps, by template design,
    the x-range of the top-right WSU-label textbox; a second line long
    enough to carry the project title ran text under that label (measured:
    first attempt did exactly this). Project title and company go in a
    dedicated subtitle textbox placed below both boxes instead, where
    nothing else sits \u2014 see `_add_subtitle`."""
    found = any(
        shape.is_placeholder and shape.placeholder_format.idx == 0
        for shape in slide.shapes
    )
    if not found:
        raise RuntimeError("title placeholder not found on the kept slide")


def _add_subtitle(slide) -> None:
    box = slide.shapes.add_textbox(TABLE_LEFT, SUBTITLE_TOP, Emu(sum(COLUMN_WIDTHS)),
                                    SUBTITLE_HEIGHT)
    tf = box.text_frame
    tf.word_wrap = True
    tf.text = f"{PROJECT_TITLE} \u2014 {COMPANY_NAME}"
    run = tf.paragraphs[0].runs[0]
    run.font.size = Pt(14)
    run.font.bold = False


def _remove_shapes_by_name(slide, names: set[str]) -> None:
    spTree = slide.shapes._spTree
    for shape in list(slide.shapes):
        if shape.name in names:
            spTree.remove(shape._element)


def _remove_screenshot_and_instructions(slide) -> None:
    """Removes the screenshot picture placeholder, its caption text, and the
    three instruction speech bubbles — none belong in a slide meant to be
    presented, and the table replaces what the screenshot was standing in for."""
    _remove_shapes_by_name(slide, {
        "Picture 2",
        "Text Placeholder 2",
        "Speech Bubble: Rectangle 7",
        "Speech Bubble: Rectangle 8",
        "Speech Bubble: Rectangle 9",
    })


def _set_cell_text(cell, text: str, *, bold: bool, header: bool) -> None:
    cell.text = text
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    for para in cell.text_frame.paragraphs:
        if not para.runs:
            para.add_run()
        for run in para.runs:
            if header:
                run.font.name = MAJOR_FONT
                run.font.size = HEADER_FONT_SIZE
                run.font.bold = True
            else:
                run.font.size = BODY_FONT_SIZE
                run.font.bold = bold


def _add_budget_table(slide, rows: tuple[BudgetRow, ...]):
    n_rows = 1 + len(rows)
    graphic_frame = slide.shapes.add_table(
        n_rows, len(COLUMN_HEADERS), TABLE_LEFT, TABLE_TOP,
        Emu(sum(COLUMN_WIDTHS)),
        HEADER_ROW_HEIGHT + DATA_ROW_HEIGHT * len(rows),
    )
    table = graphic_frame.table

    # Match the template's own table style (slide 1's action-item table).
    tbl_pr = table._tbl.find(
        "{http://schemas.openxmlformats.org/drawingml/2006/main}tblPr")
    tbl_pr.set("firstRow", "1")
    tbl_pr.set("bandRow", "1")
    style_id_elem = tbl_pr.find(
        "{http://schemas.openxmlformats.org/drawingml/2006/main}tableStyleId")
    if style_id_elem is None:
        a_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        style_id_elem = tbl_pr.makeelement(a_ns + "tableStyleId", {})
        tbl_pr.append(style_id_elem)
    style_id_elem.text = TABLE_STYLE_ID

    for ci, width in enumerate(COLUMN_WIDTHS):
        table.columns[ci].width = Emu(width)
    table.rows[0].height = HEADER_ROW_HEIGHT
    for ri in range(1, n_rows):
        table.rows[ri].height = DATA_ROW_HEIGHT

    for ci, header in enumerate(COLUMN_HEADERS):
        _set_cell_text(table.cell(0, ci), header, bold=True, header=True)

    for ri, row in enumerate(rows, start=1):
        values = [row.number, row.item, row.proposed, row.actual, row.remainder, row.basis]
        for ci, value in enumerate(values):
            _set_cell_text(table.cell(ri, ci), value, bold=row.bold, header=False)

    return graphic_frame


def _add_footer(slide, text: str) -> None:
    left = TABLE_LEFT
    top = FOOTER_TOP
    width = Emu(sum(COLUMN_WIDTHS))
    height = FOOTER_HEIGHT
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    tf.text = text
    para = tf.paragraphs[0]

    # Split so "UNDER" can be colored green, matching the template's own
    # Under/On-track/Over color convention (slide 2, Program Summary).
    para.clear()
    before, _, after = text.partition("UNDER")
    r1 = para.add_run()
    r1.text = before
    r1.font.size = BODY_FONT_SIZE
    r1.font.bold = True
    r2 = para.add_run()
    r2.text = "UNDER"
    r2.font.size = BODY_FONT_SIZE
    r2.font.bold = True
    r2.font.color.rgb = STATUS_GREEN
    r3 = para.add_run()
    r3.text = after
    r3.font.size = BODY_FONT_SIZE
    r3.font.bold = True


def _add_ai_citation(slide, text: str) -> None:
    """R1/policy F4 (round-2 fix, 2026-09-30): a small, visible in-slide
    citation line — the course's own worked example for AI-generated
    content, and what AI-USE.md's policy section (F3-F6) claims this deck
    carries."""
    box = slide.shapes.add_textbox(
        TABLE_LEFT, AI_CITATION_TOP, Emu(sum(COLUMN_WIDTHS)), AI_CITATION_HEIGHT,
    )
    tf = box.text_frame
    tf.word_wrap = True
    tf.text = text
    run = tf.paragraphs[0].runs[0]
    run.font.size = Pt(9)
    run.font.italic = True
    run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)


def build_slide(
    out_path: Path,
    rows: tuple[BudgetRow, ...] = DEFAULT_ROWS,
    footer_text: str = FOOTER_TEXT,
    template_path: Path = TEMPLATE_PATH,
    ai_citation_text: str = AI_CITATION_TEXT,
) -> Path:
    """Builds the Material Budget slide deck and saves it to `out_path`.

    Pure function of its arguments (no hidden global state besides the
    template file and layout constants above), so a test can call it against
    a temp directory and assert on the result without touching the real
    deliverable.
    """
    prs = Presentation(template_path)
    _keep_only_slide(prs, KEEP_SLIDE_INDEX)
    slide = prs.slides[0]

    _set_top_right_label(slide)
    _set_title(slide)
    _add_subtitle(slide)
    _remove_screenshot_and_instructions(slide)
    _add_budget_table(slide, rows)
    _add_footer(slide, footer_text)
    _add_ai_citation(slide, ai_citation_text)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path


if __name__ == "__main__":
    DELIVERABLE_PATH = Path(
        r"C:\Users\gui01\Capstone Project Fall 2026 (ISSIP)\07 Deliverables"
        r"\2026-09-30\2026-10-02 PSU IE ISSIP - PDR Material Budget slide - V01.pptx"
    )
    saved = build_slide(DELIVERABLE_PATH)
    print(f"Saved: {saved}")
