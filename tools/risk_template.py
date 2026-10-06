# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow
# subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
#
# Format-only risk-management template builder.
#
# This module writes an empty, pre-structured .xlsx workbook for the EDSGN 460W
# "[BONUS] Risk management" assignment. It contains NO hazard content: course
# GenAI policy forbids AI brainstorming the hazards themselves, so every
# hazard description, mitigation, owner and rating cell is left blank for the
# team (Gui and Michael) to fill in. This script only builds the mechanical
# scaffolding the brief requires: the hazard table's columns, formulas, data
# validation and conditional formatting; the severity x likelihood risk
# matrix (pre- and post-mitigation, plus a top-3 PDR mini-matrix); and a
# worked example row for the Requirements Table update the brief also asks
# for.
#
# stdlib + openpyxl only. No network calls. No API keys used or needed.

from __future__ import annotations

import argparse
import datetime as _dt
import os
from dataclasses import dataclass

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.formatting.rule import CellIsRule
from openpyxl.worksheet.worksheet import Worksheet

__version__ = "0.1.0-alpha"

# ---------------------------------------------------------------------------
# Domain constants (format only — no hazard content)
# ---------------------------------------------------------------------------

# The brief: "MUST include these hazard types" (each needs a justification if
# "not applicable"). Order follows the brief's own listing.
MANDATORY_TYPES = [
    "Global",
    "Cultural/societal",
    "Economic",
    "Environmental",
    "Public health",
    "Public safety",
    "Public welfare",
]

# The brief: "optional types" a team may add rows for.
OPTIONAL_TYPES = [
    "Technical",
    "Schedule",
    "Budget",
    "Interpersonal",
    "Staffing",
    "Political",
    "Organizational",
    "Resource",
]

N_OPTIONAL_BLANK_ROWS = 5

RISK_TABLE_HEADERS = [
    "ID",
    "Type",
    "Hazard (If X happens, then Y)",
    "Justification if N/A",
    "Likelihood (1-3)",
    "Severity (1-3)",
    "Total",
    "High?",
    "Mitigation (required if high)",
    "Post-L",
    "Post-S",
    "Post-Total",
    "Post ID",
    "Owner",
    "Notes",
]
# Column letters, by name, computed once from the header list above.
COL = {name: get_column_letter(i + 1) for i, name in enumerate(RISK_TABLE_HEADERS)}

HEADER_ROW = 1
FIRST_DATA_ROW = 2
# Room for the mandatory + default optional rows plus hand-added hazards
# before the team runs out of pre-built validation/formatting.
LAST_DATA_ROW = 60

REQ_UPDATE_HEADERS = ["ID", "Type", "Requirement", "How we measure it", "How we check it", "Why", "Priority"]

