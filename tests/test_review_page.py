# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) - beta prototype.
# AI-generated: written with Claude (Anthropic; Claude Sonnet 5.5, a workflow subagent, via Claude
# Code) on 2026-10-28 at the direction of Guilherme Franca (Treasurer). See AI-USE.md for the
# attribution record and the course GenAI-policy note. Synthetic data only: no ISSIP question
# text appears anywhere in this file.
"""The draft-2 review page -> variant records -> repo review log path.

personalize.review (page_item_sha ... draft2_kpi_keys) and personalize.cli (import-review-page,
convert-review-export, kpi --draft2-keys), plus the two places that read what it writes
(personalize.checks R-08/R-21 and the variants join in personalize.techniques). Everything below
runs on a small invented page: five questions of the four kinds the real page has (scenario,
fixed, regional, regional-maybe), two sector-stage combinations instead of nine, a few regions.
The rules R1-R8 these tests pin are written out at the top of the importer/converter section of
personalize/review.py. Revised 2026-10-28 (fix round): partial reviewers, conflicts that leave no
log row, placeholder reviewers, order-free supersession, --not-before, --strict. Revised
2026-10-29 (second fix round): records every voice blocks are not withheld (one merged row; a
lone blocking part blocks the records that embed it), the order of `superseded`, the page-sha
check for an edited-and-restamped record, the CLI's output-path checks, the R-08 title. Revised
2026-10-30 (third fix round): the import manifest (draft2-manifest.json) and what it catches that the
page sha cannot (a swapped correct answer), flagged approvals, --export as --out/--summary, the R-21
title, non-ISO dates, NFKC reviewer names. Revised 2026-10-30 (evening): a row rejected as a flagged
approval is a shadow blocking voice (rule R6, the conservative choice) that still withholds a clean
approval; a record whose only change is its component_shas field. Revised 2026-11-03 (Claude Sonnet
5.5, a subagent): the composite items of the 2026-11-03 page (axis "region+sector-stage", sha
"<regional sha>+<lead-in sha>", rule R9) at the end of the file, and one test that pins the manifest of
a page without composites to what the importer wrote before they existed.
"""
import copy
import csv
import hashlib
import io
import itertools
import json
import random
import re
import sys
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import pytest

from personalize.bank import load_bank
from personalize.checks import run_checks
from personalize.cli import main
from personalize.review import (
    COMPOSITE_AXIS, DRAFT2_MANIFEST_NAME, LOG_COLUMNS, PAGE_AXES, PAGE_EXPORT_COLUMNS, PERSONA_KEYS,
    REGION_KEYS, ReviewPageError, _compose_blocking_row, _item_registry, _norm_reviewer,
    build_draft2_manifest, build_draft2_records, composite_instances, composite_sha_halves,
    convert_page_export, draft2_kpi_keys, edit_check,
    extract_page_data, kpi, manifest_departures, manifest_missing, match_served_instances,
    orphaned_draft2_files, page_item_sha, primary_text_matches_page_sha, qhashes_from_bank,
    qhashes_from_branches, read_draft2_manifest, read_log, read_page_export, read_review_page,
    records_fingerprint, write_draft2_manifest, write_draft2_variants, write_review_log,
)
from personalize.survey import Placement
from personalize.techniques import BuildConfig, apply as apply_techniques
from personalize.variants import (
    compute_variant_sha, join_review_status, load_variants, resolve_review_status,
)

SAMPLE_BANK = str(Path(__file__).resolve().parent / "sample_bank.csv")
LETTERS = ("A", "B", "C", "D")
COMBOS = (("industry", "early"), ("academia", "late"))
BRANCH_REGIONS = ("east-asia", "south-america", "south-asia", "western")


# ------------------------------------------------------------------ an invented page
def _options(tag, edited=None):
    options = {L: f"Invented option {L} for {tag}." for L in LETTERS}
    options.update(edited or {})
    return options


def _item(axis, key, stem, options, **extra):
    item = {"axis": axis, "key": key, "stem": stem, "options": options, "grade": 8.0,
            "editedOptions": [], **extra}
    item["sha"] = page_item_sha(stem, options)
    return item


def _lead_ins(tag, plain_stem, plain_options):
    items = []
    for sector, stage in COMBOS:
        lead = f"You are in {sector} at the {stage} stage of an invented career ({tag})."
        items.append(_item("sector-stage-leadin", f"{sector}-{stage}", f"{lead} {plain_stem}",
                           plain_options, sector=sector, stage=stage, setting=f"Invented {sector}",
                           leadIn=lead))
    return items


def _plain_item(plain_stem, plain_options):
    return _item("plain-language", "plain", plain_stem, plain_options,
                 label="Plain-language rewrite", setting="Every set", plainBase=True)


def _region_item(region, stem, options):
    return _item("region", region, stem, options, region=region, setting="Invented place",
                 regionName=region.title(), note=f"Invented regional note for {region}.")


def _keep_original(region):
    return {"region": region, "regionName": region.title(), "setting": "-", "keepOriginal": True,
            "note": "Invented reason to keep the plain rewrite."}


def _question(qid, kind, dimension, answer, plain_stem, variants, batch=1):
    plain = {"stem": plain_stem, "options": _options(f"{qid} plain"),
             "hint": f"Invented hint for {qid}. See: https://example.invalid/{qid.lower()}",
             "grade": 8.0, "stemRewritten": True}
    return {"id": qid, "dimension": dimension, "kind": kind, "skill": "Invented skill",
            "answer": answer, "batch": batch,
            "issip": {"stem": f"Invented original stem for {qid}.",
                      "options": _options(f"{qid} original"), "hint": "Invented original hint.",
                      "grade": 12.0},
            "plain": plain, "variants": variants, "flag": ""}


def fake_page_data():
    """Five questions: Q001 scenario (a version per combination, one with an edited
    distractor), Q006 fixed (plain rewrite + lead-ins), Q003 regional (lead-ins + two regional
    versions, NO plain rewrite), Q004 regional-maybe (plain + lead-ins + one regional version),
    Q005 fixed. 16 reviewable items; the qids line up with tests/sample_bank.csv."""
    data = []
    versions = []
    for sector, stage in COMBOS:
        edited = {"C": f"Invented sector-specific distractor for {sector}."} if sector == "academia" else {}
        versions.append(_item(
            "sector-stage", f"{sector}-{stage}",
            f"Invented scenario stem for Q001, {sector}, {stage} stage.",
            _options("Q001 plain", edited), sector=sector, stage=stage,
            setting="Invented setting", editedOptions=sorted(edited)))
    data.append(_question("Q001", "scenario", "disciplines", "B", "Invented plain stem for Q001.",
                          versions))

    stem6 = "Invented café question for Q006."
    opts6 = _options("Q006 plain")
    data.append(_question("Q006", "fixed", "systems", "C", stem6,
                          [_plain_item(stem6, opts6)] + _lead_ins("Q006", stem6, opts6)))

    stem3 = "Invented original stem for Q003, kept as the plain text."
    opts3 = _options("Q003 plain")
    data.append(_question("Q003", "regional", "cultures", "A", stem3, _lead_ins("Q003", stem3, opts3) + [
        _region_item("east-asia", "Invented east-asia stem for Q003.",
                     _options("Q003 plain", {"D": "Invented east-asia distractor."})),
        _region_item("south-america", "Invented south-america stem for Q003.", opts3),
        _keep_original("western"),
    ], batch=2))

    stem4 = "Invented plain stem for Q004."
    opts4 = _options("Q004 plain")
    data.append(_question("Q004", "regional-maybe", "cultures", "D", stem4,
                          [_plain_item(stem4, opts4)] + _lead_ins("Q004", stem4, opts4) + [
        _keep_original("east-asia"),
        _region_item("south-asia", "Invented south-asia stem for Q004.", opts4),
    ], batch=2))

    stem5 = "Invented plain stem for Q005."
    opts5 = _options("Q005 plain")
    data.append(_question("Q005", "fixed", "cultures", "B", stem5,
                          [_plain_item(stem5, opts5)] + _lead_ins("Q005", stem5, opts5), batch=3))
    return data


def fake_page_html(data):
    return ("<!doctype html><title>Invented review page</title><script>\n"
            "const DATA = " + json.dumps(data, ensure_ascii=False) + ";\n"
            'const OWNER = {1:"A", 2:"B", 3:"C", 4:"D"};\n</script>\n')


def fake_branches(data, qhashes):
    """What the survey site would serve for the invented page: the same pick rules the real
    exporter (make_branches.pick) uses, written out again here. -> {branch_id: file dict}."""
    files = {}
    for sector, stage in COMBOS:
        for region in BRANCH_REGIONS:
            questions = []
            for q in data:
                items = [v for v in q["variants"] if not v.get("keepOriginal")]
                lead = next((v for v in items if v["axis"] == "sector-stage-leadin"
                             and v["key"] == f"{sector}-{stage}"), None)
                if q["kind"] == "scenario":
                    v = next(v for v in items if v["key"] == f"{sector}-{stage}")
                    source, stem, options, sha = "variant-sector-stage", v["stem"], v["options"], v["sha"]
                else:
                    reg = next((v for v in items if v["axis"] == "region" and v["key"] == region), None)
                    if reg:
                        source, sha = "variant-region+leadin", reg["sha"] + "+" + lead["sha"]
                        stem, options = lead["leadIn"] + " " + reg["stem"], reg["options"]
                    else:
                        source, stem, options, sha = "variant-leadin", lead["stem"], lead["options"], lead["sha"]
                questions.append({
                    "id": q["id"], "dimension": q["dimension"], "subtopic": "Invented", "stem": stem,
                    "options": options, "answer": q["answer"], "explanation": q["plain"]["hint"],
                    "resource_url": "", "source": source, "review_status": "unreviewed",
                    "qhash": qhashes[q["id"]], "variant_sha": sha})
            branch_id = f"{sector}_{stage}_{region}"
            files[branch_id] = {"branch_id": branch_id, "persona": sector, "career_stage": stage,
                                "region": region, "version": "draft-2", "questions": questions}
    return files


def write_branches(directory, files):
    directory.mkdir(parents=True, exist_ok=True)
    for branch_id, content in files.items():
        (directory / f"{branch_id}.json").write_text(
            json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8")


def item_index(data):
    """(qid, page axis, page key) -> the item's page sha, for every reviewable item."""
    return {(q["id"], v["axis"], v["key"]): v["sha"] for q in data for v in q["variants"]
            if not v.get("keepOriginal")}


def export_row(items, item_key, **overrides):
    qid, axis, key = item_key
    row = {"batch_id": "1", "qid": qid, "axis": axis, "key": key, "provenance_id": "",
           "variant_sha": items[item_key], "reviewer": "Rev One", "date": "2026-10-28",
           "outcome": "approved", "competency_changed": "no", "answer_changed": "no", "notes": ""}
    row.update(overrides)
    return row


def write_export(path, rows, *, bom=True, eol="\r\n"):
    """A CSV the way the page's csv() writes it: CRLF, a field quoted when it holds a comma,
    a quote or a newline, and (in a plain browser) a UTF-8 BOM."""
    def q(value):
        value = str(value)
        return '"' + value.replace('"', '""') + '"' if any(c in value for c in ',"\n') else value
    lines = [",".join(PAGE_EXPORT_COLUMNS)] + [
        ",".join(q(r.get(c, "")) for c in PAGE_EXPORT_COLUMNS) for r in rows]
    path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + (eol.join(lines) + eol).encode("utf-8"))


def approve_all(items, **overrides):
    return [export_row(items, k, **overrides) for k in sorted(items)]


@pytest.fixture
def page(tmp_path):
    """The invented page imported into tmp_path/variants, qhashes from the sample bank."""
    data = fake_page_data()
    html = tmp_path / "page.html"
    html.write_text(fake_page_html(data), encoding="utf-8")
    qhashes = qhashes_from_bank(load_bank(SAMPLE_BANK))
    records = build_draft2_records(read_review_page(html), qhashes)
    variants_dir = tmp_path / "variants"
    write_draft2_variants(records, variants_dir)
    return SimpleNamespace(
        data=data, html=html, records=records, variants_dir=variants_dir, qhashes=qhashes,
        variants=load_variants(variants_dir), items=item_index(data),
        by_qid={q["id"]: q for q in data}, tmp=tmp_path)


def converted(page, rows, **kwargs):
    return convert_page_export(rows, page.variants, **kwargs)


# ====================================================================== the page sha (rule R3)
def test_page_item_sha_formula_on_a_known_fixture():
    stem = "Café stem one"
    options = {"A": "alpha", "B": "beta", "C": "gamma", "D": "delta"}
    literal = '{"options": {"A": "alpha", "B": "beta", "C": "gamma", "D": "delta"}, "stem": "Café stem one"}'
    assert page_item_sha(stem, options) == hashlib.sha256(literal.encode("utf-8")).hexdigest()[:16]
    assert page_item_sha(stem, options) == "a08f578cc0ebffcd"  # pinned
    # key order of the options dict does not matter (sort_keys) ...
    assert page_item_sha(stem, dict(reversed(list(options.items())))) == "a08f578cc0ebffcd"
    # ... non-ASCII is kept as is (ensure_ascii=False) and the separators are the defaults:
    ascii_escaped = hashlib.sha256(json.dumps({"stem": stem, "options": options}, sort_keys=True)
                                   .encode("utf-8")).hexdigest()[:16]
    compact = hashlib.sha256(json.dumps({"stem": stem, "options": options}, sort_keys=True,
                                        ensure_ascii=False, separators=(",", ":"))
                             .encode("utf-8")).hexdigest()[:16]
    assert ascii_escaped == "65d05e63cdf3031c" and compact == "5b584992d517aa63"
    assert len({page_item_sha(stem, options), ascii_escaped, compact}) == 3
    # it covers the stem and every option
    assert page_item_sha(stem + ".", options) != page_item_sha(stem, options)
    assert page_item_sha(stem, {**options, "D": "deltas"}) != page_item_sha(stem, options)
    assert len(page_item_sha(stem, options)) == 16


def test_every_item_of_the_invented_page_carries_the_formula_sha():
    for q in fake_page_data():
        for v in q["variants"]:
            if not v.get("keepOriginal"):
                assert v["sha"] == page_item_sha(v["stem"], v["options"])


# ============================================================== reading the page's DATA
def test_extract_page_data_reads_the_const_data_array():
    data = fake_page_data()
    assert extract_page_data(fake_page_html(data)) == data
    assert extract_page_data(fake_page_html(data).replace("const DATA = ", "const  DATA=")) == data


def test_extract_page_data_refuses_the_unfilled_template_and_duplicates():
    with pytest.raises(ReviewPageError, match="unfilled template"):
        extract_page_data("<script>const DATA = /*DATA*/;</script>")
    with pytest.raises(ReviewPageError, match="exactly one"):
        extract_page_data("<script>nothing here</script>")
    html = fake_page_html(fake_page_data())
    with pytest.raises(ReviewPageError, match="exactly one"):
        extract_page_data(html + html)
    with pytest.raises(ReviewPageError, match="non-empty list"):
        extract_page_data("<script>const DATA = [];</script>")


def test_read_review_page_tolerates_a_bom_and_refuses_non_utf8(tmp_path):
    data = fake_page_data()
    bom_page = tmp_path / "bom.html"
    bom_page.write_bytes(b"\xef\xbb\xbf" + fake_page_html(data).encode("utf-8"))
    assert read_review_page(bom_page) == data
    bad = tmp_path / "bad.html"
    bad.write_bytes(b"const DATA = [\xff\xfe]")
    with pytest.raises(ReviewPageError, match="not UTF-8"):
        read_review_page(bad)
    with pytest.raises(ReviewPageError, match="cannot read"):
        read_review_page(tmp_path / "missing.html")


# ================================================================ import: keys (rule R1)
def test_import_key_mapping(page):
    expected = {
        ("Q001", "persona", "industry-early"), ("Q001", "persona", "academia-late"),
        ("Q006", "persona", "industry-early"), ("Q006", "persona", "academia-late"),
        ("Q006", "plain", "plain"),
        ("Q003", "persona", "industry-early"), ("Q003", "persona", "academia-late"),
        ("Q003", "region", "east_asia"), ("Q003", "region", "south_america"),
        ("Q004", "persona", "industry-early"), ("Q004", "persona", "academia-late"),
        ("Q004", "plain", "plain"), ("Q004", "region", "south_asia"),
        ("Q005", "persona", "industry-early"), ("Q005", "persona", "academia-late"),
        ("Q005", "plain", "plain"),
    }
    assert set(page.records) == expected
    assert len(page.records) == len(page.items) == 16  # one record per reviewable item
    for (qid, axis, key), rec in page.records.items():
        assert (rec["qid"], rec["axis"], rec["key"]) == (qid, axis, key)
        if axis == "region":
            assert key in REGION_KEYS  # underscores, so it matches REGION_KEYS
        if axis == "persona":
            sector, _, stage = key.partition("-")
            assert sector in PERSONA_KEYS and stage in ("early", "mid", "late")


def test_import_ignores_keep_original_entries(page):
    assert ("Q003", "region", "western") not in page.records
    assert ("Q004", "region", "east_asia") not in page.records


def test_a_keep_original_entry_is_ignored_even_when_it_carries_an_axis_and_a_key():
    # The invented fixture's keepOriginal entries carry no axis. One that does (an axis, a key, text
    # and a sha, as if it were an item) is still not reviewable, and is dropped BEFORE anything is
    # validated: even an axis the page does not know raises nothing on an entry that is ignored.
    data = fake_page_data()
    q3 = next(q for q in data if q["id"] == "Q003")
    keep = next(v for v in q3["variants"] if v.get("keepOriginal"))
    keep.update(axis="region", key="western", stem="Invented western stem for Q003.",
                options=_options("Q003 western"))
    keep["sha"] = page_item_sha(keep["stem"], keep["options"])
    records = build_draft2_records(data, {})
    assert ("Q003", "region", "western") not in records and len(records) == 16
    keep["axis"] = "bogus-axis"
    assert len(build_draft2_records(data, {})) == 16
    keep.pop("sha")
    keep.pop("options")
    assert len(build_draft2_records(data, {})) == 16
    # the control: the same entry without the keepOriginal mark IS an item, so the filter is what
    # leaves it out
    keep.update(axis="region", options=_options("Q003 western"))
    keep["sha"] = page_item_sha(keep["stem"], keep["options"])
    del keep["keepOriginal"]
    records = build_draft2_records(data, {})
    assert ("Q003", "region", "western") in records and len(records) == 17


# ===================================================== import: served text and identity (R2, R3)
def test_import_scenario_record_is_the_version_itself(page):
    q = page.by_qid["Q001"]
    version = next(v for v in q["variants"] if v["key"] == "academia-late")
    rec = page.records[("Q001", "persona", "academia-late")]
    assert rec["stem"] == version["stem"]
    assert rec["correct"] == version["options"]["B"]  # the text of the answer letter
    assert rec["distractors"] == [version["options"][L] for L in "ACD"]  # the other three, in letter order
    assert rec["distractors"][1] == "Invented sector-specific distractor for academia."  # an edited option stays
    assert rec["hint"] == q["plain"]["hint"]
    assert rec["provenance_id"] == "draft2:" + version["sha"]
    assert rec["component_shas"] == [version["sha"]]
    assert rec["components"] == [{"axis": "sector-stage", "key": "academia-late", "sha": version["sha"]}]


def test_import_lead_in_record_is_lead_in_plus_plain_stem(page):
    q = page.by_qid["Q006"]
    lead = next(v for v in q["variants"] if v["key"] == "industry-early")
    plain = next(v for v in q["variants"] if v["axis"] == "plain-language")
    rec = page.records[("Q006", "persona", "industry-early")]
    assert rec["stem"] == lead["leadIn"] + " " + plain["stem"] == lead["stem"]
    assert rec["correct"] == plain["options"]["C"]
    assert rec["distractors"] == [plain["options"][L] for L in "ABD"]
    assert rec["hint"] == q["plain"]["hint"]
    # identity is the LEAD-IN item's sha; the plain item is a second component
    assert rec["provenance_id"] == "draft2:" + lead["sha"]
    assert rec["component_shas"] == [lead["sha"], plain["sha"]]
    assert [c["axis"] for c in rec["components"]] == ["sector-stage-leadin", "plain-language"]


def test_import_lead_in_record_without_a_plain_item_depends_on_the_lead_in_alone(page):
    q = page.by_qid["Q003"]
    assert not any(v.get("axis") == "plain-language" for v in q["variants"])
    lead = next(v for v in q["variants"] if v["key"] == "academia-late")
    rec = page.records[("Q003", "persona", "academia-late")]
    assert rec["stem"] == lead["leadIn"] + " " + q["plain"]["stem"]
    assert rec["correct"] == q["plain"]["options"]["A"]
    assert rec["component_shas"] == [lead["sha"]]
    assert rec["provenance_id"] == "draft2:" + lead["sha"]


def test_import_plain_and_region_records(page):
    plain_item = next(v for v in page.by_qid["Q004"]["variants"] if v["axis"] == "plain-language")
    plain = page.records[("Q004", "plain", "plain")]
    assert plain["stem"] == plain_item["stem"]
    assert plain["correct"] == plain_item["options"]["D"]
    assert plain["component_shas"] == [plain_item["sha"]]
    region_item = next(v for v in page.by_qid["Q003"]["variants"] if v["key"] == "east-asia")
    region = page.records[("Q003", "region", "east_asia")]
    assert region["stem"] == region_item["stem"]  # the regional text alone ...
    assert "invented career" not in region["stem"]  # ... no lead-in in front of it
    assert region["distractors"][2] == "Invented east-asia distractor."
    assert region["hint"] == page.by_qid["Q003"]["plain"]["hint"]
    assert region["provenance_id"] == "draft2:" + region_item["sha"]
    assert region["change_note"] == "Invented regional note for east-asia."


def test_import_record_fields(page):
    for key, rec in page.records.items():
        assert rec["source"] == "draft2-page"
        assert rec["review_status"] == "unreviewed"
        assert rec["refused"] is False
        assert rec["competency_unchanged"] is None and rec["correct_answer_unchanged"] is None
        assert len(rec["distractors"]) == 3 and rec["correct"] not in rec["distractors"]
        assert rec["variant_sha"] == compute_variant_sha(rec)
        assert len(rec["variant_sha"]) == 64
        assert rec["provenance_id"] == "draft2:" + rec["component_shas"][0]
        assert rec["qhash"] == page.qhashes[key[0]]  # from the bank


def test_import_qhash_is_empty_without_a_source():
    records = build_draft2_records(fake_page_data())
    assert {r["qhash"] for r in records.values()} == {""}
    partial = build_draft2_records(fake_page_data(), {"Q001": "abc"})
    assert partial[("Q001", "persona", "industry-early")]["qhash"] == "abc"
    assert partial[("Q006", "plain", "plain")]["qhash"] == ""


def test_import_round_trips_through_load_variants(page):
    assert set(page.variants) == set(page.records)
    for key, rec in page.variants.items():
        assert rec["review_status"] == "unreviewed"  # load_variants' clamp leaves it alone
        assert rec == page.records[key]
    assert (page.variants_dir / "persona" / "industry-early" / "Q001.json").is_file()
    assert (page.variants_dir / "region" / "east_asia" / "Q003.json").is_file()
    assert (page.variants_dir / "plain" / "plain" / "Q006.json").is_file()


def test_import_is_idempotent(page):
    before = {p: p.read_bytes() for p in page.variants_dir.rglob("*.json")}
    write_draft2_variants(build_draft2_records(read_review_page(page.html), page.qhashes),
                          page.variants_dir)
    assert {p: p.read_bytes() for p in page.variants_dir.rglob("*.json")} == before


def test_files_of_an_earlier_import_are_reported_not_deleted(page):
    newer = build_draft2_records([q for q in fake_page_data() if q["id"] != "Q005"], page.qhashes)
    write_draft2_variants(newer, page.variants_dir)  # a newer page that dropped Q005, imported in place
    orphans = orphaned_draft2_files(newer, page.variants_dir)
    assert sorted((p.parent.parent.name, p.parent.name, p.stem) for p in orphans) == [
        ("persona", "academia-late", "Q005"), ("persona", "industry-early", "Q005"), ("plain", "plain", "Q005")]
    assert all(p.is_file() for p in orphans)  # nothing is deleted
    foreign = page.variants_dir / "persona" / "industry" / "Q009.json"
    foreign.parent.mkdir(parents=True)
    foreign.write_text(json.dumps({"qid": "Q009", "source": "llm"}), encoding="utf-8")
    (page.variants_dir / "persona" / "industry" / "broken.json").write_text("{not json", encoding="utf-8")
    assert orphaned_draft2_files(newer, page.variants_dir) == orphans  # only draft-2 imports count
    assert orphaned_draft2_files(page.records, page.variants_dir) == []  # against the full page: none


def test_records_fingerprint_tracks_the_text_the_page_sha_does_not_cover(page):
    fingerprint = records_fingerprint(page.variants)
    assert len(fingerprint) == 64
    assert records_fingerprint(dict(page.variants)) == fingerprint
    assert converted(page, [])[1]["records_fingerprint"] == fingerprint  # the summary repeats it
    # a hint change leaves every page sha alone (the sha covers stem and options only) ...
    key = ("Q001", "persona", "industry-early")
    reworded = {**page.variants, key: {**page.variants[key], "hint": "a different hint"}}
    assert reworded[key]["component_shas"] == page.variants[key]["component_shas"]
    # ... but not the fingerprint
    assert records_fingerprint(reworded) != fingerprint
    # records that are not draft-2 imports do not count
    plus_other = {**page.variants, ("Q001", "persona", "industry"): {"source": "llm", "stem": "s"}}
    assert records_fingerprint(plus_other) == fingerprint


# ======================================================================= import: strictness
def _mutated(mutate):
    data = fake_page_data()
    mutate(data)
    return data


def test_import_refuses_an_item_whose_sha_is_not_the_formula():
    def mutate(data):
        data[0]["variants"][0]["sha"] = "0" * 16
    with pytest.raises(ReviewPageError, match="not built the way the importer knows"):
        build_draft2_records(_mutated(mutate))


def test_import_refuses_text_edited_without_its_sha():
    def mutate(data):
        data[0]["variants"][0]["stem"] += " edited"
    with pytest.raises(ReviewPageError, match="page_item_sha"):
        build_draft2_records(_mutated(mutate))


def test_import_refuses_a_lead_in_that_is_not_lead_in_plus_plain_stem():
    def mutate(data):
        lead = next(v for v in data[1]["variants"] if v["axis"] == "sector-stage-leadin")
        lead["stem"] = "Something else entirely."
        lead["sha"] = page_item_sha(lead["stem"], lead["options"])
    with pytest.raises(ReviewPageError, match="rule R2"):
        build_draft2_records(_mutated(mutate))


def test_import_refuses_keys_the_rules_do_not_map():
    def bad_region(data):
        reg = next(v for v in data[2]["variants"] if v.get("axis") == "region")
        reg["key"] = "atlantis"
    with pytest.raises(ReviewPageError, match="not in"):
        build_draft2_records(_mutated(bad_region))

    def bad_sector(data):
        version = data[0]["variants"][0]
        version["key"] = "retail-early"
    with pytest.raises(ReviewPageError, match="not '<sector>-<stage>'"):
        build_draft2_records(_mutated(bad_sector))

    def bad_axis(data):
        data[0]["variants"][0]["axis"] = "mystery"
    with pytest.raises(ReviewPageError, match="unknown page axis"):
        build_draft2_records(_mutated(bad_axis))


@pytest.mark.parametrize("axis, question_index", [("sector-stage", 0), ("sector-stage-leadin", 1)])
@pytest.mark.parametrize("key", ["industry-senior", "industry-", "industry", "industry-early-x",
                                 "academia-Late", "-early", "industry--early"])
def test_import_refuses_a_persona_key_whose_stage_is_not_early_mid_or_late(axis, question_index, key):
    # The sector half is checked against the three sectors, and so is the stage half against the
    # three stages: a key like "industry-senior" would otherwise land in a record that no build
    # and no kpi key set will ever look for. Both persona axes go through the same check.
    def mutate(data):
        next(v for v in data[question_index]["variants"] if v["axis"] == axis)["key"] = key
    with pytest.raises(ReviewPageError, match="not '<sector>-<stage>'"):
        build_draft2_records(_mutated(mutate))


@pytest.mark.parametrize("sector", PERSONA_KEYS)
@pytest.mark.parametrize("stage", ("early", "mid", "late"))
def test_import_accepts_every_sector_and_stage_the_page_uses(sector, stage):
    def mutate(data):
        data[0]["variants"] = data[0]["variants"][:1]
        data[0]["variants"][0]["key"] = f"{sector}-{stage}"
    assert ("Q001", "persona", f"{sector}-{stage}") in build_draft2_records(_mutated(mutate))


def test_import_refuses_a_lead_in_whose_options_differ_from_the_plain_options():
    # The item is internally consistent (its own sha is recomputed) and its stem is exactly
    # lead-in + plain stem; only an option differs from the plain rewrite's. A record built from it
    # would not be the served text rule R2 describes, so the import must refuse it.
    def edit_option(question_index):
        def mutate(data):
            lead = next(v for v in data[question_index]["variants"] if v["axis"] == "sector-stage-leadin")
            lead["options"] = {**lead["options"], "D": "An option the plain rewrite does not have."}
            lead["sha"] = page_item_sha(lead["stem"], lead["options"])
        return mutate
    with pytest.raises(ReviewPageError, match="rule R2"):  # Q006 has a plain-language item: compared with it
        build_draft2_records(_mutated(edit_option(1)))
    with pytest.raises(ReviewPageError, match="rule R2"):  # Q003 has none: compared with the question's own
        build_draft2_records(_mutated(edit_option(2)))

    def swap_two_letters(data):  # the same texts under other letters are not the plain options either
        lead = next(v for v in data[1]["variants"] if v["axis"] == "sector-stage-leadin")
        o = lead["options"]
        lead["options"] = {**o, "A": o["B"], "B": o["A"]}
        lead["sha"] = page_item_sha(lead["stem"], lead["options"])
    with pytest.raises(ReviewPageError, match="rule R2"):
        build_draft2_records(_mutated(swap_two_letters))
    build_draft2_records(fake_page_data())  # the unmodified page imports


