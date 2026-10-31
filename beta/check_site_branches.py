"""Beta checks on the 54 site branch files (R-01, R-03, R-05, R-06, R-11, R-12, R-13, R-16, R-20).

AI-generated: written with Claude (Anthropic, Claude Opus 5.5 via Claude Code) on 2026-10-06 at the
direction of Guilherme Franca. See 09 Repo/AI-USE.md.

Revised 2026-10-30 by Claude Sonnet 5.5 (a workflow subagent) at the direction of Guilherme Franca (Treasurer); see AI-USE.md
The script was written for beta-2, where every branch carried the Sponsor's original text. Three things it
printed went stale once the branches carry different text (draft-2); only these three changed:
  R-13  scores every question in all 54 branches (not the first branch only), prints per-branch mean/min/max
        and the count above grade 12.0, against the VCRM V2.1/V2.2 target (no question above 12.0, mean reported);
  R-05  region-only pairs are judged against the rule the Sponsor accepted on 2026-10-08, as recorded in
        beta/report_content.py: "region-only pairs differ exactly in the cultures questions that have regional
        variants". Two counts are printed against it, each with target 0: pairs that differ in a question outside the
        cultures set, and differing cultures questions where neither sibling's source contains 'region' (no regional
        version exists to explain the difference). The pairs that differ are also counted per cultures question;
  label "carries the Sponsor's original text only" is printed only when no question has source != 'original'
        (a missing source field counts as original); otherwise the count of rewritten questions is printed, and the
        per-branch table at the end gives each branch's count in a 'rewritten' column.
The R-01, R-03, R-06, R-07, R-11, R-12, R-16 and R-20 lines and the file-size line are unchanged.

Usage (from 09 Repo):  .venv\\Scripts\\python.exe beta\\check_site_branches.py <branches_dir> <bank.csv> [<branches_dir_rebuild>]
Prints a markdown report to stdout. Measurements only; conclusions are the team's.
"""
import hashlib
import itertools
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from personalize.bank import load_bank  # noqa: E402
from personalize.readability import flesch_kincaid_grade  # noqa: E402

T6 = {"disciplines", "systems", "cultures", "technologies", "practices", "mindsets"}
# The R-05 change the Sponsor accepted in the ISSIP Slack on 2026-10-08, word for word as beta/report_content.py records it
# (the TABLE1 row for R-05; tests/test_check_site_branches.py checks the two stay the same).
R05_ACCEPTED = "region-only pairs differ exactly in the cultures questions that have regional variants"


def load_dir(d):
    out = {}
    for p in sorted(Path(d).glob("*.json")):
        raw = p.read_bytes()
        out[p.stem] = (raw, json.loads(raw.decode("utf-8")))
    return out


def is_rewritten(q):
    """True when a question's own "source" field says its text is not the Sponsor's original.
    beta-2 files carry source 'original' or no field at all; draft-2 files carry e.g. 'variant-sector-stage',
    'variant-leadin', 'plain-rewrite' or 'variant-region+leadin'."""
    return q.get("source") not in (None, "", "original")


