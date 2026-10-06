# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""survey.py — the intake survey (no PII) and the deterministic persona/region
placement rule (spec section 5)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DEFAULT_QUESTIONS_PATH = Path(__file__).resolve().parent / "survey" / "questions.json"

# Amendment A (added 2026-09-30 21:30 ET, after the team's 9/25 meeting notes;
# F8/traceability and F3/correctness, MAJOR, 2026-09-30 fix round — this mapping
# did not exist at all before the fix, so `build --all` produced 18 sets instead
# of the sponsor-confirmed 54 = 3 personas x 3 career stages x 6 regions).
# s4's raw survey answer (entry|mid|senior|executive) maps onto the team's three
# delivery-layout career stages (early|mid|late), per the 9/25 meeting notes.
CAREER_STAGE_KEYS: Tuple[str, ...] = ("early", "mid", "late")
_S4_TO_CAREER_STAGE: Dict[str, str] = {
    "entry": "early", "mid": "mid", "senior": "late", "executive": "late",
}


def map_career_stage(s4_answer: str) -> str:
    """entry->early, mid->mid, senior/executive->late (Amendment A). An unknown or
    empty s4 answer maps to "" (no career-stage-specific presentation changes —
    the deterministic techniques simply use their persona-level defaults)."""
    return _S4_TO_CAREER_STAGE.get(s4_answer or "", "")


@dataclass(frozen=True)
class Placement:
    persona: Optional[str]
    region: str
    career_stage: str
    preferred_format: str
    strong: Tuple[str, ...]
    weak: Tuple[str, ...]
    needs_human: bool
    reason: str

    def placement_key(self) -> str:
        # Amendment A: the delivery layout is <persona>/<career>/<region>. When
        # career_stage is unset (direct --persona/--region builds outside
        # `--all`, and every pre-Amendment-A caller/test), fall back to the
        # original two-axis key so that path is unaffected.
        if self.career_stage:
            return f"{self.persona}/{self.career_stage}/{self.region}"
        return f"{self.persona}/{self.region}"


def load_questions(path=None) -> List[dict]:
    path = Path(path) if path else DEFAULT_QUESTIONS_PATH
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["questions"]


def compute_persona(s1: str, s2: str) -> Tuple[Optional[str], bool, str]:
    """The placement rule (spec section 5): target sector wins when it names one;
    otherwise fall back to current sector; "other" must never silently become
    "industry" — if both are unusable the candidate needs a human, not a guess."""
    if s2 not in ("same", "other", "", None):
        return s2, False, ""
    if s1 not in ("other", "", None):
        return s1, False, ""
    return None, True, (
        "current sector and target sector are both 'other' (or target is 'same' and "
        "current is 'other') — no persona could be assigned; route to a human"
    )


def place(answers: Dict[str, object]) -> Placement:
    s1 = answers.get("s1", "")
    s2 = answers.get("s2", "")
    persona, needs_human, reason = compute_persona(s1, s2)
    strong = tuple(answers.get("s6", []) or [])
    weak = tuple(answers.get("s7", []) or [])
    return Placement(
        persona=persona, region=answers.get("s3", ""),
        career_stage=map_career_stage(answers.get("s4", "")), preferred_format=answers.get("s5", ""),
        strong=strong, weak=weak, needs_human=needs_human, reason=reason,
    )


def _valid_keys(question: dict) -> List[str]:
    return [o["key"] for o in question["options"]]


def prompt_for_answers(questions: List[dict], input_fn=input, print_fn=print) -> Dict[str, object]:
    """Interactive CLI collection: re-asks on invalid input (spec section 5). Each
    `single` question is answered with one option key; each `multi` question accepts a
    comma-separated list of option keys (may be empty)."""
    answers: Dict[str, object] = {}
    for q in questions:
        keys = _valid_keys(q)
        options_line = ", ".join(f"{o['key']}={o['label']}" for o in q["options"])
        while True:
            print_fn(f"{q['prompt']} [{options_line}]")
            raw = input_fn(f"{q['id']}> ").strip()
            if q["type"] == "multi":
                chosen = [c.strip() for c in raw.split(",") if c.strip()]
                if all(c in keys for c in chosen):
                    answers[q["id"]] = chosen
                    break
            else:
                if raw in keys:
                    answers[q["id"]] = raw
                    break
            print_fn(f"  invalid answer {raw!r} — choose from: {', '.join(keys)}")
    return answers


def confirmation_table(questions: List[dict], answers: Dict[str, object]) -> str:
    lines = ["Survey answers:"]
    by_id = {q["id"]: q for q in questions}
    for qid, value in answers.items():
        prompt = by_id.get(qid, {}).get("prompt", qid)
        lines.append(f"  {qid:4s} {prompt:55s} -> {value}")
    return "\n".join(lines)