def test_import_refuses_structural_collisions():
    def both(data):  # a question with sector-stage versions AND lead-ins
        data[0]["variants"].append(next(v for v in data[1]["variants"]
                                        if v["axis"] == "sector-stage-leadin"))
    with pytest.raises(ReviewPageError, match="both sector-stage versions and lead-ins"):
        build_draft2_records(_mutated(both))

    def twice(data):
        data.append(copy.deepcopy(data[0]))
    with pytest.raises(ReviewPageError, match="appears twice"):
        build_draft2_records(_mutated(twice))

    def two_plain(data):
        data[1]["variants"].append(copy.deepcopy(data[1]["variants"][0]))
    with pytest.raises(ReviewPageError, match="more than one plain-language"):
        build_draft2_records(_mutated(two_plain))

    def bad_options(data):
        v = data[0]["variants"][0]
        v["options"] = {"A": "x", "B": "y"}
    with pytest.raises(ReviewPageError, match="four strings A-D"):
        build_draft2_records(_mutated(bad_options))

    def no_hint(data):
        data[0]["plain"].pop("hint")
    with pytest.raises(ReviewPageError, match="plain.hint"):
        build_draft2_records(_mutated(no_hint))
    with pytest.raises(ReviewPageError, match="no reviewable items"):
        build_draft2_records([_question("Q001", "scenario", "disciplines", "B", "x",
                                        [_keep_original("western")])])


def test_write_refuses_to_replace_files_that_are_not_draft2_imports(tmp_path):
    records = build_draft2_records(fake_page_data())
    target = tmp_path / "variants" / "region" / "east_asia" / "Q003.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps({"qid": "Q003", "source": "llm", "stem": "generated"}), encoding="utf-8")
    with pytest.raises(ReviewPageError, match="not draft-2 imports"):
        write_draft2_variants(records, tmp_path / "variants")
    assert json.loads(target.read_text(encoding="utf-8"))["stem"] == "generated"
    assert not (tmp_path / "variants" / "persona").exists()  # nothing was written
    assert write_draft2_variants(records, tmp_path / "variants", overwrite=True) == 16
    assert json.loads(target.read_text(encoding="utf-8"))["source"] == "draft2-page"


def test_qhashes_from_bank_and_branches(tmp_path):
    bank = load_bank(SAMPLE_BANK)
    assert qhashes_from_bank(bank)["Q001"] == bank.by_qid()["Q001"].qhash
    qhashes = qhashes_from_bank(bank)
    write_branches(tmp_path / "branches", fake_branches(fake_page_data(), qhashes))
    assert qhashes_from_branches(tmp_path / "branches") == {
        qid: qhashes[qid] for qid in ("Q001", "Q003", "Q004", "Q005", "Q006")}
    one = tmp_path / "branches" / "industry_early_western.json"
    content = json.loads(one.read_text(encoding="utf-8"))
    content["questions"][0]["qhash"] = "ffffffffffffffff"
    one.write_text(json.dumps(content), encoding="utf-8")
    with pytest.raises(ReviewPageError, match="qhash"):
        qhashes_from_branches(tmp_path / "branches")


# ================================================= served instances vs records (rule R7)
def test_every_non_composite_served_instance_equals_exactly_one_record(page, tmp_path):
    write_branches(tmp_path / "branches", fake_branches(page.data, page.qhashes))
    report = match_served_instances(page.variants, tmp_path / "branches")
    assert report["branch_files"] == 8 and report["instances"] == 40
    assert report["matched"] == 34
    assert (report["unmatched"], report["ambiguous"], report["identity_disagreements"]) == ([], [], [])
    assert len(report["unbound_composite"]) == 6
    assert report["composite_matching_a_record"] == []
    assert 34 + 6 == report["instances"]


def test_composites_are_reported_not_bound_and_match_the_records_view(page, tmp_path):
    write_branches(tmp_path / "branches", fake_branches(page.data, page.qhashes))
    served = match_served_instances(page.variants, tmp_path / "branches")["unbound_composite"]
    expected = sorted({"academia_late_east-asia", "academia_late_south-america",
                       "industry_early_east-asia", "industry_early_south-america"})
    assert sorted({e["branch_id"] for e in served if e["qid"] == "Q003"}) == expected
    assert sorted({e["branch_id"] for e in served if e["qid"] == "Q004"}) == [
        "academia_late_south-asia", "industry_early_south-asia"]
    # the same list, derived from the records alone
    derived = composite_instances(page.variants)
    assert derived == sorted(({"branch_id": e["branch_id"], "qid": e["qid"]} for e in served),
                             key=lambda e: (e["branch_id"], e["qid"]))
    assert all("+" in e["variant_sha"] for e in served)


def test_served_check_negative_controls(page, tmp_path):
    write_branches(tmp_path / "branches", fake_branches(page.data, page.qhashes))
    # a record whose hint no longer matches what is served: its four branches go unmatched
    edited = dict(page.variants)
    edited[("Q006", "persona", "industry-early")] = {
        **edited[("Q006", "persona", "industry-early")], "hint": "a different hint"}
    report = match_served_instances(edited, tmp_path / "branches")
    assert len(report["unmatched"]) == 4 and report["matched"] == 30
    assert {e["qid"] for e in report["unmatched"]} == {"Q006"}
    # two records with the same text: the instance is ambiguous, not silently matched
    twin = dict(page.variants)
    twin[("Q001", "persona", "zzz")] = dict(twin[("Q001", "persona", "industry-early")])
    report = match_served_instances(twin, tmp_path / "branches")
    assert len(report["ambiguous"]) == 4 and report["matched"] == 30
    # a record with the right text but another page sha: an identity disagreement
    reshaped = dict(page.variants)
    rec = dict(reshaped[("Q001", "persona", "industry-early")])
    rec["component_shas"] = ["0" * 16]
    reshaped[("Q001", "persona", "industry-early")] = rec
    report = match_served_instances(reshaped, tmp_path / "branches")
    assert len(report["identity_disagreements"]) == 4
    # a composite that equals a record's text would be a bug in the rule: it is flagged
    clone = dict(page.variants)
    comp = next(e for e in match_served_instances(page.variants, tmp_path / "branches")["unbound_composite"]
                if e["qid"] == "Q004")
    branch = json.loads((tmp_path / "branches" / f"{comp['branch_id']}.json").read_text(encoding="utf-8"))
    served = next(x for x in branch["questions"] if x["id"] == "Q004")
    clone[("Q004", "persona", "twin")] = {
        "source": "draft2-page", "stem": served["stem"], "correct": served["options"][served["answer"]],
        "distractors": [t for L, t in served["options"].items() if L != served["answer"]],
        "hint": served["explanation"], "qid": "Q004", "component_shas": ["1" * 16]}
    assert match_served_instances(clone, tmp_path / "branches")["composite_matching_a_record"]
    with pytest.raises(ReviewPageError, match="no branch files"):
        match_served_instances(page.variants, tmp_path / "empty")


# ===================================== convert: the happy path, end to end (rules R4, R5)
def test_converted_approvals_resolve_approved_end_to_end(page):
    log_rows, summary = converted(page, approve_all(page.items))
    assert summary["rows_read"] == summary["rows_accepted"] == 16 and summary["rows_rejected"] == 0
    assert summary["rows_converted"] == 16 and summary["records_pending"] == 0
    assert summary["conflict_count"] == 0
    log_path = page.tmp / "converted-log.csv"
    write_review_log(log_rows, log_path)

    log = read_log(log_path)
    variants = load_variants(page.variants_dir)
    assert len(log) == 16 and set(log) == set(variants)
    for key, row in log.items():
        assert resolve_review_status(row, variants[key]) == "approved", key
        assert row["batch_id"] == f"B-{key[0]}"
        assert row["provenance_id"] == variants[key]["provenance_id"]
        assert row["variant_sha"] == compute_variant_sha(variants[key]) and len(row["variant_sha"]) == 64
        assert (row["competency_changed"], row["answer_changed"]) == ("n", "n")
        assert row["reviewer"] == "Rev One" and row["date"] == "2026-10-28"
    joined = join_review_status(variants, log)
    assert {v["review_status"] for v in joined.values()} == {"approved"}
    assert not any(v.get("review_stale") for v in joined.values())
    with open(log_path, "r", encoding="utf-8", newline="") as fh:
        assert next(csv.reader(fh)) == list(LOG_COLUMNS)


def test_converted_rows_carry_exactly_the_log_columns(page):
    log_rows, _ = converted(page, approve_all(page.items))
    assert all(list(r) == list(LOG_COLUMNS) for r in log_rows)


def test_write_review_log_writes_crlf_exactly_and_round_trips_awkward_notes(tmp_path):
    # The file is opened without newline translation, so a line ends in "\r\n" and not, on Windows,
    # in "\r\r\n"; and a newline INSIDE a quoted note is written as the one "\n" it is.
    notes = 'says "no", then\nrecheck, please'

    def row(qid, note):
        return {"batch_id": f"B-{qid}", "qid": qid, "axis": "persona", "key": "industry-early",
                "provenance_id": "draft2:" + "a" * 16, "variant_sha": "b" * 64, "reviewer": "Ann+Bob",
                "date": "2026-10-28", "outcome": "rejected", "competency_changed": "n",
                "answer_changed": "y", "notes": note}
    path = tmp_path / "out" / "log.csv"
    write_review_log([row("Q001", notes), row("Q002", "plain")], path)
    data = path.read_bytes()
    assert b"\r\r\n" not in data
    assert data.startswith((",".join(LOG_COLUMNS) + "\r\n").encode("utf-8")) and data.endswith(b"\r\n")
    # three records (the header and two rows) end in CRLF; the only other newline is the quoted one
    assert data.count(b"\r\n") == 3 and data.count(b"\n") == 4
    log = read_log(path)
    assert log[("Q001", "persona", "industry-early")]["notes"] == notes
    assert log[("Q002", "persona", "industry-early")]["notes"] == "plain"
    assert log[("Q001", "persona", "industry-early")]["reviewer"] == "Ann+Bob"
    # an empty log is the header line alone
    empty = tmp_path / "empty.csv"
    write_review_log([], empty)
    assert empty.read_bytes() == (",".join(LOG_COLUMNS) + "\r\n").encode("utf-8")


def test_a_converted_row_goes_stale_when_the_record_text_changes(page):
    log_rows, _ = converted(page, approve_all(page.items))
    key = ("Q001", "persona", "industry-early")
    row = next(r for r in log_rows if (r["qid"], r["axis"], r["key"]) == key)
    changed = {**page.variants[key], "hint": "a regenerated hint"}
    assert resolve_review_status(row, page.variants[key]) == "approved"
    assert resolve_review_status(row, changed) == "stale"


def test_yes_and_no_become_y_and_n(page):
    k1, k2 = ("Q001", "sector-stage", "industry-early"), ("Q001", "sector-stage", "academia-late")
    rows = [export_row(page.items, k1, outcome="revise", competency_changed="yes", answer_changed="no"),
            export_row(page.items, k2, outcome="revise", competency_changed="no", answer_changed="yes")]
    log_rows, summary = converted(page, rows)
    by_key = {r["key"]: r for r in log_rows}
    assert (by_key["industry-early"]["competency_changed"], by_key["industry-early"]["answer_changed"]) == ("y", "n")
    assert (by_key["academia-late"]["competency_changed"], by_key["academia-late"]["answer_changed"]) == ("n", "y")
    assert {r["outcome"] for r in log_rows} == {"revise"} and summary["rows_rejected"] == 0


def test_values_are_normalised_but_not_guessed(page):
    k = ("Q001", "sector-stage", "industry-early")
    rows = [export_row(page.items, k, outcome=" Revise ", competency_changed="NO ", answer_changed="Yes",
                       reviewer="  Rev   One ", variant_sha=page.items[k].upper())]
    log_rows, summary = converted(page, rows)
    assert summary["rows_rejected"] == 0 and len(log_rows) == 1
    assert log_rows[0]["outcome"] == "revise"
    assert (log_rows[0]["competency_changed"], log_rows[0]["answer_changed"]) == ("n", "y")
    assert log_rows[0]["reviewer"] == "Rev One"
    # an APPROVAL that raises a flag is another matter: see test_a_flagged_approval_is_rejected...
    rows = [export_row(page.items, k, outcome=" Approved ", answer_changed="Yes")]
    assert converted(page, rows)[1]["rejected"][0]["reasons"] == ["flagged-approval"]


def test_the_pages_no_name_placeholders_are_rejected_not_merged(page):
    # "me" (an exporter with no name) and "A reviewer" (every other reviewer with no name) stand
    # for DIFFERENT people alike: a row that carries either is not named sign-off, and equal
    # names would be merged into one reviewer, so rule R8 rejects it.
    k1, k2, k3 = (("Q001", "sector-stage", "industry-early"), ("Q001", "sector-stage", "academia-late"),
                  ("Q006", "plain-language", "plain"))
    rows = [export_row(page.items, k1, reviewer="me"), export_row(page.items, k2, reviewer="A reviewer"),
            export_row(page.items, k3, reviewer="Rev One")]
    log_rows, summary = converted(page, rows)
    assert [(r["qid"], r["axis"], r["reviewer"]) for r in log_rows] == [("Q006", "plain", "Rev One")]
    assert summary["rows_rejected"] == 2 and summary["placeholder_reviewer_rows"] == 2
    assert [r["reasons"] for r in summary["rejected"]] == [["placeholder-reviewer"]] * 2
    assert "name" in summary["rejected"][0]["reason"]
    _, clean = converted(page, [export_row(page.items, k3)])
    assert clean["placeholder_reviewer_rows"] == 0 and clean["rows_rejected"] == 0
    # spelling and case variants of a placeholder are the same placeholder; a name that merely
    # contains one is a name
    spellings = [export_row(page.items, k1, reviewer=name) for name in ("ME", " Me ", "a   REVIEWER")]
    assert converted(page, spellings)[1]["placeholder_reviewer_rows"] == 3
    assert converted(page, [export_row(page.items, k1, reviewer="Mei")])[1]["rows_rejected"] == 0


def test_two_unnamed_people_are_never_merged_into_one_reviewer(page):
    # The page calls every reviewer it has no name for "A reviewer". Person 1 approves the
    # lead-in and rejects the plain rewrite; person 2 approves the plain rewrite a day later.
    # Merged by name they would become ONE reviewer: the rejection superseded and the two
    # approvals combined into an approved persona row. They are rejected instead: no row, no
    # supersession, no combination.
    rows = [export_row(page.items, LEAD, reviewer="A reviewer", outcome="approved"),
            export_row(page.items, PLAIN, reviewer="A reviewer", outcome="rejected",
                       answer_changed="yes", date="2026-10-27"),
            export_row(page.items, PLAIN, reviewer="A reviewer", outcome="approved", date="2026-10-28")]
    log_rows, summary = converted(page, rows)
    assert log_rows == [] and summary["rows_rejected"] == 3 and summary["rows_accepted"] == 0
    assert summary["superseded_rows"] == 0 and summary["conflict_count"] == 0
    assert LEAD_RECORD in {tuple(p) for p in summary["pending"]}


# ============================================================ convert: rejected rows (rule R4)
BAD_ROWS = [
    ({"variant_sha": "0" * 16}, "sha-mismatch"),
    ({"variant_sha": "not-hex"}, "bad-sha"),
    ({"variant_sha": ""}, "bad-sha"),
    ({"qid": "Q999"}, "unknown-item"),
    ({"axis": "sector-stage-leadin"}, "unknown-item"),
    ({"key": "industry-mid"}, "unknown-item"),
    ({"outcome": "maybe"}, "bad-outcome"),
    ({"outcome": ""}, "bad-outcome"),
    ({"competency_changed": "maybe"}, "bad-flag"),
    ({"answer_changed": ""}, "bad-flag"),
    ({"competency_changed": "y"}, "bad-flag"),
    ({"reviewer": "   "}, "missing-reviewer"),
    ({"date": "10/28/2026"}, "bad-date"),
    ({"date": "2026-02-30"}, "bad-date"),
]


@pytest.mark.parametrize("overrides, code", BAD_ROWS)
def test_a_bad_row_is_rejected_with_a_reason_and_never_converted(page, overrides, code):
    bad = ("Q001", "sector-stage", "industry-early")
    good = ("Q001", "sector-stage", "academia-late")
    rows = [export_row(page.items, bad, **overrides), export_row(page.items, good)]
    log_rows, summary = converted(page, rows)
    assert summary["rows_read"] == 2 and summary["rows_rejected"] == 1
    assert [r["key"] for r in log_rows] == ["academia-late"]  # only the good row became a log row
    rejection = summary["rejected"][0]
    assert code in rejection["reasons"] and rejection["reason"]
    assert rejection["qid"] == overrides.get("qid", "Q001")
    assert summary["rows_accepted"] == 1
    assert ("Q001", "persona", "industry-early") in {tuple(p) for p in summary["pending"]}


def test_a_sha_from_another_item_or_another_page_build_is_rejected(page):
    bad = ("Q001", "sector-stage", "industry-early")
    other = ("Q001", "sector-stage", "academia-late")
    rows = [export_row(page.items, bad, variant_sha=page.items[other])]
    log_rows, summary = converted(page, rows)
    assert log_rows == [] and summary["rejected"][0]["reasons"] == ["sha-mismatch"]
    # the same item, as a page rebuilt with different text would number it
    rebuilt = page_item_sha("Invented rebuilt stem.", _options("rebuilt"))
    log_rows, summary = converted(page, [export_row(page.items, bad, variant_sha=rebuilt)])
    assert log_rows == [] and summary["rejected"][0]["reasons"] == ["sha-mismatch"]


def test_one_bad_row_lists_every_problem(page):
    k = ("Q001", "sector-stage", "industry-early")
    _, summary = converted(page, [export_row(page.items, k, outcome="x", competency_changed="x",
                                             reviewer="", date="nope")])
    assert summary["rejected"][0]["reasons"] == ["bad-outcome", "bad-flag", "missing-reviewer", "bad-date"]


def test_a_blank_date_is_accepted(page):
    k = ("Q001", "sector-stage", "industry-early")
    log_rows, summary = converted(page, [export_row(page.items, k, date="")])
    assert summary["rows_rejected"] == 0 and log_rows[0]["date"] == ""
    assert summary["not_before"] is None  # no date check unless one is asked for


def test_not_before_rejects_decisions_made_before_the_page_build(page):
    # The page exports the item's CURRENT sha, not the sha of the text a click was made on, so a
    # sha match cannot show that a decision postdates a rebuild; the date of the build can.
    k1, k2, k3, k4 = (("Q001", "sector-stage", "industry-early"), ("Q001", "sector-stage", "academia-late"),
                      ("Q006", "plain-language", "plain"), ("Q004", "plain-language", "plain"))
    rows = [export_row(page.items, k1, date="2026-10-27"), export_row(page.items, k2, date="2026-10-28"),
            export_row(page.items, k3, date="2026-10-29"), export_row(page.items, k4, date="")]
    log_rows, summary = converted(page, rows, not_before="2026-10-28")
    assert sorted(r["key"] for r in log_rows) == ["academia-late", "plain"]  # k2 (the build day) and k3
    assert [(r["key"], r["reasons"]) for r in summary["rejected"]] == [
        ("industry-early", ["predates-page-build"]), ("plain", ["predates-page-build"])]
    assert "2026-10-27" in summary["rejected"][0]["reason"] and "no date" in summary["rejected"][1]["reason"]
    assert summary["not_before"] == "2026-10-28"
    # the default asks nothing about dates
    assert converted(page, rows)[1]["rows_rejected"] == 0
    # a malformed date, or one that is not a date, is an error and converts nothing
    for bad in ("28/10/2026", "2026-02-30", "yesterday", "", "20261028", "2026-W44-2", " 2026-10-28",
                "20261029", "2026-W44-4", "20260101"):
        with pytest.raises(ReviewPageError, match="not_before"):
            converted(page, rows, not_before=bad)
    with pytest.raises(ReviewPageError, match="not_before"):
        converted(page, rows, not_before=20261028)
    # an ill-formed row date is reported once, as bad-date, not as predating the build
    _, summary = converted(page, [export_row(page.items, k1, date="10/27/2026")], not_before="2026-10-28")
    assert summary["rejected"][0]["reasons"] == ["bad-date"]


@pytest.mark.parametrize("bad", ["20261029", "2026-W44-4", "20260101", "2026-W44", "2026-10-28T00:00",
                                 "2026-1-5"])
def test_a_row_date_that_is_not_yyyy_mm_dd_is_a_bad_date_whatever_fromisoformat_accepts(page, bad):
    # datetime.date.fromisoformat takes the basic form 20261029 and the week form 2026-W44-4 (Python
    # 3.11+), and the string "20260101" sorts AFTER "2026-10-28" ('1' follows '-'), so without the
    # YYYY-MM-DD pattern a click dated New Year's Day would pass --not-before 2026-10-28 as if it
    # were newer. Such a date is a bad-date row with or without a build date.
    k = ("Q001", "sector-stage", "industry-early")
    for kwargs in ({}, {"not_before": "2026-10-28"}):
        log_rows, summary = converted(page, [export_row(page.items, k, date=bad)], **kwargs)
        assert log_rows == [] and summary["rows_accepted"] == 0, (bad, kwargs)
        assert summary["rejected"][0]["reasons"] == ["bad-date"], (bad, kwargs)
    # the control: a well-formed date on the same row converts
    assert len(converted(page, [export_row(page.items, k, date="2026-10-29")],
                         not_before="2026-10-28")[0]) == 1


def test_converting_without_an_import_is_an_error():
    with pytest.raises(ReviewPageError, match="run import-review-page first"):
        convert_page_export([], {})
    with pytest.raises(ReviewPageError, match="run import-review-page first"):
        convert_page_export([], {("Q001", "persona", "industry"): {"source": "llm"}})


# ======================================================= convert: BOM, CRLF and quoting
def test_export_files_tolerate_bom_crlf_and_quoted_fields(page):
    rows = approve_all(page.items)
    rows[0]["notes"] = 'needs "work", then\nrecheck'
    outputs = []
    for name, bom, eol in (("a.csv", True, "\r\n"), ("b.csv", False, "\n"), ("c.csv", True, "\n"),
                            ("d.csv", False, "\r\n")):
        path = page.tmp / name
        write_export(path, rows, bom=bom, eol=eol)
        read = read_page_export(path)
        assert len(read) == 16 and read[0]["qid"] == rows[0]["qid"]  # the BOM is not glued onto 'batch_id'
        assert read[0]["notes"] == 'needs "work", then\nrecheck'
        log_rows, summary = converted(page, read)
        assert summary["rows_rejected"] == 0
        outputs.append(log_rows)
    assert outputs[0] == outputs[1] == outputs[2] == outputs[3]


def test_read_page_export_records_file_and_spreadsheet_row(page):
    path = page.tmp / "decisions.csv"
    write_export(path, approve_all(page.items))
    read = read_page_export(path)
    assert (read[0]["_file"], read[0]["_row"], read[1]["_row"]) == ("decisions.csv", 2, 3)
    bad = approve_all(page.items)
    bad[2]["outcome"] = "maybe"
    write_export(path, bad)
    _, summary = converted(page, read_page_export(path))
    assert (summary["rejected"][0]["file"], summary["rejected"][0]["row"]) == ("decisions.csv", 4)


def test_read_page_export_refuses_a_file_that_is_not_an_export(page):
    wrong = page.tmp / "wrong.csv"
    wrong.write_text("qid,axis,key\nQ001,persona,industry-early\n", encoding="utf-8")
    with pytest.raises(ReviewPageError, match="missing column"):
        read_page_export(wrong)
    latin = page.tmp / "latin.csv"
    latin.write_bytes(",".join(PAGE_EXPORT_COLUMNS).encode("utf-8") + b"\n" + b"\xff\xfe\n")
    with pytest.raises(ReviewPageError, match="not UTF-8"):
        read_page_export(latin)
    with pytest.raises(ReviewPageError, match="cannot read"):
        read_page_export(page.tmp / "missing.csv")


# =========================================== convert: the two-item combination rule (rule R5)
LEAD = ("Q006", "sector-stage-leadin", "industry-early")
PLAIN = ("Q006", "plain-language", "plain")
LEAD_RECORD = ("Q006", "persona", "industry-early")


@pytest.mark.parametrize("lead_outcome, plain_outcome, expected", [
    ("approved", "approved", "approved"),
    ("approved", "revise", "revise"),
    ("revise", "approved", "revise"),
    ("approved", "rejected", "rejected"),
    ("rejected", "approved", "rejected"),
    ("revise", "rejected", "rejected"),
    ("rejected", "revise", "rejected"),
    ("revise", "revise", "revise"),
])
def test_two_item_combination_outcome(page, lead_outcome, plain_outcome, expected):
    rows = [export_row(page.items, LEAD, outcome=lead_outcome),
            export_row(page.items, PLAIN, outcome=plain_outcome)]
    log_rows, summary = converted(page, rows)
    combined = next(r for r in log_rows if (r["qid"], r["axis"], r["key"]) == LEAD_RECORD)
    assert combined["outcome"] == expected
    assert combined["provenance_id"] == page.variants[LEAD_RECORD]["provenance_id"]
    # the plain rewrite's own record maps 1:1 from the plain decision alone
    plain_row = next(r for r in log_rows if (r["qid"], r["axis"], r["key"]) == ("Q006", "plain", "plain"))
    assert plain_row["outcome"] == plain_outcome
    # The other lead-in embeds the same plain rewrite and has no decision on its own half. An
    # approved plain rewrite leaves it pending; one that blocks (revise, rejected) blocks it too
    # (rule R6), with a row that says which component was blocked.
    other = ("Q006", "persona", "academia-late")
    if plain_outcome == "approved":
        assert other in {tuple(p) for p in summary["pending"]}
    else:
        blocked_row = next(r for r in log_rows if (r["qid"], r["axis"], r["key"]) == other)
        assert blocked_row["outcome"] == plain_outcome
        assert "blocked component plain-language/plain" in blocked_row["notes"]
        assert other in {(e["qid"], e["axis"], e["key"]) for e in summary["blocked_by_component"]}


def test_combination_ors_flags_joins_notes_and_takes_the_later_date(page):
    rows = [export_row(page.items, LEAD, outcome="revise", competency_changed="yes", notes="fix the lead-in",
                       date="2026-10-27"),
            export_row(page.items, PLAIN, outcome="revise", answer_changed="yes", notes="plain note",
                       date="2026-10-29")]
    log_rows, _ = converted(page, rows)
    combined = next(r for r in log_rows if (r["qid"], r["axis"], r["key"]) == LEAD_RECORD)
    assert (combined["competency_changed"], combined["answer_changed"]) == ("y", "y")
    assert combined["notes"] == "fix the lead-in | plain note"
    assert combined["date"] == "2026-10-29"
    # one empty note is simply left out; two empty notes give an empty field
    rows[1]["notes"] = ""
    combined = next(r for r in converted(page, rows)[0] if (r["qid"], r["axis"], r["key"]) == LEAD_RECORD)
    assert combined["notes"] == "fix the lead-in"
    rows[0]["notes"] = ""
    combined = next(r for r in converted(page, rows)[0] if (r["qid"], r["axis"], r["key"]) == LEAD_RECORD)
    assert combined["notes"] == ""


def test_a_missing_half_leaves_the_record_pending(page):
    log_rows, summary = converted(page, [export_row(page.items, LEAD)])  # the plain rewrite is not decided
    assert not [r for r in log_rows if r["qid"] == "Q006"]
    assert LEAD_RECORD in {tuple(p) for p in summary["pending"]}
    partial = next(p for p in summary["partial"] if (p["qid"], p["axis"], p["key"]) == LEAD_RECORD)
    assert partial["reviewer"] == "Rev One"
    assert partial["decided"] == [list(LEAD)] and partial["missing"] == [list(PLAIN)]
    assert partial["blocking"] is False  # an approval of one half blocks nothing
    assert summary["partial_count"] == len(summary["partial"]) == 1
    # and the other way round: the plain decision alone converts only the plain record
    log_rows, summary = converted(page, [export_row(page.items, PLAIN)])
    assert [(r["axis"], r["key"]) for r in log_rows if r["qid"] == "Q006"] == [("plain", "plain")]
    assert {tuple(p) for p in summary["pending"]} >= {LEAD_RECORD, ("Q006", "persona", "academia-late")}
    # it is partial for BOTH lead-in records the plain rewrite is served with
    assert {(p["qid"], p["axis"], p["key"]) for p in summary["partial"]} == {
        LEAD_RECORD, ("Q006", "persona", "academia-late")}


def test_the_two_halves_must_come_from_the_same_reviewer(page):
    rows = [export_row(page.items, LEAD, reviewer="Rev One"), export_row(page.items, PLAIN, reviewer="Rev Two")]
    log_rows, summary = converted(page, rows)
    assert LEAD_RECORD not in {(r["qid"], r["axis"], r["key"]) for r in log_rows}
    assert LEAD_RECORD in {tuple(p) for p in summary["pending"]}
    # both halves are listed, each as a partial reviewer of the record
    assert sorted(p["reviewer"] for p in summary["partial"]
                  if (p["qid"], p["axis"], p["key"]) == LEAD_RECORD) == ["Rev One", "Rev Two"]
    assert summary["conflict_count"] == 0  # two approvals of different halves disagree about nothing
    # the same person typing the name with other case and spacing is still the same reviewer
    rows = [export_row(page.items, LEAD, reviewer="Rev One"), export_row(page.items, PLAIN, reviewer="rev  one")]
    log_rows, summary = converted(page, rows)
    assert LEAD_RECORD in {(r["qid"], r["axis"], r["key"]) for r in log_rows}
    assert next(r for r in log_rows if (r["qid"], r["axis"], r["key"]) == LEAD_RECORD)["reviewer"] == "Rev One"


