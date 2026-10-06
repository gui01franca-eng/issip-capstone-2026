# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow
# subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).

import os
import sys

import openpyxl
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import risk_template as rt  # noqa: E402


@pytest.fixture()
def wb_path(tmp_path):
    path = tmp_path / "Risk-Management-TEMPLATE-TEST.xlsx"
    wb = rt.build_workbook(build_date="2026-09-30")
    wb.save(path)
    return path


@pytest.fixture()
def wb(wb_path):
    return openpyxl.load_workbook(wb_path)


# ---------------------------------------------------------------------------
# compute_risk_matrix (pure function)
# ---------------------------------------------------------------------------


def test_compute_risk_matrix_empty():
    grid = rt.compute_risk_matrix([])
    assert len(grid) == 9
    assert all(v == "" for v in grid.values())


def test_compute_risk_matrix_places_ids_by_rating():
    rated = [
        rt.RatedHazard("1", 3, 3),
        rt.RatedHazard("2", 1, 1),
        rt.RatedHazard("3", 2, 2),
    ]
    grid = rt.compute_risk_matrix(rated)
    assert grid[(3, 3)] == "1"
    assert grid[(1, 1)] == "2"
    assert grid[(2, 2)] == "3"
    assert grid[(1, 2)] == ""


def test_compute_risk_matrix_joins_multiple_ids_same_cell_in_order():
    rated = [
        rt.RatedHazard("5", 2, 3),
        rt.RatedHazard("6", 2, 3),
        rt.RatedHazard("7", 2, 3),
    ]
    grid = rt.compute_risk_matrix(rated)
    assert grid[(2, 3)] == "5, 6, 7"


def test_compute_risk_matrix_skips_unrated_hazards():
    rated = [
        rt.RatedHazard("1", None, None),
        rt.RatedHazard("2", 1, None),
        rt.RatedHazard("3", None, 1),
        rt.RatedHazard("4", 1, 1),
    ]
    grid = rt.compute_risk_matrix(rated)
    assert grid[(1, 1)] == "4"
    total_ids = sum(1 for v in grid.values() for _ in v.split(", ") if v)
    assert total_ids == 1


def test_compute_risk_matrix_covers_all_nine_cells():
    grid = rt.compute_risk_matrix([])
    expected_keys = {(l, s) for l in (1, 2, 3) for s in (1, 2, 3)}
    assert set(grid.keys()) == expected_keys


# ---------------------------------------------------------------------------
# Workbook structure
# ---------------------------------------------------------------------------


def test_sheet_names(wb):
    assert wb.sheetnames == ["Instructions", "Risk Table", "Risk Matrix", "Requirements update"]


def test_instructions_sheet_quotes_brief_rules(wb):
    ws = wb["Instructions"]
    text = "\n".join(str(ws.cell(row=r, column=1).value or "") for r in range(1, ws.max_row + 1))
    for phrase in [
        "unique ID",
        "global, cultural/societal, economic,",
        "Justification if N/A",
        "Likelihood and Severity 1-3",
        "HIGH",
        "Post ID",
        "Top 3 (PDR)",
        "SharePoint",
    ]:
        assert phrase in text, f"missing expected phrase: {phrase!r}"


def test_risk_table_headers(wb):
    ws = wb["Risk Table"]
    headers = [ws.cell(row=1, column=c).value for c in range(1, len(rt.RISK_TABLE_HEADERS) + 1)]
    assert headers == rt.RISK_TABLE_HEADERS


def test_risk_table_has_seven_mandatory_type_rows(wb):
    ws = wb["Risk Table"]
    ids = []
    types = []
    for r in range(rt.FIRST_DATA_ROW, rt.FIRST_DATA_ROW + 7):
        ids.append(ws.cell(row=r, column=1).value)
        types.append(ws.cell(row=r, column=2).value)
    assert ids == list(range(1, 8))
    assert types == rt.MANDATORY_TYPES
    # Hazard column (3) must be blank — no AI-authored hazard content.
    for r in range(rt.FIRST_DATA_ROW, rt.FIRST_DATA_ROW + 7):
        assert ws.cell(row=r, column=3).value in (None, "")


def test_risk_table_has_five_blank_optional_rows(wb):
    ws = wb["Risk Table"]
    start = rt.FIRST_DATA_ROW + 7
    ids = [ws.cell(row=start + i, column=1).value for i in range(rt.N_OPTIONAL_BLANK_ROWS)]
    assert ids == [8, 9, 10, 11, 12]
    for i in range(rt.N_OPTIONAL_BLANK_ROWS):
        assert ws.cell(row=start + i, column=2).value in (None, "")


