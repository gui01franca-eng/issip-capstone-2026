# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""readability.py — Flesch-Kincaid grade level, stdlib only (SOW R-13 check)."""
from __future__ import annotations

import re

_SENTENCE_RE = re.compile(r"[.!?]+")
_WORD_RE = re.compile(r"\b[\w'-]+\b")
_VOWEL_GROUP_RE = re.compile(r"[aeiouy]+", re.IGNORECASE)


def count_syllables(word: str) -> int:
    """Vowel-group heuristic: count runs of [aeiouy], drop a trailing silent 'e'
    (but not '...le', e.g. "little"), minimum 1 per word."""
    w = word.lower()
    groups = _VOWEL_GROUP_RE.findall(w)
    count = len(groups)
    if w.endswith("e") and not w.endswith("le") and count > 1:
        count -= 1
    return max(count, 1)


def flesch_kincaid_grade(text: str) -> float:
    """Raw Flesch-Kincaid grade level. May be negative for very simple text (e.g. "The
    cat sat on the mat." grades at about -1.4) — callers that display a grade clamp it
    with `clamp_for_display`; this function always returns the raw value."""
    sentences = [s for s in _SENTENCE_RE.split(text) if s.strip()]
    n_sentences = max(len(sentences), 1)
    words = _WORD_RE.findall(text)
    n_words = len(words)
    if n_words == 0:
        return 0.0
    n_syllables = sum(count_syllables(w) for w in words)
    return 0.39 * (n_words / n_sentences) + 11.8 * (n_syllables / n_words) - 15.59


def clamp_for_display(grade: float) -> float:
    return max(grade, 0.0)