# Instructions quoted (not invented) from the EDSGN 460W "[BONUS] Risk
# management" Canvas brief relayed for this build.
INSTRUCTIONS_LINES = [
    "EDSGN 460W — [BONUS] Risk management — How to use this template",
    "",
    "This workbook is FORMAT ONLY. No hazard content has been written by AI: course GenAI",
    "policy forbids AI brainstorming the hazards. Gui and Michael write every Hazard,",
    "Mitigation, rating and Owner cell themselves.",
    "",
    "Risk Table sheet:",
    "  1. Every hazard gets a unique ID (column A). IDs 1-7 are pre-seeded for the seven",
    "     mandatory hazard types the brief requires: global, cultural/societal, economic,",
    "     environmental, public health, public safety, public welfare. If a mandatory type is",
    "     truly not applicable to this project, write the hazard as \"N/A\" and fill in",
    "     \"Justification if N/A\" — do not leave it blank.",
    "  2. Five blank rows (IDs 8-12) are pre-seeded for optional hazard types (technical,",
    "     schedule, budget, interpersonal, staffing, political, organizational, resource).",
    "     Add more rows below row 12 as needed, continuing the ID sequence and extending",
    "     the formulas/validation down (select the last data row and fill down).",
    "  3. Rate Likelihood and Severity 1-3 each (dropdown-restricted). Total = Likelihood x",
    "     Severity is computed automatically; a Total of 6 or more is flagged HIGH",
    "     (highlighted red) and needs an actionable Mitigation.",
    "  4. For every HIGH hazard: write the Mitigation, then re-rate Post-L and Post-S for",
    "     the hazard AFTER that mitigation is applied. Post-Total is computed the same way.",
    "     Label the post-mitigation rating with the pre-mitigation ID plus a letter suffix",
    "     in \"Post ID\", e.g. hazard 6 (pre) -> Post ID \"6b\" (the pre-mitigation rating is",
    "     implicitly \"6a\").",
    "",
    "Risk Matrix sheet:",
    "  A 2-D severity x likelihood table plots every hazard's ID into the cell matching its",
    "  rating. Pre-mitigation and post-mitigation grids sit side by side. Every HIGH hazard",
    "  must be plotted in BOTH the pre- and post-mitigation grids. Two versions of each grid",
    "  are provided: a live FORMULA grid (TEXTJOIN/IF array formulas that recompute as you",
    "  edit the Risk Table — needs Excel 2019+ or Microsoft 365) and a STATIC snapshot",
    "  (plain text, always readable, but it only reflects the data at the moment this file was",
    "  built — the script has no refresh mode that re-reads a filled-in Risk Table; to update",
    "  the static snapshot by hand, copy the live formula grid's cell VALUES (paste-as-values)",
    "  over the static grid's cells).",
    "  A HIGH hazard's pre-mitigation rating is labeled with a trailing \"a\" in both grids",
    "  (e.g. hazard 6 plots as \"6a\"), pairing it with its own \"6b\" post-mitigation entry.",
    "  A \"Top 3 (PDR)\" mini-grid plots only the three hazards you will present at PDR: type",
    "  their IDs into the three input cells and the mini pre/post grids fill in automatically.",
    "",
    "Requirements update sheet:",
    "  The brief also requires at least one NEW requirement added to the Requirements Table,",
    "  highlighted, with the footer version/last-modified date updated. The real Requirements",
    "  Table lives on SharePoint and is not reachable from this machine, so this sheet is only",
    "  a worked EXAMPLE in the team's actual Requirements Table format (see",
    "  requirements-table-v1.txt) — copy the highlighted example row's shape into the real",
    "  SharePoint table yourselves, do not paste this file's placeholder text.",
    "",
    "Submission = Risk Matrix + Risk Table + updated Requirements Table (Canvas, due Sun 9/27,",
    "locks Sun 10/4 23:59, +5 bonus, group). The PDR (Fri 10/2) reuses this as slides: the full",
    "risk table plus a simplified matrix of ONLY the top 3 hazards, pre and post.",
]

AI_USE_NOTE = (
    "This file's STRUCTURE (columns, formulas, data validation, conditional formatting, and "
    "this instructions text) was generated with Claude (Anthropic, Claude Code) on 2026-09-30 "
    "at the direction of Guilherme Franca (Treasurer). No hazard content, mitigation, rating, "
    "or Requirements Table entry (other than the one labeled EXAMPLE) was written by AI. "
    "Course GenAI policy forbids AI brainstorming the hazards; the team writes them."
)

# ---------------------------------------------------------------------------
# Styling helpers
# ---------------------------------------------------------------------------

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(bold=True, color="FFFFFF")
HIGH_FILL = PatternFill("solid", fgColor="FFC7CE")
HIGH_FONT = Font(color="9C0006")
YELLOW_FILL = PatternFill("solid", fgColor="FFFF00")
THIN_BORDER = Border(*(Side(style="thin", color="B7B7B7"),) * 4)
WRAP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="center")


def _style_header_row(ws: Worksheet, row: int, n_cols: int) -> None:
    for c in range(1, n_cols + 1):
        cell = ws.cell(row=row, column=c)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER


# ---------------------------------------------------------------------------
# compute_risk_matrix — pure function, independently testable, also used to
# fill the STATIC snapshot grid at build time (see module docstring: it does
# not require Excel to evaluate it, unlike the TEXTJOIN array formulas).
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RatedHazard:
    hazard_id: str
    likelihood: int | None
    severity: int | None


def compute_risk_matrix(
    rated: list[RatedHazard], high_ids: set[str] | None = None,
) -> dict[tuple[int, int], str]:
    """Return {(likelihood, severity): "id1, id2, ..."} for likelihood/severity in 1..3.

    Hazards with a missing likelihood or severity (not yet rated) are skipped.
    IDs land in insertion order, comma-joined.

    `high_ids` (policy F2, BLOCKER, 2026-09-30 fix round): hazard ids that are
    rated HIGH get a trailing "a" in the label (e.g. "6" -> "6a"), matching the
    Canvas brief's own convention — a HIGH hazard's pre-mitigation rating is
    "Xa", paired with its own post-mitigation "Xb" entry. Pass this only when
    computing the PRE-mitigation grid; the post-mitigation grid's labels are
    the team's own typed "Post ID" values (already "Xb"-shaped) and need no
    suffix.
    """
    high_ids = high_ids or set()
    grid: dict[tuple[int, int], list[str]] = {
        (l, s): [] for l in (1, 2, 3) for s in (1, 2, 3)
    }
    for h in rated:
        if h.likelihood in (1, 2, 3) and h.severity in (1, 2, 3):
            label = f"{h.hazard_id}a" if h.hazard_id in high_ids else h.hazard_id
            grid[(h.likelihood, h.severity)].append(label)
    return {k: ", ".join(v) for k, v in grid.items()}


# ---------------------------------------------------------------------------
# Sheet builders
# ---------------------------------------------------------------------------


def build_instructions_sheet(wb: Workbook) -> Worksheet:
    ws = wb.active
    ws.title = "Instructions"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 110
    for i, line in enumerate(INSTRUCTIONS_LINES, start=1):
        cell = ws.cell(row=i, column=1, value=line)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        if i == 1:
            cell.font = Font(bold=True, size=14)
        elif line and not line.startswith(" ") and line.endswith(":"):
            cell.font = Font(bold=True)
    ws.freeze_panes = "A2"
    return ws


