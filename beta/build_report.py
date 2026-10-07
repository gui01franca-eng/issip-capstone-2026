"""Fill the CoE Beta Prototype Report template with report_content.py.

AI-generated: written with Claude (Anthropic): Claude Opus 5.5 and Claude Fable 5.1 in Claude Code, with Claude
Sonnet 5.5 and Claude Opus 5.5 subagents, on 2026-10-06 at the direction of Guilherme Franca. See 09 Repo/AI-USE.md.
Usage: python build_report.py <template.docx> <out.docx>
"""
import copy
import sys
from pathlib import Path

import docx
from docx.shared import Inches
from docx.oxml.ns import qn

import report_content as C

HERE = Path(__file__).resolve().parent
FIG = HERE / "figures"
SCR = HERE / "screens"

tpl, out = sys.argv[1], sys.argv[2]
d = docx.Document(tpl)
body = d.element.body


def set_text(p, text, bold=None, italic=None):
    """Replace a paragraph's text, keeping the first run's formatting."""
    runs = p.runs
    if not runs:
        r = p.add_run(text)
    else:
        r = runs[0]
        r.text = text
        for extra in runs[1:]:
            extra._r.getparent().remove(extra._r)
    if bold is not None:
        r.bold = bold
    if italic is not None:
        r.italic = italic
    return r


def new_par_after(anchor_el, style="Normal"):
    p = d.add_paragraph(style=style)
    anchor_el.addnext(p._p)
    return p


def labeled(anchor_el, label, text):
    p = new_par_after(anchor_el)
    if label:
        p.add_run(label + ": ").bold = True
    p.add_run(text)
    return p


def picture(anchor_el, path, width_in, caption):
    p = new_par_after(anchor_el)
    p.alignment = 1
    p.add_run().add_picture(str(path), width=Inches(width_in))
    c = new_par_after(p._p, style="Caption")
    c.add_run(caption)
    return c


def remove(el):
    el.getparent().remove(el)


def heading(text):
    for p in d.paragraphs:
        if p.style.name.startswith("Heading") and p.text.strip() == text:
            return p
    raise KeyError(text)


def clear_after(h_par):
    """Remove body elements after heading h_par up to the next Heading paragraph or sectPr."""
    el = h_par._p.getnext()
    removed = 0
    while el is not None:
        if el.tag == qn("w:sectPr"):
            break
        if el.tag == qn("w:p"):
            sty = el.find(qn("w:pPr"))
            sname = ""
            if sty is not None and sty.find(qn("w:pStyle")) is not None:
                sname = sty.find(qn("w:pStyle")).get(qn("w:val"))
            if sname.lower().startswith("heading"):
                break
        nxt = el.getnext()
        if el.tag in (qn("w:p"), qn("w:tbl")):
            remove(el)
            removed += 1
        el = nxt
    return removed


def fill(h_text, items):
    h = heading(h_text)
    clear_after(h)
    anchor = h._p
    for label, text in items:
        anchor = labeled(anchor, label, text)._p
    return anchor


# ---- cover page
P = d.paragraphs
set_text(P[0], C.TITLE)
set_text(P[3], C.DATE)
# cover graphic: replace the template picture with the architecture figure
for r in P[4].runs:
    r._r.getparent().remove(r._r)
P[4].add_run().add_picture(str(FIG / "fig1-beta-architecture.png"), width=Inches(3.4))
set_text(P[8], C.SPONSOR_ORG)
set_text(P[9], C.SPONSOR_CONTACT)
set_text(P[10], C.SPONSOR_ADDRESS)
set_text(P[13], C.TEAM)
set_text(P[16], C.ADVISOR)

# IP / NDA: N for both (Learning Factory project page: NDA NO, IP NO)
W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
t0 = d.tables[0]
for row in t0.rows[1:]:
    tcs = row._tr.findall(qn("w:tc"))
    for col, checked in ((0, False), (1, True)):  # column 0 = Y, column 1 = N
        tc = tcs[col]
        for c in tc.iter("{%s}checked" % W14):
            c.set("{%s}val" % W14, "1" if checked else "0")
        for t in tc.iter(qn("w:t")):
            t.text = "☒" if checked else "☐"

# the cover fills page 1, so the empty paragraph and the extra page break after the IP/NDA table
# pushed the table of contents to page 4; the TOC block carries its own page break
_after = t0._tbl.getnext()
for _ in range(2):
    nxt = _after.getnext()
    if _after.tag == qn("w:p") and not "".join(_after.itertext()).strip():
        remove(_after)
    _after = nxt
