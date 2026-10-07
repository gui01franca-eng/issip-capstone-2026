"""Beta checks on the 54 site branch files (R-01, R-03, R-05, R-06, R-11, R-12, R-13, R-16, R-20).

AI-generated: written with Claude (Anthropic, Claude Opus 5.5 via Claude Code) on 2026-10-06 at the
direction of Guilherme Franca. See 09 Repo/AI-USE.md.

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


def load_dir(d):
    out = {}
    for p in sorted(Path(d).glob("*.json")):
        raw = p.read_bytes()
        out[p.stem] = (raw, json.loads(raw.decode("utf-8")))
    return out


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
    persona_stage_pairs, region_pairs = [], []
    keys = list(br)
    for a, b in itertools.combinations(keys, 2):
        da, db = br[a][1], br[b][1]
        sa, sb = stems(da), stems(db)
        diff = sum(1 for k in sa if sa[k] != sb[k])
        if da["persona"] == db["persona"] and da["career_stage"] == db["career_stage"]:
            region_pairs.append(diff)
        else:
            persona_stage_pairs.append(diff)
    lines += [f"- **R-05** branch pairs: {len(persona_stage_pairs) + len(region_pairs)} "
              f"({len(persona_stage_pairs)} differ in persona or stage, {len(region_pairs)} region-only). "
              f"Stems differing — persona/stage pairs: min {min(persona_stage_pairs)}, max {max(persona_stage_pairs)} "
              f"(target ≥ 20); region-only pairs: min {min(region_pairs)}, max {max(region_pairs)} (target exactly 10)"]
    variants_used = sum(d["generated"].get("variants_used", 0) for _, d in br.values())
    lines += [f"  - AI-rewritten stems present in the files: {variants_used} ({build} carries the Sponsor's original text only)"]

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

    # R-13 readability, two ways (same function, different sentence segmentation):
    #   (a) PRIMARY: the stem and each answer option scored as its own sentence;
    #   (b) the stem and the four options scored as one passage (options joined by spaces only).
    # The options in the bank mostly carry no final period, so (b) reads them as one long sentence.
    def terminate(s):
        s = s.strip()
        return s if s[-1:] in ".!?" else s + "."

    def text_sentences(q):
        return " ".join([terminate(q["stem"])] + [terminate(q["options"][L]) for L in "ABCD"])

    def text_passage(q):
        return q["stem"] + " " + " ".join(q["options"][L] for L in "ABCD")

    def summarize(texts):
        gr = [flesch_kincaid_grade(t) for t in texts]
        return gr, (f"mean {statistics.mean(gr):.1f}, median {statistics.median(gr):.1f}, "
                    f"min {min(gr):.1f}, max {max(gr):.1f}; above grade 10: {sum(g > 10 for g in gr)} of {len(gr)}; "
                    f"above grade 12: {sum(g > 12 for g in gr)} of {len(gr)}")

    grades, s_primary = summarize([text_sentences(q) for q in first["questions"]])
    _, s_passage = summarize([text_passage(q) for q in first["questions"]])
    lines += [f"- **R-13** Flesch-Kincaid grade, all branches carry the same text in {build} (target: mean ≤ 10.0, none above 12.0):",
              f"  - PRIMARY, stem and each option scored as its own sentence: {s_primary}",
              f"  - sensitivity, stem and options scored as one passage: {s_passage}"]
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
    print("\n".join(lines))


if __name__ == "__main__":
    main()
