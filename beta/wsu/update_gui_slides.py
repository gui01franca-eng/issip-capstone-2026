"""Update Gui's two WSU #6 slides (6 Program Summary, 12 Material Budget) in place, keeping formatting.

AI-assisted: written with Claude (Anthropic, Claude Opus 5.5 via Claude Code) on 2026-10-06 at the
direction of Guilherme Franca. Numbers from 09 Repo/budget/reports/2026-10-11-wsu6.md and SOW V23
Appendix C (Table C-1 TOTAL $428.15, 1,329 calls).
Usage: python update_gui_slides.py <in.pptx> <out.pptx>
"""
import copy
import sys

from pptx import Presentation

src, dst = sys.argv[1], sys.argv[2]
prs = Presentation(src)


def set_cell(cell, text):
    tf = cell.text_frame
    paras = tf.paragraphs
    for p in paras[1:]:
        p._p.getparent().remove(p._p)
    p = paras[0]
    runs = p.runs
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
    else:
        p.add_run().text = text


def set_shape_text(shape, text):
    tf = shape.text_frame
    paras = tf.paragraphs
    for p in paras[1:]:
        p._p.getparent().remove(p._p)
    runs = paras[0].runs
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
    else:
        paras[0].add_run().text = text


def by_id(slide, sid):
    for sh in slide.shapes:
        if sh.shape_id == sid:
            return sh
    raise KeyError(sid)


# ---- slide 6: Program Summary
s6 = prs.slides[5]
t6 = by_id(s6, 6).table
assert [c.text for c in t6.rows[0].cells] == ["Area", "Status", "Detail"], "slide 6 table changed"
rows6 = [
    ("Budget", "Under", "$0 spent of $1,250. Ceiling $950 awaits Advisor sign-off; reserve $300. "
                        "Modelled token cost $428.15 (SOW App. C). Beta built and tested at $0."),
    ("Schedule", "On Track", "PDR held 10/02; prototype phase approved. Beta report due 10/11; "
                             "review materials to the Sponsor by 10/17; CDR in Week 8. Handover 11/21 (PDR plan)."),
    ("Scope", "In Progress", "54 branches × 100 questions (3 personas × 3 stages × 6 regions): all 54 "
                             "generated and served by the site in the beta. Cultures questions: 4 of 10 cannot be reframed by region; 5 need SME review."),
    ("Phase", "On Track", "Define and Ideate closed (PIR 09/18, PDR 10/02). Prototype open: beta integration "
                          "tested 10/06; next gate CDR."),
    ("Watch", "Watch", "Sponsor decisions needed this week: regional variants (R-21), reading level (R-13), "
                       "consent and personal data (R-22), answer rule (R-11). $950 sign-off still open."),
]
for row, vals in zip(list(t6.rows)[1:], rows6):
    assert row.cells[0].text.strip() == vals[0], f"row order changed: {row.cells[0].text}"
    for cell, val in zip(row.cells, vals):
        set_cell(cell, val)
set_shape_text(by_id(s6, 2), "$0 spent; scope now waits on Sponsor decisions")

# ---- slide 12: Material Budget
s12 = prs.slides[11]
t12 = by_id(s12, 41).table
hdr = [c.text for c in t12.rows[0].cells]
assert hdr[:5] == ["#", "Budget Item", "Proposed", "Actual", "Remainder"], f"slide 12 table changed: {hdr}"
def fill_empty_like(cell, ref_cell, text):
    """Fill an empty cell copying the reference cell's paragraph and run formatting."""
    ref_p = ref_cell.text_frame.paragraphs[0]._p
    new_p = copy.deepcopy(ref_p)
    tx = cell.text_frame._txBody
    for p in tx.findall("{http://schemas.openxmlformats.org/drawingml/2006/main}p"):
        tx.remove(p)
    tx.append(new_p)
    set_cell(cell, text)


for row in list(t12.rows)[1:]:
    item = row.cells[1].text.strip()
    if item == "RESERVE":
        fill_empty_like(row.cells[3], row.cells[2], "$0.00")
        fill_empty_like(row.cells[4], row.cells[2], "$300.00")
set_shape_text(by_id(s12, 9),
               "Reconciled 10/06 against SOW V23 Table 2 and Appendix C (spend.py report through 10/11). "
               "Actual spend $0.00. Modelled token cost $428.15 across 1,329 calls (App. C, Table C-1). "
               "Nothing purchased before Advisor sign-off.")
# (the week tag on this slide is empty on purpose: the two-line title occupies that space)

prs.save(dst)
print("saved", dst)