def build_risk_table_sheet(wb: Workbook) -> Worksheet:
    ws = wb.create_sheet("Risk Table")
    for i, h in enumerate(RISK_TABLE_HEADERS, start=1):
        ws.cell(row=HEADER_ROW, column=i, value=h)
    _style_header_row(ws, HEADER_ROW, len(RISK_TABLE_HEADERS))
    ws.freeze_panes = f"A{FIRST_DATA_ROW}"
    ws.row_dimensions[HEADER_ROW].height = 32

    widths = {
        "ID": 6,
        "Type": 16,
        "Hazard (If X happens, then Y)": 42,
        "Justification if N/A": 28,
        "Likelihood (1-3)": 11,
        "Severity (1-3)": 11,
        "Total": 8,
        "High?": 8,
        "Mitigation (required if high)": 38,
        "Post-L": 8,
        "Post-S": 8,
        "Post-Total": 10,
        "Post ID": 10,
        "Owner": 14,
        "Notes": 24,
    }
    for name, w in widths.items():
        ws.column_dimensions[COL[name]].width = w

    # Pre-seed the 7 mandatory-type rows (IDs 1-7): Type filled, Hazard left
    # blank for the team.
    row = FIRST_DATA_ROW
    for i, mtype in enumerate(MANDATORY_TYPES, start=1):
        ws.cell(row=row, column=1, value=i)
        ws.cell(row=row, column=2, value=mtype)
        row += 1

    # 5 blank optional rows (IDs 8-12), Type left blank (team picks from the
    # optional list in the Instructions sheet, or writes another type).
    next_id = len(MANDATORY_TYPES) + 1
    for _ in range(N_OPTIONAL_BLANK_ROWS):
        ws.cell(row=row, column=1, value=next_id)
        row += 1
        next_id += 1

    # Formulas and formatting apply uniformly down to LAST_DATA_ROW so the
    # team can add more hazards without re-building the sheet.
    for r in range(FIRST_DATA_ROW, LAST_DATA_ROW + 1):
        l_ref = f"{COL['Likelihood (1-3)']}{r}"
        s_ref = f"{COL['Severity (1-3)']}{r}"
        total_ref = f"{COL['Total']}{r}"
        pl_ref = f"{COL['Post-L']}{r}"
        ps_ref = f"{COL['Post-S']}{r}"
        post_total_ref = f"{COL['Post-Total']}{r}"

        ws[f"{COL['Total']}{r}"] = f'=IF(OR({l_ref}="",{s_ref}=""),"",{l_ref}*{s_ref})'
        ws[f"{COL['High?']}{r}"] = f'=IF({total_ref}="","",IF({total_ref}>=6,"HIGH",""))'
        ws[f"{COL['Post-Total']}{r}"] = f'=IF(OR({pl_ref}="",{ps_ref}=""),"",{pl_ref}*{ps_ref})'

        for name in ("Hazard (If X happens, then Y)", "Mitigation (required if high)", "Justification if N/A", "Notes"):
            ws[f"{COL[name]}{r}"].alignment = WRAP
        for name in ("ID", "Likelihood (1-3)", "Severity (1-3)", "Total", "High?", "Post-L", "Post-S", "Post-Total", "Post ID"):
            ws[f"{COL[name]}{r}"].alignment = CENTER
        for c in range(1, len(RISK_TABLE_HEADERS) + 1):
            ws.cell(row=r, column=c).border = THIN_BORDER

    # Data validation 1-3 on the four rating columns.
    for name in ("Likelihood (1-3)", "Severity (1-3)", "Post-L", "Post-S"):
        dv = DataValidation(type="whole", operator="between", formula1=1, formula2=3,
                             allow_blank=True, showErrorMessage=True,
                             errorTitle="Invalid rating", error="Enter a whole number 1, 2, or 3.")
        rng = f"{COL[name]}{FIRST_DATA_ROW}:{COL[name]}{LAST_DATA_ROW}"
        dv.add(rng)
        ws.add_data_validation(dv)

    # Conditional formatting: red fill on Total >= 6 and Post-Total >= 6.
    for name in ("Total", "Post-Total"):
        rng = f"{COL[name]}{FIRST_DATA_ROW}:{COL[name]}{LAST_DATA_ROW}"
        ws.conditional_formatting.add(
            rng,
            CellIsRule(operator="greaterThanOrEqual", formula=["6"], fill=HIGH_FILL, font=HIGH_FONT),
        )
    # Also shade the High? column itself when it reads "HIGH".
    from openpyxl.formatting.rule import FormulaRule

    for name in ("High?",):
        rng = f"{COL[name]}{FIRST_DATA_ROW}:{COL[name]}{LAST_DATA_ROW}"
        ws.conditional_formatting.add(
            rng, FormulaRule(formula=[f'{COL[name]}{FIRST_DATA_ROW}="HIGH"'], fill=HIGH_FILL, font=HIGH_FONT)
        )

    ws.auto_filter.ref = f"A{HEADER_ROW}:{COL['Notes']}{LAST_DATA_ROW}"
    return ws


# The "Risk Matrix" sheet's live formulas all read from "Risk Table" — every
# range reference MUST be qualified with this, or Excel resolves A2:A60 etc.
# against the RISK MATRIX sheet's own (empty) cells instead (policy F2,
# BLOCKER, 2026-09-30 fix round: this was the #N/A-everywhere root cause for
# the Top-3 mini-grids, alongside the #NAME? root cause below).
_RISK_TABLE_SHEET_REF = "'Risk Table'!"


