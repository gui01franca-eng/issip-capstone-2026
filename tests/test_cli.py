# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
import json

import pytest

from personalize import __version__
from personalize.cli import main

SAMPLE_BANK = str((__import__("pathlib").Path(__file__).resolve().parent / "sample_bank.csv"))


def test_version_flag(capsys):
    code = main(["--version"])
    assert code == 0
    assert capsys.readouterr().out.strip() == __version__


def test_no_command_is_usage_error(capsys):
    code = main([])
    assert code == 2


def test_missing_required_arg_exits_2(capsys):
    code = main(["inspect"])  # --bank is required
    assert code == 2


def test_inspect_runs_on_sample_bank(capsys):
    code = main(["inspect", "--bank", SAMPLE_BANK])
    assert code == 0
    out = capsys.readouterr().out
    assert "questions: 12" in out


def test_label_heuristic_writes_csv(tmp_path):
    out = tmp_path / "labels.csv"
    code = main(["label", "--bank", SAMPLE_BANK, "--out", str(out)])
    assert code == 0
    assert out.is_file()
    text = out.read_text(encoding="utf-8")
    assert text.splitlines()[0].startswith("qid,qhash,dimension")


def test_label_anthropic_without_allow_spend_exits_2(tmp_path, capsys):
    out = tmp_path / "labels.csv"
    code = main(["label", "--bank", SAMPLE_BANK, "--out", str(out), "--provider", "anthropic"])
    assert code == 2
    err = capsys.readouterr().err
    assert "--allow-spend" in err
    assert not out.exists()  # no client was ever constructed, nothing was written


def test_bank_error_exits_1(tmp_path, capsys):
    bad = tmp_path / "bad.csv"
    bad.write_text("", encoding="utf-8")
    code = main(["inspect", "--bank", str(bad)])
    assert code == 1
    assert "ERROR" in capsys.readouterr().err


