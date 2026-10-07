"""Export generator sets as branch files for the team's candidate site (beta integration).

AI-generated: written with Claude (Anthropic, Claude Opus 5.5 via Claude Code) on 2026-10-06
at the direction of Guilherme Franca (Treasurer). Revised the same day (exporter site-export/2:
answer key independent of labels.csv, key_sha recorded, guard against a silent key change) by
Claude Sonnet 5.5, a subagent of a Claude Fable 5.1 session, via Claude Code. See AI-USE.md.

The generator (`build --all`) writes one set per persona x career stage x region under
<sets>/<persona>/<career>/<region>/questions.csv. The survey site (General/PDR/Survey Site)
expects <persona>_<career>_<region>.json in data/branches/, region keys hyphenated, with
questions {id, dimension, stem, options{A..D}, answer, explanation}.

Two rules from the site and the SOW drive the design:
  * R-11 + the site validator: a question's correct letter must be identical in all 54
    branches. The generator balances answer letters per set, so its letters differ from
    branch to branch. This exporter therefore builds ONE balanced key for the whole bank
    (deterministic) and applies it to every branch.
  * The site validator: branches that differ only in region may differ only in their
    cultures questions. Options and explanations come from the bank, never from a set,
    so only stems can vary, and only where a reviewed variant exists.

The answer key depends on exactly three inputs: the bank FILE's hash, the exporter version
and the seed. It does NOT depend on labels.csv (audit M2: the key used to be seeded from the
raw bytes of labels.csv, so an Excel re-save that changed no label changed 76 of 100 letters
while `version` stayed the same, and the site re-scored old attempts). Each branch file
records `generated.key_sha` (a digest of the {qid: letter} key) and `generated.key_inputs`.

The site ties a saved attempt to `version` alone, so a version's key must never change, and
two things guard that:
  * the registry beta/site/data/KEYS.json ({version: key_sha}, tracked in git, found from this
    file's location, so it is the same file whatever --out, --seed or the bank file say).
    export() checks it first: a registered version with a different key is refused, and a new
    version is registered after its first successful export (--no-register skips that).
    --allow-key-change never overrides it; a published key changes only by a deliberate,
    reviewable edit of KEYS.json, and a new key is a new version.
  * export() also refuses to overwrite a branch file already in --out with a different key
    under an unchanged version (bump --version, or pass --allow-key-change on purpose).

Known limit, kept on purpose: because the seed is the bank FILE's hash and not a digest of
the questions, an Excel re-save of input.csv that changes no question still changes the key.
Seeding from a content digest would fix that, but it would also change the published beta-2
key, so the seed is unchanged; the registry is what catches such a re-save (it is refused
under beta-2 and needs a new version).

Stems are taken from each set's questions.csv, so a reviewed persona or regional variant
flows through when one exists; today every stem is the original bank text.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import re
import string
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .bank import load_bank

EXPORTER_VERSION = "site-export/2"
DEFAULT_VERSION = "beta-2"  # the branch files' "version" field; the site ties saved attempts to it
# The registry of published keys, {version: key_sha}: tracked in git beside the branches folder it
# protects, and located from this file so that it is the same file whatever --out says.
REGISTRY_PATH = Path(__file__).resolve().parents[1] / "beta" / "site" / "data" / "KEYS.json"
_KEY_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
LETTERS = ("A", "B", "C", "D")
PERSONAS = ("industry", "academia", "government")
CAREERS = ("early", "mid", "late")
REGIONS = ("east_asia", "south_asia", "middle_east", "africa", "south_america", "western")


def site_region(key: str) -> str:
    return key.replace("_", "-")


def global_key(bank, seed: int) -> Dict[str, Tuple[Dict[str, str], str]]:
    """One balanced answer key for the whole bank: {qid: (options A-D, correct letter)}.

    Letters are spread as evenly as the bank allows (25/25/25/25 for 100 questions);
    distractor order is shuffled per question. The key is a function of the bank file's
    hash, the exporter version and the seed, and of nothing else (labels.csv never enters
    it, so a re-saved labels file cannot move a letter). Same inputs -> same key, byte for byte."""
    material = f"{bank.sha}|{EXPORTER_VERSION}|{seed}".encode()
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


def key_sha(key: Dict[str, Tuple[Dict[str, str], str]]) -> str:
    """Digest of the answer key: sha256 of json.dumps({qid: correct letter}, sort_keys=True).

    This is what a branch file records as generated.key_sha, what the registry
    (KEYS.json) stores for each version, and what export() compares before it overwrites an
    existing file under the same version."""
    letters = {qid: letter for qid, (_options, letter) in key.items()}
    return hashlib.sha256(json.dumps(letters, sort_keys=True).encode("utf-8")).hexdigest()


def read_set(path: Path) -> List[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def content_sha(questions: List[dict]) -> str:
    canon = json.dumps(questions, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def build_branch(rows: List[dict], bank, key, persona: str, career: str, region: str,
                 version: str, seed: int = 0, key_digest: str = "") -> dict:
    key_digest = key_digest or key_sha(key)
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
            "key_sha": key_digest,
            "key_inputs": {"bank_sha": bank.sha, "exporter": EXPORTER_VERSION, "seed": seed},
            "variants_used": sum(1 for x in questions if x["source"] != "original"),
            "note": "Beta build. Stems are the Sponsor's original text unless source != original; "
                    "any AI-rewritten stem must be SME-approved (R-08/R-09) before delivery.",
        },
        "questions": questions,
    }


def _recorded_key(path: Path):
    """(version, generated.key_sha or None) recorded in an existing branch file, or None when
    the file cannot be read as a branch file (there is no key to protect)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    generated = data.get("generated")
    return data.get("version"), (generated.get("key_sha") if isinstance(generated, dict) else None)


