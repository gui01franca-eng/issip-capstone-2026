# AI-generated: written with Claude (Anthropic) via Claude Code on 2026-10-06 at the direction of Guilherme Franca. See 09 Repo/AI-USE.md.
"""Beta Prototype Report figures (3 PNGs, 200 dpi, white background).

Run:  python make_figures.py          (needs matplotlib; stdlib + the repo's personalize package otherwise)
      python make_figures.py fig2     (regenerate one figure only: fig1, fig2 or fig3)
Writes fig1..fig3 next to this script. Figures 2-3 are computed from the 54 stored branch
files in beta/site/data/branches/. Figure 2 uses the PRIMARY readability measurement of
beta/check_site_branches.py (the stem and each answer option scored as its own sentence); the
script stops if the numbers differ from the checker values in results/2026-10-06-branch-checks.md
(mean 14.8, median 14.6, min 7.2, max 24.4, 92 of 100 above grade 10, 80 above 12).
The per-dimension chart (old fig4) was dropped after review: the dimension ranking came from
scoring the four options as one run-on sentence.
"""
from __future__ import annotations

import glob
import json
import sys
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent  # 09 Repo
sys.path.insert(0, str(REPO))
from personalize.readability import flesch_kincaid_grade  # noqa: E402

BRANCH_GLOB = str(REPO / "beta" / "site" / "data" / "branches" / "*.json")

# Okabe-Ito (colour-blind-safe) palette
BLUE, ORANGE, SKY, GREEN, VERM, PURPLE, YELLOW = (
    "#0072B2", "#E69F00", "#56B4E9", "#009E73", "#D55E00", "#CC79A7", "#F0E442")
INK, MUTED, GRID = "#222222", "#666666", "#D9D9D9"

plt.rcParams.update({
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "savefig.facecolor": "white",
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "Calibri", "DejaVu Sans"],
    "font.size": 11,
    "axes.edgecolor": INK,
    "axes.labelcolor": INK,
    "axes.titlecolor": INK,
    "text.color": INK,
    "xtick.color": INK,
    "ytick.color": INK,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.titleweight": "bold",
    "axes.titlesize": 12,
    "axes.labelsize": 11,
    "axes.unicode_minus": True,
})
DPI = 200


# ----------------------------------------------------------------------------- data
def _term(t: str) -> str:
    t = t.strip()
    return t if t[-1:] in ".!?" else t + "."


def qtext(q: dict) -> str:
    """PRIMARY measurement: the stem and each of the four options is its own sentence."""
    return " ".join([_term(q["stem"])] + [_term(q["options"][k]) for k in "ABCD"])


def load():
    files = sorted(glob.glob(BRANCH_GLOB))
    branches = [json.load(open(f, encoding="utf-8")) for f in files]
    base = {q["id"]: q for q in branches[0]["questions"]}
    for b in branches:  # same content in every branch (only the order differs)
        assert len(b["questions"]) == 100, b["branch_id"]
        for q in b["questions"]:
            r = base[q["id"]]
            assert (q["stem"], q["options"], q["answer"], q["dimension"]) == \
                (r["stem"], r["options"], r["answer"], r["dimension"]), (b["branch_id"], q["id"])
    return files, branches, base


files, branches, base = load()
ids = sorted(base)
grades = {i: flesch_kincaid_grade(qtext(base[i])) for i in ids}
g = np.array([grades[i] for i in ids])
stats = dict(n_files=len(files), n=len(g), mean=float(g.mean()), median=float(np.median(g)),
             min=float(g.min()), max=float(g.max()),
             above10=int((g > 10).sum()), above12=int((g > 12).sum()),
             le10=int((g <= 10).sum()), between=int(((g > 10) & (g <= 12)).sum()))
assert (stats["n_files"], stats["n"]) == (54, 100)
assert (round(stats["mean"], 1), round(stats["median"], 1), round(stats["min"], 1),
        round(stats["max"], 1), stats["above10"], stats["above12"]) == (14.8, 14.6, 7.2, 24.4, 92, 80), stats

# answer-letter counts: every branch file must show the same balanced distribution
branch_counts = {tuple(sorted(Counter(q["answer"] for q in b["questions"]).items())) for b in branches}
assert len(branch_counts) == 1, branch_counts
beta_counts = Counter(branches[0]["questions"][k]["answer"] for k in range(100))
BETA = [beta_counts[L] for L in "ABCD"]
BANK = [100, 0, 0, 0]  # as supplied: Choice_Correct is always listed first -> always position A
assert BETA == [25, 25, 25, 25], BETA


def save(fig, name):
    path = HERE / name
    fig.savefig(path, dpi=DPI, facecolor="white")
    plt.close(fig)
    return path


