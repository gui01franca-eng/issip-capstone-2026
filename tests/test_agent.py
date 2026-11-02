"""Tests for personalize/agent.py with scripted fake models (no network, no key, no ISSIP text)."""
import json

import pytest

from personalize import agent as ag
from personalize.llm import CallMeta, ProviderError

Q_SCEN = {"id": "Q901", "dimension": "practices", "subtopic": "t", "answer": "B",
          "stem": "A team keeps missing deadlines. What should the lead do first?",
          "options": {"A": "Add more staff now.", "B": "Find out why the work is late.",
                      "C": "Cut the scope at once.", "D": "Change the tools."},
          "hint": "Look before you act. See https://www.coursera.org/learn/x"}
Q_FACT = {"id": "Q902", "dimension": "disciplines", "subtopic": "t", "answer": "C",
          "stem": "What does the term service mean here?",
          "options": {"A": "A product.", "B": "A price.", "C": "Using skills for the good of others.", "D": "A shop."},
          "hint": "Think of value in use."}
Q_CULT = dict(Q_FACT, id="Q903", dimension="cultures")


def meta():
    return CallMeta(provider="fake", model_requested="fake", model_served="fake", response_id="r", stop_reason="end_turn",
                    input_tokens=100, output_tokens=50, cache_read_tokens=0, cache_write_tokens=0, refused=False,
                    refusal_category=None, prompt_sha256="x", ts="t")


class Fake:
    """Answers each step with a callable; records every call."""
    name = "fake"
    model = "fake"

    def __init__(self, **handlers):
        self.h = handlers
        self.calls = []

    def generate_json(self, *, system, user, schema, task, run_id=None, max_tokens=4096):
        step = schema["title"]
        self.calls.append((step, user))
        n = sum(1 for s, _ in self.calls if s == step)
        return self.h[step](user, n), meta()


def keys_in(user, label):
    for line in user.splitlines():
        if line.startswith(label + ": "):
            return [k.strip() for k in line.split(": ", 1)[1].split(",")]
    return []


def plain_ok(kind):
    def f(user, n):
        q = json.loads(user.split("Question (JSON): ", 1)[1].splitlines()[0])
        return {"stem": q["stem"], "options": q["options"], "hint": q["hint"], "kind": kind,
                "kind_reason": "", "reviewer_note": ""}
    return f


def scen_ok(user, n):
    return {"versions": [{"key": k, "setting": "s", "wrong_options": [],
                          "stem": f"You work in {k.split('-')[0]}. Your team keeps missing deadlines. What do you do first?"}
                         for k in keys_in(user, "Versions to write")]}


def lead_ok(user, n):
    return {"leadins": [{"key": k, "setting": "s", "lead_in": f"You work in {k.split('-')[0]} and brief your boss."}
                        for k in keys_in(user, "Lead-ins to write")]}


def critic_ok(user, n):
    vs = json.loads(user.split("Drafted versions (JSON): ", 1)[1].splitlines()[0])
    return {"verdicts": [{"key": v["key"], "ok": True, "problem": ""} for v in vs]}


def run(tmp_path, fake, qs, **kw):
    return ag.Agent(fake, tmp_path, workers=1, log=lambda *a: None, **kw).run(qs)


def test_scenario_happy_path(tmp_path):
    fake = Fake(plain=plain_ok("scenario"), scenario=scen_ok, critic=critic_ok)
    (r,) = run(tmp_path, fake, [Q_SCEN])
    assert r["kind"] == "scenario" and r["agent"]["status"] == "drafted"
    vs = [v for v in r["variants"] if v.get("sector")]
    assert len(vs) == 9 and all(v["options"]["B"] == Q_SCEN["options"]["B"] for v in vs)
    assert all(v["grade"] <= 12 and v["critic"] == "ok" for v in vs)
    prov = (tmp_path / "provenance.jsonl").read_text().splitlines()
    assert len(prov) == 9 and "missing deadlines" not in "".join(prov)  # no question text in provenance
    assert len((tmp_path / "calls.jsonl").read_text().splitlines()) == 3  # plain, scenario, critic


def test_fact_gets_leadins_and_plain_base(tmp_path):
    fake = Fake(plain=plain_ok("fact"), leadin=lead_ok, critic=critic_ok)
    (r,) = run(tmp_path, fake, [Q_FACT])
    assert r["kind"] == "fixed"
    leads = [v for v in r["variants"] if v.get("leadIn")]
    assert len(leads) == 9 and all(v["stem"].endswith(Q_FACT["stem"]) for v in leads)
    assert r["variants"][0]["plainBase"] and r["variants"][0]["passed"]


def test_retry_fixes_a_failing_version(tmp_path):
    def scen(user, n):
        d = scen_ok(user, n)
        if n == 1:  # first attempt: one version changes the correct option, which must be refused
            d["versions"][0]["wrong_options"] = [{"letter": "B", "text": "Something else."}]
        return d
    fake = Fake(plain=plain_ok("scenario"), scenario=scen, critic=critic_ok)
    (r,) = run(tmp_path, fake, [Q_SCEN])
    assert r["agent"]["status"] == "drafted"
    second = [u for s, u in fake.calls if s == "scenario"][1]
    assert "industry-early" in second and "never change" in second and "industry-mid" not in keys_in(second, "Versions to write")