def guard_key_change(planned: List[Tuple[Path, dict]], out_dir: Path, version: str,
                     allow_key_change: bool = False) -> int:
    """Refuse to replace an existing branch file with a different answer key under the SAME version.

    The site ties a saved attempt to `version` alone, so a key that changes while the version
    stays put makes it re-score old attempts against the new letters (audit M2). A file written
    by an earlier exporter records no key_sha; under the same version that counts as a change
    too, because its key cannot be shown to be the new one. Returns how many existing files
    are being re-keyed under an unchanged version (non-zero only with allow_key_change)."""
    changed = []
    for dst, branch in planned:
        recorded = _recorded_key(dst) if dst.exists() else None
        if recorded is None:
            continue
        old_version, old_sha = recorded
        new_sha = branch["generated"]["key_sha"]
        if old_version == version and old_sha != new_sha:
            changed.append((dst.name, old_sha, new_sha))
    if not changed:
        return 0
    if not allow_key_change:
        name, old_sha, new_sha = changed[0]
        before = old_sha[:12] if old_sha else "none recorded"
        raise SystemExit(
            f"refusing to change the answer key under an unchanged version {version!r}.\n"
            f"  {len(changed)} existing branch file(s) in {out_dir} do not carry this key "
            f"(generated.key_sha differs or is missing; for example {name}: {before} -> {new_sha[:12]}).\n"
            f"  The site ties a saved attempt to the version alone, so a new key needs a new version.\n"
            f"  Bump --version (for example beta-3), or pass --allow-key-change if replacing the key "
            f"under {version!r} is intended.\n"
            f"  Nothing was written.")
    print(f"warning: answer key changed under unchanged version {version!r} in {len(changed)} "
          f"file(s) (--allow-key-change)", file=sys.stderr)
    return len(changed)


def load_registry(path: Path) -> Dict[str, str]:
    """The {version: key_sha} registry at `path`; {} when the file does not exist yet.

    A file that exists but is not a JSON object of version -> 64-hex key_sha is an error and not
    an empty registry: failing open would switch the guard off without anyone noticing."""
    path = Path(path)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot read the key registry {path}: {exc}")
    if not isinstance(data, dict) or not all(
            isinstance(k, str) and isinstance(v, str) and _KEY_SHA_RE.match(v) for k, v in data.items()):
        raise SystemExit(f"the key registry {path} must be a JSON object of version -> 64-hex key_sha "
                         f"(restore it from git); refusing to export without a readable registry.")
    return data