# ----------------------------------------------------------------------------- figure 1
def fig1():
    W, H = 8.4, 4.75
    fig = plt.figure(figsize=(W, H), dpi=DPI)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.axis("off")

    TFS, DFS = 11.5, 10.5          # title / detail font sizes (pt)
    LH_T, LH_D = TFS * 1.28 / 72, DFS * 1.28 / 72   # line heights in inches
    fitted = []                    # (text artist, container patch) for the post-render fit check
    patches = {}

    def rbox(name, x, y, w, h, fc, ec, lw=1.6, ls="-", r=0.12, z=2):
        p = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
                           fc=fc, ec=ec, lw=lw, ls=ls, zorder=z)
        ax.add_patch(p)
        patches[name] = (x, y, w, h)
        return p

    # ---- main pipeline row
    bw, gap, bh = 1.464, 0.22, 1.70
    x0, ytop = 0.10, H - 0.10
    by = ytop - bh
    stages = [
        ("bank", "Sponsor\nquestion bank", "input.csv,\n100 questions"),
        ("gen", "Generator", "personalize:\nlabel + build --all"),
        ("exp", "Exporter", "site_export:\none balanced\nanswer key,\n54 branch files"),
        ("files", "54 stored\nbranch files", "3 personas ×\n3 career stages ×\n6 regions,\n100 questions each"),
        ("site", "Candidate site", "sign-up + 3 routing\nquestions → branch\n→ attempt in new\nrandom order;\ndemo backend"),
    ]
    for i, (key, title, detail) in enumerate(stages):
        x = x0 + i * (bw + gap)
        p = rbox(key, x, by, bw, bh, fc="#E3F0FA", ec=BLUE)
        cy = ytop - 0.15            # top padding; the title zone is always two lines tall so details align
        t1 = ax.text(x + bw / 2, cy - LH_T, title, ha="center", va="center", fontsize=TFS, fontweight="bold",
                     color=INK, zorder=4, linespacing=1.2)
        t2 = ax.text(x + bw / 2, cy - 2 * LH_T - 0.10, detail, ha="center", va="top", fontsize=DFS,
                     color=INK, zorder=4, linespacing=1.28)
        fitted += [(t1, key), (t2, key)]

    # ---- arrows between the main boxes
    amid = by + bh / 2
    for i in range(4):
        xa = x0 + i * (bw + gap) + bw
        ax.add_patch(FancyArrowPatch((xa + 0.015, amid), (xa + gap - 0.015, amid), arrowstyle="-|>",
                                     mutation_scale=15, lw=1.8, color=BLUE, zorder=3,
                                     shrinkA=0, shrinkB=0))

    def bx(key):  # (left, right, bottom, top) of a main box
        x, y, w, h = patches[key]
        return x, x + w, y, y + h

    # ---- test-point tags (under the row)
    def tag(name, x, y, w, h, text, fc, ec):
        rbox(name, x, y, w, h, fc=fc, ec=ec, lw=1.4, r=0.08, z=2)
        t = ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=DFS, color=INK,
                    zorder=4, linespacing=1.25, fontweight="normal")
        fitted.append((t, name))

    def leader(xs, y_from, y_to, color):
        ax.plot([xs, xs], [y_from, y_to], color=color, lw=1.3, zorder=1, solid_capstyle="butt")
        ax.plot([xs], [y_from], marker="o", ms=4.5, color=color, zorder=3)

    OR_FC, OR_EC = "#FDF0D5", "#B97A00"
    GR_FC, GR_EC = "#DDF3EB", GREEN
    f_l, f_r, f_b, _ = bx("files")
    s_l, s_r, s_b, _ = bx("site")
    # T1 (tier 1): spans branch files + site
    t1y = by - 0.30 - 0.50
    tag("T1", 6.00, t1y, 1.40, 0.50, "T1 Reliability\n(R-20, R-11)", OR_FC, OR_EC)
    leader(6.30, by, t1y + 0.50, OR_EC)
    leader(7.10, by, t1y + 0.50, OR_EC)
    # Checks (tier 2): branch files
    ch_top = t1y - 0.25
    tag("CHK", 4.55, ch_top - 0.72, 1.45, 0.72, "Checks:\nR-01 R-03 R-06\nR-11 R-13 R-16", GR_FC, GR_EC)
    leader(5.50, by, ch_top, GR_EC)
    # T2 (tier 2): site sign-up
    t2_top = ch_top
    tag("T2", 7.05, t2_top - 0.50, 1.25, 0.50, "T2 Privacy\n(R-22)", OR_FC, OR_EC)
    leader(7.90, by, t2_top, OR_EC)

    # ---- not yet in beta (dashed) feeding the generator
    gl, gr, gb, _ = bx("gen")
    ny, nh = 0.15, 0.98
    rbox("NYB", 0.10, ny, 3.80, nh, fc="#F5F5F5", ec=MUTED, lw=1.5, ls=(0, (5, 3)), r=0.12)
    t = ax.text(0.10 + 3.80 / 2, ny + nh - 0.15, "Not yet in beta", ha="center", va="top", fontsize=TFS,
                fontweight="bold", color=INK, zorder=4)
    fitted.append((t, "NYB"))
    t = ax.text(0.10 + 3.80 / 2, ny + nh - 0.15 - LH_T - 0.07,
                "AI-rewritten variants (scenario reset,\nregional framing) → SME review (R-08/R-09)",
                ha="center", va="top", fontsize=DFS, color=INK, zorder=4, linespacing=1.28)
    fitted.append((t, "NYB"))
    gx = (gl + gr) / 2
    ax.add_patch(FancyArrowPatch((gx, ny + nh + 0.015), (gx, gb - 0.015), arrowstyle="-|>",
                                 mutation_scale=15, lw=1.8, color=MUTED, ls=(0, (5, 3)), zorder=3,
                                 shrinkA=0, shrinkB=0))

    # ---- render-time checks: text inside its box, no text/text or box/box overlap
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    inv = ax.transData.inverted()

    def bbox_in(t):
        bb = t.get_window_extent(r)
        (xa, ya), (xb, yb) = inv.transform([(bb.x0, bb.y0), (bb.x1, bb.y1)])
        return xa, ya, xb, yb

    problems = []
    for t, key in fitted:
        xa, ya, xb, yb = bbox_in(t)
        x, y, w, h = patches[key]
        m = 0.05
        if xa < x + m or xb > x + w - m or ya < y + m or yb > y + h - m:
            problems.append(f"text outside its box [{key}]: {t.get_text()[:30]!r} "
                            f"({xa:.2f},{ya:.2f},{xb:.2f},{yb:.2f}) vs box ({x:.2f},{y:.2f},{x+w:.2f},{y+h:.2f})")
    boxes = list(patches.items())
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            (n1, (x1, y1, w1, h1)), (n2, (x2, y2, w2, h2)) = boxes[i], boxes[j]
            if x1 < x2 + w2 and x2 < x1 + w1 and y1 < y2 + h2 and y2 < y1 + h1:
                problems.append(f"boxes overlap: {n1} / {n2}")
    if problems:
        raise SystemExit("fig1 layout problems:\n" + "\n".join(problems))
    return save(fig, "fig1-beta-architecture.png")