# inside the TOC block an empty TOC-Heading paragraph already starts a new page; the explicit
# page-break paragraph after it produced a blank page 2
_sdt = t0._tbl.getnext()
if _sdt is not None and _sdt.tag == qn("w:sdt"):
    for _p in _sdt.iter(qn("w:p")):
        _brs = [b for b in _p.iter(qn("w:br")) if b.get(qn("w:type")) == "page"]
        if _brs and not "".join(_p.itertext()).strip():
            remove(_p)
            break

# keep a pristine copy of the requirements table + footer table before clearing Results
req_tbl_tpl = copy.deepcopy(d.tables[1]._tbl)
foot_tbl_tpl = copy.deepcopy(d.tables[2]._tbl)

# ---- section 1
fill("Technical Requirement #1", C.TECH1)
fill("Technical Requirement #2", C.TECH2)
fill("Non-technical Requirement #1", C.NONTECH1)
fill("Non-technical Requirement #2", C.NONTECH2)
a = fill("Prototype Concept", C.CONCEPT)
picture(a, FIG / "fig1-beta-architecture.png", 6.3, C.FIG1)

# ---- section 2
fill("Test and Evaluation Plan", C.PLAN)

# ---- section 3
a = fill("Results", C.RESULTS)
a = picture(a, SCR / "fig2-beta-site-screens.png", 6.5, C.FIG2)._p
a = picture(a, FIG / "fig2-readability.png", 5.6, C.FIG3)._p
a = picture(a, FIG / "fig3-answer-positions.png", 5.0, C.FIG4)._p
for label, text in C.IMPACT:
    a = labeled(a, label, text)._p
cap = new_par_after(a, style="Caption")
cap.add_run(C.TABLE1_CAPTION)
cap.paragraph_format.keep_with_next = True  # the caption sits above the table: never leave it alone at a page end
a = cap._p

# requirements table: header row from the template, one row per item
tbl = req_tbl_tpl
rows = tbl.findall(qn("w:tr"))
header, sample = rows[0], rows[1]
for r in rows[1:]:
    tbl.remove(r)


def set_cell_text(tc, text):
    ps = tc.findall(qn("w:p"))
    for extra in ps[1:]:
        tc.remove(extra)
    p = ps[0]
    rs = p.findall(qn("w:r"))
    for extra in rs[1:]:
        p.remove(extra)
    if rs:
        ts = rs[0].findall(qn("w:t"))
        for extra in ts[1:]:
            rs[0].remove(extra)
        ts[0].text = text
        ts[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    else:
        r = copy.deepcopy(header.findall(qn("w:tc"))[0].find(qn("w:p")).find(qn("w:r")))
        r.find(qn("w:t")).text = text
        p.append(r)


for item in C.TABLE1:
    tr = copy.deepcopy(sample)
    item = (item[0].replace("-", "‑"),) + tuple(item[1:])  # keep "R-01" on one line
    for tc, val in zip(tr.findall(qn("w:tc")), item):
        set_cell_text(tc, val)
        for rpr in tc.iter(qn("w:rPr")):
            for b in rpr.findall(qn("w:b")) + rpr.findall(qn("w:bCs")):
                rpr.remove(b)
            off = rpr.makeelement(qn("w:b"), {qn("w:val"): "0"})
            rpr.insert(0, off)
    tbl.append(tr)

# Table 1 holds long verbatim requirement text: give the Notes column more width, keep each row on
# one page, and repeat the header row if the table breaks across pages.
WIDTHS = (600, 3000, 1100, 4440)  # twips; total 9140 as in the template
for gc, w in zip(tbl.find(qn("w:tblGrid")).findall(qn("w:gridCol")), WIDTHS):
    gc.set(qn("w:w"), str(w))
for i, tr in enumerate(tbl.findall(qn("w:tr"))):
    for tc, w in zip(tr.findall(qn("w:tc")), WIDTHS):
        tcw = tc.find(qn("w:tcPr")).find(qn("w:tcW"))
        tcw.set(qn("w:w"), str(w))
        tcw.set(qn("w:type"), "dxa")
    trpr = tr.find(qn("w:trPr"))
    if trpr is None:
        trpr = tr.makeelement(qn("w:trPr"), {})
        tr.insert(1 if tr.find(qn("w:tblPrEx")) is not None else 0, trpr)
    flag = "w:tblHeader" if i == 0 else "w:cantSplit"
    if trpr.find(qn(flag)) is None:
        trpr.insert(0, trpr.makeelement(qn(flag), {}))
a.addnext(tbl)
foot = foot_tbl_tpl
set_cell_text(foot.find(qn("w:tr")).find(qn("w:tc")), C.TABLE1_FOOTER)
tbl.addnext(foot)
sp = d.add_paragraph()
foot.addnext(sp._p)
rv = new_par_after(sp._p)
rv.add_run(C.SPONSOR_REVIEW).italic = True
a = rv._p
for label, text in C.AI_STATEMENT:
    a = labeled(a, label, text)._p

d.save(out)
print("wrote", out)
