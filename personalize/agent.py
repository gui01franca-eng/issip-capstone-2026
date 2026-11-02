# ISSIP capstone (Penn State, Fall 2026). Written with Claude (Anthropic) in a Claude Code session on
# 2026-11-02 at the direction of Ittehad Hasnat Sian. See AI-USE.md. Every version this agent writes is a
# draft: SME review (R-08, R-09) is required before any of it reaches a candidate.
"""agent.py: the personalization agent.

For each question in a beta branch file, the agent runs this loop through the team's Claude provider
(llm.py: AnthropicProvider with the team key, or AgentMockProvider offline at $0):

  1. plain     rewrite the question at grade 12 or below and classify it (scenario or fact)
  2. versions  scenario -> 9 sector x career-stage rewrites; fact -> 9 workplace lead-ins;
               cultures questions also get regional versions where a real local example keeps the answer
  3. check     deterministic checks on every draft: same correct option (R-11), grade <= 12 by all
               three team methods (R-13), links kept, stem changed, no answer leak, lead-in hints
  4. critique  a second Claude call reviews each draft as a strict SME would (optional, on by default)
  5. fix       drafts that fail 3 or 4 go back with the reasons, up to --max-attempts in total

Anything still failing is kept out of the branches (the plain version is used there) and listed for a
human. Outputs, in --out:
  questions/<QID>.json   per-question result (resume-safe); contains ISSIP text, keep out of git
  versions.json          every question and version, in the issip-all-versions format the review page
                         and the branch builder read; contains ISSIP text, keep out of git
  provenance.jsonl       R-10: one record per drafted item (no question text)
  calls.jsonl            one record per model call: step, tokens, estimated cost (no question text)
  summary.md             counts, failures and spend
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from personalize.llm import CallMeta, ProviderError, render_prompt
from personalize.readability import flesch_kincaid_grade

PROMPT_VERSION = "agent-v1"
GRADE_LIMIT = 12.0
SECTORS = ("industry", "academia", "government")
STAGES = ("early", "mid", "late")
SECTOR_STAGE_KEYS = tuple(f"{s}-{t}" for s in SECTORS for t in STAGES)
REGIONS = ("east-asia", "south-asia", "middle-east", "africa", "south-america", "western")
REGION_NAMES = {"east-asia": "East Asia", "south-asia": "South Asia", "middle-east": "Middle East",
                "africa": "Africa", "south-america": "South America", "western": "Western"}
SETTING_DEFAULT = {"industry": "Company", "academia": "University", "government": "Public agency"}
URL = re.compile(r"https?://[^\s)]+")
LETTERS = ("A", "B", "C", "D")
_STOP = set("""a an the and or of to in on for with by from at as is are was were be been being it its this that
these those their there they them you your we our he she his her not no but if then than so such into over under
about after before more most less least very can could should would will may might must do does did done have has
had which what who whom whose when where why how all any each every some other same also only just own new use
used using make made work works working help helps""".split())

_ROOT = Path(__file__).resolve().parent.parent


# ----------------------------------------------------------------------------------------- schemas
def _obj(props: dict, title: str = "") -> dict:
    o = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    if title:
        o["title"] = title
    return o


_STR = {"type": "string"}
_OPTIONS = _obj({L: _STR for L in LETTERS})
SCHEMAS = {
    "plain": _obj({"stem": _STR, "options": _OPTIONS, "hint": _STR,
                   "kind": {"type": "string", "enum": ["scenario", "fact"]},
                   "kind_reason": _STR, "reviewer_note": _STR}, "plain"),
    "scenario": _obj({"versions": {"type": "array", "items": _obj({
        "key": {"type": "string", "enum": list(SECTOR_STAGE_KEYS)}, "setting": _STR, "stem": _STR,
        "wrong_options": {"type": "array", "items": _obj({"letter": {"type": "string", "enum": list(LETTERS)},
                                                          "text": _STR})}})}}, "scenario"),
    "leadin": _obj({"leadins": {"type": "array", "items": _obj({
        "key": {"type": "string", "enum": list(SECTOR_STAGE_KEYS)}, "setting": _STR, "lead_in": _STR})}}, "leadin"),
    "regional": _obj({"regions": {"type": "array", "items": _obj({
        "key": {"type": "string", "enum": list(REGIONS)}, "keep": {"type": "boolean"}, "setting": _STR,
        "stem": _STR, "fact_check": _STR})}}, "regional"),
    "critic": _obj({"verdicts": {"type": "array", "items": _obj({
        "key": _STR, "ok": {"type": "boolean"}, "problem": _STR})}}, "critic"),
}
TEMPLATES = {"plain": "agent_plain_v1.txt", "scenario": "agent_scenario_v1.txt", "leadin": "agent_leadin_v1.txt",
             "regional": "agent_regional_v1.txt", "critic": "agent_critic_v1.txt"}
# C-1 spend lines (budget/spend_budget.json) each step is booked against.
SPEND_TASK = {"plain": "e2e", "scenario": "e2e", "leadin": "e2e", "regional": "regional", "critic": "qa"}
MAX_TOKENS = {"plain": 2000, "scenario": 6000, "leadin": 3000, "regional": 4000, "critic": 3000}


# ------------------------------------------------------------------------------------------ checks
def _sentence(s: str) -> str:
    s = s.strip()
    return s if s[-1:] in ".!?:" else s + "."


def grades(stem: str, options: Dict[str, str], hint: str = "") -> Dict[str, float]:
    """The team's three Flesch-Kincaid methods: VCRM V2.2 (stem and each option as its own sentence),
    Gui's one-passage sensitivity check, and personalize/checks.py (stem + options + hint, links removed)."""
    opts = [options[L] for L in LETTERS]
    return {
        "v22": round(flesch_kincaid_grade(" ".join([_sentence(stem)] + [_sentence(o) for o in opts])), 1),
        "passage": round(flesch_kincaid_grade(stem + " " + " ".join(opts)), 1),
        "code": round(flesch_kincaid_grade(URL.sub("", f"{stem} {' '.join(opts)} {hint}")), 1),
    }


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", s.lower()).strip()