# ----------------------------------------------------------------------------- figure 2
def fig2():
    fig, ax = plt.subplots(figsize=(7.4, 4.5), dpi=DPI)
    edges = np.arange(7, 26, 1)
    counts, _ = np.histogram(g, bins=edges)
    assert counts.sum() == 100, counts
    ax.bar(edges[:-1], counts, width=1.0, align="edge", color=BLUE, edgecolor="white", linewidth=0.8, zorder=2)
    ymax = counts.max() * 1.42
    ax.set_ylim(0, ymax)
    ax.set_xlim(5.5, 26)
    ax.yaxis.grid(True, color=GRID, lw=0.8, zorder=0)
    ax.set_axisbelow(True)

    ax.axvline(10, color=GREEN, lw=2.0, ls=(0, (5, 3)), zorder=3)
    ax.axvline(12, color=VERM, lw=2.0, ls=(0, (5, 3)), zorder=3)
    # 2026-10-06: the team set R-13 at grade 12 after the beta; the SOW V23 grade-10 target stays on the chart
    lab10 = ax.text(9.8, ymax * 0.965, "SOW V23 target" "\n" "≤ 10", ha="right", va="top", color=GREEN,
                    fontsize=10.5, fontweight="bold", linespacing=1.25)
    lab12 = ax.text(12.25, ymax * 0.965, "Team target ≤ 12 (V2.1)", ha="left", va="top", color=VERM,
                    fontsize=10.5, fontweight="bold")
    # mean: its line stops at its own label so the longer target labels above it stay clear
    m = stats["mean"]
    MEAN_TOP = 0.80
    ax.axvline(m, ymax=MEAN_TOP, color=INK, lw=1.6, zorder=3)
    ann = ax.annotate(f"Mean {m:.1f}", xy=(m, ymax * MEAN_TOP), xytext=(m + 2.2, ymax * MEAN_TOP), ha="left", va="center",
                      fontsize=10.5, fontweight="bold", color=INK,
                      arrowprops=dict(arrowstyle="-", color=INK, lw=1.0, shrinkA=2, shrinkB=0))
    info = ax.text(0.985, 0.60, f"{stats['above10']} of 100 questions above grade 10\n"
                                f"{stats['above12']} of 100 above grade 12",
                   transform=ax.transAxes, ha="right", va="top", fontsize=10.5, color=INK, linespacing=1.4)
    ax.set_xticks(np.arange(8, 26, 2))
    ax.set_xlabel("Flesch-Kincaid grade level of each question (stem and each option scored as sentences)")
    ax.set_ylabel("Number of questions")
    ax.set_title("Reading level of the Sponsor's question bank (Flesch-Kincaid;\n"
                 "stem and each option scored as sentences)", loc="left", fontsize=11.5, pad=10)
    fig.tight_layout()
    fig.canvas.draw()  # labels must stay inside the axes and must not overlap each other
    r = fig.canvas.get_renderer()
    box = ax.get_window_extent(r)
    for t in (lab10, lab12, ann, info):
        bb = t.get_window_extent(r)
        assert bb.x0 > box.x0 + 4 and bb.x1 < box.x1 - 4 and bb.y1 < box.y1 - 2, t.get_text()
    texts = [t.get_window_extent(r) for t in (lab10, lab12, ann, info)]
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            assert not texts[i].overlaps(texts[j]), (i, j)
    # no label may sit on a vertical line: the two target lines run the full height, the mean line
    # stops at MEAN_TOP of the axes height (the target labels must start above it)
    for t in (lab10, lab12):
        bb = t.get_window_extent(r)
        for lx, top_frac in ((10, 1.0), (12, 1.0), (m, MEAN_TOP)):
            px = ax.transData.transform((lx, 0))[0]
            line_top = box.y0 + top_frac * box.height
            assert not (bb.x0 - 2 < px < bb.x1 + 2 and bb.y0 < line_top), (t.get_text(), lx)
    return save(fig, "fig2-readability.png"), counts


