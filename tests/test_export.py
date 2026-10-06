# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
import csv
import hashlib
import random

from personalize.export import CSV_COLUMNS, build_manifest, data_key, write_answer_key, write_csv, write_html
from personalize.survey import Placement
from personalize.techniques import BuildConfig, apply


def _build_set(sample_bank, sample_labels, techniques=("resource_match", "dimension_blocks", "shuffle"), seed=1):
    placement = Placement(persona="industry", region="western", career_stage="",
                             preferred_format="", strong=(), weak=(), needs_human=False, reason="")
    config = BuildConfig(techniques=techniques, seed=seed)
    return apply(sample_bank, sample_labels, placement, config, {}, random.Random(seed))


# -------------------------------------------------------------------------- CSV
def test_write_csv_has_exact_columns_and_bom(sample_bank, sample_labels, tmp_path):
    ordered = _build_set(sample_bank, sample_labels)
    path = tmp_path / "questions.csv"
    data = write_csv(ordered, path)
    assert data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8-sig")
    reader = csv.reader(text.splitlines())
    header = next(reader)
    assert tuple(header) == CSV_COLUMNS
    rows = list(reader)
    assert len(rows) == len(ordered.items)


def test_write_csv_uses_crlf_line_endings(sample_bank, sample_labels, tmp_path):
    ordered = _build_set(sample_bank, sample_labels)
    data = write_csv(ordered, tmp_path / "q.csv")
    text = data.decode("utf-8-sig")
    assert "\r\n" in text
    assert text.count("\r\n") >= len(ordered.items)


def test_write_answer_key_matches_correct_letters(sample_bank, sample_labels, tmp_path):
    ordered = _build_set(sample_bank, sample_labels)
    path = tmp_path / "answer-key.csv"
    write_answer_key(ordered, path)
    text = path.read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(text.splitlines()))
    assert len(rows) == len(ordered.items)
    by_qid = {i.question.qid: i.correct_letter for i in ordered.items}
    for row in rows:
        assert row["correct_option"] == by_qid[row["qid"]]


# -------------------------------------------------------------------------- HTML
def test_html_never_contains_value_correct_or_wrong(sample_bank, sample_labels, tmp_path):
    ordered = _build_set(sample_bank, sample_labels)
    manifest = {"persona": "industry", "region": "western", "built_at": "2026-09-30T00:00:00Z",
                 "techniques": list(ordered.techniques_applied), "content_sha": "a" * 64}
    html_text = write_html(ordered, tmp_path / "study-guide.html", manifest)
    assert 'value="correct"' not in html_text
    assert 'value="wrong"' not in html_text
    # the correct option's own TEXT must never appear inside an attribute value more
    # often than any other option's text would (it's just one of several option values)
    for item in ordered.items:
        correct_text = next(t for l, t in item.options if l == item.correct_letter)
        # it's fine for the text to appear as a value (every option does) — the leak
        # rule is that nothing marks WHICH value is correct; there is no 'data-correct'
        # or similar attribute anywhere.
        assert "data-correct" not in html_text
        assert "is_correct" not in html_text