def test_a_partial_reviewer_is_listed_even_when_another_reviewer_completed_the_record(page):
    # Ann decides both halves of Q006's industry-early record (approved). Bob rejects ONLY the
    # lead-in, with the answer flag and a note. The record has a complete reviewer, yet Bob's
    # decision must not vanish: it is listed, and it conflicts with Ann's approval of the whole.
    rows = [export_row(page.items, LEAD, reviewer="Ann"), export_row(page.items, PLAIN, reviewer="Ann"),
            export_row(page.items, LEAD, reviewer="Bob", outcome="rejected", answer_changed="yes",
                       notes="this lead-in changes the answer")]
    log_rows, summary = converted(page, rows)
    bob = [p for p in summary["partial"] if p["reviewer"] == "Bob"]
    assert [(p["qid"], p["axis"], p["key"]) for p in bob] == [LEAD_RECORD]
    assert bob[0]["decided"] == [list(LEAD)] and bob[0]["missing"] == [list(PLAIN)]
    assert bob[0]["blocking"] is True
    assert bob[0]["decisions"] == [{"item": list(LEAD), "date": "2026-10-28", "outcome": "rejected",
                                    "competency_changed": "n", "answer_changed": "y",
                                    "notes": "this lead-in changes the answer"}]
    assert summary["conflict_count"] == summary["records_conflicted"] == 1
    conflict = summary["conflicts"][0]
    assert (conflict["qid"], conflict["axis"], conflict["key"]) == LEAD_RECORD
    assert [(d["reviewer"], d["outcome"], d["complete"]) for d in conflict["decisions"]] == [
        ("Ann", "approved", True), ("Bob", "rejected", False)]
    assert conflict["decisions"][1]["decided"] == [list(LEAD)] and conflict["log"] == "withheld"
    assert [d["notes"] for d in conflict["decisions"]] == ["", "this lead-in changes the answer"]  # why, too
    # the record gets no log row, so nothing can read as approved; Ann's other row stands
    assert [(r["axis"], r["key"], r["reviewer"]) for r in log_rows] == [("plain", "plain", "Ann")]
    assert "Bob" in json.dumps(summary)  # the dissent is in the summary, in full
    # a reviewer who merely approved half of a record is listed too, but blocks nothing
    rows[2] = export_row(page.items, LEAD, reviewer="Bob")
    log_rows, summary = converted(page, rows)
    assert {(p["qid"], p["axis"], p["key"], p["reviewer"]) for p in summary["partial"]} == {
        (*LEAD_RECORD, "Bob"), ("Q006", "persona", "academia-late", "Ann")}  # Ann: plain only, there
    assert not any(p["blocking"] for p in summary["partial"]) and summary["conflict_count"] == 0
    assert {(r["axis"], r["key"], r["reviewer"]) for r in log_rows} == {
        ("plain", "plain", "Ann"), ("persona", "industry-early", "Ann")}


def test_a_rejected_plain_rewrite_conflicts_with_every_lead_in_record_served_with_it(page):
    # Ann approves every item of Q006. Bob rejects ONLY the plain rewrite (answer flag). The plain
    # rewrite's own record conflicts -- and so does each lead-in record, whose served stem ends
    # with that very plain stem. (Before: only the plain record, which is never served.)
    rows = [export_row(page.items, k, reviewer="Ann") for k in sorted(page.items) if k[0] == "Q006"]
    rows.append(export_row(page.items, PLAIN, reviewer="Bob", outcome="rejected", answer_changed="yes"))
    log_rows, summary = converted(page, rows)
    assert {(c["qid"], c["axis"], c["key"]) for c in summary["conflicts"]} == {
        ("Q006", "plain", "plain"), LEAD_RECORD, ("Q006", "persona", "academia-late")}
    assert summary["conflict_count"] == 3
    assert not [r for r in log_rows if r["qid"] == "Q006"]
    lead_conflict = next(c for c in summary["conflicts"] if (c["qid"], c["axis"], c["key"]) == LEAD_RECORD)
    assert [(d["reviewer"], d["outcome"], d["complete"]) for d in lead_conflict["decisions"]] == [
        ("Ann", "approved", True), ("Bob", "rejected", False)]
    plain_conflict = next(c for c in summary["conflicts"] if c["axis"] == "plain")
    assert [(d["reviewer"], d["complete"]) for d in plain_conflict["decisions"]] == [("Ann", True), ("Bob", True)]
    # through the repo's own binding path none of the three reads as approved
    log = _log_for(page, rows)
    for key in (("Q006", "plain", "plain"), LEAD_RECORD, ("Q006", "persona", "academia-late")):
        assert resolve_review_status(log.get(key), page.variants[key]) != "approved"
    # a lone rejection of the plain rewrite is not a disagreement (nobody approves anything, so
    # there is nothing to settle), but it blocks the plain record AND, the plain rewrite being
    # part of what they serve, both lead-in records (see the blocked-component tests below)
    log_rows, summary = converted(page, [export_row(page.items, PLAIN, reviewer="Bob", outcome="rejected")])
    assert summary["conflict_count"] == 0
    assert [(r["axis"], r["key"], r["outcome"]) for r in log_rows] == [
        ("persona", "academia-late", "rejected"), ("persona", "industry-early", "rejected"),
        ("plain", "plain", "rejected")]
    assert [p["blocking"] for p in summary["partial"]] == [True, True]  # partial for both lead-in records


def test_a_partial_approval_does_not_contest_a_complete_rejection(page):
    # Ann rejects both halves; Bob approves only the lead-in. An approval of one half is no view on
    # the record as a whole and cannot approve it, so it is listed (partial) but contests nothing.
    rows = [export_row(page.items, LEAD, reviewer="Ann", outcome="rejected"),
            export_row(page.items, PLAIN, reviewer="Ann", outcome="rejected"),
            export_row(page.items, LEAD, reviewer="Bob", outcome="approved")]
    log_rows, summary = converted(page, rows)
    assert summary["conflict_count"] == 0
    assert [(r["reviewer"], r["outcome"]) for r in log_rows
            if (r["qid"], r["axis"], r["key"]) == LEAD_RECORD] == [("Ann", "rejected")]
    assert [(p["reviewer"], p["blocking"]) for p in summary["partial"]
            if (p["qid"], p["axis"], p["key"]) == LEAD_RECORD] == [("Bob", False)]


def test_a_partial_blocking_voice_that_agrees_with_the_complete_reviewer_is_no_conflict(page):
    # Ann rejects both halves (answer flag); Bob rejects the lead-in with the same flag: they
    # hold one decision, so the record converts, as a rejection.
    rows = [export_row(page.items, LEAD, reviewer="Ann", outcome="rejected", answer_changed="yes"),
            export_row(page.items, PLAIN, reviewer="Ann", outcome="approved"),
            export_row(page.items, LEAD, reviewer="Bob", outcome="rejected", answer_changed="yes")]
    log_rows, summary = converted(page, rows)
    assert summary["conflict_count"] == 0
    assert [(r["axis"], r["key"], r["reviewer"], r["outcome"], r["answer_changed"]) for r in log_rows
            if r["axis"] == "persona"] == [("persona", "industry-early", "Ann", "rejected", "y")]
    assert [p["reviewer"] for p in summary["partial"]
            if (p["qid"], p["axis"], p["key"]) == LEAD_RECORD] == ["Bob"]
    # a harsher partial voice than the complete reviewer's decision is no conflict either: both
    # block, so nobody approves, and ONE row holds the two (the harsher outcome, both flags)
    rows[2] = export_row(page.items, LEAD, reviewer="Bob", outcome="rejected", answer_changed="yes")
    rows[0] = export_row(page.items, LEAD, reviewer="Ann", outcome="revise")
    log_rows, summary = converted(page, rows)
    assert summary["conflict_count"] == 0 and summary["blocking_disagreement_count"] == 1
    lead_rows = [r for r in log_rows if (r["qid"], r["axis"], r["key"]) == LEAD_RECORD]
    assert [(r["reviewer"], r["outcome"], r["answer_changed"]) for r in lead_rows] == [
        ("Ann+Bob", "rejected", "y")]


def test_a_lead_in_without_a_plain_item_converts_from_the_lead_in_alone(page):
    lead = ("Q003", "sector-stage-leadin", "industry-early")
    log_rows, _ = converted(page, [export_row(page.items, lead, outcome="revise")])
    assert [(r["qid"], r["axis"], r["key"], r["outcome"]) for r in log_rows] == [
        ("Q003", "persona", "industry-early", "revise")]


def test_scenario_plain_and_region_records_map_one_to_one(page):
    items = [("Q001", "sector-stage", "academia-late"), ("Q004", "plain-language", "plain"),
             ("Q003", "region", "east-asia"), ("Q004", "region", "south-asia")]
    # the plain rewrite is approved here: an approved part decides nothing about the lead-in
    # records that embed it, so only its own record gets a row (a plain rewrite that BLOCKS is
    # tested below)
    rows = [export_row(page.items, k, outcome="approved" if k[1] == "plain-language" else "revise",
                       notes=f"note {k[2]}") for k in items]
    log_rows, summary = converted(page, rows)
    assert {(r["qid"], r["axis"], r["key"]): r["notes"] for r in log_rows} == {
        ("Q001", "persona", "academia-late"): "note academia-late",
        ("Q004", "plain", "plain"): "note plain",
        ("Q003", "region", "east_asia"): "note east-asia",  # hyphens in the page, underscores in the repo
        ("Q004", "region", "south_asia"): "note south-asia"}
    assert summary["rows_converted"] == 4


# ==================================================== convert: ordering, conflicts, dedupe (R6)
def test_rows_are_ordered_by_qid_axis_key_date_reviewer_whatever_the_input_order(page):
    rows = approve_all(page.items) + approve_all(page.items, reviewer="Rev Two", date="2026-10-27")
    reference, _ = converted(page, rows)
    keys = [(r["qid"], r["axis"], r["key"], r["date"], r["reviewer"]) for r in reference]
    assert keys == sorted(keys)
    for seed in (1, 2, 3):
        shuffled = list(rows)
        random.Random(seed).shuffle(shuffled)
        assert converted(page, shuffled)[0] == reference


def test_reviewers_who_disagree_are_reported_and_the_record_gets_no_log_row(page, tmp_path):
    k = ("Q001", "sector-stage", "industry-early")
    rows = [export_row(page.items, k, reviewer="Alice", outcome="approved", date="2026-10-28"),
            export_row(page.items, k, reviewer="Bob", outcome="rejected", date="2026-10-28"),
            export_row(page.items, ("Q001", "sector-stage", "academia-late"), reviewer="Alice"),
            export_row(page.items, ("Q001", "sector-stage", "academia-late"), reviewer="Bob")]  # they agree here
    log_rows, summary = converted(page, rows)
    # the contested record has no row at all, from either reviewer; the agreed one keeps both
    assert [r["key"] for r in log_rows if r["qid"] == "Q001"] == ["academia-late", "academia-late"]
    assert summary["conflict_count"] == summary["records_conflicted"] == 1 and len(summary["conflicts"]) == 1
    conflict = summary["conflicts"][0]
    assert (conflict["qid"], conflict["axis"], conflict["key"]) == ("Q001", "persona", "industry-early")
    assert [(d["reviewer"], d["outcome"], d["complete"]) for d in conflict["decisions"]] == [
        ("Alice", "approved", True), ("Bob", "rejected", True)]
    assert conflict["log"] == "withheld" and "read_log_keeps" not in conflict
    assert any("no log row was written" in w for w in summary["warnings"])
    # through the repo's binding path: no row, so no effective status of approved
    log_path = tmp_path / "log.csv"
    write_review_log(log_rows, log_path)
    log = read_log(log_path)
    record_key = ("Q001", "persona", "industry-early")
    assert record_key not in log
    assert resolve_review_status(log.get(record_key), page.variants[record_key]) is None
    assert join_review_status(page.variants, log)[record_key]["review_status"] == "unreviewed"


@pytest.mark.parametrize("approver, rejecter, approve_date, reject_date", [
    ("Zoe", "Adam", "2026-10-28", "2026-10-28"),   # same day, the approver's name sorts last
    ("Adam", "Zoe", "2026-10-28", "2026-10-28"),   # same day, the rejecter's name sorts last
    ("Adam", "Zoe", "2026-10-27", "2026-10-29"),   # the rejection is the later one
    ("Adam", "Zoe", "2026-10-29", "2026-10-27"),   # the approval is the later one
])
def test_a_disagreement_never_reads_as_approved_whatever_the_names_or_the_dates(
        page, sample_labels, approver, rejecter, approve_date, reject_date):
    k = ("Q001", "sector-stage", "industry-early")
    other = ("Q001", "sector-stage", "academia-late")  # both approve this one: Q001 would be covered
    record_key = ("Q001", "persona", "industry-early")
    rows = [export_row(page.items, k, reviewer=approver, outcome="approved", date=approve_date),
            export_row(page.items, k, reviewer=rejecter, outcome="rejected", answer_changed="yes",
                       date=reject_date),
            export_row(page.items, other, reviewer=approver), export_row(page.items, other, reviewer=rejecter)]
    for order in (rows, rows[::-1]):
        log_rows, summary = converted(page, order)
        assert {r["key"] for r in log_rows} == {"academia-late"} and summary["conflict_count"] == 1
        log = _log_for(page, order)
        assert record_key not in log
        assert join_review_status(page.variants, log)[record_key]["review_status"] != "approved"
        result = kpi(sample_labels, page.variants, log, **draft2_kpi_keys(page.variants))
        assert result["scenario_covered"] == 0  # Q001 is not counted as covered over the rejection
    # the control: with the rejection withdrawn, the same rows cover Q001
    rows[1] = export_row(page.items, k, reviewer=rejecter, outcome="approved", date=reject_date)
    result = kpi(sample_labels, page.variants, _log_for(page, rows), **draft2_kpi_keys(page.variants))
    assert result["scenario_covered"] == 1


def test_a_flagged_approval_is_a_shadow_voice_that_withholds_a_clean_approval_and_identical_decisions_are_no_conflict(page):
    k = ("Q001", "sector-stage", "industry-early")
    # An approval that raises a flag is a rejected row (rule R4, `flagged-approval`) and never a log
    # row, but it is held as a shadow blocking voice (rule R6, the conservative choice): Alice's clean
    # approval is withheld as a conflict, exactly as when the flagged row was converted as a voice.
    rows = [export_row(page.items, k, reviewer="Alice"),
            export_row(page.items, k, reviewer="Bob", competency_changed="yes")]
    log_rows, summary = converted(page, rows)
    assert summary["conflict_count"] == 1 and log_rows == []
    assert summary["rows_rejected"] == 1 and summary["shadow_voice_count"] == 1
    assert summary["rejected"][0]["reasons"] == ["flagged-approval"] and summary["rejected"][0]["reviewer"] == "Bob"
    (conflict,) = summary["conflicts"]
    assert [(d["reviewer"], d["outcome"], d["competency_changed"], d["answer_changed"], d.get("rejected_row", False))
            for d in conflict["decisions"]] == [("Alice", "approved", "n", "n", False),
                                                ("Bob", "approved", "y", "n", True)]
    assert conflict["log"] == "withheld" and counts_add_up(summary)
    assert any("flagged approval" in w for w in summary["warnings"])
    # a flag on a decision that blocks (revise) is a voice, and conflicts with the approval
    rows = [export_row(page.items, k, reviewer="Alice"),
            export_row(page.items, k, reviewer="Bob", outcome="revise", competency_changed="yes")]
    log_rows, summary = converted(page, rows)
    assert summary["conflict_count"] == 1 and log_rows == []
    rows = [export_row(page.items, k, reviewer="Alice"), export_row(page.items, k, reviewer="Bob", notes="a remark")]
    log_rows, summary = converted(page, rows)
    assert summary["conflict_count"] == 0
    assert [(r["reviewer"], r["notes"]) for r in log_rows] == [("Alice", ""), ("Bob", "a remark")]  # agreed: both kept


def test_conflicts_do_not_depend_on_the_order_the_rows_arrive_in(page):
    rows = (approve_all(page.items)
            + [export_row(page.items, ("Q001", "sector-stage", "industry-early"), reviewer="Second",
                          outcome="rejected"),
               export_row(page.items, PLAIN, reviewer="Second", outcome="revise", notes="plain"),
               export_row(page.items, LEAD, reviewer="Third", outcome="rejected", answer_changed="yes")])
    reference = converted(page, rows)
    assert reference[1]["conflict_count"] >= 3
    for seed in range(1, 6):
        shuffled = list(rows)
        random.Random(seed).shuffle(shuffled)
        log_rows, summary = converted(page, shuffled)
        assert log_rows == reference[0]
        for field in ("conflicts", "partial", "pending", "superseded", "conflict_count"):
            assert summary[field] == reference[1][field], field


def _blocks(stance):
    """A stance (outcome, competency, answer) blocks: revise, rejected, or a raised flag."""
    outcome, competency, answer = stance
    return outcome != "approved" or competency == "y" or answer == "y"


def _stance_of(decisions):
    """The combined stance of one reviewer's decisions on the items they decided: the most severe
    outcome, each flag OR'd (rule R5), flags as the log writes them (y/n)."""
    return (max((d[0] for d in decisions), key=("approved", "revise", "rejected").index),
            "y" if any(d[1] == "yes" for d in decisions) else "n",
            "y" if any(d[2] == "yes" for d in decisions) else "n")


def test_no_approved_row_stands_over_any_reviewers_blocking_decision(page):
    """Seeded property test. Three reviewers decide random subsets of the invented page's items
    at random (a few hand-edited approvals carry a flag; rule R4 rejects those rows and rule R6
    holds each as a SHADOW blocking voice: it is no decision, no log row and no part of a composed
    row, but no clean approval may stand over it). Checked against the plain statement of the
    rules, not against the converter's own steps:

    * SAFETY   a clean approval (approved, no flag) is a log row for a record only if NO reviewer
               holds a blocking decision (revise, rejected, a raised flag) on ANY item the record
               depends on, and no reviewer's flagged approval of any such item was rejected (the
               shadow voice: a flagged approval blocks, converted or not);
    * BLOCKED  a record that some reviewer blocks, and that no reviewer who completed it approves
               cleanly, always has a log row and no row of it says approved: it never reads
               'unreviewed' (which `build --include-unreviewed` delivers) -- the defect that
               withholding records every voice had rejected caused;
    * LIVENESS with a reviewer who decided all of a record's items and no blocking decision
               anywhere on it, there is an approved row from each such reviewer;
    * ORACLE   the records reported as conflicted, as blocking disagreements and as blocked by a
               component, the rows written for each, and the partial reviewers, are exactly what
               an independent re-statement of rules R5 and R6 gives (voices = the reviewers who
               completed the record + those who decided only a part that blocks; a shadow voice
               only turns a clean approval into a conflict, where it is listed with
               `rejected_row`, and a record only shadow voices touch stays pending);
    * ORDER    shuffling the input rows changes nothing."""
    rng = random.Random(20261028)
    people = ("Ann", "Bob", "Cy")
    tally = {"clean_rows": 0, "conflicts": 0, "blocking_disagreements": 0, "blocked_by_component": 0,
             "agreed_blocking": 0, "pending": 0, "flagged_approval_rows": 0, "shadow_conflicts": 0,
             "shadow_ignored": 0, "shadow_only_pending": 0}
    for _trial in range(250):
        decisions, shadows, rows = {}, {}, []
        for item in sorted(page.items):
            for person in people:
                if rng.random() < 0.45:
                    continue
                outcome = rng.choices(("approved", "revise", "rejected"), (0.7, 0.15, 0.15))[0]
                if outcome == "approved" and rng.random() < 0.9:
                    competency = answer = "no"
                else:
                    competency, answer = rng.choice(("yes", "no")), rng.choice(("yes", "no"))
                rows.append(export_row(page.items, item, reviewer=person, outcome=outcome,
                                       competency_changed=competency, answer_changed=answer))
                if outcome == "approved" and "yes" in (competency, answer):
                    # rule R4 rejects the row: this reviewer decided nothing here, but rule R6 holds
                    # it as a shadow blocking voice (stance: approved, the flags as raised)
                    shadows[(item, person)] = ("approved", "y" if competency == "yes" else "n",
                                               "y" if answer == "yes" else "n")
                    continue
                decisions[(item, person)] = (outcome, competency, answer)
        rng.shuffle(rows)
        log_rows, summary = converted(page, rows)
        assert summary["rows_rejected"] == len(shadows) == summary["shadow_voice_count"]
        assert all(r["reasons"] == ["flagged-approval"] for r in summary["rejected"])
        tally["flagged_approval_rows"] += len(shadows)
        emitted = {}
        for r in log_rows:
            emitted.setdefault((r["qid"], r["axis"], r["key"]), []).append(r)

        def listed(name):
            return {(e["qid"], e["axis"], e["key"]) for e in summary[name]}
        conflicts, merged, by_component = (listed("conflicts"), listed("blocking_disagreements"),
                                           listed("blocked_by_component"))
        assert not (conflicts & merged) and not (conflicts & by_component) and not (merged & by_component)
        reported_partial = {(p["qid"], p["axis"], p["key"], p["reviewer"]) for p in summary["partial"]}
        expect_partial = set()
        for rec_key, rec in page.variants.items():
            comps = [(rec_key[0], c["axis"], c["key"]) for c in rec["components"]]
            held = {p: [decisions.get((c, p)) for c in comps] for p in people}
            complete = [p for p in people if all(d is not None for d in held[p])]
            held_shadow = {p: [shadows[(c, p)] for c in comps if (c, p) in shadows] for p in people}
            shadow_voices = {p: ("approved", "y" if any(s[1] == "y" for s in ss) else "n",
                                 "y" if any(s[2] == "y" for s in ss) else "n")
                             for p, ss in held_shadow.items() if ss}
            blocking_anywhere = (any(d is not None and _blocks(_stance_of([d])) for p in people for d in held[p])
                                 or bool(shadow_voices))
            here = emitted.get(rec_key, [])
            clean = [r for r in here if (r["outcome"], r["competency_changed"], r["answer_changed"])
                     == ("approved", "n", "n")]
            if clean:  # (a row that approves while raising a flag is never a row: R4 rejected it)
                assert not blocking_anywhere, (rec_key, decisions, shadows)
                tally["clean_rows"] += len(clean)
            if complete and not blocking_anywhere:
                assert sorted(r["reviewer"] for r in here) == sorted(complete), rec_key
                assert {r["outcome"] for r in here} == {"approved"}

            # the voices: a reviewer who completed the record, and one who decided only a part
            # of it and blocked that part
            voices = {}
            for p in people:
                got = [d for d in held[p] if d is not None]
                if not got:
                    continue
                stance = _stance_of(got)
                if len(got) < len(comps):
                    expect_partial.add((*rec_key, p))
                    if _blocks(stance):
                        voices[p] = stance
                else:
                    voices[p] = stance
            blockers = {p: s for p, s in voices.items() if _blocks(s)}
            approvers = {p: s for p, s in voices.items() if not _blocks(s)}
            if not voices:  # (shadow voices alone leave a record pending too)
                assert not here and rec_key not in conflicts | merged | by_component
                assert rec_key in {tuple(k) for k in summary["pending"]}
                tally["pending"] += 1
                tally["shadow_only_pending"] += bool(shadow_voices)
            elif blockers and approvers:  # someone approves it cleanly, someone blocks it
                assert not here and rec_key in conflicts, (rec_key, decisions)
                tally["conflicts"] += 1
            elif not blockers and shadow_voices:  # every real voice approves, a shadow voice blocks
                assert not here and rec_key in conflicts, (rec_key, decisions, shadows)
                tally["shadow_conflicts"] += 1
            elif not blockers:
                assert sorted(r["reviewer"] for r in here) == sorted(approvers) and approvers
                assert rec_key not in conflicts | merged | by_component
            elif complete and len(set(voices.values())) == 1:  # all block, one decision, someone completed
                assert sorted(r["reviewer"] for r in here) == sorted(complete)
                assert {(r["outcome"], r["competency_changed"], r["answer_changed"]) for r in here} \
                    == set(voices.values())
                assert rec_key not in conflicts | merged | by_component
                tally["agreed_blocking"] += 1
            else:  # all block, and the voices differ or nobody completed the record: ONE row
                assert len(here) == 1, (rec_key, decisions)
                row = here[0]
                outcome = max((s[0] for s in voices.values()), key=("approved", "revise", "rejected").index)
                assert outcome != "approved"  # no voice is an approval that only raised a flag (R4)
                assert row["outcome"] == outcome
                assert row["competency_changed"] == ("y" if any(s[1] == "y" for s in voices.values()) else "n")
                assert row["answer_changed"] == ("y" if any(s[2] == "y" for s in voices.values()) else "n")
                assert row["reviewer"] == "+".join(sorted(voices))
                assert (rec_key in merged) == bool(complete) and (rec_key in by_component) == (not complete)
                assert rec_key not in conflicts
                if not complete:
                    assert "blocked component" in row["notes"]
                    tally["blocked_by_component"] += 1
                else:
                    tally["blocking_disagreements"] += 1
            # BLOCKED: some voice blocks and no voice approves cleanly -> a row, never a clean approval
            # (and a shadow voice changes nothing there: `voices` above never held it)
            if blockers and not approvers:
                assert here and not clean, (rec_key, decisions)
                assert rec_key not in {tuple(k) for k in summary["pending"]}
                tally["shadow_ignored"] += bool(shadow_voices)
            # a conflict lists every real voice and every shadow voice, the latter as 'approved' with
            # the flags OR'd and `rejected_row`; nothing else carries that field
            entry = next((e for e in summary["conflicts"] if (e["qid"], e["axis"], e["key"]) == rec_key), None)
            if entry is not None:
                assert {d["reviewer"]: (d["outcome"], d["competency_changed"], d["answer_changed"])
                        for d in entry["decisions"] if d.get("rejected_row")} == shadow_voices, rec_key
                assert len(entry["decisions"]) == len(voices) + len(shadow_voices), rec_key
        assert reported_partial == expect_partial
        assert (summary["records_converted"] + summary["records_pending"] + summary["records_conflicted"]
                + summary["records_edited"]) == summary["records_total"]
        assert not any(d.get("rejected_row") for name in ("blocking_disagreements", "blocked_by_component")
                       for e in summary[name] for d in e["decisions"])  # a shadow voice never joins a row
        shuffled = list(rows)
        random.Random(len(rows)).shuffle(shuffled)
        again = converted(page, shuffled)
        assert again[0] == log_rows
        for field in ("conflicts", "blocking_disagreements", "blocked_by_component", "partial", "pending",
                      "superseded"):
            assert again[1][field] == summary[field], field
    # the trials reach every branch the assertions are about
    assert all(n > 20 for n in tally.values()), tally


# ================================================ convert: voices that all block (rule R6)
K1 = ("Q001", "sector-stage", "industry-early")           # a scenario version: one page item, one record
K1_RECORD = ("Q001", "persona", "industry-early")
PLAIN_RECORD = ("Q006", "plain", "plain")
OTHER_LEAD_RECORD = ("Q006", "persona", "academia-late")  # the second lead-in record that embeds PLAIN


def rows_of(log_rows, record_key):
    return [r for r in log_rows if (r["qid"], r["axis"], r["key"]) == record_key]


def listed(summary, name):
    return [(e["qid"], e["axis"], e["key"]) for e in summary[name]]


def counts_add_up(summary):
    return (summary["records_converted"] + summary["records_pending"] + summary["records_conflicted"]
            + summary["records_edited"]) == summary["records_total"]


def test_two_rejections_with_different_flags_make_one_rejected_row_with_the_flags_ord(page):
    # Both reviewers reject; Ann ticks "answer changed", Bob "competency changed". Nobody approves
    # the record, so there is nothing to settle before delivery: it is blocked, and ONE row holds
    # both voices. (Withholding it left it reading 'unreviewed', which `build --include-unreviewed`
    # delivers; see test_a_record_every_reviewer_blocked_is_never_delivered... below.)
    # Ann's decision is the later one and Bob's the earlier, so the name order and the date order
    # differ: names join in name order, notes and the listed voices run in date order.
    rows = [export_row(page.items, K1, reviewer="Ann", outcome="rejected", answer_changed="yes",
                       date="2026-10-29", notes="the answer is wrong"),
            export_row(page.items, K1, reviewer="Bob", outcome="rejected", competency_changed="yes",
                       date="2026-10-27", notes="tests another skill")]
    for order in (rows, rows[::-1]):
        log_rows, summary = converted(page, order)
        (row,) = rows_of(log_rows, K1_RECORD)
        assert (row["outcome"], row["competency_changed"], row["answer_changed"]) == ("rejected", "y", "y")
        assert row["reviewer"] == "Ann+Bob" and row["date"] == "2026-10-29"
        assert row["notes"] == "tests another skill | the answer is wrong"
        assert row["batch_id"] == "B-Q001"
        assert row["provenance_id"] == page.variants[K1_RECORD]["provenance_id"]
        assert row["variant_sha"] == compute_variant_sha(page.variants[K1_RECORD])
        assert summary["conflict_count"] == summary["records_conflicted"] == 0
        assert summary["blocking_disagreement_count"] == 1
        (entry,) = summary["blocking_disagreements"]  # nothing is hidden: every voice is listed
        assert (entry["qid"], entry["axis"], entry["key"], entry["log"]) == (*K1_RECORD, "merged")
        assert [(d["reviewer"], d["outcome"], d["competency_changed"], d["answer_changed"], d["complete"])
                for d in entry["decisions"]] == [("Bob", "rejected", "y", "n", True),
                                                 ("Ann", "rejected", "n", "y", True)]
        assert (entry["row"]["reviewer"], entry["row"]["outcome"]) == ("Ann+Bob", "rejected")
        assert summary["rows_converted"] == 1 and counts_add_up(summary)
        assert any("block them in different ways" in w for w in summary["warnings"])
    # through the repo's binding path the record reads rejected: not unreviewed, not approved
    log = _log_for(page, rows)
    assert resolve_review_status(log[K1_RECORD], page.variants[K1_RECORD]) == "rejected"
    assert join_review_status(page.variants, log)[K1_RECORD]["review_status"] == "rejected"


@pytest.mark.parametrize("ann, bob", [("rejected", "revise"), ("revise", "rejected")])
def test_a_rejection_and_a_revise_make_one_rejected_row(page, ann, bob):
    rows = [export_row(page.items, K1, reviewer="Ann", outcome=ann, notes=f"ann says {ann}"),
            export_row(page.items, K1, reviewer="Bob", outcome=bob, notes=f"bob says {bob}")]
    for order in (rows, rows[::-1]):
        log_rows, summary = converted(page, order)
        (row,) = rows_of(log_rows, K1_RECORD)
        assert (row["outcome"], row["reviewer"], row["competency_changed"], row["answer_changed"]) == (
            "rejected", "Ann+Bob", "n", "n")
        assert row["notes"] == f"ann says {ann} | bob says {bob}"
        assert summary["conflict_count"] == 0 and listed(summary, "blocking_disagreements") == [K1_RECORD]
        assert summary["rows_converted"] == 1 and counts_add_up(summary)