def test_critic_rejection_goes_back_with_reason(tmp_path):
    def critic(user, n):
        vs = json.loads(user.split("Drafted versions (JSON): ", 1)[1].splitlines()[0])
        return {"verdicts": [{"key": v["key"], "ok": not (n == 1 and v["key"] == "academia-mid"),
                              "problem": "two options are now correct"} for v in vs]}
    fake = Fake(plain=plain_ok("scenario"), scenario=scen_ok, critic=critic)
    (r,) = run(tmp_path, fake, [Q_SCEN])
    retry = [u for s, u in fake.calls if s == "scenario"][1]
    assert keys_in(retry, "Versions to write") == ["academia-mid"] and "two options are now correct" in retry
    assert r["agent"]["status"] == "drafted"


def test_gives_up_after_max_attempts(tmp_path):
    def scen(user, n):  # never personalizes: same stem as the base
        return {"versions": [{"key": k, "setting": "", "wrong_options": [], "stem": Q_SCEN["stem"]}
                             for k in keys_in(user, "Versions to write")]}
    fake = Fake(plain=plain_ok("scenario"), scenario=scen, critic=critic_ok)
    (r,) = run(tmp_path, fake, [Q_SCEN], max_attempts=2)
    assert r["agent"]["status"] == "needs_human" and len(r["agent"]["failed"]) == 9
    assert sum(1 for s, _ in fake.calls if s == "scenario") == 2
    assert "Needs a human" in (tmp_path / "summary.md").read_text()


def test_leadin_that_hints_at_the_answer_is_refused():
    plain = {"stem": Q_FACT["stem"], "options": Q_FACT["options"], "hint": ""}
    assert any("hints at the answer" in e for e in ag.check_leadin(plain, "C", "You use your skills for others daily."))
    assert ag.check_leadin(plain, "C", "You work at a city agency and brief your boss.") == []


def test_plain_must_keep_links_and_not_leak_answer():
    p = {"stem": Q_SCEN["stem"], "options": Q_SCEN["options"], "hint": "Look before you act."}
    assert any("dropped the link" in e for e in ag.check_plain(Q_SCEN, p))
    leak = dict(p, stem="Find out why the work is late. What should the lead do?", hint=Q_SCEN["hint"])
    assert any("contains the correct answer" in e for e in ag.check_plain(Q_SCEN, leak))


def test_cultures_question_gets_regions_and_kept_regions(tmp_path):
    def regional(user, n):
        return {"regions": [{"key": k, "keep": k != "south-asia", "setting": "s",
                             "stem": "In India, a team asks what service means. What is it?" if k == "south-asia" else "",
                             "fact_check": "check it"} for k in keys_in(user, "Regions")]}
    fake = Fake(plain=plain_ok("fact"), leadin=lead_ok, regional=regional, critic=critic_ok)
    (r,) = run(tmp_path, fake, [Q_CULT])
    assert r["kind"] == "regional-maybe"
    regs = {v["region"]: v for v in r["variants"] if v.get("region")}
    assert len(regs) == 6 and not regs["south-asia"].get("keepOriginal") and regs["western"]["keepOriginal"]


def test_resume_skips_done_questions(tmp_path):
    fake = Fake(plain=plain_ok("fact"), leadin=lead_ok, critic=critic_ok)
    run(tmp_path, fake, [Q_FACT])
    n = len(fake.calls)
    run(tmp_path, fake, [Q_FACT])
    assert len(fake.calls) == n


def test_refusal_stops_only_that_question(tmp_path):
    class Refuser(Fake):
        def generate_json(self, **kw):
            data, m = super().generate_json(**kw)
            if "the term service" in kw["user"]:
                m.refused = True
            return data, m
    fake = Refuser(plain=plain_ok("fact"), leadin=lead_ok, critic=critic_ok)
    out = run(tmp_path, fake, [Q_FACT, dict(Q_FACT, id="Q904", stem="What does value in use mean here?")])
    assert [r["id"] for r in out] == ["Q904"]


def test_build_branches_routes_versions(tmp_path):
    fake = Fake(plain=plain_ok("scenario"), scenario=scen_ok, critic=critic_ok)
    run(tmp_path / "run", fake, [Q_SCEN])
    tdir = tmp_path / "tpl"; tdir.mkdir()
    for sec in ("industry", "government"):
        b = {"branch_id": f"{sec}_mid_western", "persona": sec, "career_stage": "mid", "region": "western",
             "version": "beta-2", "generated": {}, "questions": [dict(Q_SCEN, explanation=Q_SCEN["hint"], source="original")]}
        (tdir / f"{sec}_mid_western.json").write_text(json.dumps(b))
    assert ag.build_branches(tmp_path / "run" / "versions.json", tdir, tmp_path / "out") == 2
    g = json.loads((tmp_path / "out" / "government_mid_western.json").read_text())["questions"][0]
    assert g["stem"].startswith("You work in government") and g["source"] == "agent-sector-stage" and g["answer"] == "B"
    bad = json.loads((tdir / "industry_mid_western.json").read_text()); bad["questions"][0]["answer"] = "A"
    (tdir / "industry_mid_western.json").write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        ag.build_branches(tmp_path / "run" / "versions.json", tdir, tmp_path / "out2")


def test_estimate_and_cli_dry_run(tmp_path, capsys):
    from personalize.cli import main
    base = tmp_path / "b.json"
    base.write_text(json.dumps({"questions": [dict(Q_SCEN, explanation=Q_SCEN["hint"]), dict(Q_CULT, explanation="")]}))
    assert main(["agent", "--base", str(base), "--out", str(tmp_path / "o"), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "2 question(s)" in out and "claude-fable-5-1" in out
    assert main(["agent", "--base", str(base), "--out", str(tmp_path / "o"), "--provider", "anthropic"]) == 2