def test_no_hazard_or_mitigation_text_anywhere_in_risk_table(wb):
    """The template must never contain AI-authored hazard content."""
    ws = wb["Risk Table"]
    for r in range(rt.FIRST_DATA_ROW, rt.LAST_DATA_ROW + 1):
        for col_name in ("Hazard (If X happens, then Y)", "Mitigation (required if high)", "Owner"):
            val = ws.cell(row=r, column=rt.RISK_TABLE_HEADERS.index(col_name) + 1).value
            assert val in (None, ""), f"unexpected pre-filled content at {col_name} row {r}: {val!r}"


def test_total_formula_present_and_correct(wb):
    ws = wb["Risk Table"]
    r = rt.FIRST_DATA_ROW
    formula = ws.cell(row=r, column=rt.RISK_TABLE_HEADERS.index("Total") + 1).value
    assert formula.startswith("=IF(")
    assert "*" in formula
    assert f"{rt.COL['Likelihood (1-3)']}{r}" in formula
    assert f"{rt.COL['Severity (1-3)']}{r}" in formula


def test_high_formula_present_and_thresholded_at_6(wb):
    ws = wb["Risk Table"]
    r = rt.FIRST_DATA_ROW
    formula = ws.cell(row=r, column=rt.RISK_TABLE_HEADERS.index("High?") + 1).value
    assert ">=6" in formula
    assert "HIGH" in formula


def test_post_total_formula_present(wb):
    ws = wb["Risk Table"]
    r = rt.FIRST_DATA_ROW
    formula = ws.cell(row=r, column=rt.RISK_TABLE_HEADERS.index("Post-Total") + 1).value
    assert formula.startswith("=IF(")
    assert f"{rt.COL['Post-L']}{r}" in formula
    assert f"{rt.COL['Post-S']}{r}" in formula


def test_formulas_extend_to_last_data_row(wb):
    ws = wb["Risk Table"]
    for col_name in ("Total", "High?", "Post-Total"):
        val = ws.cell(row=rt.LAST_DATA_ROW, column=rt.RISK_TABLE_HEADERS.index(col_name) + 1).value
        assert val is not None and str(val).startswith("=")


def test_data_validation_1_to_3_on_rating_columns(wb_path):
    wb_ = openpyxl.load_workbook(wb_path)
    ws = wb_["Risk Table"]
    dvs = ws.data_validations.dataValidation
    assert len(dvs) == 4
    covered_cols = set()
    for dv in dvs:
        assert dv.type == "whole"
        assert dv.operator == "between"
        assert str(dv.formula1) == "1"
        assert str(dv.formula2) == "3"
        for sqref in str(dv.sqref).split():
            covered_cols.add(sqref.split(":")[0].rstrip("0123456789"))
    expected = {rt.COL["Likelihood (1-3)"], rt.COL["Severity (1-3)"], rt.COL["Post-L"], rt.COL["Post-S"]}
    assert covered_cols == expected


def test_conditional_formatting_red_fill_on_total_and_post_total(wb_path):
    wb_ = openpyxl.load_workbook(wb_path)
    ws = wb_["Risk Table"]
    ranges_covered = [str(rng.sqref) for rng in ws.conditional_formatting._cf_rules.keys()]
    total_col = rt.COL["Total"]
    post_total_col = rt.COL["Post-Total"]
    assert any(str(rng).startswith(total_col + str(rt.FIRST_DATA_ROW)) for rng in ranges_covered)
    assert any(str(rng).startswith(post_total_col + str(rt.FIRST_DATA_ROW)) for rng in ranges_covered)
    # at least one rule must be a CellIsRule with >= 6 and a fill
    found_total_rule = False
    found_post_rule = False
    for rng, rules in ws.conditional_formatting._cf_rules.items():
        rng_str = str(rng.sqref)
        for rule in rules:
            if rule.formula and "6" in str(rule.formula):
                if rng_str.startswith(total_col):
                    found_total_rule = True
                if rng_str.startswith(post_total_col):
                    found_post_rule = True
    assert found_total_rule
    assert found_post_rule


def test_frozen_header(wb):
    ws = wb["Risk Table"]
    assert ws.freeze_panes == f"A{rt.FIRST_DATA_ROW}"


def test_column_widths_set(wb):
    ws = wb["Risk Table"]
    for name in ("Hazard (If X happens, then Y)", "Mitigation (required if high)"):
        dim = ws.column_dimensions[rt.COL[name]]
        assert dim.width is not None and dim.width > 20


# ---------------------------------------------------------------------------
# Risk Matrix sheet
# ---------------------------------------------------------------------------