def _matrix_block(ws: Worksheet, top_row: int, left_col: int, title: str,
                   id_ref: str, likelihood_ref: str, severity_ref: str, note: str,
                   high_ref: str | None = None) -> None:
    """Write one 3x3 TEXTJOIN/IF array-formula grid (severity 3..1 top to bottom,
    likelihood 1..3 left to right) anchored at (top_row, left_col).

    `high_ref`: when given (the pre-mitigation grid only), a HIGH hazard's ID is
    suffixed "a" in the plotted label (see `compute_risk_matrix`'s docstring).
    """
    from openpyxl.worksheet.formula import ArrayFormula

    ws.cell(row=top_row, column=left_col, value=title).font = Font(bold=True, size=12)
    ws.cell(row=top_row + 1, column=left_col, value=note).alignment = Alignment(wrap_text=True)
    ws.merge_cells(start_row=top_row + 1, start_column=left_col, end_row=top_row + 1, end_column=left_col + 3)

    header_row = top_row + 2
    ws.cell(row=header_row, column=left_col, value="Severity \\ Likelihood")
    for j, lik in enumerate((1, 2, 3), start=1):
        c = ws.cell(row=header_row, column=left_col + j, value=lik)
        c.font = Font(bold=True)
        c.alignment = CENTER
        c.fill = HEADER_FILL
        c.font = Font(bold=True, color="FFFFFF")

    full_id_range = f"{_RISK_TABLE_SHEET_REF}{id_ref}{FIRST_DATA_ROW}:{id_ref}{LAST_DATA_ROW}"
    full_l_range = f"{_RISK_TABLE_SHEET_REF}{likelihood_ref}{FIRST_DATA_ROW}:{likelihood_ref}{LAST_DATA_ROW}"
    full_s_range = f"{_RISK_TABLE_SHEET_REF}{severity_ref}{FIRST_DATA_ROW}:{severity_ref}{LAST_DATA_ROW}"
    if high_ref:
        full_high_range = f"{_RISK_TABLE_SHEET_REF}{high_ref}{FIRST_DATA_ROW}:{high_ref}{LAST_DATA_ROW}"
        id_expr = f'IF({full_high_range}="HIGH",{full_id_range}&"a",{full_id_range})'
    else:
        id_expr = full_id_range

    for i, sev in enumerate((3, 2, 1), start=1):
        r = header_row + i
        sc = ws.cell(row=r, column=left_col, value=sev)
        sc.font = Font(bold=True)
        sc.alignment = CENTER
        sc.fill = HEADER_FILL
        sc.font = Font(bold=True, color="FFFFFF")
        for j, lik in enumerate((1, 2, 3), start=1):
            cell = ws.cell(row=r, column=left_col + j)
            # _xlfn. prefix (policy F2, BLOCKER): openpyxl writes formula text
            # verbatim with no function-name translation layer. Excel's file
            # format requires post-2016 functions (TEXTJOIN included) to be
            # stored with this prefix internally; writing the bare name is
            # exactly what produced #NAME? on every cell in this grid.
            formula = (
                f'=_xlfn.TEXTJOIN(", ",TRUE,IF(({full_l_range}={lik})*({full_s_range}={sev}),'
                f'{id_expr},""))'
            )
            cell.value = ArrayFormula(cell.coordinate, formula)
            cell.alignment = WRAP
            cell.border = THIN_BORDER


