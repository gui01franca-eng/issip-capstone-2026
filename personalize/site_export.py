"""Export generator sets as branch files for the team's candidate site (beta integration).

AI-generated: written with Claude (Anthropic, Claude Opus 5.5 via Claude Code) on 2026-10-06
at the direction of Guilherme Franca (Treasurer). See AI-USE.md.

The generator (`build --all`) writes one set per persona x career stage x region under
<sets>/<persona>/<career>/<region>/questions.csv. The survey site (General/PDR/Survey Site)
expects <persona>_<career>_<region>.json in data/branches/, region keys hyphenated, with
questions {id, dimension, stem, options{A..D}, answer, explanation}.

Two rules from the site and the SOW drive the design:
  * R-11 + the site validator: a question's correct letter must be identical in all 54
    branches. The generator balances answer letters per set, so its letters differ from
    branch to branch. This exporter therefore builds ONE balanced key for the whole bank
    (deterministic, seeded from the bank and label hashes) and applies it to every branch.
  * The site validator: branches that differ only in region may differ only in their
    cultures questions. Options and explanations come from the bank, never from a set,
    so only stems can vary, and only where a reviewed variant exists.

Stems are taken from each set's questions.csv, so a reviewed persona or regional variant
flows through when one exists; today every stem is the original bank text.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import string
import sys
from pathlib import Path
from typing import Dict, List, Tuple

from .bank import load_bank

EXPORTER_VERSION = "site-export/1"
LETTERS = ("A", "B", "C", "D")
PERSONAS = ("industry", "academia", "government")
CAREERS = ("early", "mid", "late")
REGIONS = ("east_asia", "south_asia", "middle_east", "africa", "south_america", "western")


def site_region(key: str) -> str:
    return key.replace("_", "-")


def global_key(bank, labels_sha: str, seed: int) -> Dict[str, Tuple[Dict[str, str], str]]:
    """One balanced answer key for the whole bank: {qid: (options A-D, correct letter)}.

    Letters are spread as evenly as the bank allows (25/25/25/25 for 100 questions);
    distractor order is shuffled per question. Same inputs -> same key, byte for byte."""
    material = f"{bank.sha}|{labels_sha}|{EXPORTER_VERSION}|{seed}".encode()
    rng = random.Random(int(hashlib.sha256(material).hexdigest()[:16], 16))
    qs = list(bank.questions)
    for q in qs:
        if 1 + len(q.distractors) != 4:
            raise ValueError(f"{q.qid} has {1 + len(q.distractors)} options; the site needs exactly 4")
    positions = [LETTERS[i % 4] for i in range(len(qs))]
    rng.shuffle(positions)
    key = {}
    for q, letter in zip(qs, positions):
        distractors = list(q.distractors)
        rng.shuffle(distractors)
        it = iter(distractors)
        options = {L: (q.correct if L == letter else next(it)) for L in LETTERS}
        key[q.qid] = (options, letter)
    return key


def read_set(path: Path) -> List[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def content_sha(questions: List[dict]) -> str:
    canon = json.dumps(questions, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def build_branch(rows: List[dict], bank, key, persona: str, career: str, region: str,
                 version: str) -> dict:
    by_qid = bank.by_qid() if callable(getattr(bank, "by_qid", None)) else bank.by_qid
    questions = []
    for r in rows:  # keep the generator's order (persona dimension blocks); the site reshuffles per attempt
        qid = r["qid"]
        q = by_qid[qid]
        options, letter = key[qid]
        questions.append({
            "id": qid,
            "dimension": (r.get("dimension") or q.dimension).strip().lower(),
            "subtopic": r.get("subtopic") or q.subtopic,
            "stem": r["stem"],
            "options": dict(options),
            "answer": letter,
            "explanation": q.hint or "",
            "resource_url": r.get("resource_url") or "",
            "source": r.get("source") or "original",
            "review_status": r.get("review_status") or "",
            "qhash": q.qhash,
        })
    bid = f"{persona}_{career}_{site_region(region)}"
    return {
        "branch_id": bid,
        "persona": persona,
        "career_stage": career,
        "region": site_region(region),
        "version": version,
        "content_sha": content_sha(questions),
        "generated": {
            "exporter": EXPORTER_VERSION,
            "bank_sha": bank.sha,
            "variants_used": sum(1 for x in questions if x["source"] != "original"),
            "note": "Beta build. Stems are the Sponsor's original text unless source != original; "
                    "any AI-rewritten stem must be SME-approved (R-08/R-09) before delivery.",
        },
        "questions": questions,
    }


def export(sets_dir: Path, bank_path: Path, labels_path: Path, out_dir: Path,
           version: str, seed: int = 0) -> List[Path]:
    bank = load_bank(bank_path)
    labels_sha = hashlib.sha256(Path(labels_path).read_bytes()).hexdigest()
    key = global_key(bank, labels_sha, seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for persona in PERSONAS:
        for career in CAREERS:
            for region in REGIONS:
                src = sets_dir / persona / career / region / "questions.csv"
                if not src.exists():
                    raise FileNotFoundError(f"missing generator set: {src}")
                branch = build_branch(read_set(src), bank, key, persona, career, region, version)
                dst = out_dir / f"{branch['branch_id']}.json"
                dst.write_text(json.dumps(branch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                written.append(dst)
    return written


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m personalize.site_export",
                                description="Write the 54 site branch files from generator sets.")
    p.add_argument("--sets", required=True, help="generator output root (build --all --out)")
    p.add_argument("--bank", required=True)
    p.add_argument("--labels", required=True)
    p.add_argument("--out", required=True, help="the site's data/branches folder")
    p.add_argument("--version", default="beta-1")
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args(argv)
    paths = export(Path(a.sets), Path(a.bank), Path(a.labels), Path(a.out), a.version, a.seed)
    print(f"wrote {len(paths)} branch files to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