def _content_words(s: str) -> set:
    return {w for w in _norm(s).split() if len(w) >= 5 and w not in _STOP}


def check_text(stem: str, options: Dict[str, str], hint: str, answer: str) -> List[str]:
    errs = []
    if set(options) != set(LETTERS) or any(not str(options[L]).strip() for L in LETTERS):
        errs.append("all four options A-D must be present and non-empty")
        return errs
    if not stem.strip():
        errs.append("the question text is empty")
        return errs
    g = grades(stem, options, hint)
    over = {k: v for k, v in g.items() if v > GRADE_LIMIT}
    if over:
        errs.append(f"reads above grade {GRADE_LIMIT:g} ({', '.join(f'{k} {v}' for k, v in over.items())}): "
                    "use shorter sentences and common words")
    correct = _norm(options[answer])
    if len(correct) >= 15 and correct in _norm(stem):
        errs.append("the question text contains the correct answer")
    if len(stem.split()) > 140:
        errs.append("the question is longer than 140 words")
    return errs


def check_plain(orig: dict, plain: dict) -> List[str]:
    errs = check_text(plain["stem"], plain["options"], plain["hint"], orig["answer"])
    for u in URL.findall(orig.get("hint", "")):
        if u not in plain["hint"]:
            errs.append(f"the hint dropped the link {u}")
    return errs


def check_version(plain: dict, answer: str, stem: str, options: Dict[str, str], base_stem: str) -> List[str]:
    errs = []
    if options.get(answer) != plain["options"][answer]:
        errs.append(f"the correct option {answer} must stay word for word the same as the plain version (R-11)")
    if _norm(stem) == _norm(base_stem):
        errs.append("the question is unchanged, so it is not personalized")
    return errs + check_text(stem, options, plain["hint"], answer)