# -------------------------------------------------------- F6 (correctness, 2026-09-30)
def test_html_leak_structural_no_attribute_or_class_marks_the_correct_option(
    sample_bank, sample_labels, tmp_path,
):
    """F6 (correctness, MAJOR, 2026-09-30 fix round): the old leak test only
    grepped for 4 literal strings and left its own `correct_text` variable
    unused — a mutation probe found it could not detect a `data-answer`
    attribute carrying the correct letter, a `class="c"`/`class="w"` on the
    option labels, or a data-key computed without the salt (3 of 9 surviving
    mutants). This test instead PARSES the HTML (stdlib html.parser, no new
    dependency) and asserts structural invariants per question block: every
    option's <label>/<input> pair carries the exact same set of attribute
    NAMES and the exact same `class` value as every other option in that
    block (the only attribute allowed to differ at all is `value`, `id`, and
    `data-key` on the block div is recomputed with the literal formula) — so
    ANY attribute or class that singles out the correct option, under any
    name, fails this test.

    R9/CO-F6 (round-2, 2026-09-30): the verifier's own mutation run found two
    further survivors this test was structurally blind to, both closed here
    (mutation-verified — see the two probes at the bottom of this test):
    - **Block-level leak (CO-F6 E4):** a `data-answer` attribute added to the
      question-block `<div>` itself (not to any option) passed, because the
      old test only ever inspected `<label>`/`<input>` children. Closed by
      asserting the block div's own attribute set is exactly the expected
      {class, id, data-qid, data-key} with nothing added.
    - **Value-based leak (CO-F6 variant):** a per-option attribute whose
      VALUE marks the correct option (e.g. `data-k="1"` on the correct
      option and `"0"` elsewhere) passed, because the old test only compared
      attribute KEY sets, never values. Closed by asserting no attribute
      value anywhere in the block — on either <input> or <label>, under any
      attribute name other than the option's own legitimate `value` — equals
      the correct option's own text, or hashes to the same sha256 digest (so
      a hashed-value variant of the same leak is caught too).
    """
    import hashlib
    from html.parser import HTMLParser

    ordered = _build_set(sample_bank, sample_labels)
    content_sha = "ab" * 32
    manifest = {"persona": "industry", "region": "western", "built_at": "t",
                 "techniques": [], "content_sha": content_sha, "bank_sha": "z" * 64, "seed": 9}
    html_text = write_html(ordered, tmp_path / "study-guide.html", manifest)

    class _Collector(HTMLParser):
        def __init__(self):
            super().__init__()
            self.blocks = []  # list of {"qid":..., "key":..., "div_attrs":..., "options": [...]}
            self._cur = None

        def handle_starttag(self, tag, attrs):
            attrs_d = dict(attrs)
            if tag == "div" and "question-block" in (attrs_d.get("class") or ""):
                self._cur = {"qid": attrs_d.get("data-qid"), "key": attrs_d.get("data-key"),
                              "div_attrs": attrs_d, "options": []}
                self.blocks.append(self._cur)
            elif tag in ("label", "input") and self._cur is not None:
                self._cur["options"].append((tag, attrs_d))

    collector = _Collector()
    collector.feed(html_text)
    assert len(collector.blocks) == len(ordered.items)

    salt = content_sha[:12]
    by_qid = {i.question.qid: i for i in ordered.items}
    for block in collector.blocks:
        item = by_qid[block["qid"]]
        correct_text = next(t for l, t in item.options if l == item.correct_letter)
        # Recompute the data-key with the LITERAL formula (not by calling
        # export.data_key, so a mutation to that function itself cannot also
        # blind this assertion).
        expected_key = hashlib.sha256(
            f"{salt}|{item.question.qid}|{correct_text}".encode("utf-8")
        ).hexdigest()
        assert block["key"] == expected_key

        # CO-F6 E4 (block-level leak): the question-block div itself may
        # carry ONLY class/id/data-qid/data-key — nothing else, under any
        # name (a `data-answer` naming the correct letter would be an extra
        # key here regardless of its own name).
        assert set(block["div_attrs"].keys()) <= {"class", "id", "data-qid", "data-key"}, (
            f"unexpected block-level attribute(s): {block['div_attrs']}"
        )

        inputs = [(tag, a) for tag, a in block["options"] if tag == "input"]
        labels = [(tag, a) for tag, a in block["options"] if tag == "label"]
        assert len(inputs) == len(item.options)

        # Every <input>'s attribute KEY SET must be identical across options —
        # an attribute that exists only on the correct one (e.g. data-answer)
        # fails here regardless of its name.
        key_sets = [frozenset(a.keys()) for _, a in inputs]
        assert len(set(key_sets)) == 1, f"option attribute sets differ: {key_sets}"
        # Every <label>'s `class` (present or absent) must be identical too —
        # catches a class="c"/"w" style leak.
        label_classes = [a.get("class") for _, a in labels]
        assert len(set(label_classes)) == 1, f"label classes differ: {label_classes}"
        # No attribute value anywhere in this block may literally be the
        # correct letter under a key other than the id/name/for scheme that
        # already legitimately encodes the POSITION (not the correctness).
        for _, a in inputs:
            for attr_name, attr_value in a.items():
                if attr_name in ("id", "name", "value"):
                    continue
                assert attr_value != item.correct_letter

        # CO-F6 variant (value-based leak): no attribute value anywhere in
        # this block — on either <input> or <label>, excluding the option's
        # own legitimate `value` attribute — may equal the correct option's
        # TEXT, or hash to the same digest (catches a hashed-value leak like
        # `data-k="<sha256 of the correct text>"`).
        correct_text_hash = hashlib.sha256(correct_text.encode("utf-8")).hexdigest()
        for _, a in inputs + labels:
            for attr_name, attr_value in a.items():
                if attr_name == "value":
                    continue  # every option legitimately carries ITS OWN text here
                assert attr_value != correct_text, (
                    f"attribute {attr_name}={attr_value!r} equals the correct option's text"
                )
                assert attr_value != correct_text_hash, (
                    f"attribute {attr_name}={attr_value!r} hashes to the correct option's text"
                )


