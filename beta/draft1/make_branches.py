"""Build the 54 draft-2 site branch files from the beta-2 branch files and the all-versions file.

Usage: python make_branches.py <beta2_branches_dir> <out_dir> [<issip-all-versions.json>]

- <beta2_branches_dir>: the 54 BETA-2 files (sponsor-content at 823ab3f), not the draft-2 files now on sponsor-content.
  Run over the draft-2 files, the output will not match.
- <issip-all-versions.json>: every question and version, with ISSIP's original text. It is on the sponsor-content
  branch (beta/draft1/issip-all-versions.json) and must never be committed to master (beta/.gitignore lists it).
  Default: the file next to this script.

Keeps each beta-2 file's question order, ids, qhash, dimension, subtopic and answer letter; replaces stem, options,
explanation (hint) and resource_url with the version that branch serves; marks source and review status. Reads and
writes UTF-8 and writes LF line endings, so the output is byte-identical on Windows, macOS and Linux (R-20)."""
import hashlib
import json
import re
import sys
from pathlib import Path

if len(sys.argv) not in (3, 4):
    sys.exit(__doc__)
src, out = Path(sys.argv[1]), Path(sys.argv[2])
versions = Path(sys.argv[3]) if len(sys.argv) == 4 else Path(__file__).resolve().parent / "issip-all-versions.json"
out.mkdir(parents=True, exist_ok=True)
D = {q["id"]: q for q in json.loads(versions.read_text(encoding="utf-8"))}
URL = re.compile(r"https?://[^\s)]+")


def content_sha(questions):   # same as personalize/site_export.py
    return hashlib.sha256(json.dumps(questions, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def pick(q, sec, st, reg):
    # Versions withdrawn after the ISSIP review (2026-11-13) are never served; the next version down is used instead.
    vs = [v for v in q["variants"] if not v.get("withdrawn")]
    if q["kind"] == "scenario":
        v = next(v for v in vs if v.get("sector") == sec and v.get("stage") == st and not v.get("leadIn") and not v.get("composite"))
        return v, "variant-sector-stage"
    # A regional branch serves the lead-in for its sector and stage in front of the region's version (2026-11-03: these
    # composites are their own review items, with their own CSV rows and provenance records).
    comp = next((v for v in vs if v.get("composite") and v["region"] == reg and v["sector"] == sec and v["stage"] == st), None)
    if comp:
        return comp, "variant-region+leadin"
    if q["kind"] in ("regional", "regional-maybe"):
        v = next((v for v in vs if v.get("region") == reg and not v.get("composite") and not v.get("keepOriginal")
                  and not v.get("plainBase")), None)
        if v:
            return v, "variant-region"
    lead = next((v for v in vs if v.get("leadIn") and not v.get("composite") and v["sector"] == sec and v["stage"] == st), None)
    if lead:
        return lead, "variant-leadin"
    return {"stem": q["plain"]["stem"], "options": q["plain"]["options"],
            "sha": next((v["sha"] for v in vs if v.get("plainBase")), "")}, "plain-rewrite"


n = 0
for f in sorted(src.glob("*.json")):
    b = json.loads(f.read_text(encoding="utf-8"))
    if b.get("version") != "beta-2":
        sys.exit(f"{f.name} is version {b.get('version')!r}; give the beta-2 files (sponsor-content at 823ab3f).")
    sec, st, reg = b["persona"], b["career_stage"], b["region"]
    qs = []
    for x in b["questions"]:
        q = D[x["id"]]
        assert x["answer"] == q["answer"], (f.name, x["id"])
        v, source = pick(q, sec, st, reg)
        hint = q["plain"]["hint"]
        links = [u for u in URL.findall(hint)]
        cour = next((u for u in links if "coursera.org" in u), links[0] if links else "")
        y = dict(x)
        y.update({"stem": v["stem"], "options": v["options"], "explanation": hint, "resource_url": cour,
                  "source": source, "review_status": "unreviewed", "variant_sha": v.get("sha", "")})
        qs.append(y)
    b["questions"] = qs
    b["version"] = "draft-2"
    b["content_sha"] = content_sha(qs)
    g = b.setdefault("generated", {})
    g["exporter"] = "make_branches.py (Ittehad, 2026-10-27) over " + str(g.get("exporter", ""))
    g["variants_used"] = sum(1 for y in qs if y["source"] != "original")
    g["note"] = ("Draft for ISSIP review. Every question is personalized: a sector/stage version, or a "
                 "workplace lead-in for this sector and stage before the plain-language question, plus regional versions where "
                 "the answer holds. All at grade 12 or below, drafted with Claude; none is SME-approved yet (R-08/R-09). "
                 "Answer letters and question IDs are unchanged from beta-2.")
    (out / f.name).write_bytes(json.dumps(b, ensure_ascii=False, indent=1).encode("utf-8"))
    n += 1
print("wrote", n, "branch files to", out)