def main():
    bdir, bank_path = sys.argv[1], sys.argv[2]
    rebuild = sys.argv[3] if len(sys.argv) > 3 else None
    br = load_dir(bdir)
    bank = load_bank(bank_path)
    bank_ids = {q.qid for q in bank.questions}
    # The build label comes from the files' own "version" field (e.g. beta-2), never from a literal.
    versions = sorted({str(d.get("version") or "unversioned") for _, d in br.values()})
    build = "/".join(versions)
    lines = ["# Beta checks on the site branch files", "",
             f"Branch files: {len(br)} in `{bdir}`  ·  bank sha256 {bank.sha[:16]}…", ""]

    # R-03 counts
    counts = Counter(len(d["questions"]) for _, d in br.values())
    lines += [f"- **R-03** files: {len(br)} of 54; questions per file: {dict(counts)}"]

    # R-01 labels
    bad = sum(1 for _, d in br.values() for q in d["questions"] if q["dimension"] not in T6)
    total_q = sum(len(d["questions"]) for _, d in br.values())
    lines += [f"- **R-01** questions with a valid T6 label: {total_q - bad} of {total_q}"]

    # R-16 IDs
    exact = sum(1 for _, d in br.values() if {q['id'] for q in d['questions']} == bank_ids)
    lines += [f"- **R-16** branches whose IDs are exactly the bank's Q001–Q100: {exact} of {len(br)}"]

    # R-06 answer positions
    shares = []
    for _, d in br.values():
        c = Counter(q["answer"] for q in d["questions"])
        shares.append(max(c.values()) / len(d["questions"]))
    bank_a = 100  # the bank lists the correct choice first (Choice_Correct), i.e. A for all 100 if served as-is
    lines += [f"- **R-06** largest single-letter share per branch: max {max(shares):.0%}, min {min(shares):.0%} "
              f"(bank as supplied: correct answer first for {bank_a} of 100)"]
    first = next(iter(br.values()))[1]
    lines += [f"  - letter counts in `{first['branch_id']}`: {dict(sorted(Counter(q['answer'] for q in first['questions']).items()))}"]

    # R-11 identical answers across branches
    ref = {q["id"]: (q["answer"], json.dumps(q["options"], sort_keys=True)) for q in first["questions"]}
    ans_mis = opt_mis = 0
    for _, d in br.values():
        for q in d["questions"]:
            a, o = ref[q["id"]]
            ans_mis += q["answer"] != a
            opt_mis += json.dumps(q["options"], sort_keys=True) != o
    lines += [f"- **R-11** answer-letter mismatches across all branches: {ans_mis}; option-text mismatches: {opt_mis}"]

    # R-05 differences
    def stems(d):
        return {q["id"]: q["stem"] for q in d["questions"]}

    def content(d):
        # Everything a reader could see change between two branches, by question ID. The site validator's region
        # check compares stem, options and explanation; the answer letter and the resource link are added here.
        return {q["id"]: (q["stem"], json.dumps(q["options"], sort_keys=True), q["answer"],
                          q.get("explanation"), q.get("resource_url")) for q in d["questions"]}

    def cultures(d):
        return {q["id"] for q in d["questions"] if q["dimension"] == "cultures"}

    def span(xs):
        return f"min {min(xs)}, max {max(xs)}" if xs else "min n/a, max n/a (no such pairs)"

    def sources(d):
        return {q["id"]: str(q.get("source") or "") for q in d["questions"]}

    persona_stage_pairs, region_pairs = [], []
    region_differ = Counter()   # cultures question ID -> region-only pairs in which it differs
    region_outside = Counter()  # any other question ID -> region-only pairs in which it differs
    region_no_version = Counter()  # cultures question ID -> differing pairs where neither sibling's source says 'region'
    pairs_outside = 0           # region-only pairs that differ in at least one question outside the cultures set
    keys = list(br)
    content_of = {k: content(br[k][1]) for k in keys}
    cultures_of = {k: cultures(br[k][1]) for k in keys}
    source_of = {k: sources(br[k][1]) for k in keys}
    for a, b in itertools.combinations(keys, 2):
        da, db = br[a][1], br[b][1]
        sa, sb = stems(da), stems(db)
        diff = sum(1 for k in sa if sa[k] != sb.get(k))
        if da["persona"] == db["persona"] and da["career_stage"] == db["career_stage"]:
            region_pairs.append(diff)
            ca, cb = content_of[a], content_of[b]
            allowed = cultures_of[a] | cultures_of[b]  # a question is a cultures question if either branch says so
            differs = {k for k in ca.keys() | cb.keys() if ca.get(k) != cb.get(k)}
            region_differ.update(differs & allowed)
            # A differing cultures question is explained by a regional version when either sibling's own source says so
            # (draft-2 labels them e.g. 'variant-region+leadin'); beta-2 files carry 'original' or no source at all.
            region_no_version.update(k for k in differs & allowed
                                     if "region" not in source_of[a].get(k, "") and "region" not in source_of[b].get(k, ""))
            region_outside.update(differs - allowed)
            pairs_outside += bool(differs - allowed)
        else:
            persona_stage_pairs.append(diff)
    lines += [f"- **R-05** branch pairs: {len(persona_stage_pairs) + len(region_pairs)} "
              f"({len(persona_stage_pairs)} differ in persona or stage, {len(region_pairs)} region-only). "
              f"Stems differing — persona/stage pairs: {span(persona_stage_pairs)} "
              f"(target ≥ 20); region-only pairs: {span(region_pairs)} (target, as the Sponsor accepted it on "
              f"2026-10-08: \"{R05_ACCEPTED}\")"]
    cultures_ids = sorted(set().union(*cultures_of.values()))
    per_question = ", ".join(f"{k} {region_differ[k]}" for k in cultures_ids) or "no question is labelled cultures"
    lines += [f"  - region-only pairs that differ, per cultures question (of {len(region_pairs)} region-only "
              f"pair{'' if len(region_pairs) == 1 else 's'}; a question differs if its stem, options, answer, explanation "
              f"or resource_url differ): {per_question}"]
    no_version = ", ".join(f"{k} {n}" for k, n in sorted(region_no_version.items()))
    lines += [f"  - differing cultures questions with no regional version (neither sibling's source contains 'region'), "
              f"counted per region-only pair and question: {sum(region_no_version.values())} of "
              f"{sum(region_differ.values())} (target 0)" + (f"; questions: {no_version}" if region_no_version else "")]
    leaks = ", ".join(f"{k} {n}" for k, n in sorted(region_outside.items())[:20])
    more = f", … (+{len(region_outside) - 20} more questions)" if len(region_outside) > 20 else ""
    lines += [f"  - region-only pairs that differ in a question outside the cultures set: {pairs_outside} of "
              f"{len(region_pairs)} (target 0)" + (f"; questions: {leaks}{more}" if region_outside else "")]

    # Which questions carry rewritten text? From each question's own "source" field, never from a literal.
    rewritten_by_branch = {k: sum(is_rewritten(q) for q in d["questions"]) for k, (_, d) in br.items()}
    rewritten = list(rewritten_by_branch.values())
    n_rewritten = sum(rewritten)
    declared = sum((d.get("generated") or {}).get("variants_used", 0) for _, d in br.values())
    if n_rewritten == 0 and declared == 0:
        label = f"{build} carries the Sponsor's original text only"
    else:
        per_file = sorted(counts)
        of = str(per_file[0]) if len(per_file) == 1 else f"{per_file[0]}–{per_file[-1]}"
        by_source = Counter(str(q.get("source") or "(no source field)") for _, d in br.values() for q in d["questions"])
        label = (f"{build} carries rewritten text; questions per branch with source != 'original': "
                 f"min {min(rewritten)}, max {max(rewritten)} of {of}; by source: "
                 + ", ".join(f"{s} {n}" for s, n in sorted(by_source.items())))
        if n_rewritten == 0:
            label = (f"not labelled as the Sponsor's original text only: generated.variants_used totals {declared} "
                     f"but no question has source != 'original'")
        elif declared != n_rewritten:
            label += f"; generated.variants_used totals {declared}, which differs from the source fields"
    lines += [f"  - AI-rewritten stems present in the files: {n_rewritten} ({label})"]

    # R-12 encoding
    repl_bank = sum((q.stem + q.correct + "".join(q.distractors) + q.hint).count("�") for q in bank.questions)
    repl_qs = sorted(q.qid for q in bank.questions if "�" in (q.stem + q.correct + "".join(q.distractors) + q.hint))
    valid_utf8 = 0
    for raw, _ in br.values():
        try:
            raw.decode("utf-8", errors="strict")
            valid_utf8 += 1
        except UnicodeDecodeError:
            pass
    lines += [f"- **R-12** files that decode as strict UTF-8: {valid_utf8} of {len(br)}; "
              f"U+FFFD replacement characters inherited from the bank: {repl_bank} in {len(repl_qs)} questions "
              f"({', '.join(repl_qs)})"]

    # R-13 readability of EVERY question in EVERY branch (the branches carry different text from draft-2 on), two
    # ways (same function, different sentence segmentation):
    #   (a) PRIMARY: the stem and each answer option scored as its own sentence;
    #   (b) the stem and the four options scored as one passage (options joined by spaces only).
    # The options in the bank mostly carry no final period, so (b) reads them as one long sentence.
    # "Above grade 12.0" means the raw grade is > 12 (a printed 12.00 can still be above it by a rounding digit).
    def terminate(s):
        s = s.strip()
        return s if s[-1:] in ".!?" else s + "."

    def text_sentences(q):
        return " ".join([terminate(q["stem"])] + [terminate(q["options"][L]) for L in "ABCD"])

    def text_passage(q):
        return q["stem"] + " " + " ".join(q["options"][L] for L in "ABCD")

    def summarize(gr):
        return (f"mean {statistics.mean(gr):.2f}, median {statistics.median(gr):.2f}, "
                f"min {min(gr):.2f}, max {max(gr):.2f}; above grade 10: {sum(g > 10 for g in gr)} of {len(gr)}; "
                f"above grade 12: {sum(g > 12 for g in gr)} of {len(gr)}")

    rows = []  # (branch file, question ID, PRIMARY grade, one-passage grade) for every question of every branch
    for k, (_, d) in br.items():
        for q in d["questions"]:
            rows.append((k, q["id"], flesch_kincaid_grade(text_sentences(q)), flesch_kincaid_grade(text_passage(q))))
    grades = [r[2] for r in rows]
    by_branch = {k: [r[2] for r in rows if r[0] == k] for k in br}
    texts = {k: {q["id"]: (q["stem"], json.dumps(q["options"], sort_keys=True)) for q in d["questions"]}
             for k, (_, d) in br.items()}
    same_text = all(t == texts[keys[0]] for t in texts.values())
    carry = f"all branches carry the same text in {build}" if same_text else f"the branches carry different text in {build}"
    worst = max(rows, key=lambda r: r[2])
    over_ids = {r[1] for r in rows if r[2] > 12}
    over_n = f"{len(over_ids)} distinct question ID{'' if len(over_ids) == 1 else 's'}"
    means = [statistics.mean(g) for g in by_branch.values()]
    lines += [f"- **R-13** Flesch-Kincaid grade of every question in all {len(br)} branches ({len(rows)} question "
              f"instances); {carry} (V2.2 target: no question above grade 12.0, mean reported):",
              f"  - PRIMARY, stem and each option scored as its own sentence: {summarize(grades)} "
              f"({over_n}); highest {worst[2]:.2f} ({worst[0]}, {worst[1]})",
              f"  - per branch (table at the end): branch means {min(means):.2f}–{max(means):.2f}, lowest min "
              f"{min(min(g) for g in by_branch.values()):.2f}, highest max {max(max(g) for g in by_branch.values()):.2f}; "
              f"branches with a question above grade 12: {sum(any(x > 12 for x in g) for g in by_branch.values())} of {len(br)}",
              f"  - sensitivity, stem and options scored as one passage: {summarize([r[3] for r in rows])}"]
    dims = Counter(q["dimension"] for q in first["questions"])

    # R-07 info
    lines += [f"- **R-07** (desired outcome) dimension counts per branch: {dict(sorted(dims.items()))}"]

    # R-20 determinism across two independent builds
    if rebuild:
        rb = load_dir(rebuild)
        same = sum(1 for k in br if k in rb and hashlib.sha256(br[k][0]).digest() == hashlib.sha256(rb[k][0]).digest())
        lines += [f"- **R-20** generator → exporter rebuilt from scratch: {same} of {len(br)} files byte-identical"]

    # file sizes
    sizes = [len(raw) for raw, _ in br.values()]
    lines += [f"- file size per branch: {min(sizes):,}–{max(sizes):,} bytes; total {sum(sizes):,} bytes"]

    # Per branch: how many questions carry rewritten text (source != 'original') and the R-13 grades (PRIMARY scoring)
    lines += ["", "## Per branch: rewritten questions (source != 'original') and R-13 grade "
                  "(PRIMARY scoring: the stem and each option as its own sentence)", "",
              "| branch | questions | rewritten | mean | min | max | above 12.0 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for k, g in by_branch.items():
        lines += [f"| {k} | {len(g)} | {rewritten_by_branch[k]} | {statistics.mean(g):.2f} | {min(g):.2f} | {max(g):.2f} "
                  f"| {sum(x > 12 for x in g)} |"]
    print("\n".join(lines))


if __name__ == "__main__":
    main()