def _static_matrix_block(ws: Worksheet, top_row: int, left_col: int, title: str,
                          grid: dict[tuple[int, int], str]) -> None:
    ws.cell(row=top_row, column=left_col, value=title).font = Font(bold=True, size=12)
    ws.cell(row=top_row + 1, column=left_col,
             value="Static snapshot (Python-computed at build time; does not auto-update — "
                   "see Instructions sheet).").alignment = Alignment(wrap_text=True)
    ws.merge_cells(start_row=top_row + 1, start_column=left_col, end_row=top_row + 1, end_column=left_col + 3)

    header_row = top_row + 2
    ws.cell(row=header_row, column=left_col, value="Severity \\ Likelihood")
    for j, lik in enumerate((1, 2, 3), start=1):
        c = ws.cell(row=header_row, column=left_col + j, value=lik)
        c.fill = HEADER_FILL
        c.font = Font(bold=True, color="FFFFFF")
        c.alignment = CENTER

    for i, sev in enumerate((3, 2, 1), start=1):
        r = header_row + i
        sc = ws.cell(row=r, column=left_col, value=sev)
        sc.fill = HEADER_FILL
        sc.font = Font(bold=True, color="FFFFFF")
        sc.alignment = CENTER
        for j, lik in enumerate((1, 2, 3), start=1):
            cell = ws.cell(row=r, column=left_col + j, value=grid.get((lik, sev), ""))
            cell.alignment = WRAP
            cell.border = THIN_BORDER