def test_two_revises_that_differ_in_a_flag_make_one_revise_row_with_the_flag(page):
    rows = [export_row(page.items, K1, reviewer="Ann", outcome="revise"),
            export_row(page.items, K1, reviewer="Bob", outcome="revise", competency_changed="yes")]
    log_rows, summary = converted(page, rows)
    (row,) = rows_of(log_rows, K1_RECORD)
    assert (row["outcome"], row["competency_changed"], row["answer_changed"], row["reviewer"]) == (
        "revise", "y", "n", "Ann+Bob")
    assert summary["conflict_count"] == 0 and listed(summary, "blocking_disagreements") == [K1_RECORD]
    # identical blocking decisions are no disagreement at all: each reviewer keeps a row of their own
    rows[1] = export_row(page.items, K1, reviewer="Bob", outcome="revise")
    log_rows, summary = converted(page, rows)
    assert [(r["reviewer"], r["outcome"]) for r in rows_of(log_rows, K1_RECORD)] == [
        ("Ann", "revise"), ("Bob", "revise")]
    assert summary["blocking_disagreement_count"] == 0 and summary["conflict_count"] == 0


def test_a_complete_rejection_and_a_partial_revise_make_one_rejected_row(page):
    # Ann decides both halves of Q006's industry-early record and rejects them; Bob asks to revise
    # only the lead-in. Both block, so it is no conflict: one row holds the two voices, and Bob's
    # part-decision names the component he blocked.
    rows = [export_row(page.items, LEAD, reviewer="Ann", outcome="rejected", notes="ann lead"),
            export_row(page.items, PLAIN, reviewer="Ann", outcome="rejected", notes="ann plain"),
            export_row(page.items, LEAD, reviewer="Bob", outcome="revise", notes="lead-in too long")]
    log_rows, summary = converted(page, rows)
    (row,) = rows_of(log_rows, LEAD_RECORD)
    assert (row["outcome"], row["reviewer"]) == ("rejected", "Ann+Bob")
    assert row["notes"] == ("ann lead | ann plain | blocked component sector-stage-leadin/industry-early "
                            "(revise): lead-in too long")
    assert summary["conflict_count"] == 0
    (entry,) = summary["blocking_disagreements"]
    assert (entry["qid"], entry["axis"], entry["key"]) == LEAD_RECORD
    assert [(d["reviewer"], d["outcome"], d["complete"]) for d in entry["decisions"]] == [
        ("Ann", "rejected", True), ("Bob", "revise", False)]
    assert entry["decisions"][1]["decided"] == [list(LEAD)] and entry["decisions"][1]["missing"] == [list(PLAIN)]
    assert [(p["reviewer"], p["blocking"]) for p in summary["partial"]
            if (p["qid"], p["axis"], p["key"]) == LEAD_RECORD] == [("Bob", True)]  # still listed, as ever
    # Ann's rejected plain rewrite is also in the OTHER lead-in record, which she did not complete
    assert [r["outcome"] for r in rows_of(log_rows, PLAIN_RECORD)] == ["rejected"]
    assert listed(summary, "blocked_by_component") == [OTHER_LEAD_RECORD]
    assert counts_add_up(summary)


@pytest.mark.parametrize("blocker", [
    dict(outcome="rejected"), dict(outcome="revise"),
    dict(outcome="revise", competency_changed="yes"), dict(outcome="rejected", answer_changed="yes"),
])
def test_an_approval_against_a_block_stays_a_conflict_with_no_row(page, blocker):
    rows = [export_row(page.items, K1, reviewer="Ann", outcome="approved"),
            export_row(page.items, K1, reviewer="Bob", **blocker)]
    for order in (rows, rows[::-1]):
        log_rows, summary = converted(page, order)
        assert not rows_of(log_rows, K1_RECORD)
        assert listed(summary, "conflicts") == [K1_RECORD] and summary["conflict_count"] == 1
        assert summary["blocking_disagreement_count"] == 0 and summary["blocked_by_component_count"] == 0
        assert counts_add_up(summary)
    log = _log_for(page, rows)
    assert K1_RECORD not in log  # no row: it reads as unreviewed, never as approved
    assert join_review_status(page.variants, log)[K1_RECORD]["review_status"] == "unreviewed"


def test_a_lone_rejected_plain_rewrite_blocks_every_lead_in_record_that_embeds_it(page):
    # One reviewer rejects the plain rewrite of Q006 and decides nothing else. The rewrite is the
    # tail of both lead-in records' stems, so both are blocked by it: a row each (the page has
    # 9 per question), naming the component, listed under blocked_by_component.
    rows = [export_row(page.items, PLAIN, reviewer="Bob", outcome="rejected", answer_changed="yes",
                       notes="the rewrite changes the answer", date="2026-10-28")]
    log_rows, summary = converted(page, rows)
    assert sorted((r["axis"], r["key"]) for r in log_rows) == [
        ("persona", "academia-late"), ("persona", "industry-early"), ("plain", "plain")]
    for r in log_rows:
        assert (r["outcome"], r["answer_changed"], r["competency_changed"], r["reviewer"], r["date"]) == (
            "rejected", "y", "n", "Bob", "2026-10-28")
        record = page.variants[(r["qid"], r["axis"], r["key"])]
        assert r["provenance_id"] == record["provenance_id"] and r["variant_sha"] == compute_variant_sha(record)
    (plain_row,) = rows_of(log_rows, PLAIN_RECORD)
    assert plain_row["notes"] == "the rewrite changes the answer"  # its own record: the page's note as written
    for record in (LEAD_RECORD, OTHER_LEAD_RECORD):
        (row,) = rows_of(log_rows, record)
        assert row["notes"] == ("blocked component plain-language/plain (rejected, answer changed): "
                                "the rewrite changes the answer")
    assert summary["blocked_by_component_count"] == 2
    assert listed(summary, "blocked_by_component") == [OTHER_LEAD_RECORD, LEAD_RECORD]  # record-key order
    for entry in summary["blocked_by_component"]:
        assert entry["blocked"] == [list(PLAIN)] and entry["log"] == "written"
        (voice,) = entry["decisions"]
        assert (voice["reviewer"], voice["outcome"], voice["complete"], voice["decided"]) == (
            "Bob", "rejected", False, [list(PLAIN)])
        assert len(voice["missing"]) == 1 and voice["missing"][0][1] == "sector-stage-leadin"
    assert summary["conflict_count"] == 0 and summary["blocking_disagreement_count"] == 0
    assert summary["records_pending"] == 16 - 3 and counts_add_up(summary)
    assert [p["reviewer"] for p in summary["partial"]] == ["Bob", "Bob"]  # still listed as partial
    assert any("decided only part of them" in w for w in summary["warnings"])
    json.dumps(summary)  # the new lists are plain JSON too
    # the repo's own binding path: all three read rejected; none reads unreviewed
    log = _log_for(page, rows)
    for record in (PLAIN_RECORD, LEAD_RECORD, OTHER_LEAD_RECORD):
        assert resolve_review_status(log[record], page.variants[record]) == "rejected"
    # a lone APPROVAL of the plain rewrite blocks nothing: the lead-in records stay pending
    log_rows, summary = converted(page, [export_row(page.items, PLAIN, reviewer="Bob")])
    assert [(r["axis"], r["outcome"]) for r in log_rows] == [("plain", "approved")]
    assert summary["blocked_by_component_count"] == 0
    assert {LEAD_RECORD, OTHER_LEAD_RECORD} <= {tuple(p) for p in summary["pending"]}


def test_a_lone_blocked_lead_in_blocks_its_own_record_only(page):
    rows = [export_row(page.items, LEAD, reviewer="Bob", outcome="revise", notes="too long")]
    log_rows, summary = converted(page, rows)
    assert [(r["axis"], r["key"], r["outcome"], r["reviewer"]) for r in log_rows] == [
        ("persona", "industry-early", "revise", "Bob")]
    assert log_rows[0]["notes"] == "blocked component sector-stage-leadin/industry-early (revise): too long"
    assert listed(summary, "blocked_by_component") == [LEAD_RECORD]
    assert summary["blocked_by_component"][0]["blocked"] == [list(LEAD)]
    assert OTHER_LEAD_RECORD in {tuple(p) for p in summary["pending"]}  # the other lead-in is untouched
    assert PLAIN_RECORD in {tuple(p) for p in summary["pending"]}


def test_two_reviewers_each_blocking_a_different_half_make_one_row(page):
    # Nobody completed the record, but both halves are blocked, by different people.
    rows = [export_row(page.items, LEAD, reviewer="Cy", outcome="revise", competency_changed="yes",
                       notes="lead-in drifts", date="2026-10-29"),
            export_row(page.items, PLAIN, reviewer="Bob", outcome="rejected", notes="plain is wrong",
                       date="2026-10-27")]
    log_rows, summary = converted(page, rows)
    (row,) = rows_of(log_rows, LEAD_RECORD)
    assert (row["outcome"], row["competency_changed"], row["answer_changed"], row["reviewer"], row["date"]) == (
        "rejected", "y", "n", "Bob+Cy", "2026-10-29")
    assert row["notes"] == ("blocked component plain-language/plain (rejected): plain is wrong | blocked "
                            "component sector-stage-leadin/industry-early (revise, competency changed): "
                            "lead-in drifts")
    entry = next(e for e in summary["blocked_by_component"] if (e["qid"], e["axis"], e["key"]) == LEAD_RECORD)
    assert entry["blocked"] == sorted([list(LEAD), list(PLAIN)])
    assert [(d["reviewer"], d["complete"]) for d in entry["decisions"]] == [("Bob", False), ("Cy", False)]
    assert summary["conflict_count"] == 0 and counts_add_up(summary)


def test_a_row_made_of_blocking_voices_never_says_approved(page):
    # Hand-edited approvals that carry a drift flag (the page cannot write them: Approve clears both
    # flags) are rejected rows (R4, `flagged-approval`), so no converted voice is an approval that
    # only raised a flag: two such rows leave the record untouched, and a lone flagged half blocks
    # nothing.
    rows = [export_row(page.items, K1, reviewer="Ann", outcome="approved", competency_changed="yes"),
            export_row(page.items, K1, reviewer="Bob", outcome="approved", answer_changed="yes")]
    log_rows, summary = converted(page, rows)
    assert log_rows == [] and summary["rows_rejected"] == 2
    assert [r["reasons"] for r in summary["rejected"]] == [["flagged-approval"]] * 2
    assert summary["blocking_disagreement_count"] == 0 and summary["conflict_count"] == 0
    assert K1_RECORD in {tuple(p) for p in summary["pending"]}
    log_rows, summary = converted(page, [export_row(page.items, PLAIN, reviewer="Bob", outcome="approved",
                                                    answer_changed="yes")])
    assert log_rows == [] and summary["blocked_by_component_count"] == 0 and summary["partial_count"] == 0
    # What remains of the old rule is a guard inside the composer: voices that only raised flags
    # still make a 'revise' row, never an 'approved' one.
    voices = [{"reviewer": name, "reviewer_norm": name.lower(), "date": "2026-10-28", "stance": stance,
               "row_notes": ""}
              for name, stance in (("Ann", ("approved", "y", "n")), ("Bob", ("approved", "n", "y")))]
    row = _compose_blocking_row(K1_RECORD, page.variants[K1_RECORD], voices)
    assert (row["outcome"], row["competency_changed"], row["answer_changed"], row["reviewer"]) == (
        "revise", "y", "y", "Ann+Bob")


@pytest.mark.parametrize("flags", [dict(competency_changed="yes"), dict(answer_changed="yes"),
                                   dict(competency_changed="Yes", answer_changed=" YES ")])
def test_a_flagged_approval_is_rejected_and_never_written_as_an_approval(page, flags):
    # outcome approved with a 'yes' flag contradicts itself. It used to be written as an 'approved'
    # row (alone, or repeated identically) and `build` delivered it as approved; now it is a rejected
    # row, the record stays pending (a shadow voice alone decides nothing), and the row says why.
    for rows in ([export_row(page.items, K1, **flags)],
                 [export_row(page.items, K1, **flags), export_row(page.items, K1, **flags, notes="again")]):
        log_rows, summary = converted(page, rows)
        assert not rows_of(log_rows, K1_RECORD) and log_rows == []
        assert summary["rows_rejected"] == len(rows) and summary["rows_accepted"] == 0
        assert all(r["reasons"] == ["flagged-approval"] and "flag" in r["reason"] for r in summary["rejected"])
        assert K1_RECORD in {tuple(p) for p in summary["pending"]} and counts_add_up(summary)
        assert summary["conflict_count"] == 0 and summary["shadow_voice_count"] == len(rows)
    # the same row as a revise, or with the flag cleared, converts
    assert [r["outcome"] for r in converted(page, [export_row(page.items, K1, outcome="revise", **flags)])[0]] == [
        "revise"]
    assert [r["outcome"] for r in converted(page, [export_row(page.items, K1)])[0]] == ["approved"]
    # it is still a voice against a clean approval (a shadow blocking voice, the conservative choice):
    # the approval is withheld as a conflict, and no row is written for the record
    log_rows, summary = converted(page, [export_row(page.items, K1, reviewer="Ann"),
                                         export_row(page.items, K1, reviewer="Bob", **flags)])
    assert not rows_of(log_rows, K1_RECORD) and log_rows == []
    assert summary["conflict_count"] == 1 and summary["rows_rejected"] == 1 and summary["shadow_voice_count"] == 1
    assert listed(summary, "conflicts") == [K1_RECORD] and counts_add_up(summary)
    # an approval whose OTHER cell is bad lists both problems
    _, summary = converted(page, [export_row(page.items, K1, reviewer="", **flags)])
    assert summary["rejected"][0]["reasons"] == ["flagged-approval", "missing-reviewer"]
    assert summary["shadow_voice_count"] == 0  # a row with a second problem holds nothing: see below


def test_a_plain_rewrites_flagged_approval_withholds_a_clean_approval_of_every_lead_in_record_that_embeds_it(page):
    # Rev One approves every item cleanly. Bob exports a flagged approval of ONLY the plain rewrite of
    # Q006: a rejected row, never a log row, held as a shadow blocking voice on every record that
    # depends on that item -- the plain record and each lead-in record whose served stem ends with the
    # plain stem, the way a part-voice block already propagates.
    rows = approve_all(page.items) + [export_row(page.items, PLAIN, reviewer="Bob", answer_changed="yes",
                                                 notes="the key moved")]
    log_rows, summary = converted(page, rows)
    q006 = {PLAIN_RECORD, LEAD_RECORD, OTHER_LEAD_RECORD}
    assert set(listed(summary, "conflicts")) == q006 and summary["conflict_count"] == 3
    assert not [r for r in log_rows if r["qid"] == "Q006"] and len(log_rows) == 16 - 3
    assert summary["shadow_voice_count"] == 1 and summary["rows_rejected"] == 1
    assert summary["rejected"][0]["reasons"] == ["flagged-approval"] and counts_add_up(summary)
    for entry in summary["conflicts"]:
        is_lead_in = entry["axis"] == "persona"
        shadow = [d for d in entry["decisions"] if d.get("rejected_row")]
        assert [(d["reviewer"], d["outcome"], d["competency_changed"], d["answer_changed"], d["notes"])
                for d in shadow] == [("Bob", "approved", "n", "y", "the key moved")]
        assert [d["reviewer"] for d in entry["decisions"] if not d.get("rejected_row")] == ["Rev One"]
        assert shadow[0]["decided"] == [list(PLAIN)] and shadow[0]["complete"] is (not is_lead_in)
        assert shadow[0]["missing"] == ([["Q006", "sector-stage-leadin", entry["key"]]] if is_lead_in else [])
        assert entry["log"] == "withheld"
    # through the repo's binding path none of the three reads as approved; every other record does
    status = join_review_status(page.variants, _log_for(page, rows))
    assert {k for k in q006 if status[k]["review_status"] == "approved"} == set()
    assert all(status[k]["review_status"] == "approved" for k in page.variants if k[0] != "Q006")
    # Bob decided nothing but a flagged half: he is no partial reviewer (a partial voice is a decision)
    assert not [p for p in summary["partial"] if p["reviewer"] == "Bob"]
    # the control: with the flag cleared (Bob approves the plain rewrite cleanly) nothing conflicts
    rows[-1] = export_row(page.items, PLAIN, reviewer="Bob")
    log_rows, summary = converted(page, rows)
    assert summary["conflict_count"] == 0 and summary["shadow_voice_count"] == 0 and len(log_rows) == 16 + 1


def test_a_shadow_voice_never_joins_a_composed_row_or_counts_as_agreement(page):
    # Real blocking voices plus a shadow voice give exactly what the real blocking voices give alone:
    # the same rows, the same lists and counts (only the rejected row and its count are added).
    def stripped(summary):
        return {k: v for k, v in summary.items()
                if k not in ("rows_read", "rows_rejected", "rejected", "shadow_voice_count")}
    cases = {
        # voices that differ: ONE merged row for both of them
        "merged": ([export_row(page.items, K1, reviewer="Ann", outcome="rejected", notes="a"),
                    export_row(page.items, K1, reviewer="Bob", outcome="revise", answer_changed="yes",
                               notes="b")], K1),
        # voices that hold ONE blocking decision: a row for each, not a merged row (a shadow stance is
        # never the same stance, so counting it as agreement would turn this into one merged row)
        "agreed": ([export_row(page.items, K1, reviewer="Ann", outcome="rejected"),
                    export_row(page.items, K1, reviewer="Bob", outcome="rejected")], K1),
        # nobody completed the lead-in records: a blocked component; the plain record: two voices
        "component": ([export_row(page.items, PLAIN, reviewer="Ann", outcome="rejected"),
                       export_row(page.items, PLAIN, reviewer="Bob", outcome="revise",
                                  competency_changed="yes")], PLAIN),
    }
    for name, (base, item) in cases.items():
        shadow_row = export_row(page.items, item, reviewer="Cy", competency_changed="yes", notes="shadow note")
        alone, with_shadow = converted(page, base), converted(page, base + [shadow_row])
        assert with_shadow[0] == alone[0], name
        assert stripped(with_shadow[1]) == stripped(alone[1]), name
        assert (alone[1]["shadow_voice_count"], with_shadow[1]["shadow_voice_count"]) == (0, 1), name
        assert with_shadow[1]["rows_rejected"] == alone[1]["rows_rejected"] + 1, name
        assert with_shadow[1]["conflict_count"] == 0 and counts_add_up(with_shadow[1]), name
        assert "Cy" not in json.dumps([with_shadow[0], with_shadow[1]["blocking_disagreements"],
                                       with_shadow[1]["blocked_by_component"], with_shadow[1]["partial"]]), name
    # and the cases are what they claim to be
    assert [r["reviewer"] for r in rows_of(converted(page, cases["merged"][0])[0], K1_RECORD)] == ["Ann+Bob"]
    assert [r["reviewer"] for r in rows_of(converted(page, cases["agreed"][0])[0], K1_RECORD)] == ["Ann", "Bob"]
    component = converted(page, cases["component"][0])[1]
    assert set(listed(component, "blocked_by_component")) == {LEAD_RECORD, OTHER_LEAD_RECORD}
    assert listed(component, "blocking_disagreements") == [PLAIN_RECORD]


def test_a_record_with_only_shadow_voices_stays_pending_and_a_row_with_another_problem_holds_nothing(page):
    # shadow voices alone: pending, no row, no conflict (as before the shadow rule)
    rows = [export_row(page.items, K1, reviewer="Ann", competency_changed="yes"),
            export_row(page.items, K1, reviewer="Bob", answer_changed="yes")]
    log_rows, summary = converted(page, rows)
    assert log_rows == [] and summary["conflict_count"] == 0 and summary["shadow_voice_count"] == 2
    assert K1_RECORD in {tuple(p) for p in summary["pending"]} and counts_add_up(summary)
    log_rows, summary = converted(page, [export_row(page.items, PLAIN, reviewer="Bob", answer_changed="yes")])
    assert log_rows == [] and summary["conflict_count"] == 0 and summary["shadow_voice_count"] == 1
    assert {PLAIN_RECORD, LEAD_RECORD, OTHER_LEAD_RECORD} <= {tuple(p) for p in summary["pending"]}
    # a flagged approval that has ANOTHER problem too is a plain rejected row and holds nothing: Ann's
    # clean approval stands next to each of these
    ann = export_row(page.items, K1, reviewer="Ann")
    flagged = dict(competency_changed="yes")
    for what, overrides, kwargs, other in (
            ("no reviewer", dict(reviewer=""), {}, "missing-reviewer"),
            ("placeholder 'me'", dict(reviewer="me"), {}, "placeholder-reviewer"),
            ("placeholder 'A reviewer'", dict(reviewer="A reviewer"), {}, "placeholder-reviewer"),
            ("ill-formed date", dict(date="20261029"), {}, "bad-date"),
            ("another build's sha", dict(variant_sha="f" * 16), {}, "sha-mismatch"),
            ("unknown item", dict(qid="Q999"), {}, "unknown-item"),
            ("a bad second flag", dict(answer_changed="maybe"), {}, "bad-flag"),
            ("predates the page build", dict(date="2026-10-20"), dict(not_before="2026-10-25"),
             "predates-page-build")):
        bob = export_row(page.items, K1, **{"reviewer": "Bob", **flagged, **overrides})
        log_rows, summary = converted(page, [ann, bob], **kwargs)
        assert len(summary["rejected"]) == 1, what
        reasons = summary["rejected"][0]["reasons"]
        assert "flagged-approval" in reasons and other in reasons, what
        assert [(r["reviewer"], r["outcome"]) for r in rows_of(log_rows, K1_RECORD)] == [("Ann", "approved")], what
        assert summary["conflict_count"] == 0 and summary["shadow_voice_count"] == 0, what
    # the other checks are what leaves a flagged approval as ONLY a flagged approval: the same row
    # with the date check passed is a shadow voice
    bob = export_row(page.items, K1, reviewer="Bob", date="2026-10-26", **flagged)
    log_rows, summary = converted(page, [ann, bob], not_before="2026-10-25")
    assert summary["conflict_count"] == 1 and summary["shadow_voice_count"] == 1 and log_rows == []


def test_shadow_voices_do_not_depend_on_row_order_and_pool_a_reviewers_flagged_rows(page):
    rows = approve_all(page.items) + [
        export_row(page.items, PLAIN, reviewer="Bob", competency_changed="yes", notes="n1", date="2026-10-27"),
        export_row(page.items, PLAIN, reviewer=" bob ", answer_changed="yes", notes="n2", date="2026-10-29"),
        export_row(page.items, LEAD, reviewer="BOB", competency_changed="yes", date="2026-10-28"),
        # the clean approver's own flagged row on the same item (a second export of hers): any reviewer
        export_row(page.items, K1, reviewer="Rev One", answer_changed="yes")]
    reference = converted(page, rows)
    log_rows, summary = reference
    assert set(listed(summary, "conflicts")) == {K1_RECORD, PLAIN_RECORD, LEAD_RECORD, OTHER_LEAD_RECORD}
    assert summary["shadow_voice_count"] == 4 and summary["rows_rejected"] == 4 and counts_add_up(summary)
    assert not [r for r in log_rows if (r["qid"], r["axis"], r["key"]) in set(listed(summary, "conflicts"))]
    by_record = {(e["qid"], e["axis"], e["key"]): e for e in summary["conflicts"]}
    # Bob's three rows (two spellings of one name) are ONE voice on each record they touch, flags OR'd
    lead = [d for d in by_record[LEAD_RECORD]["decisions"] if d.get("rejected_row")]
    assert len(lead) == 1 and _norm_reviewer(lead[0]["reviewer"]) == "bob"
    assert (lead[0]["competency_changed"], lead[0]["answer_changed"], lead[0]["date"], lead[0]["notes"],
            lead[0]["complete"]) == ("y", "y", "2026-10-29", "n1 | n2", True)
    other = [d for d in by_record[OTHER_LEAD_RECORD]["decisions"] if d.get("rejected_row")]
    assert len(other) == 1 and other[0]["complete"] is False and other[0]["decided"] == [list(PLAIN)]
    k1 = by_record[K1_RECORD]["decisions"]
    assert [(d["reviewer"], d["outcome"], d.get("rejected_row", False)) for d in k1] == [
        ("Rev One", "approved", False), ("Rev One", "approved", True)]
    for seed in range(1, 8):
        shuffled = list(rows)
        random.Random(seed).shuffle(shuffled)
        again = converted(page, shuffled)
        assert again[0] == log_rows
        for field in ("conflicts", "pending", "partial", "superseded", "shadow_voice_count", "conflict_count"):
            assert again[1][field] == summary[field], field


def test_a_merged_row_does_not_depend_on_the_order_the_rows_arrive_in(page):
    rows = [export_row(page.items, LEAD, reviewer="Ann", outcome="rejected", notes="a1"),
            export_row(page.items, PLAIN, reviewer="Ann", outcome="revise", notes="a2"),
            export_row(page.items, LEAD, reviewer="Bob", outcome="revise", answer_changed="yes", notes="b1"),
            export_row(page.items, PLAIN, reviewer="Cy", outcome="rejected", competency_changed="yes",
                       notes="c1")]
    reference = converted(page, rows)
    # the lead-in record (Ann complete; Bob and Cy each blocked a half) and the plain record (Ann
    # revise, Cy rejected) are blocking disagreements; the other lead-in record is blocked by the
    # plain rewrite alone (Ann and Cy both blocked it; nobody decided that record's lead-in)
    assert listed(reference[1], "blocking_disagreements") == [LEAD_RECORD, PLAIN_RECORD]
    assert listed(reference[1], "blocked_by_component") == [OTHER_LEAD_RECORD]
    (row,) = rows_of(reference[0], LEAD_RECORD)
    assert (row["outcome"], row["reviewer"], row["competency_changed"], row["answer_changed"]) == (
        "rejected", "Ann+Bob+Cy", "y", "y")
    for order in itertools.permutations(rows):
        log_rows, summary = converted(page, list(order))
        assert log_rows == reference[0]
        for field in ("conflicts", "blocking_disagreements", "blocked_by_component", "partial", "pending"):
            assert summary[field] == reference[1][field], field


def test_a_record_every_reviewer_blocked_is_never_delivered_even_with_include_unreviewed(
        page, sample_bank, sample_labels):
    # Two rejections that differ in a flag (a scenario version), a rejection and a revise (a regional
    # version), and a lone rejection of a plain rewrite (the lead-in record that embeds it). Under
    # the earlier rule the first two read 'unreviewed' and `--include-unreviewed` delivered them
    # (techniques rule F4: rejected text is never delivered under any flag).
    east_asia = ("Q003", "region", "east-asia")
    rows = [export_row(page.items, K1, reviewer="Ann", outcome="rejected"),
            export_row(page.items, K1, reviewer="Bob", outcome="rejected", answer_changed="yes"),
            export_row(page.items, east_asia, reviewer="Ann", outcome="rejected"),
            export_row(page.items, east_asia, reviewer="Bob", outcome="revise"),
            export_row(page.items, PLAIN, reviewer="Cy", outcome="rejected")]
    variants = join_review_status(page.variants, _log_for(page, rows))
    blocked_records = (K1_RECORD, ("Q003", "region", "east_asia"), LEAD_RECORD)
    assert [variants[k]["review_status"] for k in blocked_records] == ["rejected"] * 3  # revise + rejected
    for include in (False, True):
        delivered = _delivered(sample_bank, sample_labels, variants, include_unreviewed=include)
        for qid in ("Q001", "Q003", "Q006"):
            assert delivered[qid].variant_axis is None, (qid, include)  # the original, not blocked text
    # the control: records nobody decided ARE delivered as drafts under the flag, so the check above bites
    undecided = join_review_status(page.variants, {})
    delivered = _delivered(sample_bank, sample_labels, undecided, include_unreviewed=True)
    assert [(delivered[q].variant_axis, delivered[q].review_status) for q in ("Q001", "Q003", "Q006")] == [
        ("persona", "unreviewed"), ("region", "unreviewed"), ("persona", "unreviewed")]
    assert _delivered(sample_bank, sample_labels, undecided, include_unreviewed=False)["Q001"].variant_axis is None


def _delivered(sample_bank, sample_labels, variants, *, include_unreviewed):
    """What a build for industry / early stage / east_asia delivers, by qid."""
    placement = Placement(persona="industry", region="east_asia", career_stage="early", preferred_format="",
                          strong=(), weak=(), needs_human=False, reason="")
    ordered = apply_techniques(sample_bank, sample_labels, placement,
                               BuildConfig(techniques=(), seed=0, include_unreviewed=include_unreviewed),
                               variants, random.Random(1))
    return {i.question.qid: i for i in ordered.items}


def test_the_same_reviewer_deciding_again_supersedes_the_earlier_row(page):
    k = ("Q001", "sector-stage", "industry-early")
    rows = [export_row(page.items, k, outcome="revise", date="2026-10-28"),
            export_row(page.items, k, outcome="approved", date="2026-10-29"),
            export_row(page.items, k, outcome="rejected", date="2026-10-27")]  # older, listed last
    log_rows, summary = converted(page, rows)
    assert [(r["outcome"], r["date"]) for r in log_rows] == [("approved", "2026-10-29")]
    assert summary["superseded_rows"] == 2 and summary["conflict_count"] == 0
    assert len(summary["superseded"]) == 2  # both changed the outcome
    assert [s["same_date"] for s in summary["superseded"]] == [False, False]
    # an identical repeat is counted but not listed
    log_rows, summary = converted(page, [export_row(page.items, k), export_row(page.items, k)])
    assert len(log_rows) == 1 and summary["superseded_rows"] == 1 and summary["superseded"] == []


@pytest.mark.parametrize("first, second", [
    (dict(outcome="revise"), dict(outcome="approved")),
    (dict(outcome="approved"), dict(outcome="revise")),
    (dict(outcome="approved"), dict(outcome="rejected")),
    (dict(outcome="revise"), dict(outcome="rejected", answer_changed="yes")),
    (dict(outcome="revise", competency_changed="yes"), dict(outcome="revise")),
])
def test_a_same_day_tie_keeps_the_more_severe_decision_whatever_the_file_order(page, first, second):
    # The page stamps a date, not a time, so one reviewer who changes their mind on the same day
    # exports two rows with equal dates. The choice must not depend on which file was read last.
    k = ("Q001", "sector-stage", "industry-early")
    severe = max((first, second), key=lambda d: (("approved", "revise", "rejected").index(d["outcome"]),
                                                 d.get("competency_changed") == "yes",
                                                 d.get("answer_changed") == "yes"))
    for order in ((first, second), (second, first)):
        rows = [export_row(page.items, k, **overrides) for overrides in order]
        log_rows, summary = converted(page, rows)
        assert [r["outcome"] for r in log_rows] == [severe["outcome"]]
        assert (log_rows[0]["competency_changed"] == "y") == (severe.get("competency_changed") == "yes")
        assert (log_rows[0]["answer_changed"] == "y") == (severe.get("answer_changed") == "yes")
        assert summary["superseded_rows"] == 1 and summary["superseded"][0]["same_date"] is True


