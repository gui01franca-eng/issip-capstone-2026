# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
from pathlib import Path

import pytest

from personalize.bank import load_bank
from personalize.labels import build_heuristic_labels

SAMPLE_BANK_PATH = Path(__file__).resolve().parent / "sample_bank.csv"


@pytest.fixture
def sample_bank():
    return load_bank(SAMPLE_BANK_PATH)


@pytest.fixture
def sample_labels(sample_bank):
    return build_heuristic_labels(sample_bank)