# -------------------------------------------------------- end-to-end with MockProvider
def test_mock_end_to_end_generate_then_build(tmp_path):
    labels_path = tmp_path / "labels.csv"
    assert main(["label", "--bank", SAMPLE_BANK, "--out", str(labels_path)]) == 0

    variants_dir = tmp_path / "variants"
    provenance_dir = tmp_path / "provenance"
    assert main([
        "generate", "--bank", SAMPLE_BANK, "--labels", str(labels_path), "--axis", "persona",
        "--provider", "mock", "--variants", str(variants_dir), "--provenance", str(provenance_dir),
        "--run-id", "test-run",
    ]) == 0
    assert main([
        "generate", "--bank", SAMPLE_BANK, "--labels", str(labels_path), "--axis", "region",
        "--provider", "mock", "--variants", str(variants_dir), "--provenance", str(provenance_dir),
        "--run-id", "test-run",
    ]) == 0

    out_dir = tmp_path / "out"
    code = main([
        "build", "--bank", SAMPLE_BANK, "--labels", str(labels_path), "--variants", str(variants_dir),
        "--persona", "industry", "--region", "western", "--allow-mock", "--include-unreviewed",
        "--seed", "3", "--out", str(out_dir),
    ])
    assert code == 0

    set_dir = out_dir / "industry" / "western"
    assert (set_dir / "questions.csv").is_file()
    assert (set_dir / "study-guide.html").is_file()
    assert (set_dir / "answer-key.csv").is_file()
    assert (set_dir / "manifest.json").is_file()

    manifest = json.loads((set_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"]["total"] == 12
    assert manifest["counts"]["mock"] > 0  # at least one mock-sourced variant was adopted

    html_text = (set_dir / "study-guide.html").read_text(encoding="utf-8")
    assert "MOCK" in html_text
    assert "DRAFT" in html_text
    assert 'value="correct"' not in html_text

    assert (out_dir / "competency_map.csv").is_file()


def test_build_without_allow_mock_falls_back_to_original(tmp_path):
    labels_path = tmp_path / "labels.csv"
    main(["label", "--bank", SAMPLE_BANK, "--out", str(labels_path)])
    variants_dir = tmp_path / "variants"
    provenance_dir = tmp_path / "provenance"
    main(["generate", "--bank", SAMPLE_BANK, "--labels", str(labels_path), "--axis", "persona",
          "--provider", "mock", "--variants", str(variants_dir), "--provenance", str(provenance_dir),
          "--run-id", "r1"])

    out_dir = tmp_path / "out"
    code = main(["build", "--bank", SAMPLE_BANK, "--labels", str(labels_path),
                   "--variants", str(variants_dir), "--persona", "industry", "--region", "western",
                   "--include-unreviewed", "--out", str(out_dir)])  # no --allow-mock
    assert code == 0
    manifest = json.loads((out_dir / "industry" / "western" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["counts"]["mock"] == 0


def test_build_all_produces_54_sets(tmp_path):
    # Amendment A (2026-09-30, F8/F3 fix round): 3 personas x 3 career stages x
    # 6 regions = 54 sets, laid out <persona>/<career>/<region>/.
    labels_path = tmp_path / "labels.csv"
    main(["label", "--bank", SAMPLE_BANK, "--out", str(labels_path)])
    out_dir = tmp_path / "out"
    code = main(["build", "--bank", SAMPLE_BANK, "--labels", str(labels_path), "--all",
                   "--out", str(out_dir)])
    assert code == 0
    built = list(out_dir.glob("*/*/*/manifest.json"))
    assert len(built) == 54
    sample_manifest = json.loads(built[0].read_text(encoding="utf-8"))
    assert sample_manifest["career"] in ("early", "mid", "late")


def test_survey_with_answers_file(tmp_path, capsys):
    answers_path = tmp_path / "answers.json"
    answers_path.write_text(json.dumps({
        "s1": "industry", "s2": "same", "s3": "western", "s4": "mid", "s5": "mixed",
        "s6": ["systems"], "s7": ["cultures"], "s8": "2-5h", "s9": "both",
    }), encoding="utf-8")
    code = main(["survey", "--answers", str(answers_path)])
    assert code == 0
    out = capsys.readouterr().out
    assert "persona=industry" in out
    assert "region=western" in out


def test_review_batches_and_kpi_commands(tmp_path):
    labels_path = tmp_path / "labels.csv"
    main(["label", "--bank", SAMPLE_BANK, "--out", str(labels_path)])
    variants_dir = tmp_path / "variants"
    provenance_dir = tmp_path / "provenance"
    main(["generate", "--bank", SAMPLE_BANK, "--labels", str(labels_path), "--axis", "persona",
          "--provider", "mock", "--variants", str(variants_dir), "--provenance", str(provenance_dir),
          "--run-id", "r1"])

    review_dir = tmp_path / "review"
    assert main(["review-batches", "--bank", SAMPLE_BANK, "--labels", str(labels_path),
                  "--variants", str(variants_dir), "--out", str(review_dir)]) == 0
    assert (review_dir / "rating-sheet.csv").is_file()
    assert (review_dir / "log.csv").is_file()

    code = main(["kpi", "--labels", str(labels_path), "--variants", str(variants_dir),
                  "--review-log", str(review_dir / "log.csv")])
    assert code == 0


# -------------------------------------------------------- F10 (policy, 2026-09-30)
def test_build_writes_gitignore_marker_in_arbitrarily_named_out_dir(tmp_path):
    labels_path = tmp_path / "labels.csv"
    main(["label", "--bank", SAMPLE_BANK, "--out", str(labels_path)])
    out_dir = tmp_path / "my-custom-output-name"
    main(["build", "--bank", SAMPLE_BANK, "--labels", str(labels_path),
          "--persona", "industry", "--region", "western", "--out", str(out_dir)])
    marker = out_dir / ".gitignore"
    assert marker.is_file()
    assert marker.read_text(encoding="utf-8").strip() == "*"


def _write_synthetic_100_bank(path):
    # F7 (traceability, MAJOR, 2026-09-30 fix round): a minimal, fully-synthetic
    # 100-question bank in the sponsor's own key/value block CSV shape — never the
    # real sponsor bank — so R-03's "100 distinct qids, CSV+HTML on disk" rule can
    # be exercised end-to-end through the real CLI build+check pipeline.
    dims = ["Mindsets", "Disciplines", "Systems", "Cultures", "Technologies", "Practices"]
    blocks = []
    for i in range(1, 101):
        dim = dims[i % len(dims)]
        blocks.append(
            f"Q_Type,T6_{dim}_X\nQ_Creator,TEST\nQ_Hint,\n"
            f"Q_Question,Synthetic stem number {i} for a fully invented test question.\n"
            f"Choice_Correct,Correct answer {i}\n"
            f"Choice_Distractor,Wrong {i}a\nChoice_Distractor,Wrong {i}b\n"
            f"Choice_Distractor,Wrong {i}c\nChoice_Distractor,\n"
        )
    path.write_text("\n".join(blocks), encoding="utf-8")


def test_check_r03_fails_when_study_guide_html_missing_from_disk(tmp_path):
    # F7 (traceability, MAJOR, 2026-09-30 fix round): before this fix, `check`
    # loaded a set from questions.csv+manifest.json alone, so R-03 PASSed even
    # with every study-guide.html deleted from disk. Proven here end-to-end
    # through the real CLI: build one complete 100-question set, delete its
    # study-guide.html, and confirm `check` now reports that persona as missing.
    bank_path = tmp_path / "bank100.csv"
    _write_synthetic_100_bank(bank_path)
    labels_path = tmp_path / "labels.csv"
    main(["label", "--bank", str(bank_path), "--out", str(labels_path)])
    out_dir = tmp_path / "out"
    main(["build", "--bank", str(bank_path), "--labels", str(labels_path),
          "--persona", "industry", "--region", "western", "--out", str(out_dir)])
    set_dir = out_dir / "industry" / "western"
    assert (set_dir / "study-guide.html").is_file()

    checks_dir = tmp_path / "checks"
    code = main(["check", "--bank", str(bank_path), "--labels", str(labels_path),
                  "--sets", str(out_dir), "--out", str(checks_dir)])
    data = json.loads((checks_dir / "report.json").read_text(encoding="utf-8"))
    r03 = next(c for c in data["checks"] if c["id"] == "R-03")
    assert "industry" not in r03["measured"]["missing"]  # HTML present -> industry is built

    (set_dir / "study-guide.html").unlink()
    code = main(["check", "--bank", str(bank_path), "--labels", str(labels_path),
                  "--sets", str(out_dir), "--out", str(checks_dir)])
    data = json.loads((checks_dir / "report.json").read_text(encoding="utf-8"))
    r03 = next(c for c in data["checks"] if c["id"] == "R-03")
    assert r03["status"] == "FAIL"
    assert "industry" in r03["measured"]["missing"]


def test_check_empty_review_log_reports_fail_not_na(tmp_path):
    """R8 (round-2 fix, 2026-09-30): passing --review-log pointing at a real,
    but header-only (zero data rows), log.csv used to collapse to the same
    "review_log or None" as never having passed --review-log at all, so R-08/
    R-09/R-21 reported NA instead of the real FAIL-at-0 numbers — directly
    contradicting `kpi`, which (correctly) reports 0/N for the same empty log.
    """
    labels_path = tmp_path / "labels.csv"
    main(["label", "--bank", SAMPLE_BANK, "--out", str(labels_path)])
    variants_dir = tmp_path / "variants"
    main(["generate", "--bank", SAMPLE_BANK, "--labels", str(labels_path), "--axis", "persona",
          "--provider", "mock", "--variants", str(variants_dir),
          "--provenance", str(tmp_path / "provenance"), "--run-id", "r1"])
    out_dir = tmp_path / "out"
    main(["build", "--bank", SAMPLE_BANK, "--labels", str(labels_path), "--persona", "industry",
          "--region", "western", "--out", str(out_dir), "--variants", str(variants_dir),
          "--include-unreviewed", "--allow-mock"])

    # An empty, header-only log — real input, zero rows.
    from personalize.review import ensure_log_header
    log_path = tmp_path / "log.csv"
    ensure_log_header(log_path)

    checks_dir = tmp_path / "checks"
    main(["check", "--bank", SAMPLE_BANK, "--labels", str(labels_path),
          "--sets", str(out_dir), "--out", str(checks_dir), "--variants", str(variants_dir),
          "--review-log", str(log_path)])
    data = json.loads((checks_dir / "report.json").read_text(encoding="utf-8"))
    r08 = next(c for c in data["checks"] if c["id"] == "R-08")
    r21 = next(c for c in data["checks"] if c["id"] == "R-21")
    r10 = next(c for c in data["checks"] if c["id"] == "R-10")
    assert r08["status"] == "FAIL"
    assert r08["status"] != "NA"
    assert r21["status"] == "FAIL"
    assert r10["status"] != "NA"  # --variants was provided too (even if cache had entries)


def test_check_command_runs_and_writes_report(tmp_path):
    labels_path = tmp_path / "labels.csv"
    main(["label", "--bank", SAMPLE_BANK, "--out", str(labels_path)])
    out_dir = tmp_path / "out"
    main(["build", "--bank", SAMPLE_BANK, "--labels", str(labels_path), "--persona", "industry",
          "--region", "western", "--out", str(out_dir)])

    checks_dir = tmp_path / "checks"
    code = main(["check", "--bank", SAMPLE_BANK, "--labels", str(labels_path),
                  "--sets", str(out_dir), "--out", str(checks_dir)])
    assert code == 0
    assert (checks_dir / "report.json").is_file()
    data = json.loads((checks_dir / "report.json").read_text(encoding="utf-8"))
    ids = {c["id"] for c in data["checks"]}
    assert "R-20" in ids
    r20 = next(c for c in data["checks"] if c["id"] == "R-20")
    assert r20["status"] == "PASS"  # in-memory rebuild of the same inputs matches