def test_two_spellings_of_one_name_are_told_apart_the_same_way_in_either_order(page):
    k = ("Q001", "sector-stage", "industry-early")
    rows = [export_row(page.items, k, reviewer="Rev One"), export_row(page.items, k, reviewer="rev  one")]
    first, second = converted(page, rows), converted(page, rows[::-1])
    assert first[0] == second[0] and len(first[0]) == 1  # one reviewer, one row, one spelling kept
    assert first[1]["superseded_rows"] == 1 and first[1]["superseded"] == []


def test_the_composed_and_decomposed_spellings_of_one_name_are_one_reviewer(page):
    # "José Núñez" typed on one machine is é/ñ as single code points (NFC) and on another as a base
    # letter plus a combining mark (NFD): the same person, two different strings. Without NFKC
    # they were two reviewers, so an approval and a block from one person read as a CONFLICT.
    name = "Jos" + chr(0xE9) + " N" + chr(0xFA) + chr(0xF1) + "ez"  # built with chr() so the test cannot depend on how an editor saved it
    nfc, nfd = unicodedata.normalize("NFC", name), unicodedata.normalize("NFD", name)
    assert nfc != nfd and len(nfd) > len(nfc)
    assert _norm_reviewer(nfc) == _norm_reviewer(nfd) == _norm_reviewer(
        "  JOS" + chr(0xC9) + "   N" + chr(0xDA) + chr(0xD1) + "EZ ")
    assert _norm_reviewer(nfc) != _norm_reviewer("Jose Nunez")  # a different spelling stays a different name
    rows = [export_row(page.items, K1, reviewer=nfc, outcome="approved"),
            export_row(page.items, K1, reviewer=nfd, outcome="rejected")]  # the same day
    for order in (rows, rows[::-1]):
        log_rows, summary = converted(page, order)
        assert summary["conflict_count"] == 0 and summary["superseded_rows"] == 1
        (row,) = rows_of(log_rows, K1_RECORD)
        assert row["outcome"] == "rejected"  # one reviewer who decided twice: the more severe wins
        assert _norm_reviewer(row["reviewer"]) == _norm_reviewer(name)
    # two spellings of one name who agree are one row, not two
    log_rows, summary = converted(page, [export_row(page.items, K1, reviewer=nfc),
                                         export_row(page.items, K1, reviewer=nfd)])
    assert len(rows_of(log_rows, K1_RECORD)) == 1 and summary["superseded_rows"] == 1
    # the two halves of a lead-in record decided under the two spellings are one reviewer's decision
    log_rows, summary = converted(page, [export_row(page.items, LEAD, reviewer=nfc),
                                         export_row(page.items, PLAIN, reviewer=nfd)])
    assert len(rows_of(log_rows, LEAD_RECORD)) == 1
    assert [(p["qid"], p["axis"], p["key"]) for p in summary["partial"]] == [OTHER_LEAD_RECORD]  # not LEAD_RECORD
    # compatibility forms fold too, so a placeholder cannot hide behind full-width letters
    fullwidth_me = chr(0xFF4D) + chr(0xFF45)
    assert _norm_reviewer(fullwidth_me) == "me"
    assert _norm_reviewer("A" + chr(0xA0) + "Reviewer") == "a reviewer"
    _, summary = converted(page, [export_row(page.items, K1, reviewer=fullwidth_me)])
    assert summary["rejected"][0]["reasons"] == ["placeholder-reviewer"]


def _placed(row, file, number):
    """The row as `read_page_export` would hand it over: with the file and spreadsheet row it came from."""
    return dict(row, _file=file, _row=number)


def test_the_superseded_list_does_not_depend_on_the_order_the_rows_arrive_in(page):
    # One reviewer decides one item three times. Two rows are dropped; both changed the outcome, so
    # both are listed -- and the list reads oldest first whichever way the rows arrive (it used to
    # follow input order: 36 of 40 seeds of a verifier's fuzz listed the same entries differently).
    rows = [_placed(export_row(page.items, K1, outcome="rejected", date="2026-10-27"), "d.csv", 2),
            _placed(export_row(page.items, K1, outcome="revise", date="2026-10-28"), "d.csv", 3),
            _placed(export_row(page.items, K1, outcome="approved", date="2026-10-29"), "d.csv", 4)]
    expected = [
        {"qid": "Q001", "axis": "sector-stage", "key": "industry-early", "reviewer": "Rev One",
         "kept": "d.csv row 4", "dropped": "d.csv row 2", "same_date": False},
        {"qid": "Q001", "axis": "sector-stage", "key": "industry-early", "reviewer": "Rev One",
         "kept": "d.csv row 4", "dropped": "d.csv row 3", "same_date": False}]
    seen = set()
    for order in itertools.permutations(rows):
        log_rows, summary = converted(page, list(order))
        assert summary["superseded"] == expected
        assert summary["superseded_rows"] == 2
        assert [(r["outcome"], r["date"]) for r in log_rows] == [("approved", "2026-10-29")]
        seen.add(tuple(r["_row"] for r in order))
    assert len(seen) == 6  # all six input orders were tried


def test_the_kept_row_and_the_superseded_list_do_not_depend_on_file_order_when_rows_tie(page):
    # Two exports carry the very same decision; a third, older row says something else. Which of the
    # identical rows is "kept" must not depend on which export comes first.
    same_a = _placed(export_row(page.items, K1, outcome="approved", date="2026-10-29"), "a.csv", 2)
    same_b = _placed(export_row(page.items, K1, outcome="approved", date="2026-10-29"), "b.csv", 2)
    older = _placed(export_row(page.items, K1, outcome="rejected", date="2026-10-27"), "c.csv", 2)
    results = set()
    for order in itertools.permutations([same_a, same_b, older]):
        _, summary = converted(page, list(order))
        results.add(json.dumps(summary["superseded"], sort_keys=True))
        assert [(s["kept"], s["dropped"]) for s in summary["superseded"]] == [("b.csv row 2", "c.csv row 2")]
        assert summary["superseded_rows"] == 2  # the identical repeat and the older row
    assert len(results) == 1


def test_summary_counts_add_up(page):
    rows = approve_all(page.items)[:10]
    rows[0]["outcome"] = "bogus"  # one rejected row among ten
    contested = ("Q001", "sector-stage", "industry-early")  # the second row of the sorted ten
    assert (rows[1]["qid"], rows[1]["axis"], rows[1]["key"]) == contested
    rows.append(export_row(page.items, contested, reviewer="Other", outcome="rejected"))  # against it
    log_rows, summary = converted(page, rows)
    assert summary["rows_read"] == 11
    assert summary["rows_read"] == summary["rows_accepted"] + summary["rows_rejected"]
    assert summary["items_total"] == 16
    assert summary["items_decided"] + summary["items_pending"] == 16
    assert summary["records_total"] == 16
    assert summary["conflict_count"] == summary["records_conflicted"] >= 1
    assert (summary["records_converted"] + summary["records_pending"] + summary["records_conflicted"]
            + summary["records_edited"]) == 16
    assert summary["records_pending"] == len(summary["pending"])
    assert summary["rows_converted"] == len(log_rows)
    assert summary["partial_count"] == len(summary["partial"])
    assert summary["unbound_composite_count"] == 6 == len(summary["unbound_composite"])
    json.dumps(summary)  # the summary is plain JSON


def test_a_record_edited_after_the_import_is_not_converted(page):
    path = page.variants_dir / "persona" / "industry-early" / "Q001.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["stem"] = record["stem"] + " (hand-edited)"
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    variants = load_variants(page.variants_dir)
    log_rows, summary = convert_page_export(approve_all(page.items), variants)
    assert summary["records_edited"] == 1 and summary["edited"] == [["Q001", "persona", "industry-early"]]
    assert len(log_rows) == 15
    assert ("Q001", "persona", "industry-early") not in {(r["qid"], r["axis"], r["key"]) for r in log_rows}


def _rewrite_record(page, key, **changes):
    """Edit a record file of the import in place and restamp its variant_sha, as a careful hand
    edit (or a script) would."""
    path = page.variants_dir / key[1] / key[2] / f"{key[0]}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record.update(changes)
    record["variant_sha"] = compute_variant_sha(record)
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    return load_variants(page.variants_dir)


@pytest.mark.parametrize("key, field, change", [
    (("Q001", "persona", "industry-early"), "stem", lambda r: r["stem"] + " (hand-edited)"),
    (("Q001", "persona", "academia-late"), "correct", lambda r: r["correct"] + " (hand-edited)"),
    (("Q001", "persona", "industry-early"), "distractors",
     lambda r: [r["distractors"][0] + "!"] + r["distractors"][1:]),
    (("Q001", "persona", "industry-early"), "distractors", lambda r: r["distractors"][::-1]),  # other positions
    (("Q006", "persona", "industry-early"), "stem", lambda r: r["stem"] + " (hand-edited)"),  # lead-in, 2 items
    (("Q003", "persona", "academia-late"), "correct", lambda r: r["correct"] + " (hand-edited)"),  # no plain item
    (("Q003", "region", "east_asia"), "stem", lambda r: "Reworded. " + r["stem"]),
    (("Q006", "plain", "plain"), "distractors", lambda r: r["distractors"][:2] + [r["distractors"][2] + "!"]),
])
def test_a_record_edited_and_restamped_is_found_through_the_page_sha(page, key, field, change):
    # Editing a record's text AND recomputing its variant_sha hides the edit from the variant_sha
    # check, which compares the stored value with the text. The record's stem and answer texts must
    # also hash to the page sha of the item the record was made from (its component_shas), and
    # after an edit they no longer do.
    variants = _rewrite_record(page, key, **{field: change(page.variants[key])})
    assert variants[key]["variant_sha"] == compute_variant_sha(variants[key])  # the first check is blind to it
    assert edit_check(variants[key]) == "page_sha" and not primary_text_matches_page_sha(variants[key])
    log_rows, summary = convert_page_export(approve_all(page.items), variants)
    assert summary["records_edited"] == 1 and summary["edited"] == [list(key)]
    (detail,) = summary["edited_detail"]
    assert (detail["qid"], detail["axis"], detail["key"], detail["check"], detail["reason"]) == (
        *key, "page_sha", "page_sha")
    assert detail["detail"].startswith("page_sha: ") and summary["manifest"] == {"checked": False}
    assert not rows_of(log_rows, key) and len(log_rows) == 15  # no row binds the approval to the edit
    assert counts_add_up(summary) and summary["records_pending"] == 0
    assert any("edited after the import" in w for w in summary["warnings"])


def test_a_hint_only_edit_is_a_blind_spot_of_the_page_sha_that_the_manifest_closes(page):
    # The page sha covers the stem and the four options, not the hint. A hint edit with a restamped
    # variant_sha therefore passes both checks that need no manifest; the records fingerprint changes
    # (the control for that), and the import manifest, which holds the variant_sha, sees it.
    key = ("Q001", "persona", "industry-early")
    before = records_fingerprint(page.variants)
    variants = _rewrite_record(page, key, hint="a different hint")
    assert edit_check(variants[key]) is None
    log_rows, summary = convert_page_export(approve_all(page.items), variants)
    assert summary["records_edited"] == 0 and len(log_rows) == 16
    assert summary["records_fingerprint"] != before
    log_rows, summary = convert_page_export(approve_all(page.items), variants,
                                            manifest=read_draft2_manifest(page.variants_dir))
    assert summary["records_edited"] == 1 and summary["edited"] == [list(key)] and len(log_rows) == 15
    assert summary["edited_detail"][0]["reason"] == "manifest"
    # without the restamp the variant_sha check does catch a hint edit
    path = page.variants_dir / key[1] / key[2] / f"{key[0]}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["variant_sha"] = page.variants[key]["variant_sha"]
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    stale = load_variants(page.variants_dir)
    assert edit_check(stale[key]) == "variant_sha"
    assert convert_page_export(approve_all(page.items), stale)[1]["records_edited"] == 1


def test_no_unedited_record_is_taken_for_edited_and_unreadable_ones_count_as_edited(page):
    assert all(edit_check(r) is None and primary_text_matches_page_sha(r) for r in page.variants.values())
    assert convert_page_export(approve_all(page.items), page.variants)[1]["records_edited"] == 0
    sample = page.variants[("Q001", "persona", "industry-early")]
    for broken in ({"stem": 5}, {"distractors": "abc"}, {"distractors": ["a", "b"]}, {"correct": None},
                   {"components": []}):
        assert edit_check({**sample, **broken}) is not None, broken  # and nothing raises


def test_a_record_with_inconsistent_components_is_refused(page):
    variants = dict(page.variants)
    key = ("Q006", "persona", "industry-early")
    variants[key] = {**variants[key], "component_shas": ["0" * 16, "1" * 16]}
    with pytest.raises(ReviewPageError, match="component_shas"):
        convert_page_export([], variants)
    variants[key] = {**page.variants[key], "provenance_id": "draft2:" + "f" * 16}
    with pytest.raises(ReviewPageError, match="provenance_id"):
        convert_page_export([], variants)
    variants[key] = {k: v for k, v in page.variants[key].items() if k != "components"}
    with pytest.raises(ReviewPageError, match="components"):
        convert_page_export([], variants)


def test_two_records_that_disagree_about_the_sha_of_one_page_item_are_refused(page):
    # The plain rewrite of Q006 is a component of its own record AND of both Q006 lead-in records. A
    # plain record that is consistent in itself but holds another sha for that page item cannot be
    # the same page as the lead-in records, and `_item_registry` says so rather than keep one of the two.
    other = "e" * 16
    plain = ("Q006", "plain", "plain")
    rec = copy.deepcopy(page.variants[plain])
    rec["components"][0]["sha"] = other
    rec["component_shas"] = [other]
    rec["provenance_id"] = "draft2:" + other  # self-consistent: record_components accepts it alone
    variants = dict(page.variants)
    variants[plain] = rec
    assert _item_registry({plain: rec})[("Q006", "plain-language", "plain")]["sha"] == other
    with pytest.raises(ReviewPageError, match="disagree about the sha of page item"):
        _item_registry({k: v for k, v in variants.items() if k[0] == "Q006"})
    with pytest.raises(ReviewPageError, match="disagree about the sha of page item"):
        convert_page_export([], variants)
    # the unedited records agree, and every item lists the records that depend on it
    registry = _item_registry(page.variants)
    assert registry[("Q006", "plain-language", "plain")]["records"] == [
        ("Q006", "persona", "academia-late"), ("Q006", "persona", "industry-early"), plain]
    assert len(registry) == 16


def test_records_that_are_not_draft2_imports_are_left_alone(page):
    variants = dict(page.variants)
    variants[("Q001", "persona", "industry")] = {"source": "llm", "stem": "generated", "correct": "x",
                                                  "distractors": ["a", "b", "c"], "hint": ""}
    log_rows, summary = convert_page_export(approve_all(page.items), variants)
    assert summary["records_total"] == 16 and len(log_rows) == 16
    assert draft2_kpi_keys(variants)["persona_keys"] == ("industry-early", "academia-late")


# ============================================================ the import manifest (fix round 3)
SWAP_KEYS = [("Q001", "persona", "industry-early"),   # a scenario version
             ("Q006", "persona", "industry-early"),   # a lead-in record (two page items)
             ("Q003", "region", "east_asia"),         # a regional version
             ("Q006", "plain", "plain")]              # a plain-language rewrite


def _answer_swap(rec):
    """(correct, distractors) for ``rec`` with ANOTHER of its four options marked as the answer. The
    four options are rebuilt from the record (the position at which they hash to the page sha of the
    primary item), the next position's text becomes the correct one and the other three keep their
    letter order: what a careful editor does, and a change of the answer key that the page sha (the
    stem and the four options, not which one is right) cannot see."""
    sha = rec["components"][0]["sha"]
    for p in range(4):
        texts = rec["distractors"][:p] + [rec["correct"]] + rec["distractors"][p:]
        if page_item_sha(rec["stem"], dict(zip(LETTERS, texts))) == sha:
            q = (p + 1) % 4
            return texts[q], texts[:q] + texts[q + 1:]
    raise AssertionError("the record's options do not match its page sha")


def _swap_answer(page, key):
    """Swap the record's correct answer for another option and restamp the variant_sha."""
    correct, distractors = _answer_swap(page.variants[key])
    return _rewrite_record(page, key, correct=correct, distractors=distractors)


def _edit_file(page, key, mutate):
    """Edit a record file of the import in place, without restamping anything."""
    path = page.variants_dir / key[1] / key[2] / f"{key[0]}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    mutate(record)
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    return load_variants(page.variants_dir)


def test_the_import_writes_a_manifest_next_to_the_records(page):
    path = page.variants_dir / DRAFT2_MANIFEST_NAME
    assert DRAFT2_MANIFEST_NAME == "draft2-manifest.json" and path.is_file()
    manifest = read_draft2_manifest(page.variants_dir)
    assert manifest["name"] == "draft2-manifest.json" and manifest["records"] == 16
    assert set(manifest["entries"]) == set(page.variants) and len(manifest["entries"]) == 16
    for key, entry in manifest["entries"].items():
        rec = page.variants[key]
        assert entry["variant_sha"] == compute_variant_sha(rec) == rec["variant_sha"]
        assert len(entry["variant_sha"]) == 64 and len(entry["page_sha"]) == 16
        assert entry["page_sha"] == rec["components"][0]["sha"] == entry["component_shas"][0]
        assert entry["component_shas"] == rec["component_shas"]
    # a lead-in record depends on two page items, every other kind on one
    assert len(manifest["entries"][LEAD_RECORD]["component_shas"]) == 2
    assert len(manifest["entries"][K1_RECORD]["component_shas"]) == 1
    assert manifest["records_fingerprint"] == records_fingerprint(page.variants)
    assert manifest["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    # plain JSON with LF ends and no clock: the same page gives the same bytes ...
    raw = path.read_bytes()
    assert b"\r" not in raw and raw.endswith(b"\n")
    write_draft2_variants(page.records, page.variants_dir)
    assert path.read_bytes() == raw
    assert json.loads(raw.decode("utf-8")) == build_draft2_manifest(page.records)
    assert write_draft2_manifest(page.records, page.variants_dir) == path and path.read_bytes() == raw
    # ... and the file is invisible to the readers of the <axis>/<key>/<qid>.json layout
    assert len(load_variants(page.variants_dir)) == 16
    assert orphaned_draft2_files(page.records, page.variants_dir) == []


def test_a_refused_import_writes_no_manifest(tmp_path):
    data = fake_page_data()
    records = build_draft2_records(data, {})
    clash = tmp_path / "variants" / "region" / "east_asia" / "Q003.json"
    clash.parent.mkdir(parents=True)
    clash.write_text(json.dumps({"qid": "Q003", "source": "llm"}), encoding="utf-8")
    with pytest.raises(ReviewPageError, match="not draft-2 imports"):
        write_draft2_variants(records, tmp_path / "variants")
    assert not (tmp_path / "variants" / DRAFT2_MANIFEST_NAME).exists()
    assert write_draft2_variants(records, tmp_path / "variants", overwrite=True) == 16
    assert read_draft2_manifest(tmp_path / "variants")["records"] == 16


def test_a_manifest_that_cannot_be_used_is_refused_not_ignored(page):
    path = page.variants_dir / DRAFT2_MANIFEST_NAME
    good = json.loads(path.read_text(encoding="utf-8"))

    def broken(mutate):
        data = copy.deepcopy(good)
        mutate(data)
        return data
    other64, other16 = "ab" * 32, "cd" * 8
    cases = [
        ("not JSON", "{", "cannot read the import manifest"),
        ("not a dict", [1, 2], "not a draft-2 import manifest"),
        ("wrong kind", broken(lambda d: d.update(kind="other")), "not a draft-2 import manifest"),
        ("wrong version", broken(lambda d: d.update(version=2)), "not a draft-2 import manifest"),
        ("records not a list", broken(lambda d: d.update(records={})), "not a draft-2 import manifest"),
        ("entry not a dict", broken(lambda d: d["records"].__setitem__(0, "x")), "entry 0"),
        ("empty qid", broken(lambda d: d["records"][0].update(qid="")), "entry 0"),
        ("bad variant_sha", broken(lambda d: d["records"][1].update(variant_sha="xyz")), "entry 1"),
        ("upper-case variant_sha", broken(lambda d: d["records"][1].update(
            variant_sha=d["records"][1]["variant_sha"].upper())), "entry 1"),
        ("bad page_sha", broken(lambda d: d["records"][2].update(page_sha="nothex")), "entry 2"),
        ("page_sha is not the first component", broken(lambda d: d["records"][2].update(page_sha=other16)),
         "entry 2"),
        ("no components", broken(lambda d: d["records"][3].update(component_shas=[])), "entry 3"),
        ("bad component", broken(lambda d: d["records"][3]["component_shas"].append("zz")), "entry 3"),
        ("listed twice", broken(lambda d: d["records"].append(copy.deepcopy(d["records"][0]))), "listed twice"),
        ("record_count", broken(lambda d: d.update(record_count=15)), "does not agree with itself"),
        ("records_fingerprint", broken(lambda d: d.update(records_fingerprint=other64)),
         "does not agree with itself"),
        ("an entry's sha edited alone", broken(lambda d: d["records"][0].update(variant_sha=other64)),
         "does not agree with itself"),
    ]
    for name, data, match in cases:
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        with pytest.raises(ReviewPageError, match=match):
            read_draft2_manifest(page.variants_dir)
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(ReviewPageError, match="cannot read the import manifest"):
        read_draft2_manifest(page.variants_dir)
    # a BOM (an editor's re-save) is tolerated; no file at all is None, not an error
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps(good).encode("utf-8"))
    assert read_draft2_manifest(page.variants_dir)["records"] == 16
    path.unlink()
    assert read_draft2_manifest(page.variants_dir) is None


def test_the_manifest_finds_nothing_in_an_unedited_import(page):
    manifest = read_draft2_manifest(page.variants_dir)
    assert manifest_departures(page.variants, manifest) == {} and manifest_missing(page.variants, manifest) == []
    log_rows, summary = convert_page_export(approve_all(page.items), page.variants, manifest=manifest)
    assert summary["records_edited"] == 0 and summary["edited_detail"] == [] and len(log_rows) == 16
    assert summary["manifest_missing_count"] == 0 and summary["manifest_missing"] == []
    assert summary["warnings"] == [] and counts_add_up(summary)
    assert summary["manifest"] == {"checked": True, "file": "draft2-manifest.json", "sha256": manifest["sha256"],
                                   "records": 16, "records_fingerprint": records_fingerprint(page.variants)}
    # the manifest changes nothing about what converts: the same log with and without it
    assert log_rows == convert_page_export(approve_all(page.items), page.variants)[0]
    json.dumps(summary)
    # records that are not draft-2 imports are not the manifest's business
    variants = dict(page.variants)
    variants[("Q001", "persona", "industry")] = {"source": "llm", "stem": "generated", "correct": "x",
                                                  "distractors": ["a", "b", "c"], "hint": ""}
    assert manifest_departures(variants, manifest) == {} and manifest_missing(variants, manifest) == []


@pytest.mark.parametrize("key", SWAP_KEYS)
def test_a_swapped_correct_answer_with_a_restamped_variant_sha_is_found_by_the_manifest(page, key):
    # The finding: the page sha covers the stem and the four options but not which one is right, and
    # the check tries the correct text in all four positions, so a record whose correct text was
    # swapped with a distractor, variant_sha restamped, passed every check there was and converted as
    # an approval of the swapped answer key. (Measured on all four kinds of record.)
    before = page.variants[key]
    variants = _swap_answer(page, key)
    changed = variants[key]
    assert changed["correct"] != before["correct"] and changed["correct"] in before["distractors"]
    assert sorted([changed["correct"]] + changed["distractors"]) == sorted([before["correct"]] + before["distractors"])
    assert changed["variant_sha"] == compute_variant_sha(changed) != before["variant_sha"]
    assert edit_check(changed) is None and primary_text_matches_page_sha(changed)  # the second signal is blind
    rows = approve_all(page.items)
    log_rows, summary = convert_page_export(rows, variants)  # no manifest: the old behaviour
    assert summary["records_edited"] == 0 and len(log_rows) == 16
    assert any("manifest was NOT checked" in w for w in summary["warnings"])
    (row,) = rows_of(log_rows, key)
    assert resolve_review_status(row, changed) == "approved"  # an approval of the swapped answer key

    manifest = read_draft2_manifest(page.variants_dir)
    log_rows, summary = convert_page_export(rows, variants, manifest=manifest)
    assert summary["records_edited"] == 1 and summary["edited"] == [list(key)]
    (detail,) = summary["edited_detail"]
    assert (detail["qid"], detail["axis"], detail["key"]) == key
    assert (detail["reason"], detail["check"]) == ("manifest", "manifest")
    assert "its text hashes to" in detail["detail"] and detail["detail"].startswith("manifest: ")
    assert not rows_of(log_rows, key) and len(log_rows) == 15
    assert summary["records_pending"] == 0 and counts_add_up(summary)
    assert summary["manifest"]["checked"] is True and summary["manifest"]["records"] == 16
    assert any("edited after the import" in w for w in summary["warnings"])
    assert not any("NOT checked" in w for w in summary["warnings"])
    # through the repo's own binding path nothing approves the swapped text: a log converted
    # BEFORE the edit goes stale against it, and the converter writes no log row after it
    joined = join_review_status(variants, read_log_of(page, log_rows))
    assert joined[key]["review_status"] != "approved"
    before_rows, _ = convert_page_export(rows, page.variants, manifest=manifest)
    assert join_review_status(variants, read_log_of(page, before_rows))[key]["review_status"] == "stale"


def read_log_of(page, log_rows):
    path = page.tmp / "swap-log.csv"
    write_review_log(log_rows, path)
    return read_log(path)


@pytest.mark.parametrize("what, rewrite", [
    ("a stem edit, variant_sha restamped", lambda page, key: _rewrite_record(
        page, key, stem=page.variants[key]["stem"] + " (edited)")),
    ("a hint edit, variant_sha restamped", lambda page, key: _rewrite_record(page, key, hint="other hint")),
    ("a distractor edit, variant_sha restamped", lambda page, key: _rewrite_record(
        page, key, distractors=page.variants[key]["distractors"][::-1])),
    ("a stem edit, variant_sha NOT restamped", lambda page, key: _edit_file(
        page, key, lambda r: r.update(stem=r["stem"] + " (edited)"))),
    ("a stored variant_sha replaced, text untouched", lambda page, key: _edit_file(
        page, key, lambda r: r.update(variant_sha="0" * 64))),
    ("component shas edited consistently", lambda page, key: _edit_file(
        page, key, lambda r: (r["components"][0].update(sha="f" * 16),
                              r.update(component_shas=["f" * 16] + r["component_shas"][1:],
                                       provenance_id="draft2:" + "f" * 16)))),
])
def test_every_kind_of_change_to_a_record_is_a_departure_from_the_manifest(page, what, rewrite):
    key = ("Q001", "persona", "industry-early")
    variants = rewrite(page, key)
    manifest = read_draft2_manifest(page.variants_dir)
    assert set(manifest_departures(variants, manifest)) == {key}, what
    log_rows, summary = convert_page_export(approve_all(page.items), variants, manifest=manifest)
    assert summary["edited"] == [list(key)] and summary["edited_detail"][0]["reason"] == "manifest", what
    assert not rows_of(log_rows, key) and counts_add_up(summary)


def test_a_record_the_manifest_does_not_list_is_edited_and_a_listed_one_that_is_gone_is_reported(page):
    manifest = read_draft2_manifest(page.variants_dir)
    # a draft-2 record added after the import (here a copy of another one under a new key) ...
    extra = ("Q001", "persona", "industry-late")
    source = json.loads((page.variants_dir / "persona" / "industry-early" / "Q001.json").read_text(encoding="utf-8"))
    path = page.variants_dir / "persona" / "industry-late" / "Q001.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")
    variants = load_variants(page.variants_dir)
    log_rows, summary = convert_page_export(approve_all(page.items), variants, manifest=manifest)
    assert summary["records_total"] == 17 and summary["edited"] == [list(extra)]
    assert "does not list this record" in summary["edited_detail"][0]["detail"]
    assert not rows_of(log_rows, extra) and len(log_rows) == 16 and counts_add_up(summary)
    # ... and a record the manifest lists whose file is gone, or was replaced by another kind of record
    for gone in (("Q004", "region", "south_asia"), ("Q005", "plain", "plain")):
        page_path = page.variants_dir / gone[1] / gone[2] / f"{gone[0]}.json"
        if gone[1] == "plain":
            page_path.write_text(json.dumps({"qid": gone[0], "source": "llm"}), encoding="utf-8")
        else:
            page_path.unlink()
    variants = load_variants(page.variants_dir)
    log_rows, summary = convert_page_export(approve_all(page.items), variants, manifest=manifest)
    assert summary["manifest_missing_count"] == 2 == len(summary["manifest_missing"])
    assert sorted(summary["manifest_missing"]) == [["Q004", "region", "south_asia"], ["Q005", "plain", "plain"]]
    # the regional item of Q004 existed only in the deleted record, so its row is an unknown item; the
    # plain rewrite of Q005 is still a component of that question's lead-in records, so its row is not
    assert [(r["qid"], r["key"], r["reasons"]) for r in summary["rejected"]] == [
        ("Q004", "south-asia", ["unknown-item"])]
    assert any("no longer in the variants directory" in w for w in summary["warnings"])
    assert any("rejected as unknown-item unless another record still embeds the item" in w
               for w in summary["warnings"])
    assert counts_add_up(summary)