def check_leadin(plain: dict, answer: str, lead: str) -> List[str]:
    errs = []
    if not lead.strip():
        return ["the lead-in is empty"]
    if len(lead.split()) > 40:
        errs.append("the lead-in is longer than 40 words")
    leak = _content_words(lead) & (_content_words(plain["options"][answer]) - _content_words(plain["stem"]))
    if leak:
        errs.append(f"the lead-in uses words from the correct option ({', '.join(sorted(leak))}), which hints at the answer")
    return errs + check_text(f"{lead} {plain['stem']}", plain["options"], plain["hint"], answer)


def text_sha(stem: str, options: Dict[str, str]) -> str:
    return hashlib.sha256(json.dumps({"stem": stem, "options": options}, sort_keys=True,
                                     ensure_ascii=False).encode()).hexdigest()[:16]


# -------------------------------------------------------------------------------------------- cost
def load_prices() -> dict:
    try:
        return json.loads((_ROOT / "budget" / "prices.json").read_text(encoding="utf-8"))["models"]
    except Exception:
        return {}


def call_cost(meta: CallMeta, prices: dict) -> Optional[float]:
    p = prices.get(meta.model_served) or prices.get(meta.model_requested)
    if not p or p.get("input") is None:
        return None
    return round((meta.input_tokens * p["input"] + meta.output_tokens * p["output"]
                  + meta.cache_read_tokens * p.get("cache_read", p["input"])
                  + meta.cache_write_tokens * p.get("cache_write_5m", p["input"])) / 1e6, 6)


# Rough per-call token sizes for --dry-run (system prompt ~600 tokens included in input).
_EST = {"plain": (1400, 450), "scenario": (1500, 1800), "leadin": (1400, 900), "regional": (1500, 1500),
        "critic": (2600, 600)}


def estimate(questions: List[dict], model: str, critic: bool = True, retry_rate: float = 0.25) -> dict:
    n_cult = sum(1 for q in questions if q.get("dimension") == "cultures")
    calls = {"plain": len(questions), "scenario_or_leadin": len(questions), "regional": n_cult,
             "critic": (len(questions) + n_cult) if critic else 0}
    tin = (len(questions) * (_EST["plain"][0] + _EST["scenario"][0]) + n_cult * _EST["regional"][0]
           + calls["critic"] * _EST["critic"][0])
    tout = (len(questions) * (_EST["plain"][1] + (_EST["scenario"][1] + _EST["leadin"][1]) / 2)
            + n_cult * _EST["regional"][1] + calls["critic"] * _EST["critic"][1])
    tin, tout = int(tin * (1 + retry_rate)), int(tout * (1 + retry_rate))
    out = {"calls": int(sum(calls.values()) * (1 + retry_rate)), "input_tokens": tin, "output_tokens": tout,
           "by_model": {}}
    for m, p in load_prices().items():
        if p.get("input") is not None:
            out["by_model"][m] = round((tin * p["input"] + tout * p["output"]) / 1e6, 2)
    out["model"] = model
    out["usd"] = out["by_model"].get(model)
    return out


# ------------------------------------------------------------------------------------- mock model
def _field_json(user: str, label: str):
    m = re.search(re.escape(label) + r" \(JSON\): (.*)", user)
    return json.loads(m.group(1)) if m else None


def _field(user: str, label: str) -> str:
    m = re.search(re.escape(label) + r": (.*)", user)
    return m.group(1).strip() if m else ""