def register_version(path: Path, registry: Dict[str, str], version: str, digest: str) -> None:
    """Add {version: digest} to the registry file (insertion order kept, LF line endings).

    The text is encoded before anything is written, and the file is replaced in one step, so a
    failure cannot leave a truncated registry behind."""
    path = Path(path)
    updated = dict(registry)
    updated[version] = digest
    data = (json.dumps(updated, indent=2) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def guard_registry(registry: Dict[str, str], registry_file: Path, version: str, digest: str,
                   bank, seed: int) -> None:
    """Refuse an export whose key differs from the key registered for its version.

    Unlike guard_key_change this needs no file in --out: an empty folder, another seed or a
    re-saved bank file are all caught (audit N1), and --allow-key-change does not override it."""
    registered = registry.get(version)
    if registered is None or registered == digest:
        return
    raise SystemExit(
        f"refusing to export version {version!r}: the key registered for it is not the key this "
        f"export would write.\n"
        f"  registered in {registry_file}: {registered}\n"
        f"  this export would write:      {digest}\n"
        f"  inputs now: bank_sha {bank.sha[:12]}..., exporter {EXPORTER_VERSION}, seed {seed}. The key "
        f"depends on the bank FILE's bytes (an Excel re-save of input.csv changes it), so compare these "
        f"with generated.key_inputs in the files published under {version!r}.\n"
        f"  The site ties a saved attempt to the version alone, so a new key needs a new version: bump "
        f"--version to a label that is not in the registry. --allow-key-change does not override the "
        f"registry.\n"
        f"  Nothing was written.")


def export(sets_dir: Path, bank_path: Path, labels_path: Path, out_dir: Path,
           version: str, seed: int = 0, allow_key_change: bool = False,
           registry_path: Optional[Path] = None, register: bool = True) -> List[Path]:
    """Write the 54 branch files into out_dir; returns their paths.

    labels_path is the labels.csv the generator sets were built from. It is only checked for
    existence here: labels never enter the answer key (see global_key), so re-saving the labels
    file cannot change a letter.

    The key is computed first and checked against the registry (registry_path, default
    REGISTRY_PATH): a registered version with a different key is refused whatever out_dir holds.
    Every branch is then built, and the check against the files already in out_dir is applied,
    before the first file is written, so a refused export leaves out_dir untouched. A version
    that is not in the registry is recorded in it after the files are written, unless
    register is False."""
    if not version or version != version.strip():
        raise SystemExit("--version must be a non-empty label without leading or trailing spaces")
    sets_dir, out_dir = Path(sets_dir), Path(out_dir)
    registry_file = Path(registry_path) if registry_path is not None else REGISTRY_PATH
    bank = load_bank(bank_path)
    if not Path(labels_path).is_file():
        raise FileNotFoundError(f"labels file not found: {labels_path}")
    key = global_key(bank, seed)
    digest = key_sha(key)
    registry = load_registry(registry_file)
    guard_registry(registry, registry_file, version, digest, bank, seed)
    planned = []
    for persona in PERSONAS:
        for career in CAREERS:
            for region in REGIONS:
                src = sets_dir / persona / career / region / "questions.csv"
                if not src.exists():
                    raise FileNotFoundError(f"missing generator set: {src}")
                branch = build_branch(read_set(src), bank, key, persona, career, region, version,
                                      seed=seed, key_digest=digest)
                planned.append((out_dir / f"{branch['branch_id']}.json", branch))
    guard_key_change(planned, out_dir, version, allow_key_change)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for dst, branch in planned:
        dst.write_text(json.dumps(branch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written.append(dst)
    if version not in registry:
        if register:
            register_version(registry_file, registry, version, digest)
            print(f"registered version {version!r} (key_sha {digest[:12]}) in {registry_file}; "
                  f"commit that file", flush=True)
        else:
            print(f"note: version {version!r} is not in the key registry (--no-register), so its key "
                  f"is not protected", file=sys.stderr)
    return written


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m personalize.site_export",
                                description="Write the 54 site branch files from generator sets.")
    p.add_argument("--sets", required=True, help="generator output root (build --all --out)")
    p.add_argument("--bank", required=True)
    p.add_argument("--labels", required=True,
                   help="the labels.csv the sets were built from; labels do NOT affect the answer key")
    p.add_argument("--out", required=True, help="the site's data/branches folder")
    p.add_argument("--version", default=DEFAULT_VERSION,
                   help="the branch files' version field (default: %(default)s); the site ties saved "
                        "attempts to it, so bump it whenever the answer key or the content changes")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--allow-key-change", action="store_true",
                   help="overwrite branch files already in --out even when that changes their answer "
                        "key under the same --version (otherwise refused); never overrides KEYS.json")
    p.add_argument("--no-register", action="store_true",
                   help="do not record a new version's key in beta/site/data/KEYS.json; a version that "
                        "is already registered is still enforced")
    a = p.parse_args(argv)
    paths = export(Path(a.sets), Path(a.bank), Path(a.labels), Path(a.out), a.version, a.seed,
                   allow_key_change=a.allow_key_change, register=not a.no_register)
    recorded = _recorded_key(paths[0])
    print(f"wrote {len(paths)} branch files to {a.out} "
          f"(version {a.version}, key_sha {recorded[1][:12] if recorded and recorded[1] else '?'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