def test_the_manifest_check_does_not_raise_on_a_record_that_is_garbage(page):
    manifest = read_draft2_manifest(page.variants_dir)
    sample = page.variants[("Q001", "persona", "industry-early")]
    for broken in ({"stem": 5}, {"distractors": "abc"}, {"distractors": ["a", "b"]}, {"correct": None},
                   {"components": []}, {"components": "x"}, {"components": [None]}, {"variant_sha": None},
                   {"distractors": [1, 2, 3]}):
        variants = {**page.variants, ("Q001", "persona", "industry-early"): {**sample, **broken}}
        assert list(manifest_departures(variants, manifest)) == [("Q001", "persona", "industry-early")], broken


def test_the_manifest_does_not_change_what_a_clean_conversion_writes(page):
    # the log rows are the same with and without it, in every way the rules define
    rows = approve_all(page.items) + [export_row(page.items, K1, reviewer="Other", outcome="rejected")]
    manifest = read_draft2_manifest(page.variants_dir)
    with_manifest = convert_page_export(rows, page.variants, manifest=manifest)
    without = convert_page_export(rows, page.variants)
    assert with_manifest[0] == without[0]
    for field in ("conflicts", "partial", "pending", "superseded", "rejected", "records_fingerprint"):
        assert with_manifest[1][field] == without[1][field], field


# ======================================================================== the KPI parameters
def _log_for(page, rows):
    """Convert the rows, write the repo log and read it back the way `kpi` and `build` do."""
    log_rows, _ = converted(page, rows)
    log_path = page.tmp / "kpi-log.csv"
    write_review_log(log_rows, log_path)
    return read_log(log_path)


def test_draft2_kpi_keys_are_derived_from_the_import(page):
    keys = draft2_kpi_keys(page.variants)
    assert keys["persona_keys"] == ("industry-early", "academia-late")
    assert keys["region_keys_by_qid"] == {"Q003": ("east_asia", "south_america"), "Q004": ("south_asia",)}
    with pytest.raises(ReviewPageError, match="no draft-2 persona records"):
        draft2_kpi_keys({})


def test_kpi_with_the_draft2_key_sets_counts_the_imported_approvals(page, sample_labels):
    labels = sample_labels
    log = _log_for(page, approve_all(page.items))
    result = kpi(labels, page.variants, log, **draft2_kpi_keys(page.variants))
    # the sample bank has 5 adaptable non-Cultures qids; the invented page covers two of them
    assert (result["scenario_covered"], result["scenario_total"]) == (2, 5)
    # three Cultures qids, but only Q003 and Q004 have regional versions: Q005 counts in neither
    assert (result["regional_covered"], result["regional_total"]) == (2, 2)
    assert result["regional_coverage"] == 1.0
    # the same inputs under the old defaults score nothing, which is why the parameters exist
    old = kpi(labels, page.variants, log)
    assert old["scenario_covered"] == 0 and old["regional_covered"] == 0 and old["regional_total"] == 3


def test_kpi_regional_needs_exactly_the_listed_regions(page, sample_labels):
    labels = sample_labels
    rows = approve_all(page.items)
    rows = [r for r in rows if not (r["qid"] == "Q003" and r["key"] == "south-america")]
    log = _log_for(page, rows)
    result = kpi(labels, page.variants, log, **draft2_kpi_keys(page.variants))
    assert (result["regional_covered"], result["regional_total"]) == (1, 2)  # Q003 lacks one listed region
    # asking only for the region it has makes Q003 covered
    only_east = kpi(labels, page.variants, log, persona_keys=("industry-early", "academia-late"),
                    region_keys_by_qid={"Q003": ("east_asia",), "Q004": ("south_asia",)})
    assert (only_east["regional_covered"], only_east["regional_total"]) == (2, 2)


def test_kpi_a_rejected_item_blocks_coverage_of_its_question(page, sample_labels):
    labels = sample_labels
    rows = approve_all(page.items)
    for r in rows:
        if r["qid"] == "Q006" and r["axis"] == "plain-language":
            r["outcome"] = "rejected"  # the plain rewrite feeds both lead-in records and its own
    log = _log_for(page, rows)
    result = kpi(labels, page.variants, log, **draft2_kpi_keys(page.variants))
    assert result["scenario_covered"] == 1  # Q001 only; Q006's lead-in records are now rejected


def test_kpi_region_map_edge_cases(page, sample_labels):
    labels = sample_labels
    log = _log_for(page, approve_all(page.items))
    keys = draft2_kpi_keys(page.variants)
    # an empty entry is no entry
    result = kpi(labels, page.variants, log, persona_keys=keys["persona_keys"],
                 region_keys_by_qid={"Q003": ("east_asia", "south_america"), "Q004": ()})
    assert (result["regional_covered"], result["regional_total"]) == (1, 1)
    # an empty map scores no Cultures question at all (not a division by zero)
    result = kpi(labels, page.variants, log, persona_keys=keys["persona_keys"], region_keys_by_qid={})
    assert (result["regional_covered"], result["regional_total"], result["regional_coverage"]) == (0, 0, 0.0)
    with pytest.raises(ValueError, match="persona_keys"):
        kpi(labels, page.variants, log, persona_keys=())


def test_kpi_defaults_are_unchanged(page, sample_labels):
    labels = sample_labels
    log = _log_for(page, approve_all(page.items))
    assert kpi(labels, page.variants, log) == kpi(
        labels, page.variants, log, persona_keys=PERSONA_KEYS, region_keys_by_qid=None)
    assert kpi(labels, page.variants, log)["regional_total"] == 3  # every Cultures qid, six regions each


def _check(report, check_id):
    return next(c for c in report.checks if c.id == check_id)


def test_check_scores_a_draft2_import_with_its_own_key_sets(page, sample_bank, sample_labels):
    # `check`'s R-08 and R-21 used kpi's defaults, so a variants directory filled by the importer
    # (nine "<sector>-<stage>" persona keys; regions only where the answer holds) always FAILED.
    log = _log_for(page, approve_all(page.items))
    report = run_checks(sample_bank, sample_labels, {}, [], review_log=log, variants=page.variants)
    r21 = _check(report, "R-21")
    assert (r21.status, r21.measured) == ("PASS", {"covered": 2, "total": 2})  # Q003 and Q004
    assert "draft-2 key sets" in r21.detail
    r08 = _check(report, "R-08")
    assert r08.measured == {"covered": 2, "total": 5} and "draft-2 key sets" in r08.detail
    # the same log and records, but a contested record: not covered, so R-21 fails honestly
    contested = approve_all(page.items) + [
        export_row(page.items, ("Q003", "region", "east-asia"), reviewer="Other", outcome="rejected")]
    report = run_checks(sample_bank, sample_labels, {}, [], review_log=_log_for(page, contested),
                        variants=page.variants)
    assert (_check(report, "R-21").status, _check(report, "R-21").measured) == (
        "FAIL", {"covered": 1, "total": 2})
    # records that are not draft-2 imports are scored exactly as before
    plain = {("Q001", "persona", "industry"): {"source": "llm", "stem": "s", "correct": "c",
                                                "distractors": ["a", "b", "d"], "hint": "h"}}
    report = run_checks(sample_bank, sample_labels, {}, [], review_log={}, variants=plain)
    assert _check(report, "R-21").measured == {"covered": 0, "total": 3}
    assert "draft-2" not in _check(report, "R-21").detail
    # it is the draft-2 PERSONA records that switch the key sets on: an import's persona records
    # alone are enough (no regional version at all) ...
    persona_only = {k: v for k, v in page.variants.items() if k[1] != "region"}
    report = run_checks(sample_bank, sample_labels, {}, [], review_log=log, variants=persona_only)
    assert _check(report, "R-08").measured == {"covered": 2, "total": 5}
    assert _check(report, "R-21").measured == {"covered": 0, "total": 0}  # no Cultures question has a regional version
    # ... and regional records without persona records cannot be keyed (no raise, defaults)
    region_only = {k: v for k, v in page.variants.items() if k[1] == "region"}
    report = run_checks(sample_bank, sample_labels, {}, [], review_log=log, variants=region_only)
    assert _check(report, "R-21").measured == {"covered": 0, "total": 3}


def test_check_r08_title_names_the_keys_it_scores_not_three_personas(page, sample_bank, sample_labels):
    log = _log_for(page, approve_all(page.items))
    r08 = _check(run_checks(sample_bank, sample_labels, {}, [], review_log=log, variants=page.variants), "R-08")
    # The invented page has two <sector>-<stage> keys (the real page has nine): the title and the
    # detail say the number actually scored, not "(3-persona)".
    assert "(3-persona)" not in r08.title and "2 <sector>-<stage> persona keys" in r08.title
    assert "2 <sector>-<stage> persona keys" in r08.detail and "nine" not in r08.detail
    # records that are not draft-2 imports are scored, and titled, exactly as before
    plain = {("Q001", "persona", "industry"): {"source": "llm", "stem": "s", "correct": "c",
                                                "distractors": ["a", "b", "d"], "hint": "h"}}
    r08 = _check(run_checks(sample_bank, sample_labels, {}, [], review_log={}, variants=plain), "R-08")
    assert "(3-persona)" in r08.title and "draft-2" not in r08.detail
    # with no review log R-08 is not scored at all
    r08 = _check(run_checks(sample_bank, sample_labels, {}, [], variants=page.variants), "R-08")
    assert r08.status == "NA"


def test_check_r21_title_says_what_a_draft2_import_scores_not_all_six_regions(
        page, sample_bank, sample_labels):
    # R-21 scored a draft-2 import with its own region sets (only the Cultures questions that have
    # regional versions, each on the regions it has) but kept the title "all 6 approved regional
    # variants": PASS 3/3 on the real page, where Q037 and Q038 have two regions each and 7 of the
    # 10 Cultures questions are not scored at all. The title now says what is scored and how many.
    log = _log_for(page, approve_all(page.items))
    r21 = _check(run_checks(sample_bank, sample_labels, {}, [], review_log=log, variants=page.variants), "R-21")
    cultures = sum(1 for r in sample_labels if r.dimension == "Cultures")
    assert cultures == 3 and r21.measured == {"covered": 2, "total": 2}
    assert r21.title == ("Each Cultures qid with regional versions reaches approval of every regional "
                         "version it has (2 of 3 Cultures qids scored)")
    assert "all 6" not in r21.title
    # a failing score names the same denominator
    contested = approve_all(page.items) + [
        export_row(page.items, ("Q003", "region", "east-asia"), reviewer="Other", outcome="rejected")]
    r21 = _check(run_checks(sample_bank, sample_labels, {}, [], review_log=_log_for(page, contested),
                            variants=page.variants), "R-21")
    assert r21.status == "FAIL" and "(2 of 3 Cultures qids scored)" in r21.title
    # records that are not draft-2 imports keep the title (and the six-region rule) they always had
    plain = {("Q001", "persona", "industry"): {"source": "llm", "stem": "s", "correct": "c",
                                                "distractors": ["a", "b", "d"], "hint": "h"}}
    r21 = _check(run_checks(sample_bank, sample_labels, {}, [], review_log={}, variants=plain), "R-21")
    assert r21.title == "Each Cultures qid reaches all 6 approved regional variants"
    # with no review log R-21 is not scored at all, and keeps its original title too
    r21 = _check(run_checks(sample_bank, sample_labels, {}, [], variants=page.variants), "R-21")
    assert r21.status == "NA" and r21.title == "Each Cultures qid reaches all 6 approved regional variants"


# ============================================ build: the variants join and the staged persona key
def _join_item(sample_bank, sample_labels, variants, career, qid="Q001"):
    placement = Placement(persona="industry", region="western", career_stage=career, preferred_format="",
                          strong=(), weak=(), needs_human=False, reason="")
    ordered = apply_techniques(sample_bank, sample_labels, placement,
                               BuildConfig(techniques=(), seed=0), variants, random.Random(1))
    return next(i for i in ordered.items if i.question.qid == qid)


def test_the_variants_join_tries_the_staged_persona_key_first(sample_bank, sample_labels):
    # A draft-2 import keys its persona records "<persona>-<career stage>"; `build` looked up the
    # bare persona only, so 900 of the real page's 960 records could never be delivered.
    qhash = sample_bank.by_qid()["Q001"].qhash

    def record(stem):
        return {"qid": "Q001", "qhash": qhash, "stem": stem, "correct": "c", "distractors": ["a", "b", "d"],
                "hint": "h", "review_status": "approved", "source": "llm", "provenance_id": "p-" + stem}
    both = {("Q001", "persona", "industry"): record("bare"),
            ("Q001", "persona", "industry-early"): record("staged")}
    item = _join_item(sample_bank, sample_labels, both, "early")
    assert (item.question.stem, item.variant_axis, item.variant_key) == ("staged", "persona", "industry-early")
    # a stage with no staged record, or no stage at all, keeps the bare persona record: unchanged
    for career in ("mid", ""):
        item = _join_item(sample_bank, sample_labels, both, career)
        assert (item.question.stem, item.variant_key) == ("bare", "industry")
    bare_only = {k: v for k, v in both.items() if k[2] == "industry"}
    assert _join_item(sample_bank, sample_labels, bare_only, "early").question.stem == "bare"
    # nothing at all: the original content, as before
    assert _join_item(sample_bank, sample_labels, {}, "early").variant_axis is None
    # the staged record is still gated: an unreviewed one is not delivered
    unreviewed = {("Q001", "persona", "industry-early"): {**record("staged"), "review_status": "unreviewed"}}
    assert _join_item(sample_bank, sample_labels, unreviewed, "early").variant_axis is None


# ======================================================================== the CLI, end to end
def _cli_inputs(tmp_path, rows_for=None):
    data = fake_page_data()
    html = tmp_path / "page.html"
    html.write_text(fake_page_html(data), encoding="utf-8")
    qhashes = qhashes_from_bank(load_bank(SAMPLE_BANK))
    branches = tmp_path / "branches"
    write_branches(branches, fake_branches(data, qhashes))
    labels = tmp_path / "labels.csv"
    assert main(["label", "--bank", SAMPLE_BANK, "--out", str(labels)]) == 0
    export = tmp_path / "decisions.csv"
    write_export(export, approve_all(item_index(data)) if rows_for is None else rows_for(item_index(data)))
    return SimpleNamespace(data=data, html=html, branches=branches, labels=labels, export=export,
                           variants=tmp_path / "variants", log=tmp_path / "review" / "log.csv",
                           items=item_index(data))


def test_cli_round_trip_import_convert_kpi_batches_and_build(tmp_path, capsys):
    c = _cli_inputs(tmp_path)
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK, "--branches", str(c.branches)]) == 0
    out = import_out = capsys.readouterr().out
    assert "imported 16 records from 5 questions" in out and "persona: 10, plain: 3, region: 3" in out
    assert "composite instances (lead-in + regional text, bound to no record): 6" in out
    assert "matched to exactly one record: 34; composite (unbound): 6; unmatched: 0; ambiguous: 0" in out
    assert (c.variants / ".gitignore").read_text(encoding="utf-8").strip() == "*"
    assert len(load_variants(c.variants)) == 16

    assert main(["convert-review-export", "--export", str(c.export), "--variants", str(c.variants),
                 "--out", str(c.log)]) == 0
    out = capsys.readouterr().out
    assert "converted 16 log rows, rejected 0, pending records 0, conflicts 0, unbound composite 6" in out
    summary_path = c.log.with_suffix(".summary.json")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["rows_converted"] == 16 and summary["inputs"][0]["file"] == "decisions.csv"
    assert f"records fingerprint: {summary['records_fingerprint'][:16]}" in import_out  # the same records
    assert summary["inputs"][0]["sha256"] == hashlib.sha256(c.export.read_bytes()).hexdigest()
    log = read_log(c.log)
    variants = load_variants(c.variants)
    assert all(resolve_review_status(row, variants[key]) == "approved" for key, row in log.items())

    assert main(["kpi", "--labels", str(c.labels), "--variants", str(c.variants),
                 "--review-log", str(c.log), "--draft2-keys"]) == 0
    out = capsys.readouterr().out
    assert "draft-2 keys: 2 persona keys; regional questions: Q003 (2), Q004 (1)" in out
    assert "| Scenario personalization coverage (R-08/KPI) | 2/5 (40.0%) |" in out
    assert "| Regional coverage (Cultures, R-21) | 2/2 (100.0%) |" in out
    assert "| Review batches pending | 0 / 5 |" in out
    # without the flag the same files are scored with the old defaults
    assert main(["kpi", "--labels", str(c.labels), "--variants", str(c.variants),
                 "--review-log", str(c.log)]) == 0
    assert "| Regional coverage (Cultures, R-21) | 0/3 (0.0%) |" in capsys.readouterr().out

    # the existing review-batches command reads the imported records unchanged
    review_dir = tmp_path / "review-batches"
    assert main(["review-batches", "--bank", SAMPLE_BANK, "--labels", str(c.labels),
                 "--variants", str(c.variants), "--out", str(review_dir)]) == 0
    with open(review_dir / "rating-sheet.csv", "r", encoding="utf-8", newline="") as fh:
        sheet = list(csv.DictReader(fh))
    assert len(sheet) == 16
    for row in sheet:
        rec = variants[(row["qid"], row["axis"], row["key"])]
        assert row["provenance_id"] == rec["provenance_id"] and row["variant_sha"] == compute_variant_sha(rec)

    # and build reads the converted log: a Cultures question in a region gets its approved record
    out_dir = tmp_path / "out"
    assert main(["build", "--bank", SAMPLE_BANK, "--labels", str(c.labels), "--variants", str(c.variants),
                 "--review-log", str(c.log), "--persona", "industry", "--region", "east_asia",
                 "--out", str(out_dir)]) == 0
    with open(out_dir / "industry" / "east_asia" / "questions.csv", "r", encoding="utf-8-sig", newline="") as fh:
        built = {r["qid"]: r for r in csv.DictReader(fh)}
    rec = variants[("Q003", "region", "east_asia")]
    assert built["Q003"]["stem"] == rec["stem"]
    assert (built["Q003"]["review_status"], built["Q003"]["variant_axis"], built["Q003"]["variant_key"]) == (
        "approved", "region", "east_asia")
    assert built["Q003"]["provenance_id"] == rec["provenance_id"]
    assert built["Q004"]["variant_axis"] == ""  # no south_asia record is asked for in east_asia


def test_cli_build_delivers_the_staged_persona_records_of_an_import(tmp_path, capsys):
    c = _cli_inputs(tmp_path)
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK]) == 0
    assert main(["convert-review-export", "--export", str(c.export), "--variants", str(c.variants),
                 "--out", str(c.log)]) == 0
    capsys.readouterr()
    variants = load_variants(c.variants)

    def built(career, name):
        out_dir = tmp_path / name
        assert main(["build", "--bank", SAMPLE_BANK, "--labels", str(c.labels), "--variants", str(c.variants),
                     "--review-log", str(c.log), "--persona", "industry", "--region", "east_asia",
                     "--out", str(out_dir)] + (["--career-stage", career] if career else [])) == 0
        set_dir = out_dir / "industry" / career / "east_asia" if career else out_dir / "industry" / "east_asia"
        with open(set_dir / "questions.csv", "r", encoding="utf-8-sig", newline="") as fh:
            return {r["qid"]: r for r in csv.DictReader(fh)}

    early = built("early", "out-early")
    for qid in ("Q001", "Q006"):  # a scenario version, and a lead-in + plain stem
        rec = variants[(qid, "persona", "industry-early")]
        assert early[qid]["stem"] == rec["stem"] and early[qid]["provenance_id"] == rec["provenance_id"]
        assert (early[qid]["variant_axis"], early[qid]["variant_key"], early[qid]["review_status"]) == (
            "persona", "industry-early", "approved")
    # a stage the import has no record for, and a build without a stage (the old two-axis layout)
    # find no bare "industry" record either: the original content, exactly as before
    for career, name in (("late", "out-late"), ("", "out-none")):
        assert built(career, name)["Q001"]["variant_axis"] == ""


def test_cli_check_reads_a_staged_build_and_scores_the_import(tmp_path, capsys):
    c = _cli_inputs(tmp_path)
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK]) == 0
    assert main(["convert-review-export", "--export", str(c.export), "--variants", str(c.variants),
                 "--out", str(c.log)]) == 0
    sets_dir = tmp_path / "sets"
    assert main(["build", "--bank", SAMPLE_BANK, "--labels", str(c.labels), "--variants", str(c.variants),
                 "--review-log", str(c.log), "--persona", "industry", "--career-stage", "early",
                 "--region", "east_asia", "--out", str(sets_dir)]) == 0
    capsys.readouterr()
    check_dir = tmp_path / "checks"
    assert main(["check", "--bank", SAMPLE_BANK, "--labels", str(c.labels), "--sets", str(sets_dir),
                 "--variants", str(c.variants), "--review-log", str(c.log), "--out", str(check_dir)]) == 0
    by_id = {x["id"]: x for x in json.loads((check_dir / "report.json").read_text(encoding="utf-8"))["checks"]}
    # the rebuild R-20 makes (career stage from the manifest, staged record) reproduces the files on disk
    assert by_id["R-20"]["status"] == "PASS" and by_id["R-20"]["measured"] == {"industry/early/east_asia": True}
    assert (by_id["R-21"]["status"], by_id["R-21"]["measured"]) == ("PASS", {"covered": 2, "total": 2})
    assert by_id["R-08"]["measured"] == {"covered": 2, "total": 5} and "draft-2 key sets" in by_id["R-08"]["detail"]
    assert by_id["R-09"]["status"] == "PASS" and by_id["R-10"]["status"] == "PASS"


def test_cli_convert_refuses_to_overwrite_and_strict_fails_on_a_rejected_row(tmp_path, capsys):
    def rows_for(items):
        rows = approve_all(items)
        rows[0]["variant_sha"] = "0" * 16
        return rows
    c = _cli_inputs(tmp_path, rows_for)
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants)]) == 0
    assert "WARNING: no qhash for 5 question(s)" in capsys.readouterr().err
    args = ["convert-review-export", "--export", str(c.export), "--variants", str(c.variants),
            "--out", str(c.log)]
    assert main(args) == 0  # a rejected row is reported, not fatal
    out = capsys.readouterr().out
    assert "converted 15 log rows, rejected 1" in out
    summary = json.loads(c.log.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert summary["rows_rejected"] == 1 and summary["rejected"][0]["reasons"] == ["sha-mismatch"]
    before = c.log.read_bytes()
    assert main(args) == 1  # the log is there already
    assert "refusing to overwrite" in capsys.readouterr().err
    assert c.log.read_bytes() == before
    assert main(args + ["--force", "--strict"]) == 1  # written again, but strict fails on the rejected row
    assert c.log.read_bytes() == before


def test_cli_accepts_several_exports_and_reports_the_conflict(tmp_path, capsys):
    c = _cli_inputs(tmp_path)
    second = tmp_path / "second.csv"
    k = ("Q001", "sector-stage", "industry-early")
    # the second reviewer rejects a whole 1:1 record AND only the lead-in half of a two-item record
    write_export(second, [export_row(c.items, k, reviewer="Other Reviewer", outcome="rejected"),
                          export_row(c.items, LEAD, reviewer="Other Reviewer", outcome="rejected")])
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK]) == 0
    capsys.readouterr()
    args = ["convert-review-export", "--export", str(c.export), str(second),
            "--variants", str(c.variants), "--out", str(c.log)]
    assert main(args) == 0  # reported, and --strict not asked for
    captured = capsys.readouterr()
    assert "CONFLICT Q001 persona/industry-early: Other Reviewer: rejected; Rev One: approved" in captured.err
    assert ("CONFLICT Q006 persona/industry-early: Other Reviewer: rejected (part of the record only); "
            "Rev One: approved") in captured.err
    assert "no log row written" in captured.err and "conflicts 2" in captured.out
    assert "partial entries (a reviewer who decided part of a record) 1," in captured.out
    summary = json.loads(c.log.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert summary["rows_read"] == 18 and summary["rows_converted"] == 14  # two contested records have no row
    assert summary["conflict_count"] == 2 and summary["partial_count"] == 1
    assert [i["rows"] for i in summary["inputs"]] == [16, 2]
    log = read_log(c.log)
    assert ("Q001", "persona", "industry-early") not in log and LEAD_RECORD not in log and len(log) == 14
    # --strict fails on it, after writing the files
    assert main(args + ["--force", "--strict"]) == 1
    assert "ERROR (--strict): 2 conflicted record(s)" in capsys.readouterr().err
    assert len(read_log(c.log)) == 14


def test_cli_report_survives_a_console_that_cannot_encode_a_reviewers_name(tmp_path, capsys, monkeypatch):
    c = _cli_inputs(tmp_path)
    second = tmp_path / "second.csv"
    k = ("Q001", "sector-stage", "industry-early")
    write_export(second, [export_row(c.items, k, reviewer="李雷", outcome="rejected"),  # cp1252 cannot hold it
                          export_row(c.items, ("Q001", "sector-stage", "academia-late"), reviewer="me")])
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK]) == 0
    capsys.readouterr()
    narrow = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")  # a Windows pipe
    monkeypatch.setattr(sys, "stderr", narrow)
    assert main(["convert-review-export", "--export", str(c.export), str(second),
                 "--variants", str(c.variants), "--out", str(c.log)]) == 0
    narrow.flush()
    text = narrow.buffer.getvalue().decode("cp1252")
    assert "CONFLICT Q001 persona/industry-early: " in text and "\\u674e\\u96f7: rejected" in text
    assert "placeholder-reviewer" in text  # the other lines are unaffected
    assert read_log(c.log) and c.log.with_suffix(".summary.json").is_file()  # written before any print


def test_cli_strict_also_fails_on_a_record_edited_after_the_import(tmp_path, capsys):
    c = _cli_inputs(tmp_path)
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK]) == 0
    capsys.readouterr()
    path = c.variants / "persona" / "industry-early" / "Q001.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["stem"] += " (hand-edited)"
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    args = ["convert-review-export", "--export", str(c.export), "--variants", str(c.variants),
            "--out", str(c.log)]
    assert main(args) == 0
    captured = capsys.readouterr()
    assert "edited records 1" in captured.out and "edited after the import" in captured.err
    assert main(args + ["--force", "--strict"]) == 1
    assert "ERROR (--strict): 1 edited record(s)" in capsys.readouterr().err


def test_cli_not_before_rejects_decisions_older_than_the_page_build(tmp_path, capsys):
    def rows_for(items):
        rows = approve_all(items)
        for r in rows[:3]:
            r["date"] = "2026-10-20"  # clicked before the page was rebuilt
        return rows
    c = _cli_inputs(tmp_path, rows_for)
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK]) == 0
    capsys.readouterr()
    args = ["convert-review-export", "--export", str(c.export), "--variants", str(c.variants),
            "--out", str(c.log)]
    assert main(args + ["--not-before", "2026-10-25"]) == 0
    captured = capsys.readouterr()
    assert "converted 13 log rows, rejected 3" in captured.out
    assert captured.err.count("predates-page-build") == 3
    summary = json.loads(c.log.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert summary["not_before"] == "2026-10-25" and summary["rows_rejected"] == 3
    assert main(args + ["--force", "--not-before", "2026-10-25", "--strict"]) == 1
    assert main(args + ["--force"]) == 0  # no date check by default
    assert "converted 16 log rows, rejected 0" in capsys.readouterr().out
    assert main(args + ["--force", "--not-before", "last week"]) == 1
    assert "not_before" in capsys.readouterr().err


def test_cli_errors_are_reported_not_raised(tmp_path, capsys):
    c = _cli_inputs(tmp_path)
    template = tmp_path / "template.html"
    template.write_text("<script>const DATA = /*DATA*/;</script>", encoding="utf-8")
    assert main(["import-review-page", "--page", str(template), "--variants", str(c.variants)]) == 1
    assert "ERROR" in capsys.readouterr().err
    # a variants directory that holds a generated record in the way
    clash = c.variants / "region" / "east_asia" / "Q003.json"
    clash.parent.mkdir(parents=True)
    clash.write_text(json.dumps({"qid": "Q003", "source": "llm"}), encoding="utf-8")
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants)]) == 1
    assert "pass --force" in capsys.readouterr().err
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--force"]) == 0
    capsys.readouterr()
    # a CSV that is not an export, and a kpi --draft2-keys against records that are not draft-2
    wrong = tmp_path / "wrong.csv"
    wrong.write_text("a,b\n1,2\n", encoding="utf-8")
    assert main(["convert-review-export", "--export", str(wrong), "--variants", str(c.variants),
                 "--out", str(tmp_path / "x.csv")]) == 1
    assert "missing column" in capsys.readouterr().err
    empty_variants = tmp_path / "plain-variants"
    (empty_variants / "persona" / "industry").mkdir(parents=True)
    (empty_variants / "persona" / "industry" / "Q001.json").write_text(
        json.dumps({"qid": "Q001", "source": "llm", "stem": "s", "correct": "c",
                    "distractors": ["a", "b", "d"], "hint": "h"}), encoding="utf-8")
    empty_log = tmp_path / "empty-log.csv"
    write_review_log([], empty_log)
    assert main(["kpi", "--labels", str(c.labels), "--variants", str(empty_variants),
                 "--review-log", str(empty_log), "--draft2-keys"]) == 1
    assert "no draft-2 persona records" in capsys.readouterr().err


def _imported(tmp_path, capsys):
    c = _cli_inputs(tmp_path)
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK]) == 0
    capsys.readouterr()
    return c, ["convert-review-export", "--export", str(c.export), "--variants", str(c.variants)]


def test_cli_convert_refuses_a_summary_that_is_the_log_and_writes_nothing(tmp_path, capsys):
    # --summary equal to --out used to overwrite the log with the JSON summary and exit 0.
    c, base = _imported(tmp_path, capsys)
    before = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    spelled_two_ways = (str(c.log), str(c.log.parent / ".." / c.log.parent.name / c.log.name))
    for summary in spelled_two_ways:
        assert main(base + ["--out", str(c.log), "--summary", summary]) == 2
        err = capsys.readouterr().err
        assert "same file as --out" in err and "Traceback" not in err
        assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")) == before  # not even the folder
    # --force does not override it, and an existing log is left byte for byte
    c.log.parent.mkdir()
    c.log.write_bytes(b"an earlier log")
    assert main(base + ["--out", str(c.log), "--summary", str(c.log), "--force"]) == 2
    assert c.log.read_bytes() == b"an earlier log"
    assert "same file as --out" in capsys.readouterr().err
    # a different --summary works as it always did
    assert main(base + ["--out", str(c.log), "--summary", str(tmp_path / "summary.json"), "--force"]) == 0
    assert json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))["rows_converted"] == 16
    assert len(read_log(c.log)) == 16