class AgentMockProvider:
    """Offline stand-in for Claude: deterministic, no network, no key, $0. It exercises the whole loop
    (calls, checks, critic, retries, outputs) but writes placeholder text, so its output is never content."""
    name = "mock"

    def __init__(self):
        self.model = "mock"

    def generate_json(self, *, system, user, schema, task, run_id=None, max_tokens=4096):
        step = schema.get("title", "")
        prompt_sha = hashlib.sha256((system + "\n" + user).encode()).hexdigest()
        meta = CallMeta(provider="mock", model_requested="mock", model_served="mock", response_id="mock",
                        stop_reason="end_turn", input_tokens=0, output_tokens=0, cache_read_tokens=0,
                        cache_write_tokens=0, refused=False, refusal_category=None, prompt_sha256=prompt_sha,
                        ts=_now())
        q = (_field_json(user, "Question") or _field_json(user, "Plain-language question")
             or _field_json(user, "Plain-language question with the correct option marked") or {})
        keys = [k.strip() for k in _field(user, "Versions to write").split(",") if k.strip()] or \
               [k.strip() for k in _field(user, "Lead-ins to write").split(",") if k.strip()] or \
               [k.strip() for k in _field(user, "Regions").split(",") if k.strip()]
        if step == "plain":
            from personalize.labels import classify_heuristic
            kind = "scenario" if classify_heuristic(q.get("stem", ""))[0] == "adaptable" else "fact"
            return {"stem": q.get("stem", ""), "options": q.get("options", {}), "hint": q.get("hint", ""),
                    "kind": kind, "kind_reason": "mock: heuristic", "reviewer_note": ""}, meta
        if step == "scenario":
            return {"versions": [{"key": k, "setting": f"mock {k}", "wrong_options": [],
                                  "stem": f"You work in {k.split('-')[0]}. {q.get('stem', '')}"} for k in keys]}, meta
        if step == "leadin":
            return {"leadins": [{"key": k, "setting": f"mock {k}",
                                 "lead_in": f"You work in {k.split('-')[0]} and are briefing your team."}
                                for k in keys]}, meta
        if step == "regional":
            return {"regions": [{"key": k, "keep": True, "setting": "", "stem": "",
                                 "fact_check": "mock: no regional example was checked"} for k in keys]}, meta
        if step == "critic":
            vs = _field_json(user, "Drafted versions") or []
            return {"verdicts": [{"key": v["key"], "ok": True, "problem": ""} for v in vs]}, meta
        return {}, meta


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------------------------------- agent
class Agent:
    def __init__(self, provider, out_dir, *, max_attempts: int = 3, critic: bool = True, workers: int = 4,
                 run_id: str = "", operator: str = "", log=print):
        self.p = provider
        self.out = Path(out_dir)
        self.max_attempts = max(1, int(max_attempts))
        self.critic = critic
        self.workers = max(1, int(workers))
        self.run_id = run_id or ("agent-" + _now().replace(":", ""))
        self.operator = operator
        self.log = log
        self.prices = load_prices()
        self.system = render_prompt("agent_system_v1.txt")
        self.system_sha = hashlib.sha256(self.system.encode()).hexdigest()
        self._lock = threading.Lock()
        (self.out / "questions").mkdir(parents=True, exist_ok=True)

    # -- model calls ------------------------------------------------------------------------------
    def _call(self, step: str, qid: str, **fields) -> dict:
        user = render_prompt(TEMPLATES[step], **fields)
        data, meta = self.p.generate_json(system=self.system, user=user, schema=SCHEMAS[step],
                                          task=SPEND_TASK[step], run_id=self.run_id, max_tokens=MAX_TOKENS[step])
        rec = {"ts": meta.ts, "run_id": self.run_id, "qid": qid, "step": step, "template": TEMPLATES[step],
               "prompt_version": PROMPT_VERSION, "prompt_sha256": meta.prompt_sha256,
               "system_sha256": self.system_sha, "provider": meta.provider, "model_requested": meta.model_requested,
               "model_served": meta.model_served, "response_id": meta.response_id, "stop_reason": meta.stop_reason,
               "refused": meta.refused, "input_tokens": meta.input_tokens, "output_tokens": meta.output_tokens,
               "cache_read_tokens": meta.cache_read_tokens, "cache_write_tokens": meta.cache_write_tokens,
               "est_usd": call_cost(meta, self.prices)}
        with self._lock:
            with open(self.out / "calls.jsonl", "a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps(rec) + "\n")
        if meta.refused:
            raise ProviderError(f"the model declined the {step} step for {qid}")
        return data or {}

    @staticmethod
    def _feedback(fb: Dict[str, List[str]]) -> str:
        lines = [f"- {k}: {'; '.join(v)}" for k, v in fb.items() if v]
        return ("\nYour previous attempt had problems. Fix them:\n" + "\n".join(lines)) if lines else ""

    # -- step 1: plain ----------------------------------------------------------------------------
    def _plain(self, q: dict) -> Tuple[dict, dict]:
        qj = json.dumps({"stem": q["stem"], "options": q["options"], "hint": q["hint"],
                         "correct": q["answer"], "dimension": q["dimension"]}, ensure_ascii=False)
        fb: List[str] = []
        for attempt in range(1, self.max_attempts + 1):
            d = self._call("plain", q["id"], question=qj, feedback=self._feedback({"plain": fb}))
            plain = {"stem": str(d.get("stem", "")), "hint": str(d.get("hint", "")),
                     "options": {L: str((d.get("options") or {}).get(L, "")) for L in LETTERS}}
            fb = check_plain(q, plain)
            if not fb:
                return plain, {"attempts": attempt, "kind": d.get("kind", "fact"), "kind_reason": d.get("kind_reason", ""),
                               "reviewer_note": d.get("reviewer_note", ""), "failed": []}
        return plain, {"attempts": self.max_attempts, "kind": d.get("kind", "fact"),
                       "kind_reason": d.get("kind_reason", ""), "reviewer_note": d.get("reviewer_note", ""), "failed": fb}

    # -- steps 2-5: versions with check, critique and fix -------------------------------------------
    def _make(self, step: str, q: dict, plain: dict, key: str, item: dict) -> Tuple[Optional[dict], List[str]]:
        ans = q["answer"]
        if step == "scenario":
            opts = dict(plain["options"]); edited = []
            for w in item.get("wrong_options") or []:
                L = w.get("letter")
                if L == ans:
                    return None, ["it changed the correct option, which must never change"]
                if L in LETTERS and str(w.get("text", "")).strip():
                    opts[L] = str(w["text"]).strip(); edited.append(L)
            stem = str(item.get("stem", ""))
            errs = check_version(plain, ans, stem, opts, plain["stem"])
            sec, st = key.split("-")
            return ({"key": key, "axis": "sector-stage", "sector": sec, "stage": st, "setting": item.get("setting", ""),
                     "stem": stem, "options": opts, "editedOptions": sorted(edited)}, errs)
        if step == "leadin":
            lead = str(item.get("lead_in", "")).strip()
            errs = check_leadin(plain, ans, lead)
            sec, st = key.split("-")
            return ({"key": key, "axis": "sector-stage-leadin", "sector": sec, "stage": st,
                     "setting": item.get("setting", "") or SETTING_DEFAULT[sec], "leadIn": lead,
                     "stem": f"{lead} {plain['stem']}", "options": dict(plain["options"]), "editedOptions": []}, errs)
        # regional
        if item.get("keep"):
            return ({"key": key, "axis": "region", "region": key, "regionName": REGION_NAMES[key], "keepOriginal": True,
                     "note": str(item.get("fact_check", "")) or "no regional example keeps the answer"}, [])
        stem = str(item.get("stem", ""))
        errs = check_version(plain, ans, stem, dict(plain["options"]), plain["stem"])
        if not str(item.get("fact_check", "")).strip():
            errs.append("name the regional example and how a reviewer can check it in fact_check")
        return ({"key": key, "axis": "region", "region": key, "regionName": REGION_NAMES[key],
                 "setting": item.get("setting", ""), "stem": stem, "options": dict(plain["options"]),
                 "note": "Fact-check: " + str(item.get("fact_check", ""))}, errs)

    def _versions(self, step: str, q: dict, plain: dict, keys: Tuple[str, ...]):
        qj = json.dumps({"stem": plain["stem"], "options": plain["options"], "hint": plain["hint"],
                         "correct": q["answer"], "dimension": q["dimension"]}, ensure_ascii=False)
        list_key = {"scenario": "versions", "leadin": "leadins", "regional": "regions"}[step]
        done: Dict[str, dict] = {}
        attempts = {k: 0 for k in keys}
        fb: Dict[str, List[str]] = {k: [] for k in keys}
        pending = list(keys)
        while pending:
            for k in pending:
                attempts[k] += 1
            d = self._call(step, q["id"], question=qj, keys=", ".join(pending),
                           feedback=self._feedback({k: fb[k] for k in pending}))
            items = {str(i.get("key")): i for i in (d.get(list_key) or []) if isinstance(i, dict)}
            drafted = {}
            for k in pending:
                if k not in items:
                    fb[k] = ["this version was missing from the reply"]
                    continue
                v, errs = self._make(step, q, plain, k, items[k])
                if errs:
                    fb[k] = errs
                else:
                    drafted[k] = v
            to_review = {k: v for k, v in drafted.items() if not v.get("keepOriginal")}
            if self.critic and to_review:
                marked = dict(json.loads(qj)); marked["correct"] = q["answer"]
                vs = [{"key": k, "stem": v["stem"], "options": v["options"]} for k, v in to_review.items()]
                cd = self._call("critic", q["id"], question=json.dumps(marked, ensure_ascii=False),
                                versions=json.dumps(vs, ensure_ascii=False))
                verdicts = {str(x.get("key")): x for x in (cd.get("verdicts") or []) if isinstance(x, dict)}
                for k in list(to_review):
                    vd = verdicts.get(k)
                    if vd is None:
                        drafted[k]["critic"] = "not returned"
                    elif vd.get("ok"):
                        drafted[k]["critic"] = "ok"
                    else:
                        fb[k] = ["reviewer: " + str(vd.get("problem", "")).strip()]
                        drafted.pop(k)
            for k, v in drafted.items():
                v["attempts"] = attempts[k]
                v["passed"] = True
                v.setdefault("critic", "skipped" if not self.critic or v.get("keepOriginal") else "ok")
                if not v.get("keepOriginal"):
                    v["grade"] = max(grades(v["stem"], v["options"], plain["hint"]).values())
                    v["sha"] = text_sha(v["stem"], v["options"])
                done[k] = v
            pending = [k for k in pending if k not in done and attempts[k] < self.max_attempts]
        failed = {k: fb[k] for k in keys if k not in done}
        return done, failed

    # -- one question -----------------------------------------------------------------------------
    def process(self, q: dict) -> dict:
        plain, info = self._plain(q)
        flags = []
        if info["reviewer_note"]:
            flags.append(info["reviewer_note"])
        if info["failed"]:
            flags.append("Plain rewrite still failing after the agent's attempts: " + "; ".join(info["failed"]))
        failed: Dict[str, List[str]] = {}
        variants: List[dict] = []
        if info["kind"] == "scenario":
            done, f = self._versions("scenario", q, plain, SECTOR_STAGE_KEYS)
        else:
            done, f = self._versions("leadin", q, plain, SECTOR_STAGE_KEYS)
        variants += [done[k] for k in SECTOR_STAGE_KEYS if k in done]; failed.update(f)
        regional = {}
        if q["dimension"] == "cultures":
            regional, f = self._versions("regional", q, plain, REGIONS)
            failed.update(f)
            for r in REGIONS:
                if r in regional:
                    variants.append(regional[r])
                else:
                    variants.append({"key": r, "axis": "region", "region": r, "regionName": REGION_NAMES[r],
                                     "keepOriginal": True, "note": "The agent could not draft a version that passed: "
                                     + "; ".join(f.get(r, []))})
        if failed:
            flags.append("Needs a human: " + " | ".join(f"{k}: {'; '.join(v)}" for k, v in failed.items()))
        live_regions = [v for v in variants if v.get("region") and not v.get("keepOriginal")]
        if info["kind"] == "scenario":
            kind = "scenario"
        elif q["dimension"] == "cultures":
            kind = "regional" if len(live_regions) == len(REGIONS) else "regional-maybe"
        else:
            kind = "fixed"
        if kind != "scenario":
            variants.insert(0, {"key": "plain", "axis": "plain-language", "label": "Plain-language rewrite",
                                "setting": "Every set", "stem": plain["stem"], "options": plain["options"],
                                "grade": max(grades(plain["stem"], plain["options"], plain["hint"]).values()),
                                "sha": text_sha(plain["stem"], plain["options"]), "plainBase": True,
                                "attempts": info["attempts"], "passed": not info["failed"]})
        rec = {"id": q["id"], "kind": kind, "dimension": q["dimension"], "subtopic": q.get("subtopic", ""),
               "answer": q["answer"], "skill": "", "batch": 0,
               "issip": {"stem": q["stem"], "options": q["options"], "hint": q["hint"],
                         "grade": max(grades(q["stem"], q["options"], q["hint"]).values())},
               "plain": {"stem": plain["stem"], "options": plain["options"], "hint": plain["hint"],
                         "grade": max(grades(plain["stem"], plain["options"], plain["hint"]).values()),
                         "stemRewritten": _norm(plain["stem"]) != _norm(q["stem"])},
               "flag": " ".join(flags), "variants": variants,
               "agent": {"run_id": self.run_id, "kind": info["kind"], "kind_reason": info["kind_reason"],
                         "plain_attempts": info["attempts"], "failed": failed,
                         "status": "needs_human" if (failed or info["failed"]) else "drafted"}}
        (self.out / "questions" / f"{q['id']}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1),
                                                                 encoding="utf-8")
        return rec

    # -- whole run --------------------------------------------------------------------------------
    def run(self, questions: List[dict], redo: bool = False) -> List[dict]:
        results: Dict[str, dict] = {}
        todo = []
        for q in questions:
            path = self.out / "questions" / f"{q['id']}.json"
            if path.exists() and not redo:
                results[q["id"]] = json.loads(path.read_text(encoding="utf-8"))
            else:
                todo.append(q)
        self.log(f"agent: {len(todo)} question(s) to process, {len(results)} already done (use --redo to rerun)")
        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            futs = {ex.submit(self.process, q): q["id"] for q in todo}
            for f in as_completed(futs):
                qid = futs[f]
                try:
                    results[qid] = f.result()
                    r = results[qid]
                    self.log(f"agent: {qid} {r['kind']} -> {r['agent']['status']}"
                             f" ({sum(1 for v in r['variants'] if not v.get('keepOriginal'))} items)")
                except ProviderError as exc:
                    self.log(f"agent: {qid} stopped: {exc}")
        order = [q["id"] for q in questions if q["id"] in results]
        out = [results[i] for i in order]
        self._write_outputs(out)
        return out

    def _write_outputs(self, recs: List[dict]) -> None:
        (self.out / "versions.json").write_text(json.dumps(recs, ensure_ascii=False, indent=1), encoding="utf-8")
        tool = "Claude via the Anthropic API (personalize/agent.py)" if self.p.name == "anthropic" else "mock provider"
        with open(self.out / "provenance.jsonl", "w", encoding="utf-8", newline="\n") as fh:
            for r in recs:
                for v in r["variants"]:
                    if v.get("keepOriginal"):
                        continue
                    step = ("plain-language rewrite" if v.get("plainBase") else "sector-stage lead-in" if v.get("leadIn")
                            else "sector-stage version" if v.get("sector") else "regional version")
                    fh.write(json.dumps({
                        "qid": r["id"], "axis": v["axis"], "key": v["key"], "variant_sha": v["sha"], "step": step,
                        "tool": tool, "model": getattr(self.p, "model", ""), "prompt_version": PROMPT_VERSION,
                        "system_sha256": self.system_sha, "run_id": self.run_id, "date": _now()[:10],
                        "attempts": v.get("attempts"), "critic": v.get("critic", ""), "passed_checks": bool(v.get("passed")),
                        "operator": self.operator,
                        "review_status": "unreviewed"}) + "\n")
        calls = []
        if (self.out / "calls.jsonl").exists():
            calls = [json.loads(l) for l in (self.out / "calls.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        usd = sum(c["est_usd"] or 0 for c in calls)
        items = sum(1 for r in recs for v in r["variants"] if not v.get("keepOriginal") and v.get("passed"))
        need = [r for r in recs if r["agent"]["status"] == "needs_human"]
        kinds = {}
        for r in recs:
            kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        lines = [f"# Agent run {self.run_id}", "",
                 f"- Questions: {len(recs)} ({', '.join(f'{k} {n}' for k, n in sorted(kinds.items()))})",
                 f"- Items drafted and passing every check: {items}",
                 f"- Questions needing a human: {len(need)}",
                 f"- Model calls: {len(calls)} · tokens in {sum(c['input_tokens'] for c in calls):,}"
                 f" · out {sum(c['output_tokens'] for c in calls):,} · estimated cost ${usd:.2f}"
                 f" (actual spend is in the Treasurer's ledger)", ""]
        if need:
            lines.append("## Needs a human")
            lines += [f"- {r['id']}: " + " | ".join(f"{k}: {'; '.join(v)}" for k, v in r["agent"]["failed"].items())
                      for r in need]
        (self.out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# ------------------------------------------------------------------------------------ inputs/outputs
def load_base(path) -> List[dict]:
    """Questions from one beta branch file (any branch: in beta-2 every branch carries ISSIP's text)."""
    b = json.loads(Path(path).read_text(encoding="utf-8"))
    return [{"id": x["id"], "dimension": x.get("dimension", ""), "subtopic": x.get("subtopic", ""),
             "stem": x["stem"], "options": {L: x["options"][L] for L in LETTERS}, "answer": x["answer"],
             "hint": x.get("explanation", "") or ""} for x in b["questions"]]


def _content_sha(questions) -> str:  # same as personalize/site_export.py
    return hashlib.sha256(json.dumps(questions, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def pick(q: dict, sector: str, stage: str, region: str) -> Tuple[dict, str]:
    vs = q["variants"]
    reg = next((v for v in vs if v.get("region") == region and not v.get("keepOriginal")), None)
    sec = next((v for v in vs if v.get("sector") == sector and v.get("stage") == stage), None)
    if reg:
        if sec and sec.get("leadIn"):
            return {"stem": f"{sec['leadIn']} {reg['stem']}", "options": reg["options"],
                    "sha": f"{reg['sha']}+{sec['sha']}"}, "agent-region+leadin"
        return reg, "agent-region"
    if sec:
        return sec, "agent-leadin" if sec.get("leadIn") else "agent-sector-stage"
    return {"stem": q["plain"]["stem"], "options": q["plain"]["options"],
            "sha": text_sha(q["plain"]["stem"], q["plain"]["options"])}, "agent-plain"


def build_branches(versions_path, template_dir, out_dir, version: str = "agent-1") -> int:
    V = {q["id"]: q for q in json.loads(Path(versions_path).read_text(encoding="utf-8"))}
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in sorted(Path(template_dir).glob("*.json")):
        b = json.loads(f.read_text(encoding="utf-8"))
        qs = []
        for x in b["questions"]:
            q = V.get(x["id"])
            y = dict(x)
            if q is not None:
                if x["answer"] != q["answer"]:
                    raise ValueError(f"{f.name} {x['id']}: answer {x['answer']} differs from the agent's {q['answer']}")
                v, source = pick(q, b["persona"], b["career_stage"], b["region"])
                links = URL.findall(q["plain"]["hint"])
                y.update({"stem": v["stem"], "options": v["options"], "explanation": q["plain"]["hint"],
                          "resource_url": next((u for u in links if "coursera.org" in u), links[0] if links else x.get("resource_url", "")),
                          "source": source, "review_status": "unreviewed", "variant_sha": v.get("sha", "")})
            qs.append(y)
        b["questions"] = qs
        b["version"] = version
        b["content_sha"] = _content_sha(qs)
        g = b.setdefault("generated", {})
        g["exporter"] = "personalize.agent " + PROMPT_VERSION
        g["variants_used"] = sum(1 for y in qs if str(y.get("source", "")).startswith("agent-")
                                 and y["source"] != "agent-plain")
        g["note"] = ("Drafted by the personalization agent (Claude). Not SME-approved (R-08/R-09). "
                     "Question IDs and answer letters are unchanged from the template.")
        # bytes with LF, so the files are byte-identical on Windows, macOS and Linux (R-20)
        (out / f.name).write_bytes(json.dumps(b, ensure_ascii=False, indent=1).encode("utf-8"))
        n += 1
    return n