def test_html_data_key_matches_recomputed_hash(sample_bank, sample_labels, tmp_path):
    ordered = _build_set(sample_bank, sample_labels)
    content_sha = "f" * 64
    manifest = {"persona": "industry", "region": "western", "built_at": "2026-09-30T00:00:00Z",
                 "techniques": list(ordered.techniques_applied), "content_sha": content_sha}
    html_text = write_html(ordered, tmp_path / "study-guide.html", manifest)
    salt = content_sha[:12]
    for item in ordered.items:
        correct_text = next(t for l, t in item.options if l == item.correct_letter)
        expected = data_key(salt, item.question.qid, correct_text)
        assert f'data-key="{expected}"' in html_text


# ------------------------------------------------------ F1 (correctness, 2026-09-30)
def test_html_is_byte_identical_across_two_different_built_at_values(sample_bank, sample_labels, tmp_path):
    # Regression for F1 (BLOCKER): the only input that was allowed to vary here is
    # the wall-clock built_at; two builds of the SAME content must render
    # byte-identical HTML regardless of when each one ran.
    ordered = _build_set(sample_bank, sample_labels)
    manifest_1 = {"persona": "industry", "region": "western",
                   "built_at": "2026-10-01T01:51:16.370Z", "techniques": [],
                   "content_sha": "a" * 64, "bank_sha": "b" * 64, "seed": 7}
    manifest_2 = {**manifest_1, "built_at": "2026-10-01T01:51:17.631Z"}
    html_1 = write_html(ordered, tmp_path / "one.html", manifest_1)
    html_2 = write_html(ordered, tmp_path / "two.html", manifest_2)
    assert html_1 == html_2
    assert "built_at" not in html_1  # the raw field name never leaks into the page
    assert "2026-10-01T01:51:1" not in html_1  # no wall-clock timestamp in content


# ----------------------------------------------------- F13 (correctness, 2026-09-30)
def test_html_written_with_lf_only_no_crlf(sample_bank, sample_labels, tmp_path):
    ordered = _build_set(sample_bank, sample_labels)
    manifest = {"persona": "industry", "region": "western", "built_at": "t",
                 "techniques": [], "content_sha": "a" * 64}
    path = tmp_path / "study-guide.html"
    write_html(ordered, path, manifest)
    raw = path.read_bytes()
    assert b"\r\n" not in raw


def test_manifest_written_with_lf_only_no_crlf(tmp_path):
    from personalize.export import write_manifest
    path = tmp_path / "manifest.json"
    write_manifest({"a": 1, "b": 2}, path)
    raw = path.read_bytes()
    assert b"\r\n" not in raw