def build_risk_matrix_sheet(wb: Workbook, static_pre: dict, static_post: dict) -> Worksheet:
    ws = wb.create_sheet("Risk Matrix")
    ws.sheet_view.showGridLines = False
    for col in "ABCDEFGHI":
        ws.column_dimensions[col].width = 20

    # Live formula grids, side by side: pre (A1 block) and post (F1 block).
    _matrix_block(
        ws, top_row=1, left_col=1, title="Pre-mitigation (live formula)",
        id_ref=COL["ID"], likelihood_ref=COL["Likelihood (1-3)"], severity_ref=COL["Severity (1-3)"],
        high_ref=COL["High?"],
        note="Needs Excel 2019+ or Microsoft 365 (array formulas). Lists every hazard ID whose "
             "(Likelihood, Severity) lands in that cell; a HIGH hazard's ID is suffixed \"a\".",
    )
    _matrix_block(
        ws, top_row=1, left_col=6, title="Post-mitigation (live formula)",
        id_ref=COL["Post ID"], likelihood_ref=COL["Post-L"], severity_ref=COL["Post-S"],
        note="Only hazards with a Post-L/Post-S rating appear here (i.e. hazards that were HIGH "
             "and got a mitigation + re-rating).",
    )

    # Static Python-computed snapshots, below the live grids.
    _static_matrix_block(ws, top_row=8, left_col=1, title="Pre-mitigation (static snapshot)", grid=static_pre)
    _static_matrix_block(ws, top_row=8, left_col=6, title="Post-mitigation (static snapshot)", grid=static_post)

    # Top 3 (PDR) mini-grid: three input cells, pre and post mini-grids.
    top3_row = 15
    ws.cell(row=top3_row, column=1, value="Top 3 (PDR)").font = Font(bold=True, size=13)
    ws.cell(row=top3_row + 1, column=1,
            value="Type the three hazard IDs you will present at PDR (as they appear in the Risk "
                  "Table's ID column) into the three yellow cells below.").alignment = Alignment(wrap_text=True)
    ws.merge_cells(start_row=top3_row + 1, start_column=1, end_row=top3_row + 1, end_column=8)

    input_row = top3_row + 2
    ws.cell(row=input_row, column=1, value="Hazard ID #1")
    ws.cell(row=input_row, column=2, value="Hazard ID #2")
    ws.cell(row=input_row, column=3, value="Hazard ID #3")
    id1 = f"{get_column_letter(1)}{input_row + 1}"
    id2 = f"{get_column_letter(2)}{input_row + 1}"
    id3 = f"{get_column_letter(3)}{input_row + 1}"
    for c in (1, 2, 3):
        cell = ws.cell(row=input_row + 1, column=c, value="")
        cell.fill = YELLOW_FILL
        cell.border = THIN_BORDER
        cell.alignment = CENTER

    # Every range below lives on "Risk Table", not this sheet — qualified for
    # the same reason as `_matrix_block`'s ranges (policy F2, BLOCKER).
    id_full = f"{_RISK_TABLE_SHEET_REF}{COL['ID']}{FIRST_DATA_ROW}:{COL['ID']}{LAST_DATA_ROW}"
    l_full = f"{_RISK_TABLE_SHEET_REF}{COL['Likelihood (1-3)']}{FIRST_DATA_ROW}:{COL['Likelihood (1-3)']}{LAST_DATA_ROW}"
    s_full = f"{_RISK_TABLE_SHEET_REF}{COL['Severity (1-3)']}{FIRST_DATA_ROW}:{COL['Severity (1-3)']}{LAST_DATA_ROW}"
    high_full = f"{_RISK_TABLE_SHEET_REF}{COL['High?']}{FIRST_DATA_ROW}:{COL['High?']}{LAST_DATA_ROW}"
    pid_full = f"{_RISK_TABLE_SHEET_REF}{COL['Post ID']}{FIRST_DATA_ROW}:{COL['Post ID']}{LAST_DATA_ROW}"
    pl_full = f"{_RISK_TABLE_SHEET_REF}{COL['Post-L']}{FIRST_DATA_ROW}:{COL['Post-L']}{LAST_DATA_ROW}"
    ps_full = f"{_RISK_TABLE_SHEET_REF}{COL['Post-S']}{FIRST_DATA_ROW}:{COL['Post-S']}{LAST_DATA_ROW}"

    def mini_grid(title: str, top: int, left: int, mode: str) -> None:
        """`mode`: "pre" plots the typed ID itself (suffixed "a" if HIGH);
        "post" looks up that SAME typed (pre-mitigation) ID's row in the ID
        column (MATCH on A — policy F2, BLOCKER fix: the old code matched
        against the POST ID column instead, which never contains a bare typed
        ID like "6", only "6b"-shaped labels, so it could never find a row)
        and plots that row's own Post-L/Post-S/Post ID (J/K/M) values."""
        ws.cell(row=top, column=left, value=title).font = Font(bold=True)
        header_row = top + 1
        ws.cell(row=header_row, column=left, value="Sev\\Lik")
        for j, lik in enumerate((1, 2, 3), start=1):
            c = ws.cell(row=header_row, column=left + j, value=lik)
            c.fill = HEADER_FILL
            c.font = Font(bold=True, color="FFFFFF")
            c.alignment = CENTER
        for i, sev in enumerate((3, 2, 1), start=1):
            r = header_row + i
            sc = ws.cell(row=r, column=left, value=sev)
            sc.fill = HEADER_FILL
            sc.font = Font(bold=True, color="FFFFFF")
            sc.alignment = CENTER
            for j, lik in enumerate((1, 2, 3), start=1):
                parts = []
                for id_cell in (id1, id2, id3):
                    row_match = f"MATCH({id_cell},{id_full},0)"
                    if mode == "pre":
                        cond = (
                            f'AND(COUNTIF({id_full},{id_cell})>0,'
                            f'INDEX({l_full},{row_match})={lik},'
                            f'INDEX({s_full},{row_match})={sev})'
                        )
                        label = f'{id_cell}&IF(INDEX({high_full},{row_match})="HIGH","a","")&" "'
                    else:
                        cond = (
                            f'AND(COUNTIF({id_full},{id_cell})>0,'
                            f'INDEX({pl_full},{row_match})={lik},'
                            f'INDEX({ps_full},{row_match})={sev})'
                        )
                        label = f'INDEX({pid_full},{row_match})&" "'
                    # IFERROR (policy F2, BLOCKER): a blank input cell, or an
                    # id not (yet) present in the Risk Table, makes MATCH
                    # return #N/A; AND() is not short-circuiting in Excel, so
                    # that #N/A propagates through the whole expression
                    # without this wrapper — the old formula's #N/A-everywhere
                    # symptom on 2 of 3 blank input cells.
                    parts.append(f'IFERROR(IF({cond},{label},""),"")')
                formula = "=" + "&".join(parts)
                cell = ws.cell(row=r, column=left + j, value=formula)
                cell.alignment = WRAP
                cell.border = THIN_BORDER

    mini_row = input_row + 3
    mini_grid("Top 3 — Pre-mitigation", mini_row, 1, "pre")
    mini_grid("Top 3 — Post-mitigation", mini_row, 6, "post")

    return ws