# ----------------------------------------------------------------------------- figure 3
def fig3():
    fig, ax = plt.subplots(figsize=(7.0, 4.4), dpi=DPI)
    x = np.arange(4)
    w = 0.36
    b1 = ax.bar(x - w / 2, BANK, w, color=VERM, label="Bank as supplied (correct choice listed first)", zorder=2)
    b2 = ax.bar(x + w / 2, BETA, w, color=BLUE, label="Beta branch files (one balanced key)", zorder=2)
    ax.set_ylim(0, 128)
    ax.yaxis.grid(True, color=GRID, lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    ax.axhline(30, color=INK, lw=1.5, ls=(0, (5, 3)), zorder=3)
    ax.text(3.55, 31.5, "R-06 cap: 30 per letter", ha="right", va="bottom", fontsize=10.5, fontweight="bold")
    for bars in (b1, b2):
        for r_ in bars:
            v = int(r_.get_height())
            if v >= 20:
                ax.text(r_.get_x() + r_.get_width() / 2, v - 2.5, str(v), ha="center", va="top", color="white",
                        fontsize=11, fontweight="bold", zorder=4)
            else:
                ax.text(r_.get_x() + r_.get_width() / 2, v + 1.5, str(v), ha="center", va="bottom", color=INK,
                        fontsize=11, fontweight="bold", zorder=4)
    ax.set_xticks(x)
    ax.set_xticklabels(list("ABCD"))
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Position of the correct answer")
    ax.set_ylabel("Questions (of 100)")
    ax.set_title("Where the correct answer sits: supplied bank vs beta branch files", loc="left", fontsize=11.5, pad=10)
    ax.legend(loc="upper right", frameon=False, fontsize=10.5, handlelength=1.2, borderaxespad=0.2)
    fig.tight_layout()
    return save(fig, "fig3-answer-positions.png")


if __name__ == "__main__":
    only = sys.argv[1] if len(sys.argv) > 1 else "all"
    out = []
    counts = None
    if only in ("all", "fig1"):
        out.append(fig1())
    if only in ("all", "fig2"):
        p2, counts = fig2()
        out.append(p2)
    if only in ("all", "fig3"):
        out.append(fig3())
    print("branch files:", stats["n_files"], "| questions:", stats["n"])
    print("grade (primary: stem and each option as a sentence): mean %.2f median %.2f min %.2f max %.2f | >10: %d >12: %d | <=10: %d, 10-12: %d" % (
        stats["mean"], stats["median"], stats["min"], stats["max"], stats["above10"], stats["above12"],
        stats["le10"], stats["between"]))
    if counts is not None:
        print("histogram bins 7..24:", dict(zip(range(7, 25), counts.tolist())))
    print("answer letters (bank as supplied):", dict(zip("ABCD", BANK)), "| beta branch files:", dict(zip("ABCD", BETA)))
    from PIL import Image
    for p in out:
        with Image.open(p) as im:
            print(p.name, im.size)