def test_cli_convert_out_that_is_a_directory_is_a_clear_error_not_a_traceback(tmp_path, capsys):
    # --out <directory> --force used to end in an uncaught PermissionError (IsADirectoryError off
    # Windows); without --force it said "refusing to overwrite", which --force could not fix.
    c, base = _imported(tmp_path, capsys)
    adir = tmp_path / "adir"
    adir.mkdir()
    for extra in ([], ["--force"]):
        assert main(base + ["--out", str(adir)] + extra) == 2
        err = capsys.readouterr().err
        assert "--out" in err and "is a directory" in err and "Traceback" not in err
        assert list(adir.iterdir()) == [] and not (tmp_path / "adir.summary.json").exists()
    # the summary path is checked the same way, and before the log is written
    assert main(base + ["--out", str(c.log), "--summary", str(adir)]) == 2
    err = capsys.readouterr().err
    assert "--summary" in err and "is a directory" in err
    assert not c.log.exists()


def test_cli_reports_blocking_disagreements_and_blocked_components_and_strict_still_passes(tmp_path, capsys):
    # Two reviewers reject one scenario version with different flags (a blocking disagreement), and
    # one reviewer rejects the plain rewrite of each of the three lead-in questions and nothing else
    # (3 plain records, and 6 lead-in records blocked by that component). None of it is a conflict,
    # a rejected row or an edit, so --strict has nothing to fail on; all of it is printed.
    def rows_for(items):
        k1 = ("Q001", "sector-stage", "industry-early")
        return ([export_row(items, k1, reviewer="Ann", outcome="rejected", answer_changed="yes"),
                 export_row(items, k1, reviewer="Bob", outcome="rejected", competency_changed="yes")]
                + [export_row(items, (q, "plain-language", "plain"), reviewer="Bob", outcome="rejected")
                   for q in ("Q006", "Q004", "Q005")])
    c = _cli_inputs(tmp_path, rows_for)
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK]) == 0
    capsys.readouterr()
    args = ["convert-review-export", "--export", str(c.export), "--variants", str(c.variants),
            "--out", str(c.log)]
    assert main(args + ["--strict"]) == 0
    captured = capsys.readouterr()
    assert "converted 10 log rows, rejected 0, pending records 6, conflicts 0" in captured.out
    assert captured.out.rstrip().splitlines()[0].endswith("blocking disagreements 1, records blocked by a component 6")
    assert ("BLOCKING-DISAGREEMENT Q001 persona/industry-early: Ann: rejected; Bob: rejected -- one log row "
            "written (rejected)") in captured.err
    assert ("BLOCKED-BY-COMPONENT Q004 persona/academia-late: Bob: rejected (part of the record only) "
            "[plain-language/plain] -- one log row written (rejected)") in captured.err
    assert captured.err.count("BLOCKED-BY-COMPONENT") == 5  # the first five are printed ...
    assert "... and 1 more blocked-by-component record(s) (see the summary)" in captured.err  # ... then the count
    assert "WARNING: 6 record(s) are blocked by a reviewer who decided only part of them" in captured.err
    assert "CONFLICT" not in captured.err
    summary = json.loads(c.log.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert summary["blocking_disagreement_count"] == 1 and summary["blocked_by_component_count"] == 6
    assert len(summary["blocked_by_component"]) == 6 and summary["conflict_count"] == 0
    log = read_log(c.log)
    assert log[K1_RECORD]["reviewer"] == "Ann+Bob" and log[K1_RECORD]["outcome"] == "rejected"
    assert len(log) == 10 and {r["outcome"] for r in log.values()} == {"rejected"}


def test_cli_convert_help_says_force_replaces_the_whole_log_and_dates_are_utc_days(capsys):
    assert main(["convert-review-export", "--help"]) == 0
    text = " ".join(capsys.readouterr().out.split())
    assert "replaced WHOLE" in text and "rows already in it" in text
    assert "UTC days" in text and "--out" in text
    readme = (Path(__file__).resolve().parent.parent / "personalize" / "README.md").read_text(encoding="utf-8")
    assert "UTC" in readme and "replaces the whole log" in " ".join(readme.split())


def test_cli_import_fails_when_the_branch_files_do_not_match_the_page(tmp_path, capsys):
    c = _cli_inputs(tmp_path)
    one = c.branches / "industry_early_western.json"
    content = json.loads(one.read_text(encoding="utf-8"))
    content["questions"][0]["explanation"] = "a hint the page does not have"
    one.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--branches", str(c.branches)]) == 1
    captured = capsys.readouterr()
    assert "unmatched: 1" in captured.out and "does not reproduce what the branch files serve" in captured.err
    assert len(load_variants(c.variants)) == 16  # the records were written; the check is a finding


def test_cli_convert_rejects_the_pages_no_name_placeholders(tmp_path, capsys):
    c = _cli_inputs(tmp_path, lambda items: approve_all(items, reviewer="me"))
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK]) == 0
    capsys.readouterr()
    args = ["convert-review-export", "--export", str(c.export), "--variants", str(c.variants),
            "--out", str(c.log)]
    assert main(args) == 0
    captured = capsys.readouterr()
    assert "converted 0 log rows, rejected 16" in captured.out
    assert "REJECTED decisions.csv row 2 (Q001 sector-stage/academia-late, me): placeholder-reviewer" in captured.err
    assert "... and 11 more rejected row(s)" in captured.err
    summary = json.loads(c.log.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert summary["placeholder_reviewer_rows"] == 16 and summary["rows_converted"] == 0
    assert read_log(c.log) == {}
    assert main(args + ["--force", "--strict"]) == 1
    assert "ERROR (--strict): 16 rejected row(s)" in capsys.readouterr().err


def test_cli_import_warns_about_files_left_by_an_earlier_import(tmp_path, capsys):
    c = _cli_inputs(tmp_path)
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK]) == 0
    assert "WARNING: no qhash" not in capsys.readouterr().err
    newer = tmp_path / "newer.html"
    newer.write_text(fake_page_html([q for q in fake_page_data() if q["id"] != "Q005"]), encoding="utf-8")
    assert main(["import-review-page", "--page", str(newer), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK]) == 0
    err = capsys.readouterr().err
    assert "WARNING: 3 draft-2 record file(s)" in err and "Q005.json" in err
    assert len(load_variants(c.variants)) == 16  # left in place


def test_rows_with_missing_or_empty_cells_are_rejected_not_a_crash(page):
    k = ("Q001", "sector-stage", "industry-early")
    good = export_row(page.items, k)
    rows = [{c: None for c in PAGE_EXPORT_COLUMNS}, {"qid": "Q001"}, dict(good, notes=None, date=None), {}]
    log_rows, summary = converted(page, rows)
    assert summary["rows_read"] == 4 and summary["rows_rejected"] == 3  # only the third row is whole
    assert [(r["key"], r["date"], r["notes"]) for r in log_rows] == [("industry-early", "", "")]
    assert all(r["reasons"] and r["reason"] for r in summary["rejected"])
    assert summary["rejected"][0]["qid"] == "" and summary["rejected"][0]["reviewer"] == ""
    json.dumps(summary)  # no None cells leaked into the summary


def test_cli_import_takes_the_qhash_from_the_bank_over_the_branch_files(tmp_path, capsys):
    c = _cli_inputs(tmp_path)
    for path in c.branches.glob("*.json"):  # every branch file carries the same wrong qhash for Q001
        content = json.loads(path.read_text(encoding="utf-8"))
        for x in content["questions"]:
            if x["id"] == "Q001":
                x["qhash"] = "ffffffffffffffff"
        path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    bank_qhash = qhashes_from_bank(load_bank(SAMPLE_BANK))["Q001"]
    only_branches = tmp_path / "v-branches"
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(only_branches),
                 "--branches", str(c.branches)]) == 0
    assert load_variants(only_branches)[("Q001", "persona", "industry-early")]["qhash"] == "ffffffffffffffff"
    both = tmp_path / "v-both"
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(both),
                 "--branches", str(c.branches), "--bank", SAMPLE_BANK]) == 0
    assert load_variants(both)[("Q001", "persona", "industry-early")]["qhash"] == bank_qhash
    assert load_variants(both)[("Q006", "plain", "plain")]["qhash"] == qhashes_from_bank(load_bank(SAMPLE_BANK))["Q006"]


def test_the_texts_say_what_the_served_check_does_and_does_not_prove():
    # match_served_instances proves served -> record only. 69 of the 960 records of the draft-2
    # page are review-bound but equal no served instance; the README and the importer's own header
    # must say so rather than claim that every record equals what the site serves.
    root = Path(__file__).resolve().parent.parent / "personalize"
    header = (root / "review.py").read_text(encoding="utf-8")
    header = header[header.index("WHAT THE BINDING PROVES"):header.index("THE RULES")]
    header = re.sub(r"(?m)^#", " ", header)  # the comment markers
    texts = {"review.py": header, "README.md": (root / "README.md").read_text(encoding="utf-8")}
    for name, text in texts.items():
        flat = " ".join(text.split()).lower()
        assert re.search(r"69 of the (page's )?960 records", flat), name
        for part in ("50 plain-language rewrites", "10 regional versions", "9 lead-ins of q032"):
            assert part in flat, (name, part)
        assert "match_served_instances" in flat and "no served instance" in flat, name
        assert "one direction" in flat or "served -> record" in flat, name


# ========================================================== the CLI and the manifest (fix round 3)
def _swap_in_files(variants_dir, key):
    """Swap a record FILE's correct text with its first distractor and restamp its variant_sha, as a
    careful hand edit or a script would. Returns the edited record."""
    path = variants_dir / key[1] / key[2] / f"{key[0]}.json"
    rec = json.loads(path.read_text(encoding="utf-8"))
    rec["correct"], rec["distractors"] = _answer_swap(rec)
    rec["variant_sha"] = compute_variant_sha(rec)
    path.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    return rec


def _files_under(tmp_path):
    return sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))


def test_cli_import_writes_the_manifest_and_prints_its_hash(tmp_path, capsys):
    c = _cli_inputs(tmp_path)
    args = ["import-review-page", "--page", str(c.html), "--variants", str(c.variants), "--bank", SAMPLE_BANK]
    assert main(args) == 0
    out = capsys.readouterr().out
    path = c.variants / DRAFT2_MANIFEST_NAME
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    assert "import manifest: " in out and f"(16 records, sha256 {sha[:16]})" in out
    assert DRAFT2_MANIFEST_NAME in out and "checks every record against it" in out
    assert len(load_variants(c.variants)) == 16  # the manifest is not a record
    assert (c.variants / ".gitignore").read_text(encoding="utf-8").strip() == "*"
    first = path.read_bytes()
    assert main(args) == 0  # the same page again gives the same manifest, byte for byte
    assert path.read_bytes() == first