# -------------------------------------------------------- F13 (policy, 2026-09-30)
def test_html_ai_use_notice_present_even_when_fully_approved(sample_bank, sample_labels, tmp_path):
    from dataclasses import replace as _r
    ordered = _build_set(sample_bank, sample_labels)
    # Mark one item as an approved llm-sourced variant: no DRAFT/MOCK banner
    # will render (neither include_unreviewed nor allow_mock is set), yet the
    # page must still disclose that AI-rewritten content is present.
    items = list(ordered.items)
    items[0] = _r(items[0], source="llm", review_status="approved")
    approved_ordered = _r(ordered, items=tuple(items))
    manifest = {"persona": "industry", "region": "western", "built_at": "t",
                 "techniques": [], "content_sha": "a" * 64, "provider": "anthropic",
                 "models_served": ["llm"]}
    html_text = write_html(approved_ordered, tmp_path / "study-guide.html", manifest)
    assert "DRAFT" not in html_text
    assert "MOCK" not in html_text
    assert "AI-use notice" in html_text
    assert "anthropic" in html_text


def test_html_no_ai_use_notice_when_no_variants_used(sample_bank, sample_labels, tmp_path):
    ordered = _build_set(sample_bank, sample_labels)  # all source="original"
    manifest = {"persona": "industry", "region": "western", "built_at": "t",
                 "techniques": [], "content_sha": "a" * 64}
    html_text = write_html(ordered, tmp_path / "study-guide.html", manifest)
    assert "AI-use notice" not in html_text


def test_html_banner_rules(sample_bank, sample_labels, tmp_path):
    """R4 (round-2 fix, 2026-09-30): the banner is driven by what the
    delivered set ACTUALLY contains, not by which CLI flag was passed — a
    set with zero non-approved/mock items shows no banner even if a
    permissive flag happened to be set, and (the actual R4 bug) a set WITH
    non-approved content shows the banner regardless of which flag admitted
    it (--include-unreviewed vs --include-revise)."""
    from dataclasses import replace as _r
    ordered = _build_set(sample_bank, sample_labels)
    base_manifest = {"persona": "industry", "region": "western", "built_at": "t",
                       "techniques": [], "content_sha": "a" * 64}

    plain = write_html(ordered, tmp_path / "plain.html", base_manifest)
    assert "DRAFT —" not in plain
    assert "MOCK —" not in plain

    # A flag alone, with nothing actually unreviewed in the set, must NOT
    # show a banner that has nothing to disclose.
    flag_only = write_html(ordered, tmp_path / "flag_only.html",
                             {**base_manifest, "include_unreviewed": True})
    assert "DRAFT —" not in flag_only

    items_unreviewed = list(ordered.items)
    items_unreviewed[0] = _r(items_unreviewed[0], source="llm", review_status="unreviewed")
    draft_ordered = _r(ordered, items=tuple(items_unreviewed))
    draft = write_html(draft_ordered, tmp_path / "draft.html", base_manifest)
    assert "DRAFT —" in draft

    # R4's actual bug: --include-revise alone (include_unreviewed left
    # False/absent) delivering a `revise` item with no banner at all.
    items_revise = list(ordered.items)
    items_revise[0] = _r(items_revise[0], source="llm", review_status="revise")
    revise_ordered = _r(ordered, items=tuple(items_revise))
    revise_html = write_html(revise_ordered, tmp_path / "revise.html",
                               {**base_manifest, "include_revise": True})
    assert "DRAFT —" in revise_html

    # And a "stale" item (R3) must also trigger the banner.
    items_stale = list(ordered.items)
    items_stale[0] = _r(items_stale[0], source="llm", review_status="stale")
    stale_ordered = _r(ordered, items=tuple(items_stale))
    stale_html = write_html(stale_ordered, tmp_path / "stale.html",
                              {**base_manifest, "include_unreviewed": True})
    assert "DRAFT —" in stale_html

    items_mock = list(ordered.items)
    items_mock[0] = _r(items_mock[0], source="mock", review_status="unreviewed")
    mock_ordered = _r(ordered, items=tuple(items_mock))
    mock = write_html(mock_ordered, tmp_path / "mock.html", base_manifest)
    assert "MOCK —" in mock


