# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) - beta prototype.
# AI-generated: written with Claude (Anthropic; Claude Sonnet 5.5, a subagent of a Claude Fable 5.1
# session, via Claude Code) on 2026-10-06 at the direction of Guilherme Franca (Treasurer). See
# AI-USE.md for the attribution record and the course GenAI-policy note.
"""personalize.site_export (audit M2 and N1): the site's answer key is a function of the bank file,
the exporter version and the seed only; labels.csv never enters it; every branch file records
generated.key_sha; a changed key under an unchanged version is refused unless the caller passes
allow_key_change (--allow-key-change); and the registry beta/site/data/KEYS.json ({version:
key_sha}) refuses a different key under a registered version whatever the output folder holds,
and never yields to --allow-key-change."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from personalize import site_export
from personalize.bank import load_bank
from personalize.cli import main as cli_main
from personalize.site_export import export, global_key, key_sha

REPO = Path(__file__).resolve().parents[1]
SAMPLE_BANK = Path(__file__).resolve().parent / "sample_bank.csv"
REAL_REGISTRY = REPO / "beta" / "site" / "data" / "KEYS.json"
REAL_BRANCHES = REPO / "beta" / "site" / "data" / "branches"
# The Sponsor's bank is not in the repository; tests that need it skip when it is not on this machine.
REAL_BANK = Path(os.environ.get("ISSIP_BANK") or REPO.parent / "01 Slack" / "2026-psu" / "input.csv")
ORIGINAL_REGISTRY_PATH = site_export.REGISTRY_PATH  # captured before any test patches it
N_BRANCHES = 54


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    """labels.csv and the 54 generator sets for the 12-question sample bank, built once."""
    root = tmp_path_factory.mktemp("site_export")
    labels, sets = root / "labels.csv", root / "sets"
    assert cli_main(["label", "--bank", str(SAMPLE_BANK), "--out", str(labels)]) == 0
    assert cli_main(["build", "--bank", str(SAMPLE_BANK), "--labels", str(labels), "--all",
                     "--out", str(sets)]) == 0
    return {"root": root, "labels": labels, "sets": sets}


@pytest.fixture(autouse=True)
def isolated_registry(tmp_path, monkeypatch):
    """No test may read or write the tracked beta/site/data/KEYS.json: the default registry is a
    temp file (absent until a test writes it), so the file-level tests run with an empty registry."""
    monkeypatch.setattr(site_export, "REGISTRY_PATH", tmp_path / "registry" / "KEYS.json")


def _export(gen, name, *, bank=SAMPLE_BANK, labels=None, version="beta-2", seed=0, allow=False,
            register=False):
    out = gen["root"] / name
    paths = export(gen["sets"], bank, labels or gen["labels"], out, version, seed,
                   allow_key_change=allow, register=register)
    return out, paths


def _load(out):
    return {p.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(out).glob("*.json"))}


def _bytes(out):
    return {p.name: p.read_bytes() for p in sorted(Path(out).glob("*.json"))}


def _key_sha_of(out):
    """The single key_sha shared by every branch file in out (asserts they all agree)."""
    shas = {d["generated"]["key_sha"] for d in _load(out).values()}
    assert len(shas) == 1
    return shas.pop()


def _write_registry(entries):
    path = site_export.REGISTRY_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")


def _read_registry():
    return json.loads(site_export.REGISTRY_PATH.read_text(encoding="utf-8"))


def _sample_key(seed=0):
    return key_sha(global_key(load_bank(SAMPLE_BANK), seed))


# ------------------------------------------------------------------ the key itself
def test_same_inputs_give_an_identical_key_twice(generated):
    bank_a, bank_b = load_bank(SAMPLE_BANK), load_bank(SAMPLE_BANK)
    key_a, key_b = global_key(bank_a, 0), global_key(bank_b, 0)
    assert key_a == key_b
    assert key_sha(key_a) == key_sha(key_b)
    out1, _ = _export(generated, "twice-1")
    out2, _ = _export(generated, "twice-2")
    assert _bytes(out1) == _bytes(out2)  # the whole branch files, not just the letters
    assert _key_sha_of(out1) == _key_sha_of(out2) == key_sha(key_a)


def test_key_is_balanced_and_keeps_the_banks_options():
    bank = load_bank(SAMPLE_BANK)
    key = global_key(bank, 0)
    assert set(key) == {q.qid for q in bank.questions}
    letters = [letter for _options, letter in key.values()]
    assert [letters.count(L) for L in "ABCD"] == [len(bank.questions) // 4] * 4  # 12 questions: 3 each
    for q in bank.questions:
        options, letter = key[q.qid]
        assert sorted(options) == ["A", "B", "C", "D"]
        assert options[letter] == q.correct
        assert sorted(options.values()) == sorted((q.correct,) + q.distractors)
    # both shuffles are on: the letters are not the A,B,C,D cycle, and some distractors moved
    assert letters != [site_export.LETTERS[i % 4] for i in range(len(letters))]
    assert any(tuple(text for L, text in key[q.qid][0].items() if L != key[q.qid][1]) != q.distractors
               for q in bank.questions)


def test_key_depends_on_bank_exporter_version_and_seed(tmp_path, monkeypatch):
    bank = load_bank(SAMPLE_BANK)
    base = key_sha(global_key(bank, 0))
    assert key_sha(global_key(bank, 1)) != base  # seed
    bumped = tmp_path / "bank.csv"
    bumped.write_bytes(SAMPLE_BANK.read_bytes() + b"\n")  # same 12 questions, different file bytes
    assert len(load_bank(bumped).questions) == len(bank.questions)
    assert key_sha(global_key(load_bank(bumped), 0)) != base  # bank sha
    monkeypatch.setattr(site_export, "EXPORTER_VERSION", "site-export/99")
    assert key_sha(global_key(bank, 0)) != base  # exporter version


def test_labels_do_not_enter_the_key(generated, tmp_path):
    """Audit M2: an Excel re-save of labels.csv (same labels, new bytes) used to move 76 of 100
    letters while `version` stayed the same. Neither that nor a real label edit may move one now."""
    original = generated["labels"].read_bytes()
    resaved = tmp_path / "labels-resaved.csv"  # what Excel does: UTF-8 BOM and CRLF line endings
    resaved.write_bytes(b"\xef\xbb\xbf" + original.replace(b"\n", b"\r\n"))
    edited = tmp_path / "labels-edited.csv"  # a real change of one label
    assert b"Systems" in original
    edited.write_bytes(original.replace(b"Systems", b"Mindsets", 1))
    for changed in (resaved, edited):
        assert hashlib.sha256(changed.read_bytes()).digest() != hashlib.sha256(original).digest()

    base_out, _ = _export(generated, "labels-base")
    base_bytes, base_sha = _bytes(base_out), _key_sha_of(base_out)
    for name, changed in (("labels-resaved", resaved), ("labels-edited", edited)):
        out, _ = _export(generated, name, labels=changed)
        assert _key_sha_of(out) == base_sha
        assert _bytes(out) == base_bytes


# ------------------------------------------------------------------ what each branch file records
def test_every_branch_records_key_sha_and_key_inputs(generated):
    bank = load_bank(SAMPLE_BANK)
    out, paths = _export(generated, "records")
    assert len(paths) == N_BRANCHES
    branches = _load(out)
    assert len(branches) == N_BRANCHES
    expected = key_sha(global_key(bank, 0))
    first_letters = None
    for name, d in branches.items():
        assert d["version"] == "beta-2"
        gen = d["generated"]
        assert gen["key_sha"] == expected
        assert gen["key_inputs"] == {"bank_sha": bank.sha, "exporter": "site-export/2", "seed": 0}
        assert gen["exporter"] == "site-export/2" and gen["bank_sha"] == bank.sha
        assert gen["variants_used"] == 0
        assert gen["note"].startswith("Beta build.")
        letters = {q["id"]: q["answer"] for q in d["questions"]}
        # key_sha is the sha256 of json.dumps({qid: letter}, sort_keys=True), recomputed from the file
        assert gen["key_sha"] == hashlib.sha256(json.dumps(letters, sort_keys=True).encode("utf-8")).hexdigest()
        first_letters = first_letters or letters
        assert letters == first_letters, f"{name}: answer letters differ from the first branch (R-11)"


def test_seed_is_recorded_in_key_inputs(generated):
    out, _ = _export(generated, "seed-recorded", seed=7)
    assert {d["generated"]["key_inputs"]["seed"] for d in _load(out).values()} == {7}


# ------------------------------------------------------------------ the guard on files already in --out
def test_guard_refuses_a_key_change_under_the_same_version_and_the_flag_overrides_it(generated, capsys):
    bank = load_bank(SAMPLE_BANK)
    out, _ = _export(generated, "guard", seed=0)
    before, old_sha = _bytes(out), _key_sha_of(out)
    new_sha = key_sha(global_key(bank, 1))
    assert new_sha != old_sha  # seed 1 really is a different key
    with pytest.raises(SystemExit) as refused:
        _export(generated, "guard", seed=1)  # same dir, same version "beta-2", different key
    message = str(refused.value)
    assert "--allow-key-change" in message and "--version" in message and "beta-2" in message
    assert _bytes(out) == before  # refused before the first write: nothing was touched
    capsys.readouterr()

    _export(generated, "guard", seed=1, allow=True)  # the flag is the deliberate override
    assert _key_sha_of(out) == new_sha
    assert "unchanged version" in capsys.readouterr().err  # and it says so on stderr


def test_guard_allows_a_key_change_under_a_new_version(generated):
    out, _ = _export(generated, "guard-newversion", seed=0, version="beta-2")
    _export(generated, "guard-newversion", seed=1, version="beta-3")  # no flag needed
    assert {d["version"] for d in _load(out).values()} == {"beta-3"}


def test_guard_allows_rewriting_the_same_key_under_the_same_version(generated):
    out, _ = _export(generated, "guard-same")
    before = _bytes(out)
    _export(generated, "guard-same")  # an idempotent re-export is not a key change
    assert _bytes(out) == before


def test_guard_counts_a_legacy_file_without_key_sha_as_a_change(generated):
    out = generated["root"] / "guard-legacy"
    out.mkdir()
    legacy = out / "industry_early_africa.json"
    legacy.write_text(json.dumps({"branch_id": "industry_early_africa", "version": "beta-2",
                                  "generated": {"exporter": "site-export/1"}}), encoding="utf-8")
    with pytest.raises(SystemExit):
        _export(generated, "guard-legacy")  # same version, no key_sha on record: cannot show it is the same key
    assert json.loads(legacy.read_text(encoding="utf-8"))["generated"] == {"exporter": "site-export/1"}
    _export(generated, "guard-legacy", allow=True)
    assert "key_sha" in json.loads(legacy.read_text(encoding="utf-8"))["generated"]


def test_guard_ignores_a_file_that_is_not_a_branch(generated):
    out = generated["root"] / "guard-garbage"
    out.mkdir()
    (out / "industry_early_africa.json").write_text("not json at all", encoding="utf-8")
    _export(generated, "guard-garbage")  # nothing on record to protect
    assert len(_load(out)) == N_BRANCHES


def test_a_missing_labels_file_is_reported_even_though_it_is_not_part_of_the_key(generated, tmp_path):
    out = tmp_path / "out"
    with pytest.raises(FileNotFoundError):
        export(generated["sets"], SAMPLE_BANK, tmp_path / "no-such-labels.csv", out, "beta-2")
    assert not out.exists()


def test_a_missing_set_leaves_the_output_folder_untouched_and_registers_nothing(generated, tmp_path):
    sets = tmp_path / "sets"
    shutil.copytree(generated["sets"], sets)
    (sets / "government" / "late" / "western" / "questions.csv").unlink()
    out = tmp_path / "out"
    with pytest.raises(FileNotFoundError):
        export(sets, SAMPLE_BANK, generated["labels"], out, "beta-3")  # register=True by default
    assert not out.exists()
    assert not site_export.REGISTRY_PATH.exists()  # a failed export must not claim its version


def test_a_version_label_must_be_a_plain_non_empty_string(generated):
    for bad in ("", " ", " beta-2", "beta-2 "):
        with pytest.raises(SystemExit):
            _export(generated, "bad-version", version=bad)
    assert not (generated["root"] / "bad-version").exists()


# ------------------------------------------------------------------ the registry (audit N1)
def test_registry_refuses_a_different_key_under_a_registered_version_with_an_empty_folder(generated):
    """The file check has nothing to compare with in an empty folder; the registry does not need it."""
    registered, other = _sample_key(0), _sample_key(1)
    assert registered != other
    _write_registry({"beta-2": registered})
    _export(generated, "reg-same", register=True)  # the registered key itself is fine
    for name, allow in (("reg-seed", False), ("reg-seed-flag", True)):
        with pytest.raises(SystemExit) as refused:
            _export(generated, name, seed=1, allow=allow, register=True)  # another seed, empty folder
        message = str(refused.value)
        assert registered in message and other in message  # names both shas, in full
        assert "--version" in message and "bump" in message and "beta-2" in message
        assert "does not override" in message
        assert not (generated["root"] / name).exists()  # nothing written
    assert _read_registry() == {"beta-2": registered}  # and the registry is untouched


def test_registry_compares_the_whole_sha_not_a_prefix(generated):
    digest = _sample_key(0)
    lookalike = digest[:12] + ("0" if digest[12] != "0" else "1") * 52  # same first 12 hex digits, different key
    assert lookalike != digest and lookalike[:12] == digest[:12]
    _write_registry({"beta-2": lookalike})
    with pytest.raises(SystemExit):
        _export(generated, "reg-prefix", register=True)
    assert not (generated["root"] / "reg-prefix").exists()


def test_registry_catches_a_resaved_bank_file_even_with_an_empty_folder(generated, tmp_path):
    """The key is seeded from the bank FILE's bytes, so a re-save (another line ending, with or
    without a BOM, the same questions) moves it; the registry is what refuses that under a
    registered version."""
    _write_registry({"beta-2": _sample_key(0)})
    original = SAMPLE_BANK.read_bytes()
    bom = b"\xef\xbb\xbf"
    plain = original.removeprefix(bom).replace(b"\r\n", b"\n")
    variants = {"lf-no-bom": plain, "bom-crlf": bom + plain.replace(b"\n", b"\r\n")}
    changed = {name: data for name, data in variants.items() if data != original}
    assert changed  # at least one re-save really differs from the file in the repository
    same_questions = [(q.qid, q.stem, q.correct, q.distractors) for q in load_bank(SAMPLE_BANK).questions]
    for name, data in changed.items():
        resaved = tmp_path / f"bank-{name}.csv"
        resaved.write_bytes(data)
        assert [(q.qid, q.stem, q.correct, q.distractors) for q in load_bank(resaved).questions] == same_questions
        assert load_bank(resaved).sha != load_bank(SAMPLE_BANK).sha
        with pytest.raises(SystemExit) as refused:
            _export(generated, f"reg-resaved-{name}", bank=resaved, register=True)
        assert key_sha(global_key(load_bank(resaved), 0)) in str(refused.value)
        assert not (generated["root"] / f"reg-resaved-{name}").exists()


def test_version_beta_1_over_beta_2_files_is_refused_and_leaves_them_alone(generated):
    """Audit C1: `--version beta-1` over beta-2 files used to relabel them. beta-1 is registered
    with its own (different) key, so the registry now refuses it."""
    beta_1 = hashlib.sha256(b"the beta-1 key, which this exporter cannot reproduce").hexdigest()
    beta_2 = _sample_key(0)
    _write_registry({"beta-1": beta_1})
    out, _ = _export(generated, "c1", version="beta-2", register=True)  # registers beta-2
    assert _read_registry() == {"beta-1": beta_1, "beta-2": beta_2}
    before = _bytes(out)
    with pytest.raises(SystemExit) as refused:
        _export(generated, "c1", version="beta-1", register=True)
    assert beta_1 in str(refused.value) and beta_2 in str(refused.value)
    assert _bytes(out) == before  # still the beta-2 files, not relabelled
    assert {d["version"] for d in _load(out).values()} == {"beta-2"}


def test_a_new_version_is_registered_after_its_first_export_and_then_protected(generated, capsys):
    assert not site_export.REGISTRY_PATH.exists()
    out, _ = _export(generated, "reg-new", version="beta-3", register=True)
    digest = _sample_key(0)
    assert _read_registry() == {"beta-3": digest}
    assert "registered version 'beta-3'" in capsys.readouterr().out
    registry_bytes = site_export.REGISTRY_PATH.read_bytes()
    _export(generated, "reg-new", version="beta-3", register=True)  # same key again: fine, no rewrite
    assert site_export.REGISTRY_PATH.read_bytes() == registry_bytes
    with pytest.raises(SystemExit):  # beta-3 is now bound to this key, in any folder
        _export(generated, "reg-new-other", version="beta-3", seed=1, register=True)
    _export(generated, "reg-new-4", version="beta-4", seed=1, register=True)  # a new version may bring a new key
    assert _read_registry() == {"beta-3": digest, "beta-4": _sample_key(1)}  # insertion order kept
    assert {d["version"] for d in _load(out).values()} == {"beta-3"}


def test_the_registry_is_written_with_lf_line_endings_and_read_back_intact(generated):
    _export(generated, "reg-lf", version="beta-5", register=True)
    data = site_export.REGISTRY_PATH.read_bytes()
    assert b"\r" not in data and data.endswith(b"}\n") and data[:3] != b"\xef\xbb\xbf"
    assert site_export.load_registry(site_export.REGISTRY_PATH) == {"beta-5": _sample_key(0)}
    assert not site_export.REGISTRY_PATH.with_name("KEYS.json.tmp").exists()  # the temp file is gone


def test_no_register_leaves_the_registry_alone_but_registered_versions_are_still_enforced(generated):
    _export(generated, "noreg", version="beta-3", register=False)
    assert not site_export.REGISTRY_PATH.exists()
    registered = _sample_key(0)
    _write_registry({"beta-2": registered})
    before = site_export.REGISTRY_PATH.read_bytes()
    with pytest.raises(SystemExit):
        _export(generated, "noreg-2", version="beta-2", seed=1, register=False)
    assert site_export.REGISTRY_PATH.read_bytes() == before


@pytest.mark.parametrize("content", [
    "not json", "[]", '{"beta-2": "short"}', '{"beta-2": 5}', '{"beta-2": "' + "G" * 64 + '"}', '{"beta-2": "' + "A" * 64 + '"}'])
def test_a_corrupt_registry_fails_closed(generated, content):
    """An unreadable registry must stop the export; reading it as empty would switch the guard off."""
    path = site_export.REGISTRY_PATH
    path.parent.mkdir(parents=True)
    path.write_text(content, encoding="utf-8")
    with pytest.raises(SystemExit) as refused:
        _export(generated, "corrupt", register=True)
    assert "registry" in str(refused.value)
    assert not (generated["root"] / "corrupt").exists()
    assert path.read_text(encoding="utf-8") == content  # left as found


def test_the_default_registry_is_the_tracked_file_beside_the_branches_folder():
    assert ORIGINAL_REGISTRY_PATH == REAL_REGISTRY
    assert REAL_REGISTRY.is_file()
    if shutil.which("git") and (REPO / ".git").exists():  # a broad ignore rule would stop it being committed
        checked = subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q", str(REAL_REGISTRY)])
        if checked.returncode == 128:
            pytest.skip("git could not check ignore rules here")
        assert checked.returncode == 1, "beta/site/data/KEYS.json is ignored by git, so it would never be committed"


def test_the_committed_registry_matches_the_published_branch_files():
    """beta-1 and beta-2 are registered, and any branch file in this working tree whose version is
    registered carries exactly that key (recomputed from its own letters, not from its key_sha field)."""
    registry = json.loads(REAL_REGISTRY.read_text(encoding="utf-8"))
    assert {"beta-1", "beta-2"} <= set(registry)
    assert all(re.fullmatch(r"[0-9a-f]{64}", v) for v in registry.values())
    files = sorted(REAL_BRANCHES.glob("*.json"))
    if not files:
        pytest.skip("the 54 branch files are not in this working tree (they live on sponsor-content)")
    checked = 0
    for path in files:
        d = json.loads(path.read_text(encoding="utf-8"))
        if d["version"] not in registry:
            continue  # an unregistered experiment (--no-register) is not published
        letters = {q["id"]: q["answer"] for q in d["questions"]}
        digest = hashlib.sha256(json.dumps(letters, sort_keys=True).encode("utf-8")).hexdigest()
        assert digest == registry[d["version"]], f"{path.name}: its key is not the one registered for {d['version']}"
        if "key_sha" in d.get("generated", {}):
            assert d["generated"]["key_sha"] == digest
        checked += 1
    if not checked:
        pytest.skip("no branch file in this working tree carries a registered version")


@pytest.mark.skipif(not REAL_BANK.is_file(), reason="the Sponsor's input.csv is not at the expected path here")
def test_unchanged_inputs_still_give_the_registered_beta_2_key():
    """If this fails, the key construction or the bank file changed: beta-2 can no longer be
    reproduced, and a new key needs a new version (and a new KEYS.json entry), not an edit of beta-2."""
    registry = json.loads(REAL_REGISTRY.read_text(encoding="utf-8"))
    assert site_export.EXPORTER_VERSION == "site-export/2"
    assert key_sha(global_key(load_bank(REAL_BANK), 0)) == registry["beta-2"]


@pytest.mark.skipif(not REAL_BANK.is_file(), reason="the Sponsor's input.csv is not at the expected path here")
def test_draft_2_1_is_the_beta_2_key_with_only_q023_moved_from_c_to_a():
    """Sponsor ruling on the reviewer call of 2026-11-04 (Jim Spohrer's email of 2026-10-31 corrects Q023's
    hint): the key of Q023 moves from C to A. draft-2.1 is registered as the beta-2 key with exactly that
    one letter changed;
    the other 99 letters are the beta-2 letters. Only question ids and letters are used here."""
    registry = json.loads(REAL_REGISTRY.read_text(encoding="utf-8"))
    letters = {qid: letter for qid, (_options, letter) in global_key(load_bank(REAL_BANK), 0).items()}
    assert letters["Q023"] == "C"
    moved = dict(letters, Q023="A")
    assert sum(letters[q] != moved[q] for q in letters) == 1
    assert hashlib.sha256(json.dumps(moved, sort_keys=True).encode("utf-8")).hexdigest() == registry["draft-2.1"]
    assert registry["draft-2.1"] != registry["beta-2"]


# ------------------------------------------------------------------ the command line
def test_cli_defaults_to_beta_2_and_has_allow_key_change_and_no_register_flags(generated, capsys):
    out = generated["root"] / "cli"
    common = ["--sets", str(generated["sets"]), "--bank", str(SAMPLE_BANK),
              "--labels", str(generated["labels"]), "--out", str(out), "--no-register"]
    assert site_export.main(common) == 0  # no --version: the default
    assert f"wrote {N_BRANCHES} branch files" in capsys.readouterr().out
    assert {d["version"] for d in _load(out).values()} == {"beta-2"} == {site_export.DEFAULT_VERSION}
    assert not site_export.REGISTRY_PATH.exists()  # --no-register
    with pytest.raises(SystemExit):
        site_export.main(common + ["--seed", "1"])  # the file check: a different key under the same default version
    assert site_export.main(common + ["--seed", "1", "--allow-key-change"]) == 0
    assert _key_sha_of(out) == key_sha(global_key(load_bank(SAMPLE_BANK), 1))


def test_cli_registers_the_version_and_the_flag_does_not_override_the_registry(generated, capsys):
    first = generated["root"] / "cli-reg-1"
    empty = generated["root"] / "cli-reg-2"
    args = ["--sets", str(generated["sets"]), "--bank", str(SAMPLE_BANK), "--labels", str(generated["labels"])]
    assert site_export.main(args + ["--out", str(first)]) == 0  # registers the default version
    assert _read_registry() == {"beta-2": _sample_key(0)}
    assert "registered version 'beta-2'" in capsys.readouterr().out
    with pytest.raises(SystemExit):  # an empty folder, another seed, and the flag: still refused
        site_export.main(args + ["--out", str(empty), "--seed", "1", "--allow-key-change"])
    assert not empty.exists()


# ------------------------------------------------------------------ the check script
def _run_check(branches_dir):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    return subprocess.run([sys.executable, str(REPO / "beta" / "check_site_branches.py"),
                           str(branches_dir), str(SAMPLE_BANK)],
                          capture_output=True, text=True, encoding="utf-8", env=env)


def test_check_script_labels_the_build_from_the_files_version_field(generated):
    out, _ = _export(generated, "check-label", version="beta-9")
    result = _run_check(out)
    assert result.returncode == 0, result.stderr
    assert "carry the same text in beta-9" in result.stdout
    assert "(beta-9 carries the Sponsor's original text only)" in result.stdout
    assert "beta-1" not in result.stdout  # no hard-coded label left
    first = sorted(out.glob("*.json"))[0]  # a folder that mixes two versions names both
    d = json.loads(first.read_text(encoding="utf-8"))
    d["version"] = "beta-8"
    first.write_text(json.dumps(d), encoding="utf-8")
    mixed = _run_check(out)
    assert mixed.returncode == 0, mixed.stderr
    assert "beta-8/beta-9" in mixed.stdout