def build_requirements_update_sheet(wb: Workbook, build_date: str) -> Worksheet:
    ws = wb.create_sheet("Requirements update")
    for i, h in enumerate(REQ_UPDATE_HEADERS, start=1):
        ws.cell(row=1, column=i, value=h)
    _style_header_row(ws, 1, len(REQ_UPDATE_HEADERS))
    widths = [10, 14, 50, 30, 30, 40, 10]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    ws.cell(row=2, column=1, value="EXAMPLE — R-22")
    ws.cell(row=2, column=2, value="<fill in: e.g. Health, Safety & Welfare / Global / Economic / ...>")
    ws.cell(row=2, column=3,
            value="<EXAMPLE PLACEHOLDER — write the actual new requirement the risk-management "
                  "pass surfaced, in the team's Requirements Table voice (see requirements-table-v1.txt, "
                  "column 'Requirement').>")
    ws.cell(row=2, column=4, value="<How we measure it — a concrete, checkable threshold.>")
    ws.cell(row=2, column=5, value="<How we check it — the verification method.>")
    ws.cell(row=2, column=6, value="<Why — tie it back to the risk/hazard that motivated it.>")
    # F15 (policy, MINOR, 2026-09-30 fix round): "Must" was a judgment call this
    # script has no authority to make — Priority is the team's own call, left
    # blank like every other example-row placeholder (contrast with the
    # bracketed <...> placeholders: this one has no bracket because "Must"
    # read as a real pre-filled value, not an instruction to the team).
    ws.cell(row=2, column=7, value="<Must / Should / Could>")
    for c in range(1, len(REQ_UPDATE_HEADERS) + 1):
        cell = ws.cell(row=2, column=c)
        cell.fill = YELLOW_FILL
        cell.alignment = WRAP
        cell.border = THIN_BORDER

    ws.cell(row=4, column=1,
            value="Copy this row's SHAPE (not its placeholder text) into the real Requirements Table on "
                  "SharePoint, which this machine cannot reach. Do not fabricate the live table here.")
    ws.merge_cells(start_row=4, start_column=1, end_row=4, end_column=7)
    ws.cell(row=4, column=1).alignment = Alignment(wrap_text=True)

    # F15 (policy, MINOR): the BUILD date is not "when the team last modified
    # this" — this script never touches the Requirements Table content itself
    # (the real table lives on SharePoint), so printing the build date here
    # read as a false claim about when a human edit happened. The brief asks
    # the team to update this footer themselves when they add the requirement.
    ws.cell(row=6, column=1, value="Version __ | Last modified ____")
    ws.cell(row=6, column=1).font = Font(italic=True)
    ws.merge_cells(start_row=6, start_column=1, end_row=6, end_column=4)

    ws.cell(row=8, column=1, value=AI_USE_NOTE)
    ws.cell(row=8, column=1).alignment = Alignment(wrap_text=True)
    ws.merge_cells(start_row=8, start_column=1, end_row=12, end_column=7)
    return ws


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def build_workbook(build_date: str | None = None) -> Workbook:
    if build_date is None:
        build_date = _dt.date.today().isoformat()
    wb = Workbook()
    build_instructions_sheet(wb)
    build_risk_table_sheet(wb)
    # The template ships with no ratings yet, so both static snapshots are
    # empty grids — this exercises the same compute_risk_matrix() the tests
    # cover with populated data.
    empty_grid = compute_risk_matrix([])
    build_risk_matrix_sheet(wb, static_pre=empty_grid, static_post=empty_grid)
    build_requirements_update_sheet(wb, build_date=build_date)
    wb.active = wb["Instructions"]
    return wb


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the ISSIP risk-management template (format only).")
    parser.add_argument("--out", required=True, help="Output .xlsx path.")
    args = parser.parse_args(argv)

    out_dir = os.path.dirname(args.out)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    wb = build_workbook()
    wb.save(args.out)
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