def test_risk_matrix_sheet_has_live_and_static_blocks(wb):
    ws = wb["Risk Matrix"]
    texts = []
    for row in ws.iter_rows():
        for cell in row:
            if isinstance(cell.value, str):
                texts.append(cell.value)
    joined = "\n".join(texts)
    assert "Pre-mitigation (live formula)" in joined
    assert "Post-mitigation (live formula)" in joined
    assert "Pre-mitigation (static snapshot)" in joined
    assert "Post-mitigation (static snapshot)" in joined
    assert "Top 3 (PDR)" in joined


def test_risk_matrix_live_grid_uses_textjoin_array_formula(wb):
    ws = wb["Risk Matrix"]
    found = False
    for row in ws.iter_rows():
        for cell in row:
            v = cell.value
            text = getattr(v, "text", None) if v is not None else None
            if text and "TEXTJOIN" in text and "IF" in text:
                found = True
    assert found


def test_risk_matrix_top3_input_cells_present_and_highlighted(wb):
    ws = wb["Risk Matrix"]
    found_yellow = 0
    for row in ws.iter_rows():
        for cell in row:
            if cell.fill is not None and cell.fill.fgColor and cell.fill.fgColor.rgb == "00FFFF00":
                found_yellow += 1
    assert found_yellow >= 3


def test_build_risk_matrix_sheet_static_grid_reflects_python_data(tmp_path):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    rated = [rt.RatedHazard("6", 3, 3)]
    grid = rt.compute_risk_matrix(rated)
    rt.build_risk_table_sheet(wb)
    ws = rt.build_risk_matrix_sheet(wb, static_pre=grid, static_post={})
    found = False
    for row in ws.iter_rows():
        for cell in row:
            if cell.value == "6":
                found = True
    assert found


# ---------------------------------------------------------------------------
# Requirements update sheet
# ---------------------------------------------------------------------------


def test_requirements_update_headers(wb):
    ws = wb["Requirements update"]
    headers = [ws.cell(row=1, column=c).value for c in range(1, len(rt.REQ_UPDATE_HEADERS) + 1)]
    assert headers == rt.REQ_UPDATE_HEADERS


def test_requirements_update_example_row_highlighted_yellow(wb):
    ws = wb["Requirements update"]
    cell = ws.cell(row=2, column=1)
    assert cell.fill.fgColor.rgb == "00FFFF00"
    assert "EXAMPLE" in cell.value
    assert "R-22" in cell.value


def test_requirements_update_footer_has_version_and_blank_date_placeholder(wb):
    # F15 (policy, MINOR, 2026-09-30 fix round): the footer must NOT pre-fill
    # the script's own build date as if it were "when a human last modified
    # this" — this script never edits the real (SharePoint) table. The footer
    # is a blank placeholder for the TEAM to fill in themselves.
    ws = wb["Requirements update"]
    found = False
    for row in ws.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and "Version" in cell.value and "Last modified" in cell.value:
                assert "2026-09-30" not in cell.value
                assert "____" in cell.value
                found = True
    assert found


def test_requirements_update_priority_is_a_placeholder_not_a_judgment_call(wb):
    # F15 (policy, MINOR): "Must" was a judgment call this script has no
    # authority to make.
    ws = wb["Requirements update"]
    cell = ws.cell(row=2, column=7)
    assert cell.value != "Must"
    assert "Must" in cell.value and "<" in cell.value  # still a bracketed placeholder


def test_requirements_update_no_real_sharepoint_data_fabricated(wb):
    ws = wb["Requirements update"]
    text = "\n".join(
        str(c.value) for row in ws.iter_rows() for c in row if isinstance(c.value, str)
    )
    assert "SharePoint" in text
    assert "cannot reach" in text or "not reachable" in text


# ---------------------------------------------------------------------------
# Attribution header
# ---------------------------------------------------------------------------


def test_source_file_has_attribution_header():
    path = os.path.join(os.path.dirname(__file__), "..", "risk_template.py")
    with open(path, encoding="utf-8") as f:
        head = f.read(600)
    assert "ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype." in head
    assert "Generated with Claude" in head
    assert "Human review and SME sign-off are required" in head


# ---------------------------------------------------------------------------
# CLI / main()
# ---------------------------------------------------------------------------


def test_main_writes_file(tmp_path):
    out = tmp_path / "out" / "Risk-Management-TEMPLATE-TEST.xlsx"
    rc = rt.main(["--out", str(out)])
    assert rc == 0
    assert out.exists()
    wb_ = openpyxl.load_workbook(out)
    assert "Risk Table" in wb_.sheetnames