def test_cli_convert_refuses_a_directory_without_a_manifest_unless_no_manifest_is_given(tmp_path, capsys):
    c, base = _imported(tmp_path, capsys)
    (c.variants / DRAFT2_MANIFEST_NAME).unlink()  # a directory imported before the manifest existed
    before = _files_under(tmp_path)
    assert main(base + ["--out", str(c.log)]) == 1
    err = capsys.readouterr().err
    assert DRAFT2_MANIFEST_NAME in err and "--no-manifest" in err and "swapped" in err
    assert "Traceback" not in err and _files_under(tmp_path) == before  # nothing was written
    # asked for, it converts, and says in the summary, the console and the warnings that it did not check
    assert main(base + ["--out", str(c.log), "--no-manifest"]) == 0
    captured = capsys.readouterr()
    assert "manifest: NOT checked (--no-manifest)" in captured.out
    assert "the import manifest was NOT checked" in captured.err
    summary = json.loads(c.log.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert summary["manifest"] == {"checked": False, "waived": True} and summary["rows_converted"] == 16
    # a directory with no draft-2 record at all keeps its old error
    empty = tmp_path / "empty-variants"
    empty.mkdir()
    assert main(["convert-review-export", "--export", str(c.export), "--variants", str(empty),
                 "--out", str(tmp_path / "x.csv")]) == 1
    assert "import-review-page first" in capsys.readouterr().err
    # a manifest that cannot be read is an error, never a pass; --no-manifest does not read it
    (c.variants / DRAFT2_MANIFEST_NAME).write_text("{", encoding="utf-8")
    assert main(base + ["--out", str(tmp_path / "y.csv")]) == 1
    assert "cannot read the import manifest" in capsys.readouterr().err and not (tmp_path / "y.csv").exists()
    assert main(base + ["--out", str(tmp_path / "y.csv"), "--no-manifest"]) == 0


def test_cli_convert_checks_the_manifest_and_reports_it(tmp_path, capsys):
    c, base = _imported(tmp_path, capsys)
    assert main(base + ["--out", str(c.log), "--strict"]) == 0
    captured = capsys.readouterr()
    manifest_sha = hashlib.sha256((c.variants / DRAFT2_MANIFEST_NAME).read_bytes()).hexdigest()
    assert (f"manifest: checked 16 records against draft2-manifest.json (sha256 {manifest_sha[:16]}); "
            "records edited since the import: 0") in captured.out
    assert captured.err == ""  # nothing to warn about in an unedited import
    summary = json.loads(c.log.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert summary["manifest"] == {"checked": True, "file": "draft2-manifest.json", "sha256": manifest_sha,
                                   "records": 16, "records_fingerprint": summary["records_fingerprint"]}
    # a record file deleted after the import: reported, and --strict fails on it
    (c.variants / "region" / "south_asia" / "Q004.json").unlink()
    assert main(base + ["--out", str(c.log), "--force"]) == 0
    captured = capsys.readouterr()
    assert "no longer in the variants directory" in captured.err
    summary = json.loads(c.log.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert summary["manifest_missing"] == [["Q004", "region", "south_asia"]]
    assert main(base + ["--out", str(c.log), "--force", "--strict"]) == 1
    assert "1 record(s) of the manifest missing" in capsys.readouterr().err


def test_cli_convert_prints_a_shadow_voice_as_a_rejected_row_and_keeps_its_exit_codes(tmp_path, capsys):
    c = _cli_inputs(tmp_path, rows_for=lambda items: approve_all(items) + [
        export_row(items, K1, reviewer="Bob", competency_changed="yes")])
    assert main(["import-review-page", "--page", str(c.html), "--variants", str(c.variants),
                 "--bank", SAMPLE_BANK]) == 0
    capsys.readouterr()
    base = ["convert-review-export", "--export", str(c.export), "--variants", str(c.variants),
            "--out", str(c.log)]
    assert main(base) == 0  # without --strict the exit code is as it always was
    captured = capsys.readouterr()
    assert captured.out.splitlines()[0].startswith(
        "read 17 rows from 1 file(s): converted 15 log rows, rejected 1, pending records 0, conflicts 1, ")
    assert ("CONFLICT Q001 persona/industry-early: Bob: approved (rejected row, flagged approval); "
            "Rev One: approved -- no log row written") in captured.err
    assert "REJECTED decisions.csv row" in captured.err and "flagged-approval" in captured.err
    assert "rejected as a flagged approval" in captured.err and "the conservative choice" in captured.err
    summary = json.loads(c.log.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert (summary["shadow_voice_count"], summary["conflict_count"], summary["rows_rejected"]) == (1, 1, 1)
    assert K1_RECORD not in read_log(c.log) and len(read_log(c.log)) == 15
    assert main(base + ["--force", "--strict"]) == 1  # --strict fails on the rejected row and the conflict
    assert "ERROR (--strict): 1 rejected row(s), 1 conflicted record(s)" in capsys.readouterr().err


def test_an_edit_to_only_a_records_component_shas_field_is_a_departure_and_kpi_leaves_it_out(tmp_path, capsys):
    # The record's own `component_shas` field is compared with the manifest's as well as its
    # components' shas. Convert cannot reach this edit (the record is refused first), but kpi, check
    # and build read the log of an EARLIER clean conversion, and must leave the record's decisions out.
    c, base = _imported(tmp_path, capsys)
    assert main(base + ["--out", str(c.log), "--strict"]) == 0  # a clean conversion of all 16 records
    capsys.readouterr()
    key = ("Q001", "persona", "industry-early")
    path = c.variants / key[1] / key[2] / f"{key[0]}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    original = list(record["component_shas"])

    def kpi_run():
        assert main(["kpi", "--labels", str(c.labels), "--variants", str(c.variants),
                     "--review-log", str(c.log), "--draft2-keys"]) == 0
        return capsys.readouterr()

    unedited = kpi_run()
    assert "| Scenario personalization coverage (R-08/KPI) | 2/5 (40.0%) |" in unedited.out
    assert "depart from the import manifest" not in unedited.err
    record["component_shas"] = ["0" * 16]
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    edited = load_variants(c.variants)[key]
    # nothing but that one field changed: the text, the stored variant_sha and the components are the import's
    assert edited["component_shas"] != original and edited["variant_sha"] == compute_variant_sha(edited)
    assert [x["sha"] for x in edited["components"]] == original
    manifest = read_draft2_manifest(c.variants)
    departures = manifest_departures(load_variants(c.variants), manifest)
    assert list(departures) == [key] and "component shas" in departures[key]
    with pytest.raises(ReviewPageError, match="component_shas"):
        convert_page_export(approve_all(item_index(c.data)), load_variants(c.variants), manifest=manifest)
    got = kpi_run()
    assert "| Scenario personalization coverage (R-08/KPI) | 1/5 (20.0%) |" in got.out
    assert "WARNING: kpi: 1 draft-2 record(s) depart from the import manifest (Q001/persona/industry-early)" in got.err
    # the control: restore the field and the record counts again
    record["component_shas"] = original
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    restored = kpi_run()
    assert "| Scenario personalization coverage (R-08/KPI) | 2/5 (40.0%) |" in restored.out
    assert "depart from the import manifest" not in restored.err


def test_the_convert_help_says_that_an_export_is_refused_as_the_summary_or_under_force(capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "400")  # no line wrapping to cut a phrase in two
    assert main(["convert-review-export", "--help"]) == 0  # main() returns argparse's exit code
    flat = " ".join(capsys.readouterr().out.split())
    assert "it must not be the same file as --out, nor one of the --export files" in flat
    assert "It never lets --out or --summary replace one of the --export files" in flat
    assert "or a clean approval stands against a row rejected as a flagged approval" in flat  # --strict


def test_cli_convert_finds_a_swapped_answer_the_page_sha_cannot_see(tmp_path, capsys):
    c, base = _imported(tmp_path, capsys)
    key = ("Q001", "persona", "industry-early")
    _swap_in_files(c.variants, key)
    assert main(base + ["--out", str(c.log)]) == 0
    captured = capsys.readouterr()
    assert "edited records 1" in captured.out and "records edited since the import: 1" in captured.out
    assert "EDITED Q001 persona/industry-early (manifest): manifest: " in captured.err
    assert "its text hashes to" in captured.err and "no log row written" in captured.err
    summary = json.loads(c.log.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert summary["edited"] == [list(key)] and summary["edited_detail"][0]["reason"] == "manifest"
    assert summary["manifest"]["checked"] is True
    assert key not in read_log(c.log) and len(read_log(c.log)) == 15
    assert main(base + ["--out", str(c.log), "--force", "--strict"]) == 1
    assert "ERROR (--strict): 1 edited record(s)" in capsys.readouterr().err
    # the control: with --no-manifest the same file converts, as an approval of the swapped answer key
    assert main(base + ["--out", str(c.log), "--force", "--no-manifest"]) == 0
    capsys.readouterr()
    log, variants = read_log(c.log), load_variants(c.variants)
    assert len(log) == 16 and resolve_review_status(log[key], variants[key]) == "approved"


def test_cli_kpi_check_and_build_do_not_count_the_decisions_of_an_edited_record(tmp_path, capsys):
    c, base = _imported(tmp_path, capsys)
    key = ("Q001", "persona", "industry-early")
    swapped = _swap_in_files(c.variants, key)
    # a log that binds to the swapped text: only a conversion WITHOUT the manifest check writes one
    assert main(base + ["--out", str(c.log), "--no-manifest"]) == 0
    capsys.readouterr()
    assert resolve_review_status(read_log(c.log)[key], load_variants(c.variants)[key]) == "approved"

    def kpi_run():
        assert main(["kpi", "--labels", str(c.labels), "--variants", str(c.variants),
                     "--review-log", str(c.log), "--draft2-keys"]) == 0
        return capsys.readouterr()

    def built(name):
        out_dir = tmp_path / name
        assert main(["build", "--bank", SAMPLE_BANK, "--labels", str(c.labels), "--variants", str(c.variants),
                     "--review-log", str(c.log), "--persona", "industry", "--career-stage", "early",
                     "--region", "east_asia", "--out", str(out_dir)]) == 0
        with open(out_dir / "industry" / "early" / "east_asia" / "questions.csv", "r", encoding="utf-8-sig",
                  newline="") as fh:
            return out_dir, {r["qid"]: r for r in csv.DictReader(fh)}

    # kpi: Q001 needs both its persona records approved, and one of them departs from the manifest
    got = kpi_run()
    assert "| Scenario personalization coverage (R-08/KPI) | 1/5 (20.0%) |" in got.out
    assert "| Review batches pending | 1 / 5 |" in got.out
    assert "WARNING: kpi: 1 draft-2 record(s) depart from the import manifest (Q001/persona/industry-early)" in got.err
    # build: the edited record is not delivered as approved (the original question is), the others are
    sets_dir, delivered = built("sets-guarded")
    assert capsys.readouterr().err.count("depart from the import manifest") == 1
    assert delivered["Q001"]["variant_axis"] == "" and delivered["Q006"]["variant_axis"] == "persona"
    # check: rebuilt the same way (R-20 passes) and scored with the same view
    check_dir = tmp_path / "checks"
    assert main(["check", "--bank", SAMPLE_BANK, "--labels", str(c.labels), "--sets", str(sets_dir),
                 "--variants", str(c.variants), "--review-log", str(c.log), "--out", str(check_dir)]) == 0
    err = capsys.readouterr().err
    assert "WARNING: check: 1 draft-2 record(s) depart from the import manifest" in err
    by_id = {x["id"]: x for x in json.loads((check_dir / "report.json").read_text(encoding="utf-8"))["checks"]}
    assert by_id["R-08"]["measured"] == {"covered": 1, "total": 5} and by_id["R-20"]["status"] == "PASS"

    # the control that makes the above bite: without the manifest the same log counts the swapped
    # record, and build delivers it as approved (with a warning that edits cannot be seen)
    (c.variants / DRAFT2_MANIFEST_NAME).unlink()
    got = kpi_run()
    assert "| Scenario personalization coverage (R-08/KPI) | 2/5 (40.0%) |" in got.out
    assert f"holds draft-2 records but no {DRAFT2_MANIFEST_NAME}" in got.err
    _, delivered = built("sets-unguarded")
    assert f"WARNING: build: {c.variants} holds draft-2 records but no " in capsys.readouterr().err
    assert delivered["Q001"]["variant_axis"] == "persona" and delivered["Q001"]["review_status"] == "approved"
    assert delivered["Q001"]["provenance_id"] == swapped["provenance_id"]


def test_cli_kpi_and_build_say_nothing_about_a_manifest_when_there_are_no_draft2_records(tmp_path, capsys):
    c = _cli_inputs(tmp_path)
    plain = tmp_path / "plain-variants"
    (plain / "persona" / "industry").mkdir(parents=True)
    (plain / "persona" / "industry" / "Q001.json").write_text(
        json.dumps({"qid": "Q001", "source": "llm", "stem": "s", "correct": "c",
                    "distractors": ["a", "b", "d"], "hint": "h"}), encoding="utf-8")
    log = tmp_path / "plain-log.csv"
    write_review_log([], log)
    assert main(["kpi", "--labels", str(c.labels), "--variants", str(plain), "--review-log", str(log)]) == 0
    assert "manifest" not in capsys.readouterr().err
    assert main(["build", "--bank", SAMPLE_BANK, "--labels", str(c.labels), "--variants", str(plain),
                 "--review-log", str(log), "--persona", "industry", "--region", "east_asia",
                 "--out", str(tmp_path / "plain-out")]) == 0
    assert "manifest" not in capsys.readouterr().err


def test_cli_convert_refuses_an_out_or_summary_that_is_one_of_the_exports(tmp_path, capsys):
    # --force with --out equal to an --export used to replace the export with the log (and --summary
    # equal to an --export with the JSON summary): the reviewers' decisions were gone. Refused before
    # anything is read or written, whatever the spelling and with or without --force.
    c, _base = _imported(tmp_path, capsys)
    second = tmp_path / "second.csv"
    write_export(second, [export_row(c.items, K1, reviewer="Other Reviewer")])
    collide = tmp_path / "log.summary.json"  # an export that is the default summary path of log.csv
    write_export(collide, [export_row(c.items, K1)])
    exports = (c.export, second, collide)
    originals = {p: p.read_bytes() for p in exports}
    before = _files_under(tmp_path)
    base = ["convert-review-export", "--export", str(c.export), str(second), "--variants", str(c.variants)]
    spellings = (str(second), str(second.parent / ".." / second.parent.name / second.name),
                 str(c.export).upper() if sys.platform == "win32" else str(c.export))
    for flag, other in (("--out", ["--summary", str(tmp_path / "s.json")]), ("--summary", ["--out", str(tmp_path / "l.csv")])):
        for spelling in spellings:
            for extra in ([], ["--force"]):
                assert main(base + [flag, spelling] + other + extra) == 2, (flag, spelling, extra)
                err = capsys.readouterr().err
                assert "same file as the export" in err and flag in err and "Traceback" not in err
                assert {p: p.read_bytes() for p in exports} == originals and _files_under(tmp_path) == before
    # the default summary path (--out with the suffix .summary.json) is checked too
    assert main(["convert-review-export", "--export", str(collide), "--variants", str(c.variants),
                 "--out", str(tmp_path / "log.csv")]) == 2
    err = capsys.readouterr().err
    assert "--summary" in err and "same file as the export" in err
    assert collide.read_bytes() == originals[collide] and _files_under(tmp_path) == before
    # the control: paths that are not an export convert, and the exports are left alone
    assert main(base + ["--out", str(tmp_path / "l.csv"), "--summary", str(tmp_path / "s.json")]) == 0
    capsys.readouterr()
    assert {p: p.read_bytes() for p in exports} == originals and (tmp_path / "l.csv").is_file()


def test_cli_convert_help_names_no_manifest_and_what_it_gives_up(capsys):
    assert main(["convert-review-export", "--help"]) == 0
    text = re.sub(r"-\s+", "-", " ".join(capsys.readouterr().out.split()))  # argparse may wrap at a hyphen
    assert "--no-manifest" in text and "draft2-manifest.json" in text
    assert "swapped" in text and "variant_sha" in text and "exit 1" in text
    assert "departs from the import manifest" in text


def test_the_texts_state_what_the_manifest_proves_and_what_it_does_not():
    # The earlier texts named the HINT as the one edit the checks miss. A swapped correct answer with a
    # restamped variant_sha is missed too (until the manifest), and the manifest has limits of its own:
    # the review.py header, the README and AI-USE.md must say both, and not the old thing.
    root = Path(__file__).resolve().parent.parent
    source = (root / "personalize" / "review.py").read_text(encoding="utf-8")
    header = source[source.index("THE IMPORT MANIFEST"):source.index("THE RULES")]
    header = re.sub(r"(?m)^#", " ", header)
    readme = (root / "personalize" / "README.md").read_text(encoding="utf-8")
    readme = readme[readme.index("The import manifest."):readme.index("What the binding proves")]
    ai_use = (root / "AI-USE.md").read_text(encoding="utf-8")
    ai_use = ai_use[ai_use.index("Fix round 2026-10-30"):]
    texts = {"review.py": header, "README.md": readme, "AI-USE.md": ai_use}
    for name, text in texts.items():
        flat = " ".join(text.split()).lower()
        assert "draft2-manifest.json" in flat, name
        assert "correct answer" in flat and "swapped" in flat and "variant_sha" in flat, name
        assert "page sha" in flat or "item sha" in flat, name
        assert "not signed" in flat or "unsigned" in flat, name  # what it does not prove
        assert "records_fingerprint" in flat or "fingerprint" in flat, name
        assert "which text" in flat and "judged" in flat, name   # the page's weakness is untouched
        assert "--no-manifest" in flat or "no-manifest" in flat, name
        assert "the hint is the only" not in flat and "hint-only edit with a restamped" not in flat, name
    # the first checks' docstrings and the section header no longer call the hint the only blind spot
    flat_source = " ".join(re.sub(r"(?m)^\s*#", " ", source).split()).lower()
    assert "a hint-only edit with a restamped variant_sha slips through both" not in flat_source
    assert "answer letter" in flat_source and "swap of the correct text with a distractor" in flat_source
    assert "NOT checked" in source and "--no-manifest" in source

# ==================================================== composite items (rule R9, 2026-11-03)
# The 2026-11-03 build of the real page reviews what a regional branch serves, a lead-in in front of
# the region's version, as an item of its own (page axis "region+sector-stage", sha "<regional
# sha>+<lead-in sha>"). Everything below runs on invented data: the invented page plus one composite
# per (lead-in, regional version) of the two questions that have both (Q003: 2 x 2, Q004: 2 x 1).
COMPOSITE_PAGE_AXIS = "region+sector-stage"
Q003_COMPOSITE = ("Q003", COMPOSITE_PAGE_AXIS, "east-asia+industry-early")   # (qid, page axis, page key)
Q003_COMPOSITE_RECORD = ("Q003", "composite", "east_asia+industry-early")     # (qid, repo axis, repo key)


def _composite_item(sector, stage, lead, reg, lead_in_sha):
    return {"axis": COMPOSITE_PAGE_AXIS, "key": f"{reg['key']}+{sector}-{stage}", "composite": True,
            "region": reg["key"], "regionName": reg["regionName"], "sector": sector, "stage": stage,
            "setting": f"Invented {sector}", "leadIn": lead, "stem": f"{lead} {reg['stem']}",
            "options": reg["options"], "grade": 8.0, "editedOptions": [],
            "sha": f"{reg['sha']}+{lead_in_sha}", "parts": [reg["sha"], lead_in_sha]}


def fake_composite_page_data(*, without_lead_ins=()):
    """The invented page plus a composite for every lead-in x regional version of Q003 and Q004
    (6 items: 22 in all). For the qids in ``without_lead_ins`` the lead-in ITEMS are then removed,
    the way the real page no longer has Q032's nine; the composites keep their sha."""
    data = copy.deepcopy(fake_page_data())
    for q in data:
        regions = [v for v in q["variants"] if v.get("axis") == "region"]
        leads = [v for v in q["variants"] if v.get("axis") == "sector-stage-leadin"]
        if not (regions and leads):
            continue
        q["variants"] += [_composite_item(ld["sector"], ld["stage"], ld["leadIn"], reg, ld["sha"])
                          for ld in leads for reg in regions]
        if q["id"] in without_lead_ins:
            q["variants"] = [v for v in q["variants"] if v.get("axis") != "sector-stage-leadin"]
    return data


def _import_invented(tmp_path, data):
    html = tmp_path / "page.html"
    html.write_text(fake_page_html(data), encoding="utf-8")
    qhashes = qhashes_from_bank(load_bank(SAMPLE_BANK))
    records = build_draft2_records(read_review_page(html), qhashes)
    variants_dir = tmp_path / "variants"
    write_draft2_variants(records, variants_dir)
    return SimpleNamespace(
        data=data, html=html, records=records, variants_dir=variants_dir, qhashes=qhashes,
        variants=load_variants(variants_dir), items=item_index(data),
        by_qid={q["id"]: q for q in data}, tmp=tmp_path)


@pytest.fixture
def cpage(tmp_path):
    """The invented page with composites (22 items), imported into tmp_path/variants."""
    return _import_invented(tmp_path, fake_composite_page_data())


def _page_item(data, qid, axis, key):
    return next(v for q in data if q["id"] == qid for v in q["variants"]
                if v.get("axis") == axis and v["key"] == key)


def test_the_composite_axis_is_one_of_the_page_axes_and_its_repo_axis_is_composite():
    assert PAGE_AXES[-1] == "region+sector-stage" == COMPOSITE_PAGE_AXIS and len(PAGE_AXES) == 5
    assert COMPOSITE_AXIS == "composite"


def test_composite_items_import_as_records_of_their_own(cpage):
    assert len(cpage.items) == 22 and len(cpage.records) == 22
    assert {k for k in cpage.records if k[1] == COMPOSITE_AXIS} == {
        ("Q003", "composite", k) for k in ("east_asia+industry-early", "east_asia+academia-late",
                                           "south_america+industry-early", "south_america+academia-late")
    } | {("Q004", "composite", k) for k in ("south_asia+industry-early", "south_asia+academia-late")}
    item = _page_item(cpage.data, "Q003", COMPOSITE_PAGE_AXIS, "east-asia+industry-early")
    reg_item = _page_item(cpage.data, "Q003", "region", "east-asia")
    lead_item = _page_item(cpage.data, "Q003", "sector-stage-leadin", "industry-early")
    rec, reg_rec = cpage.records[Q003_COMPOSITE_RECORD], cpage.records[("Q003", "region", "east_asia")]
    # rule R2: the text a candidate is served
    assert rec["stem"] == item["leadIn"] + " " + reg_item["stem"]
    assert (rec["correct"], rec["distractors"]) == (reg_rec["correct"], reg_rec["distractors"])
    assert rec["hint"] == cpage.by_qid["Q003"]["plain"]["hint"] == reg_rec["hint"]
    assert rec["lead_in"] == item["leadIn"] and rec["qhash"] == cpage.qhashes["Q003"]
    assert rec["source"] == "draft2-page" and rec["review_status"] == "unreviewed"
    # rule R3: the composite sha is its page sha, its provenance and its only component; both halves
    # are in it, regional first (measured on the real page: all 90 items)
    sha = item["sha"]
    assert re.fullmatch(r"[0-9a-f]{16}\+[0-9a-f]{16}", sha)
    assert sha.split("+") == [reg_item["sha"], lead_item["sha"]] == item["parts"]
    assert rec["provenance_id"] == "draft2:" + sha
    assert rec["component_shas"] == [sha]
    assert rec["components"] == [{"axis": COMPOSITE_PAGE_AXIS, "key": "east-asia+industry-early", "sha": sha}]
    assert rec["variant_sha"] == compute_variant_sha(rec) and len(rec["variant_sha"]) == 64
    # the records of the two parts are what they were without composites
    assert {k: v for k, v in cpage.records.items() if k[1] != COMPOSITE_AXIS} == build_draft2_records(
        fake_page_data(), cpage.qhashes)


def test_composite_sha_halves_reads_exactly_the_two_part_shape():
    a, b = "0123456789abcdef", "fedcba9876543210"
    assert composite_sha_halves(f"{a}+{b}", "t") == (a, b)
    for bad in (a, f"{a}+{b}+{a}", f"{a}{b}", f"{a}+", f"+{b}", f"{a.upper()}+{b}", f"{a} + {b}",
                f"{a}+{b[:-1]}", f"{a}-{b}", "", None, 16):
        with pytest.raises(ReviewPageError, match="not a composite page sha"):
            composite_sha_halves(bad, "t")


def test_a_composite_does_not_need_its_lead_in_item_on_the_page(tmp_path):
    # the real page no longer has Q032's nine lead-ins as items, yet its 54 composites keep their sha
    data = fake_composite_page_data(without_lead_ins=("Q003",))
    records = build_draft2_records(data, {})
    assert len(records) == 20 and sum(1 for k in records if k[1] == COMPOSITE_AXIS) == 6
    assert [k for k in records if k[0] == "Q003" and k[1] == "persona"] == []
    assert composite_instances(records) == []
    # the lead-in half is then checked against lead-in + plain stem with the plain options
    item = _page_item(data, "Q003", COMPOSITE_PAGE_AXIS, "east-asia+industry-early")
    wrong = "0" * 16
    item["sha"] = item["parts"][0] + "+" + wrong
    item["parts"] = [item["parts"][0], wrong]
    with pytest.raises(ReviewPageError, match="lead-in half"):
        build_draft2_records(data, {})
    # and a question with neither a plain item nor a plain stem cannot be checked at all
    data = fake_composite_page_data(without_lead_ins=("Q003",))
    next(q for q in data if q["id"] == "Q003")["plain"]["stem"] = None
    with pytest.raises(ReviewPageError, match="no plain stem"):
        build_draft2_records(data, {})
    imported = _import_invented(tmp_path, fake_composite_page_data(without_lead_ins=("Q003",)))
    assert len(imported.variants) == 20 and read_draft2_manifest(imported.variants_dir)["records"] == 20


def _flip_sha(item, half, to):
    parts = list(item["parts"])
    parts[half] = to
    item["parts"], item["sha"] = parts, "+".join(parts)


MALFORMED_COMPOSITES = [
    ("sha without a plus", lambda i, d: i.update(sha=i["sha"].split("+")[0]), "not a composite page sha"),
    ("sha with three parts", lambda i, d: i.update(sha=i["sha"] + "+" + "0" * 16), "not a composite page sha"),
    ("sha in upper case", lambda i, d: i.update(sha=i["sha"].upper()), "not a composite page sha"),
    ("sha is a plain 16-hex sha", lambda i, d: i.update(sha=i["parts"][0]), "not a composite page sha"),
    ("sha is not a string", lambda i, d: i.update(sha=None), "not a composite page sha"),
    ("halves reversed", lambda i, d: i.update(sha="+".join(i["parts"][::-1]), parts=i["parts"][::-1]),
     "regional half"),
    ("parts disagree with the sha", lambda i, d: i.update(parts=i["parts"][::-1]), "its parts"),
    ("regional half of another region", lambda i, d: _flip_sha(
        i, 0, _page_item(d, "Q003", "region", "south-america")["sha"]), "regional half"),
    ("lead-in half wrong", lambda i, d: _flip_sha(i, 1, "0" * 16), "lead-in half"),
    ("lead-in text edited, sha not", lambda i, d: i.update(
        leadIn="Another invented lead-in.",
        stem="Another invented lead-in. " + _page_item(d, "Q003", "region", "east-asia")["stem"]),
     "lead-in half"),
    ("stem is not lead-in + regional stem", lambda i, d: i.update(stem="Invented different stem."),
     "lead-in + space"),
    ("options are not the regional options", lambda i, d: i.update(options=_options("another")),
     "lead-in + space"),
    ("no lead-in text", lambda i, d: i.pop("leadIn"), "lead-in text is missing"),
    ("key without a plus", lambda i, d: i.update(key="east-asia"), "not '<region>+<sector>-<stage>'"),
    ("unknown region", lambda i, d: i.update(key="mars+industry-early"), "region 'mars'"),
    ("unknown persona", lambda i, d: i.update(key="east-asia+industry-eventually"), "not '<sector>-<stage>'"),
    ("region field disagrees with the key", lambda i, d: i.update(region="south-america"), "its region"),
    ("sector field disagrees with the key", lambda i, d: i.update(sector="academia"), "its sector"),
    ("stage field disagrees with the key", lambda i, d: i.update(stage="late"), "its stage"),
    ("no regional item for the key's region", lambda i, d: i.update(key="western+industry-early",
                                                                    region="western"), "no regional item"),
]


@pytest.mark.parametrize("name, mutate, fragment", MALFORMED_COMPOSITES,
                         ids=[c[0] for c in MALFORMED_COMPOSITES])
def test_a_malformed_composite_is_refused_at_the_import(name, mutate, fragment):
    data = fake_composite_page_data()
    item = _page_item(data, "Q003", COMPOSITE_PAGE_AXIS, "east-asia+industry-early")
    mutate(item, data)
    with pytest.raises(ReviewPageError) as exc:
        build_draft2_records(data, {})
    assert fragment in str(exc.value), str(exc.value)


@pytest.mark.parametrize("axis", ["region+nothing", "composite", "region+sector-stage ", "sector-stage+region",
                                  "REGION+SECTOR-STAGE", ""])
def test_an_unknown_page_axis_is_still_rejected(axis):
    data = fake_composite_page_data()
    _page_item(data, "Q003", COMPOSITE_PAGE_AXIS, "east-asia+industry-early")["axis"] = axis
    with pytest.raises(ReviewPageError, match="unknown page axis"):
        build_draft2_records(data, {})
    data = fake_page_data()
    next(v for v in data[0]["variants"])["axis"] = axis or "nothing"
    with pytest.raises(ReviewPageError, match="unknown page axis"):
        build_draft2_records(data, {})


def test_the_manifest_lists_both_halves_of_a_composite_and_only_a_composite(cpage):
    manifest = read_draft2_manifest(cpage.variants_dir)
    assert manifest["records"] == 22 and set(manifest["entries"]) == set(cpage.variants)
    regional_sha = _page_item(cpage.data, "Q003", "region", "east-asia")["sha"]
    lead_sha = _page_item(cpage.data, "Q003", "sector-stage-leadin", "industry-early")["sha"]
    for key, entry in manifest["entries"].items():
        rec = cpage.variants[key]
        if key[1] == COMPOSITE_AXIS:
            regional, lead_in = rec["component_shas"][0].split("+")
            assert entry["parts"] == {"regional": regional, "lead_in": lead_in}
            assert entry["page_sha"] == rec["component_shas"][0] and len(entry["page_sha"]) == 33
            assert entry["component_shas"] == [entry["page_sha"]]
        else:
            assert "parts" not in entry and len(entry["page_sha"]) == 16
    assert manifest["entries"][Q003_COMPOSITE_RECORD]["parts"] == {"regional": regional_sha, "lead_in": lead_sha}
    raw = json.loads((cpage.variants_dir / DRAFT2_MANIFEST_NAME).read_text(encoding="utf-8"))
    kinds = {e["axis"]: set(e) for e in raw["records"]}
    assert kinds["composite"] == {"qid", "axis", "key", "variant_sha", "page_sha", "component_shas", "parts"}
    assert kinds["persona"] == {"qid", "axis", "key", "variant_sha", "page_sha", "component_shas"}
    assert manifest["records_fingerprint"] == records_fingerprint(cpage.variants)


MALFORMED_MANIFEST_ENTRIES = [
    ("a composite entry with a 16-hex page sha", lambda c, p: (
        c.update(page_sha=c["page_sha"][:16]), c.update(component_shas=[c["page_sha"]]))),
    ("a composite entry without parts", lambda c, p: c.pop("parts")),
    ("a composite entry whose parts are not its halves", lambda c, p: c["parts"].update(lead_in="0" * 16)),
    ("a composite entry with an extra part", lambda c, p: c["parts"].update(extra="0" * 16)),
    ("a composite entry whose parts are not a mapping", lambda c, p: c.update(parts=["a", "b"])),
    ("a composite entry whose parts are not 16-hex", lambda c, p: c.update(
        parts={"regional": "x" * 16, "lead_in": c["parts"]["lead_in"]})),
    ("an ordinary entry with a two-part page sha", lambda c, p: (
        p.update(page_sha="0" * 16 + "+" + "0" * 16), p.update(component_shas=[p["page_sha"]]))),
    ("an ordinary entry with parts", lambda c, p: p.update(parts={"regional": "0" * 16, "lead_in": "0" * 16})),
]


@pytest.mark.parametrize("name, mutate", MALFORMED_MANIFEST_ENTRIES, ids=[c[0] for c in MALFORMED_MANIFEST_ENTRIES])
def test_a_manifest_entry_of_the_wrong_shape_for_its_axis_is_refused(cpage, name, mutate):
    path = cpage.variants_dir / DRAFT2_MANIFEST_NAME
    data = json.loads(path.read_text(encoding="utf-8"))
    comp = next(e for e in data["records"] if e["axis"] == COMPOSITE_AXIS)
    plain = next(e for e in data["records"] if e["axis"] != COMPOSITE_AXIS)
    mutate(comp, plain)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ReviewPageError, match="not a well-formed manifest entry"):
        read_draft2_manifest(cpage.variants_dir)


def test_a_composite_row_must_carry_exactly_the_two_part_sha(cpage):
    sha = cpage.items[Q003_COMPOSITE]
    regional, lead_in = composite_sha_halves(sha, "t")
    other = cpage.items[("Q003", COMPOSITE_PAGE_AXIS, "east-asia+academia-late")]
    cases = [
        ("the regional half alone", regional, "bad-sha"),
        ("the lead-in half alone", lead_in, "bad-sha"),
        ("three parts", f"{sha}+{lead_in}", "bad-sha"),
        ("a bare plus", "+", "bad-sha"),
        ("nothing", "", "bad-sha"),
        ("spaces round the plus", f"{regional} + {lead_in}", "bad-sha"),
        ("a non-hex half", "z" * 16 + "+" + lead_in, "bad-sha"),
        ("halves in the other order", f"{lead_in}+{regional}", "sha-mismatch"),
        ("another composite's sha", other, "sha-mismatch"),
    ]
    for label, value, code in cases:
        log_rows, summary = converted(cpage, [export_row(cpage.items, Q003_COMPOSITE, variant_sha=value)])
        assert log_rows == [] and summary["rows_rejected"] == 1, label
        assert summary["rejected"][0]["reasons"] == [code], label
    log_rows, summary = converted(cpage, [export_row(cpage.items, Q003_COMPOSITE)])
    assert len(log_rows) == 1 and summary["rows_rejected"] == 0
    # nothing else may carry the two-part shape: every other axis still needs a plain 16-hex sha
    for key in (("Q003", "region", "east-asia"), ("Q003", "sector-stage-leadin", "industry-early"),
                ("Q001", "sector-stage", "industry-early"), ("Q006", "plain-language", "plain")):
        log_rows, summary = converted(cpage, [export_row(cpage.items, key, variant_sha=sha)])
        assert log_rows == [] and summary["rejected"][0]["reasons"] == ["bad-sha"], key
    # and a composite key under another axis is not an item
    log_rows, summary = converted(cpage, [export_row(cpage.items, Q003_COMPOSITE, axis="region")])
    assert log_rows == [] and "unknown-item" in summary["rejected"][0]["reasons"]
    log_rows, summary = converted(cpage, [export_row(cpage.items, Q003_COMPOSITE, axis="composite")])
    assert log_rows == [] and "unknown-item" in summary["rejected"][0]["reasons"]


def test_a_composite_decision_is_a_log_row_of_its_own(cpage):
    keys = [k for k in cpage.items if k[1] == COMPOSITE_PAGE_AXIS]
    assert len(keys) == 6
    log_rows, summary = convert_page_export([export_row(cpage.items, k) for k in keys], cpage.variants,
                                             manifest=read_draft2_manifest(cpage.variants_dir))
    assert len(log_rows) == 6 and summary["rows_rejected"] == 0
    assert {r["axis"] for r in log_rows} == {"composite"}
    row = next(r for r in log_rows if r["key"] == "east_asia+industry-early")
    rec = cpage.variants[Q003_COMPOSITE_RECORD]
    assert (row["batch_id"], row["qid"], row["outcome"]) == ("B-Q003", "Q003", "approved")
    assert (row["provenance_id"], row["variant_sha"]) == (rec["provenance_id"], rec["variant_sha"])
    assert row["provenance_id"].startswith("draft2:") and row["provenance_id"].count("+") == 1
    # R5 does not apply: one card, one record, so a reviewer who decided only composites is complete
    assert summary["partial_count"] == 0 and summary["partial"] == []
    assert summary["composite_records"] == 6 and summary["unbound_composite_count"] == 0
    assert (summary["items_total"], summary["items_decided"], summary["records_pending"]) == (22, 6, 16)
    assert counts_add_up(summary) and summary["warnings"] == []
    # through the repo's own join: the composite reads approved, the records of its parts do not
    joined = join_review_status(cpage.variants, _log_for(cpage, [export_row(cpage.items, k) for k in keys]))
    assert joined[Q003_COMPOSITE_RECORD]["review_status"] == "approved"
    assert joined[("Q003", "region", "east_asia")]["review_status"] == "unreviewed"
    assert joined[("Q003", "persona", "industry-early")]["review_status"] == "unreviewed"


def test_a_composite_is_not_folded_into_its_parts_and_does_not_block_them(cpage):
    region_item = ("Q003", "region", "east-asia")
    lead_item = ("Q003", "sector-stage-leadin", "industry-early")
    # a rejected composite next to approved parts: three rows, no conflict, nothing merged
    rows = [export_row(cpage.items, region_item), export_row(cpage.items, lead_item),
            export_row(cpage.items, Q003_COMPOSITE, outcome="rejected", notes="invented note")]
    log_rows, summary = converted(cpage, rows)
    by = {(r["axis"], r["key"]): r["outcome"] for r in log_rows}
    assert by == {("region", "east_asia"): "approved", ("persona", "industry-early"): "approved",
                  ("composite", "east_asia+industry-early"): "rejected"}
    assert summary["conflict_count"] == summary["blocking_disagreement_count"] == 0
    assert summary["blocked_by_component_count"] == 0
    # the converse, a decision this converter deliberately does not propagate (see rule R9): rejected
    # parts next to an approved composite leave the composite approved
    rows = [export_row(cpage.items, region_item, outcome="rejected"),
            export_row(cpage.items, lead_item, outcome="rejected"), export_row(cpage.items, Q003_COMPOSITE)]
    log_rows, summary = converted(cpage, rows)
    by = {(r["axis"], r["key"]): r["outcome"] for r in log_rows}
    assert by[("composite", "east_asia+industry-early")] == "approved"
    assert by[("region", "east_asia")] == by[("persona", "industry-early")] == "rejected"
    assert summary["conflict_count"] == 0 and summary["blocked_by_component_count"] == 0


def test_two_reviewers_who_disagree_on_a_composite_conflict_on_it_alone(cpage):
    rows = [export_row(cpage.items, Q003_COMPOSITE, reviewer="Rev One"),
            export_row(cpage.items, Q003_COMPOSITE, reviewer="Rev Two", outcome="rejected"),
            export_row(cpage.items, ("Q003", COMPOSITE_PAGE_AXIS, "east-asia+academia-late"), reviewer="Rev One"),
            export_row(cpage.items, ("Q003", COMPOSITE_PAGE_AXIS, "east-asia+academia-late"), reviewer="Rev Two")]
    log_rows, summary = converted(cpage, rows)
    assert summary["conflict_count"] == 1 and summary["conflicts"][0]["axis"] == "composite"
    assert summary["conflicts"][0]["key"] == "east_asia+industry-early"
    assert sorted((r["key"], r["reviewer"]) for r in log_rows) == [
        ("east_asia+academia-late", "Rev One"), ("east_asia+academia-late", "Rev Two")]


def test_an_edited_composite_is_found_by_the_page_sha_check_and_the_manifest(cpage):
    rec = dict(cpage.variants[Q003_COMPOSITE_RECORD])
    assert edit_check(rec) is None and primary_text_matches_page_sha(rec)
    assert all(edit_check(r) is None for k, r in cpage.variants.items() if k[1] == COMPOSITE_AXIS)

    def restamped(**changes):
        edited = dict(rec, **changes)
        edited["variant_sha"] = compute_variant_sha(edited)
        return edited
    # the regional text edited and the variant_sha restamped: no longer the regional half of the sha
    assert edit_check(restamped(stem=rec["stem"] + " Edited.")) == "page_sha"
    assert edit_check(restamped(correct="Invented other answer.")) == "page_sha"
    # the separator between the lead-in and the regional stem edited (a newline for the space)
    regional_stem = rec["stem"][len(rec["lead_in"]) + 1:]
    assert edit_check(restamped(stem=rec["lead_in"] + "\n" + regional_stem)) == "page_sha"
    # a record that lost its lead-in text, or whose lead-in text is not the start of the stem, cannot
    # be checked and counts as edited
    no_lead = dict(rec)
    del no_lead["lead_in"]
    assert edit_check(no_lead) == "page_sha"
    assert edit_check(dict(rec, lead_in="Not the start of the stem.")) == "page_sha"
    assert edit_check(dict(rec, lead_in="")) == "page_sha" and edit_check(dict(rec, lead_in=3)) == "page_sha"
    assert edit_check(dict(rec, components=[{"axis": COMPOSITE_PAGE_AXIS, "key": "x", "sha": "0" * 16}])) == "page_sha"
    # blind spots of the page sha, as for every other kind of record: the lead-in half cannot be seen
    # from the record, and a swap of the correct text with a distractor keeps the four option texts
    new_lead = "Another invented lead-in."
    relead = restamped(stem=new_lead + rec["stem"][len(rec["lead_in"]):], lead_in=new_lead)
    swapped = restamped(correct=rec["distractors"][0], distractors=[rec["correct"]] + rec["distractors"][1:])
    assert edit_check(relead) is None and edit_check(swapped) is None
    # ... which the manifest closes
    manifest = read_draft2_manifest(cpage.variants_dir)
    for edited in (relead, swapped, restamped(stem=rec["stem"] + " Edited.")):
        variants = dict(cpage.variants)
        variants[Q003_COMPOSITE_RECORD] = edited
        assert list(manifest_departures(variants, manifest)) == [Q003_COMPOSITE_RECORD]
        log_rows, summary = convert_page_export(approve_all(cpage.items), variants, manifest=manifest)
        assert summary["records_edited"] == 1 and summary["edited_detail"][0]["reason"] == "manifest"
        assert Q003_COMPOSITE_RECORD[2] not in {r["key"] for r in log_rows if r["axis"] == "composite"}
        assert len(log_rows) == 21 and counts_add_up(summary)


def test_served_composites_bind_to_their_composite_records(cpage, tmp_path):
    write_branches(tmp_path / "branches", fake_branches(cpage.data, cpage.qhashes))
    report = match_served_instances(cpage.variants, tmp_path / "branches")
    assert report["instances"] == 40 and report["matched"] == 34 and report["composite_bound"] == 6
    assert report["unbound_composite"] == [] and report["composite_matching_a_record"] == []
    assert (report["unmatched"], report["ambiguous"], report["identity_disagreements"]) == ([], [], [])
    assert composite_instances(cpage.variants) == []
    # a page without composite records is judged exactly as before (rule R7)
    old = match_served_instances(build_draft2_records(fake_page_data(), cpage.qhashes), tmp_path / "branches")
    assert old["composite_bound"] == 0 and len(old["unbound_composite"]) == 6


def test_served_composite_negative_controls(cpage, tmp_path):
    write_branches(tmp_path / "branches", fake_branches(cpage.data, cpage.qhashes))
    # a combination with no composite record is unbound again, and `composite_instances` says which
    fewer = {k: v for k, v in cpage.variants.items() if k != Q003_COMPOSITE_RECORD}
    report = match_served_instances(fewer, tmp_path / "branches")
    assert [(e["qid"], e["branch_id"]) for e in report["unbound_composite"]] == [("Q003", "industry_early_east-asia")]
    assert report["composite_bound"] == 5
    assert composite_instances(fewer) == [{"branch_id": "industry_early_east-asia", "qid": "Q003"}]
    # the same, derived from a page that simply lacks that composite
    data = fake_composite_page_data()
    q4 = next(q for q in data if q["id"] == "Q004")
    q4["variants"] = [v for v in q4["variants"] if v.get("key") != "south-asia+academia-late"]
    assert composite_instances(build_draft2_records(data, {})) == [
        {"branch_id": "academia_late_south-asia", "qid": "Q004"}]
    # a composite record with the right text and another page sha is an identity disagreement
    reshaped = dict(cpage.variants)
    reshaped[Q003_COMPOSITE_RECORD] = dict(reshaped[Q003_COMPOSITE_RECORD], component_shas=["0" * 16 + "+" + "1" * 16])
    report = match_served_instances(reshaped, tmp_path / "branches")
    assert len(report["identity_disagreements"]) == 1 and report["composite_bound"] == 6
    # two composite records with one text: ambiguous, never silently bound
    twin = dict(cpage.variants)
    twin[("Q003", "composite", "east_asia+twin")] = dict(twin[Q003_COMPOSITE_RECORD])
    report = match_served_instances(twin, tmp_path / "branches")
    assert len(report["ambiguous"]) == 1 and report["composite_bound"] == 5 and report["unbound_composite"] == []
    # a composite instance that also equals a record that is not a composite is flagged, and not bound
    clone = dict(cpage.variants)
    clone[("Q003", "persona", "twin")] = dict(clone[Q003_COMPOSITE_RECORD])
    report = match_served_instances(clone, tmp_path / "branches")
    assert len(report["composite_matching_a_record"]) == 1 and len(report["unbound_composite"]) == 1
    assert report["composite_bound"] == 5


def test_composite_decisions_do_not_move_the_scenario_or_regional_coverage(cpage, sample_labels):
    base_keys = draft2_kpi_keys(build_draft2_records(fake_page_data(), cpage.qhashes))
    assert draft2_kpi_keys(cpage.variants) == base_keys
    composites = [export_row(cpage.items, k) for k in cpage.items if k[1] == COMPOSITE_PAGE_AXIS]
    result = kpi(sample_labels, cpage.variants, _log_for(cpage, composites), **draft2_kpi_keys(cpage.variants))
    assert (result["scenario_covered"], result["regional_covered"]) == (0, 0)
    # approving everything gives the totals the page without composites gives (2 of 5, 2 of 2)
    result = kpi(sample_labels, cpage.variants, _log_for(cpage, approve_all(cpage.items)),
                 **draft2_kpi_keys(cpage.variants))
    assert (result["scenario_covered"], result["scenario_total"]) == (2, 5)
    assert (result["regional_covered"], result["regional_total"]) == (2, 2)
    # a batch (a question's variants) is resolved only when its composites are decided as well
    without = [r for r in approve_all(cpage.items) if r["axis"] != COMPOSITE_PAGE_AXIS]
    pending = kpi(sample_labels, cpage.variants, _log_for(cpage, without), **draft2_kpi_keys(cpage.variants))
    assert pending["batches_pending"] == 2 and result["batches_pending"] == 0


def test_a_page_without_composites_imports_exactly_as_before(tmp_path):
    # Pinned from the importer as it stood before composite support (master ccd7e05), run on the
    # invented page: the manifest's bytes and the records' fingerprint. If the invented page is
    # edited on purpose, re-pin both from the importer as it then stands.
    records = build_draft2_records(fake_page_data(), {})
    path = write_draft2_manifest(records, tmp_path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "948ee20bc01f2effbba8ed9ffce74961baaa2578d3fb43564d9a3168e4c90921")
    assert records_fingerprint(records) == "3e1cf4ff730cf5a0caccd40dfdcd7f1abc6868810c8aab281cfd71747afd5492"
    assert not any(k[1] == COMPOSITE_AXIS for k in records) and b'"parts"' not in path.read_bytes()
    assert not any("lead_in" in r for r in records.values())


def test_the_cli_round_trip_with_composites(tmp_path, capsys):
    data = fake_composite_page_data()
    html = tmp_path / "page.html"
    html.write_text(fake_page_html(data), encoding="utf-8")
    branches = tmp_path / "branches"
    write_branches(branches, fake_branches(data, qhashes_from_bank(load_bank(SAMPLE_BANK))))
    variants, log, export = tmp_path / "variants", tmp_path / "review" / "log.csv", tmp_path / "decisions.csv"
    assert main(["import-review-page", "--page", str(html), "--variants", str(variants),
                 "--bank", SAMPLE_BANK, "--branches", str(branches)]) == 0
    out = capsys.readouterr().out
    assert "imported 22 records from 5 questions" in out
    assert "(composite: 6, persona: 10, plain: 3, region: 3)" in out
    assert "composite instances (lead-in + regional text, bound to no record): 0" in out
    assert ("composite records (the lead-in + regional version a regional branch serves, one review "
            "item each): 6") in out
    assert "matched to exactly one record: 34; composite (unbound): 0; unmatched: 0; ambiguous: 0" in out
    assert "composite bound to a composite record: 6" in out
    write_export(export, approve_all(item_index(data)))
    assert main(["convert-review-export", "--export", str(export), "--variants", str(variants),
                 "--out", str(log), "--strict"]) == 0
    out = capsys.readouterr().out
    assert "converted 22 log rows, rejected 0, pending records 0, conflicts 0, unbound composite 0" in out
    summary = json.loads(log.with_suffix(".summary.json").read_text(encoding="utf-8"))
    assert summary["composite_records"] == 6 and summary["manifest"]["checked"] is True
    assert summary["manifest"]["records"] == 22
    loaded = load_variants(variants)
    rows = read_log(log)
    assert len(rows) == 22 and all(resolve_review_status(row, loaded[key]) == "approved"
                                   for key, row in rows.items())
    assert sum(1 for key in rows if key[1] == "composite") == 6