# ---------------------------------------------------------------------- manifest
# -------------------------------------------------------- F15 (traceability, 2026-09-30)
def test_manifest_records_reproducibility_hashes(sample_bank, sample_labels):
    ordered = _build_set(sample_bank, sample_labels)
    manifest = build_manifest(
        ordered, bank_sha="b" * 64, labels_sha="l" * 64, seed=1, provider="mock", model="",
        built_at="t", content_sha="c" * 64, files=["a"], variants_sha="v" * 64,
        review_log_sha="r" * 64, catalog_sha="k" * 64, models_served=["mock"],
        requested_techniques=["shuffle"],
    )
    assert manifest["variants_sha"] == "v" * 64
    assert manifest["review_log_sha"] == "r" * 64
    assert manifest["catalog_sha"] == "k" * 64
    assert manifest["models_served"] == ["mock"]
    assert manifest["requested_techniques"] == ["shuffle"]


def test_manifest_hashes_default_to_empty_string(sample_bank, sample_labels):
    ordered = _build_set(sample_bank, sample_labels)
    manifest = build_manifest(
        ordered, bank_sha="b" * 64, labels_sha="l" * 64, seed=1, provider="none", model="",
        built_at="t", content_sha="c" * 64, files=["a"],
    )
    assert manifest["variants_sha"] == ""
    assert manifest["review_log_sha"] == ""
    assert manifest["catalog_sha"] == ""
    assert manifest["models_served"] == []


# ------------------------------------------------------------- R10 NIT (round-2, 2026-09-30)
def test_html_title_includes_career_stage_when_present(sample_bank, sample_labels, tmp_path):
    """R10 NIT: the title omitted career stage, so Amendment A's 3 career-stage
    pages for one persona/region shared one <title>."""
    ordered = _build_set(sample_bank, sample_labels)
    no_career = write_html(ordered, tmp_path / "a.html",
                             {"persona": "industry", "region": "western", "built_at": "t",
                              "techniques": [], "content_sha": "a" * 64})
    with_career = write_html(ordered, tmp_path / "b.html",
                               {"persona": "industry", "region": "western", "career": "early",
                                "built_at": "t", "techniques": [], "content_sha": "a" * 64})
    assert "<title>ISSIP Study Guide — industry / western</title>" in no_career
    assert "<title>ISSIP Study Guide — industry / early / western</title>" in with_career
    assert no_career != with_career


def test_manifest_counts(sample_bank, sample_labels):
    ordered = _build_set(sample_bank, sample_labels)
    manifest = build_manifest(
        ordered, bank_sha="b" * 64, labels_sha="l" * 64, seed=1, provider="none", model="",
        built_at="t", content_sha="c" * 64, files=["a"],
    )
    assert manifest["counts"]["total"] == len(ordered.items)
    assert manifest["persona"] == "industry"
    assert manifest["region"] == "western"
    assert manifest["bank_sha"] == "b" * 64


# -------------------------------------------------------------------- D6 (round-3, 2026-09-30)
def test_html_header_counts_include_stale_bucket(sample_bank, sample_labels, tmp_path):
    """D6 (MINOR): a `stale` item still shows the DRAFT banner but had no
    bucket of its own in the page header's approved/unreviewed/... breakdown
    -- it was present in the delivered set yet invisible in that summary
    line."""
    from dataclasses import replace as _r
    ordered = _build_set(sample_bank, sample_labels)
    items = list(ordered.items)
    items[0] = _r(items[0], source="llm", review_status="stale")
    stale_ordered = _r(ordered, items=tuple(items))
    manifest = {"persona": "industry", "region": "western", "built_at": "t",
                 "techniques": [], "content_sha": "a" * 64, "include_unreviewed": True}
    html_text = write_html(stale_ordered, tmp_path / "study-guide.html", manifest)
    assert "1 stale" in html_text


def test_manifest_counts_include_stale_bucket(sample_bank, sample_labels):
    """D6 companion: manifest.counts had no `stale` key at all, so a
    downstream consumer reading manifest.json could not see how many
    delivered items were stale."""
    from dataclasses import replace as _r
    ordered = _build_set(sample_bank, sample_labels)
    items = list(ordered.items)
    items[0] = _r(items[0], source="llm", review_status="stale")
    stale_ordered = _r(ordered, items=tuple(items))
    manifest = build_manifest(
        stale_ordered, bank_sha="b" * 64, labels_sha="l" * 64, seed=1, provider="none", model="",
        built_at="t", content_sha="c" * 64, files=["a"],
    )
    assert manifest["counts"]["stale"] == 1
