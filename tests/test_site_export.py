# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) - beta prototype.
# AI-generated: written with Claude (Anthropic; Claude Sonnet 5.5, a subagent of a Claude Fable 5.1
# session, via Claude Code) on 2026-10-06 at the direction of Guilherme Franca (Treasurer). See
# AI-USE.md for the attribution record and the course GenAI-policy note.
"""personalize.site_export (audit M2): the site's answer key is a function of the bank file, the
exporter version and the seed only; labels.csv never enters it; every branch file records
generated.key_sha; and a changed key under an unchanged version is refused unless the caller
passes allow_key_change (--allow-key-change on the command line)."""
import hashlib
import json
from pathlib import Path

import pytest

from personalize import site_export
from personalize.bank import load_bank
from personalize.cli import main as cli_main
from personalize.site_export import export, global_key, key_sha

SAMPLE_BANK = Path(__file__).resolve().parent / "sample_bank.csv"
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


def _export(gen, name, *, bank=SAMPLE_BANK, labels=None, version="beta-2", seed=0, allow=False):
    out = gen["root"] / name
    paths = export(gen["sets"], bank, labels or gen["labels"], out, version, seed, allow_key_change=allow)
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


# ------------------------------------------------------------------ the guard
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


def test_a_missing_set_leaves_the_output_folder_untouched(generated, tmp_path):
    import shutil
    sets = tmp_path / "sets"
    shutil.copytree(generated["sets"], sets)
    (sets / "government" / "late" / "western" / "questions.csv").unlink()
    out = tmp_path / "out"
    with pytest.raises(FileNotFoundError):
        export(sets, SAMPLE_BANK, generated["labels"], out, "beta-2")
    assert not out.exists()


# ------------------------------------------------------------------ the command line
def test_cli_defaults_to_beta_2_and_has_an_allow_key_change_flag(generated, capsys):
    out = generated["root"] / "cli"
    common = ["--sets", str(generated["sets"]), "--bank", str(SAMPLE_BANK),
              "--labels", str(generated["labels"]), "--out", str(out)]
    assert site_export.main(common) == 0  # no --version: the default
    assert f"wrote {N_BRANCHES} branch files" in capsys.readouterr().out
    assert {d["version"] for d in _load(out).values()} == {"beta-2"} == {site_export.DEFAULT_VERSION}
    with pytest.raises(SystemExit):
        site_export.main(common + ["--seed", "1"])  # a different key under the same default version
    assert site_export.main(common + ["--seed", "1", "--allow-key-change"]) == 0
    assert _key_sha_of(out) == key_sha(global_key(load_bank(SAMPLE_BANK), 1))
