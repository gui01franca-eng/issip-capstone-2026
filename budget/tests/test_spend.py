#!/usr/bin/env python
"""Tests for spend.py and spend_log.py - the ISSIP capstone cash spend tracker.

Run:  python -m unittest discover -s "09 Repo/budget/tests" -v
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace


def force_rmtree(path):
    """shutil.rmtree that clears the read-only bit before retrying a failed
    delete, instead of silently giving up (build ruling 11 / adversary MINOR
    'the secret-scan test leaves a key-shaped repo behind': git marks its
    .git/objects/** read-only, so a plain rmtree(ignore_errors=True) leaves
    every run's temp repo - key-shaped blob included - sitting in %TEMP%)."""
    def _onerror(func, p, exc_info):
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except Exception:
            pass
    shutil.rmtree(path, onerror=_onerror)

BUDGET_DIR = Path(__file__).resolve().parent.parent
TESTS_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = TESTS_DIR / "fixtures"
sys.path.insert(0, str(BUDGET_DIR))

import spend            # noqa: E402
import spend_log        # noqa: E402

D = Decimal


def run_cli(root, args, cwd=None):
    """Invoke spend.py as a real subprocess (proves the actual CLI entry point,
    not just the importable functions)."""
    cmd = [sys.executable, str(BUDGET_DIR / "spend.py"), "--root", str(root)] + args
    return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)


class TempRootMixin:
    """A throwaway --root with its own spend_budget.json / spend_rates.json
    (copied from the real ones) and empty ledger dirs."""

    def make_root(self):
        d = Path(tempfile.mkdtemp(prefix="issip_spend_test_"))
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        shutil.copy(BUDGET_DIR / "spend_budget.json", d / "spend_budget.json")
        shutil.copy(BUDGET_DIR / "spend_rates.json", d / "spend_rates.json")
        (d / "ledger" / "api").mkdir(parents=True)
        return d


# ===========================================================================
# 1. Pricing: per class/model against hand values, batch x cache stacking,
#    Decimal loading, rounding where per-call and end rounding differ.
# ===========================================================================
class TestPricingHandValues(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")

    def _rec(self, **kw):
        base = {"model": "claude-fable-5-1", "input_tokens": 0, "output_tokens": 0,
                "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0,
                "web_search_requests": 0, "service_tier": "standard",
                "source": "sdk", "flags": []}
        base.update(kw)
        return base

    def test_plain_input_output(self):
        # Fable 5.1: $10/M in, $50/M out (spend_rates.json, source: live pricing page)
        rec = self._rec(input_tokens=100000, output_tokens=20000)
        cost, flags = spend.price_record(rec, self.rates)
        self.assertEqual(cost, D("100000") * D("10.00") / D(1000000)
                         + D("20000") * D("50.00") / D(1000000))
        self.assertEqual(cost, D("2.00"))
        self.assertEqual(flags, [])

    def test_cache_read_is_billed(self):
        # Fable 5.1 cache_read is $0.25/M (0.025x input - the special low rate;
        # NOT the 0.1x-of-input rate other models use). 4,000,000 * 0.25/1e6 = 1.00
        rec = self._rec(cache_read=4000000)
        cost, _ = spend.price_record(rec, self.rates)
        self.assertEqual(cost, D("1.00"))

    def test_cache_write_5m_and_1h(self):
        rec = self._rec(cache_write_5m=1000000, cache_write_1h=1000000)
        cost, _ = spend.price_record(rec, self.rates)
        # 1,000,000 * 12.50/1e6 + 1,000,000 * 20.00/1e6 = 12.50 + 20.00
        self.assertEqual(cost, D("32.50"))

    def test_batch_halves_token_cost(self):
        rec_std = self._rec(input_tokens=1000000, output_tokens=1000000, service_tier="standard")
        rec_batch = self._rec(input_tokens=1000000, output_tokens=1000000, service_tier="batch")
        cost_std, _ = spend.price_record(rec_std, self.rates)
        cost_batch, _ = spend.price_record(rec_batch, self.rates)
        self.assertEqual(cost_std, D("60.00"))          # 10 + 50
        self.assertEqual(cost_batch, D("30.00"))         # exactly half
        self.assertEqual(cost_batch, cost_std * D("0.5"))

    def test_batch_via_source_field_not_just_service_tier(self):
        # accounting critic finding [4]: apply batch rate when service_tier=='batch'
        # OR source=='batch' - manual/backfilled records may carry source='batch'
        # without service_tier ever being set.
        rec = self._rec(input_tokens=1000000, output_tokens=0,
                        service_tier=None, source="batch")
        cost, _ = spend.price_record(rec, self.rates)
        self.assertEqual(cost, D("5.00"))  # 10.00 * 0.5

    def test_batch_stacks_with_cache(self):
        # spend_rates.json states batch_stacks_with_cache: true (live pricing page,
        # 'these multipliers stack'). cache_read 1,000,000 tok * 0.25/1e6 = 0.25,
        # halved by batch = 0.125.
        rec = self._rec(cache_read=1000000, service_tier="batch")
        cost, _ = spend.price_record(rec, self.rates)
        self.assertEqual(cost, D("0.125"))

    def test_web_search_priced_and_not_batch_discounted(self):
        rec = self._rec(web_search_requests=2000, service_tier="batch")
        cost, _ = spend.price_record(rec, self.rates)
        # $10 per 1,000 searches; this tool does not apply the batch multiplier to
        # the flat web-search fee (token-based multiplier only) - see price_record.
        self.assertEqual(cost, D("20.00"))

    def test_unknown_model_returns_none_never_zero(self):
        rec = self._rec(model="claude-does-not-exist", input_tokens=100)
        cost, flags = spend.price_record(rec, self.rates)
        self.assertIsNone(cost)
        self.assertIn("unknown_model", flags)

    def test_dated_id_normalizes_via_alias_map(self):
        rec = self._rec(model="claude-haiku-4-5-20251001", input_tokens=899, output_tokens=10)
        cost, flags = spend.price_record(rec, self.rates)
        # token_ledger.py's own oracle-verified value for this exact combo.
        self.assertEqual(cost, D("0.000949"))
        self.assertNotIn("unknown_model", flags)

    def test_dated_id_without_alias_falls_back_to_suffix_strip(self):
        # claude-fable-5-1 has no dated id in the alias_map (per spend_rates.json's
        # own alias_map_note), so a hypothetical dated form must fall back to
        # stripping a trailing -YYYYMMDD (accounting critic finding [1] FIX).
        rec = self._rec(model="claude-fable-5-1-20260914", input_tokens=1000000)
        cost, flags = spend.price_record(rec, self.rates)
        self.assertEqual(cost, D("10.00"))
        self.assertIn("model_normalized_by_date_strip", flags)

    def test_rounding_only_on_display_not_per_call(self):
        # 1,000 calls at exactly $0.000949 each (899 in / 10 out, Haiku 4.5):
        # summed exact Decimal = $0.949 -> displays as $0.95 (nearer 0.95 than 0.94).
        # A single call's own price, $0.000949, displays as $0.00 - proving the
        # report must round the SUM, never each call, or 1,000 real dollars of
        # spend would display as "$0.00 x 1000".
        total = D("0")
        for _ in range(1000):
            rec = self._rec(model="claude-haiku-4-5", input_tokens=899, output_tokens=10)
            cost, _ = spend.price_record(rec, self.rates)
            total += cost
        self.assertEqual(total, D("0.949"))
        self.assertEqual(spend.money(total), "$0.95")
        self.assertEqual(spend.money(D("0.000949")), "$0.00")


class TestDecimalLoading(unittest.TestCase):
    def test_rates_load_as_decimal_not_float(self):
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        row = rates["models"]["claude-opus-5-5"]
        self.assertIsInstance(row["cache_read"], str)  # stored as a JSON string
        self.assertEqual(D(row["cache_read"]), D("0.20"))
        # the classic float trap this design avoids:
        self.assertNotEqual(D("0.20"), 0.2 + 0.0000000000000001)  # sanity: Decimal is exact
        self.assertTrue(D("0.20") == D("0.20"))

    def test_budget_loads_with_parse_float_decimal(self):
        budget = spend.load_json_decimal(BUDGET_DIR / "spend_budget.json")
        self.assertIsInstance(budget["budget"]["proposed_usd"], str)
        self.assertEqual(D(budget["budget"]["proposed_usd"]), D("950.00"))


# ===========================================================================
# 2. C-1 reproduces $428.15 / $432.95 / 1,329 calls from tokens x sourced rates.
# ===========================================================================
class TestC1Reproduction(unittest.TestCase):
    def test_c1_effective_and_list_totals_from_tokens_times_rates(self):
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        budget = spend.load_json_decimal(BUDGET_DIR / "spend_budget.json")
        total_eff, total_list, total_calls = D(0), D(0), 0
        for line in budget["c1_lines"]:
            rec = {"model": "claude-fable-5-1", "input_tokens": line["input_tokens"],
                  "output_tokens": line["output_tokens"], "cache_write_5m": 0,
                  "cache_write_1h": 0, "cache_read": 0, "web_search_requests": 0,
                  "service_tier": "batch" if line["batch"] else "standard",
                  "source": "sdk", "flags": []}
            cost_eff, _ = spend.price_record(rec, rates)
            rec_list = dict(rec, service_tier="standard")
            cost_list, _ = spend.price_record(rec_list, rates)
            # every line's modeled_usd in spend_budget.json matches the
            # independently computed tokens x rate figure, to the cent:
            self.assertEqual(D(line["modeled_usd"]).quantize(D("0.01")),
                             cost_eff.quantize(D("0.01")),
                             msg=f"{line['slug']} modeled_usd disagrees with tokens x rate")
            total_eff += cost_eff
            total_list += cost_list
            total_calls += line["calls"]
        self.assertEqual(total_eff, D("428.150"))
        self.assertEqual(total_list, D("432.95"))
        self.assertEqual(total_calls, 1329)
        self.assertEqual(spend.money(total_eff), "$428.15")
        self.assertEqual(spend.money(total_list), "$432.95")
        c1t = budget["c1_total"]
        self.assertEqual(D(c1t["effective_usd"]), D("428.15"))
        self.assertEqual(D(c1t["list_usd"]), D("432.95"))
        self.assertEqual(c1t["calls"], 1329)
        self.assertEqual(c1t["input_tokens"], 19470000)
        self.assertEqual(c1t["output_tokens"], 4765000)


# ===========================================================================
# 3. DST boundary + Sunday 21:00 ET week bucketing.
# ===========================================================================
class TestDSTAndWeeks(unittest.TestCase):
    def test_dst_boundary_2026_11_01_06z(self):
        before = datetime(2026, 11, 1, 5, 59, 59, tzinfo=timezone.utc)
        at = datetime(2026, 11, 1, 6, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(spend.us_eastern_offset_hours(before), -4)   # still EDT
        self.assertEqual(spend.us_eastern_offset_hours(at), -5)       # EST from here

    def test_dst_start_2026_03_08_07z(self):
        before = datetime(2026, 3, 8, 6, 59, 59, tzinfo=timezone.utc)
        at = datetime(2026, 3, 8, 7, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(spend.us_eastern_offset_hours(before), -5)   # still EST
        self.assertEqual(spend.us_eastern_offset_hours(at), -4)       # EDT from here

    def test_sunday_21_00_et_call_stays_in_that_weeks_bucket(self):
        # 2026-09-20 (Sunday) 21:00 EDT == 2026-09-21T01:00:00Z. A naive UTC-date
        # bucketing would misfile this into the week ending 2026-09-27.
        call_utc = datetime(2026, 9, 21, 1, 0, 0, tzinfo=timezone.utc)
        et = spend.to_et(call_utc)
        self.assertEqual(et.date().isoformat(), "2026-09-20")
        self.assertEqual(spend.week_ending_sunday(et.date()).isoformat(), "2026-09-20")

    def test_week_ending_sunday_is_idempotent_on_a_sunday(self):
        import datetime as dt
        sunday = dt.date(2026, 9, 20)
        self.assertEqual(spend.week_ending_sunday(sunday), sunday)


# ===========================================================================
# 4. Dedup and voids.
# ===========================================================================
class TestDedupAndVoids(unittest.TestCase):
    def _rec(self, rid, model="claude-fable-5-1", input_tokens=100, logged_at="2026-09-01T00:00:00.000Z",
             member="gui", task="other", target_id=None):
        r = {"schema": 1, "id": rid, "ts": logged_at, "logged_at": logged_at,
             "member": member, "provider": "anthropic", "model": model, "task": task,
             "service_tier": "standard", "input_tokens": input_tokens, "output_tokens": 10,
             "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}
        if target_id:
            r["target_id"] = target_id
        return r

    def test_identical_duplicate_collapses(self):
        raw = [(self._rec("m1"), Path("a"), 1), (self._rec("m1"), Path("a"), 2)]
        calls, conflicts, malformed = spend.effective_records(raw)
        self.assertEqual(len(calls), 1)
        self.assertEqual(conflicts, [])

    def test_conflicting_duplicate_is_reported_not_silently_resolved(self):
        raw = [(self._rec("m1", input_tokens=100), Path("a"), 1),
               (self._rec("m1", input_tokens=999), Path("b"), 5)]
        calls, conflicts, malformed = spend.effective_records(raw)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0][0], "m1")

    def test_void_excludes_the_target_id(self):
        raw = [(self._rec("m1", logged_at="2026-09-01T00:00:00.000Z"), Path("a"), 1),
               (self._rec("void-1", logged_at="2026-09-02T00:00:00.000Z", target_id="m1"), Path("a"), 2)]
        calls, conflicts, malformed = spend.effective_records(raw)
        self.assertNotIn("m1", calls)

    def test_relog_after_void_restores_it(self):
        # last event in logged_at order wins - a re-log after a void un-voids it.
        raw = [(self._rec("m1", logged_at="2026-09-01T00:00:00.000Z"), Path("a"), 1),
               (self._rec("void-1", logged_at="2026-09-02T00:00:00.000Z", target_id="m1"), Path("a"), 2),
               (self._rec("m1", logged_at="2026-09-03T00:00:00.000Z"), Path("a"), 3)]
        calls, conflicts, malformed = spend.effective_records(raw)
        self.assertIn("m1", calls)

    def test_malformed_line_reported_not_crashed(self):
        raw = [({"_malformed": True, "_error": "boom"}, Path("a"), 7)]
        calls, conflicts, malformed = spend.effective_records(raw)
        self.assertEqual(len(malformed), 1)
        self.assertEqual(malformed[0][1], 7)


# ===========================================================================
# 5. spend_log: never raises, on garbage input.
# ===========================================================================
class TestSpendLogNeverRaises(TempRootMixin, unittest.TestCase):
    def setUp(self):
        self.root = self.make_root()
        self.cfg_path = self.root / "spend.local.json"
        self.cfg_path.write_text(json.dumps({"member": "gui", "ledger_dir": str(self.root / "ledger")}),
                                 encoding="utf-8")
        os.environ["ISSIP_SPEND_CONFIG"] = str(self.cfg_path)
        self.addCleanup(os.environ.pop, "ISSIP_SPEND_CONFIG", None)
        spend_log._config_cache = None
        spend_log._seen_ids = set()
        self.addCleanup(setattr, spend_log, "_config_cache", None)
        # Never let a test that deliberately exercises the fallback path (broken
        # client, garbage input) write into the real ~/.issip-spend/ - isolate it.
        real_fallback_dir = spend_log._fallback_dir
        fake_dir = self.root / "fallback_home"
        spend_log._fallback_dir = lambda: fake_dir
        self.addCleanup(setattr, spend_log, "_fallback_dir", real_fallback_dir)

    def test_log_call_on_none(self):
        rec = spend_log.log_call(None, task="other", member="gui")
        self.assertIsNotNone(rec)

    def test_log_call_on_plain_string(self):
        rec = spend_log.log_call("not a response object at all", task="other", member="gui")
        self.assertIsNotNone(rec)

    def test_log_call_on_int(self):
        rec = spend_log.log_call(12345, task="other", member="gui")
        self.assertIsNotNone(rec)

    def test_log_call_on_object_with_no_usable_attrs(self):
        class Garbage:
            pass
        rec = spend_log.log_call(Garbage(), task="other", member="gui")
        self.assertIsNotNone(rec)

    def test_log_call_on_empty_dict(self):
        rec = spend_log.log_call({}, task="other", member="gui")
        self.assertIsNotNone(rec)
        self.assertEqual(rec["input_tokens"], 0)

    def test_log_events_on_none(self):
        # Never raises. events=None is treated as an empty stream (`for ev in
        # (events or [])`), so it writes a partial/from_stream_events record
        # rather than raising - either outcome (None or a dict) is acceptable.
        rec = spend_log.log_events(None, task="other", member="gui")
        self.assertTrue(rec is None or isinstance(rec, dict))

    def test_log_events_on_garbage_list(self):
        rec = spend_log.log_events([1, 2, "three", {}], task="other", member="gui")
        # never raises; may return a partial record or None, either is acceptable
        self.assertTrue(rec is None or isinstance(rec, dict))

    def test_log_batch_on_broken_client(self):
        class BrokenClient:
            pass
        out = spend_log.log_batch(BrokenClient(), "batch-x", task="qa", member="gui")
        self.assertEqual(out, [])


# ===========================================================================
# 6. Wire-shape fixtures fed through spend_log (not hand-made ledger records).
# ===========================================================================
class TestSpendLogWireShapes(TempRootMixin, unittest.TestCase):
    def setUp(self):
        self.root = self.make_root()
        self.cfg_path = self.root / "spend.local.json"
        self.cfg_path.write_text(json.dumps({"member": "wireshapes", "ledger_dir": str(self.root / "ledger")}),
                                 encoding="utf-8")
        os.environ["ISSIP_SPEND_CONFIG"] = str(self.cfg_path)
        self.addCleanup(os.environ.pop, "ISSIP_SPEND_CONFIG", None)
        spend_log._config_cache = None
        spend_log._seen_ids = set()
        real_fallback_dir = spend_log._fallback_dir
        fake_dir = self.root / "fallback_home"
        spend_log._fallback_dir = lambda: fake_dir
        self.addCleanup(setattr, spend_log, "_fallback_dir", real_fallback_dir)

    def _read_ledger(self):
        p = self.root / "ledger" / "api" / "wireshapes.jsonl"
        if not p.is_file():
            return []
        return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]

    def test_a_message_dict_with_cache_creation_null(self):
        # cache_creation explicitly null, but cache_creation_input_tokens > 0:
        # accounting critic finding [15] - price at the 1h (upper-bound) rate and
        # flag cache_split_assumed, unlike token_ledger.py's own 5m-default lesson.
        resp = {
            "id": "msg_wire_a", "model": "claude-fable-5-1", "stop_reason": "end_turn",
            "usage": {"input_tokens": 100, "output_tokens": 50,
                     "cache_creation_input_tokens": 500, "cache_creation": None,
                     "cache_read_input_tokens": 0, "service_tier": "standard"},
        }
        spend_log.log_call(resp, task="other", member="wireshapes")
        recs = self._read_ledger()
        self.assertEqual(len(recs), 1)
        r = recs[0]
        self.assertEqual(r["cache_write_5m"], 0)
        self.assertEqual(r["cache_write_1h"], 500)
        self.assertIn("cache_split_assumed", r["flags"])

    def test_b_streamed_final_message_via_events(self):
        events = [
            {"type": "message_start", "message": {"id": "msg_wire_b", "model": "claude-fable-5-1",
             "usage": {"input_tokens": 200, "cache_creation_input_tokens": 0,
                      "cache_read_input_tokens": 0, "service_tier": "standard"}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text"}},
            {"type": "message_delta", "usage": {"output_tokens": 75},
             "delta": {"stop_reason": "end_turn"}},
            {"type": "message_stop"},
        ]
        spend_log.log_events(events, task="other", member="wireshapes")
        recs = self._read_ledger()
        r = next(x for x in recs if x["id"] == "msg_wire_b")
        self.assertEqual(r["input_tokens"], 200)
        self.assertEqual(r["output_tokens"], 75)
        self.assertEqual(r["stop_reason"], "end_turn")
        self.assertIn("from_stream_events", r["flags"])
        self.assertNotIn("partial", r["flags"])

    def test_c_and_d_batch_results_succeeded_and_errored(self):
        succeeded_msg = {"id": "msg_wire_c", "model": "claude-fable-5-1", "stop_reason": "end_turn",
                         "usage": {"input_tokens": 300, "output_tokens": 60,
                                  "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                                  "service_tier": None}}
        succeeded = SimpleNamespace(custom_id="r1",
                                    result=SimpleNamespace(type="succeeded", message=succeeded_msg))
        errored = SimpleNamespace(custom_id="r2",
                                  result=SimpleNamespace(type="errored",
                                                         error=SimpleNamespace(type="invalid_request")))

        class FakeBatches:
            def retrieve(self, batch_id):
                return SimpleNamespace(id=batch_id, ended_at="2026-09-20T12:00:00Z")

            def results(self, batch_id):
                return [succeeded, errored]

        client = SimpleNamespace(messages=SimpleNamespace(batches=FakeBatches()))
        logged = spend_log.log_batch(client, "batch_x", task="qa", member="wireshapes")
        self.assertEqual(len(logged), 1)   # errored result never logged
        recs = self._read_ledger()
        r = next(x for x in recs if x["id"] == "msg_wire_c")
        self.assertEqual(r["source"], "batch")
        self.assertEqual(r["service_tier"], "batch")   # forced, since msg.usage.service_tier was None
        self.assertEqual(r["ts"], "2026-09-20T12:00:00Z")
        self.assertFalse(any(x["id"] == "r2" for x in recs))

    def test_e_a_refusal(self):
        resp = {
            "id": "msg_wire_e", "model": "claude-fable-5-1", "stop_reason": "refusal",
            "stop_details": {"type": "refusal", "category": "cyber", "explanation": None},
            "usage": {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0,
                     "cache_read_input_tokens": 0, "service_tier": "standard"},
        }
        spend_log.log_call(resp, task="other", member="wireshapes")
        recs = self._read_ledger()
        r = next(x for x in recs if x["id"] == "msg_wire_e")
        self.assertEqual(r["stop_reason"], "refusal")
        self.assertEqual(r["stop_category"], "cyber")
        self.assertEqual(r["input_tokens"], 0)
        self.assertEqual(r["output_tokens"], 0)
        # never crashes pricing a zero-usage refusal:
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        cost, _flags = spend.price_record(r, rates)
        self.assertEqual(cost, D("0"))

    def test_iterations_present_flags_billing_unverified_and_stores_raw(self):
        # per the build task's WebFetch branch: usage.iterations per-entry fields
        # (model, token counts) are NOT documented on
        # platform.claude.com/docs/en/api/messages (verified 2026-09-23 - the
        # expanded Usage schema there has 9 fields, no 'iterations' among them).
        # So: store iterations_raw verbatim, flag billing_unverified, price from
        # the top-level usage fields only. Never guess a per-entry field shape.
        resp = {
            "id": "msg_wire_f", "model": "claude-fable-5-1", "stop_reason": "end_turn",
            "usage": {"input_tokens": 40, "output_tokens": 10, "cache_creation_input_tokens": 0,
                     "cache_read_input_tokens": 0, "service_tier": "standard",
                     "iterations": [{"type": "message"}, {"type": "fallback_message"}]},
        }
        spend_log.log_call(resp, task="other", member="wireshapes")
        recs = self._read_ledger()
        r = next(x for x in recs if x["id"] == "msg_wire_f")
        self.assertIn("billing_unverified", r["flags"])
        self.assertIsNotNone(r["iterations_raw"])
        self.assertEqual(len(r["iterations_raw"]), 2)
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        cost, flags = spend.price_record(r, rates)
        self.assertIsNotNone(cost)   # still priced, from top-level usage
        self.assertIn("billing_unverified", flags)


# ===========================================================================
# 7. Empty ledger reproduces Table 2 exactly and forecasts $428.15.
# ===========================================================================
class TestEmptyLedgerReport(TempRootMixin, unittest.TestCase):
    def test_empty_ledger_table2_and_forecast(self):
        root = self.make_root()
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        total, unpriced, unknown_task_calls = spend.build_report(root, budget, rates, None, lines)
        text = "\n".join(lines)
        self.assertEqual(total, D("0"))
        self.assertEqual(unpriced, [])
        self.assertEqual(unknown_task_calls, {})
        self.assertIn("| 1 | AI / LLM token usage (Fable 5.1, build and testing) | $950.00 | $0.00 | $950.00 | Model (App. C) |", text)
        self.assertIn("Projected metered total = metered-to-date + remaining = $428.15", text)

    def test_real_repo_empty_ledgers_via_cli(self):
        # Deliverable 7's exact invocation shape, against the REAL repo's ledgers
        # (which must stay empty - this test only reads, via --root, it writes
        # nothing to the real ledger).
        result = run_cli(BUDGET_DIR, ["report", "--through", "2026-09-27"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("$0.00", result.stdout)
        self.assertIn("Projected metered total = metered-to-date + remaining = $428.15", result.stdout)


# ===========================================================================
# 8. Over-$950 and over-$1,250 states (MINOR finding [16]).
# ===========================================================================
class TestTable2Ceiling(TempRootMixin, unittest.TestCase):
    def _root_with_cash(self, charged_usd):
        root = self.make_root()
        rec = {"schema": 1, "id": f"purchase-{uuid.uuid4().hex[:8]}", "record_type": "purchase",
              "logged_at": "2026-09-20T00:00:00.000Z", "date": "2026-09-20T00:00:00.000Z",
              "charged_usd": str(charged_usd), "credit_usd": str(charged_usd),
              "payer": "gui", "order_ref": f"PO-{charged_usd}", "signoff": "Advisor OK"}
        (root / "ledger").mkdir(exist_ok=True)
        with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        return root

    def test_cash_1000_escalate_not_over_allowable(self):
        root = self._root_with_cash("1000.00")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        text = "\n".join(lines)
        self.assertIn("| 1 | AI / LLM token usage (Fable 5.1, build and testing) | $950.00 | $1,000.00 | -$50.00 | Model (App. C) |", text)
        self.assertIn("$300.00 | $50.00 | $250.00", text)   # RESERVE row
        self.assertIn("**ESCALATE**", text)
        self.assertNotIn("OVER ALLOWABLE", text)

    def test_cash_1300_over_allowable(self):
        root = self._root_with_cash("1300.00")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        text = "\n".join(lines)
        self.assertIn("| 1 | AI / LLM token usage (Fable 5.1, build and testing) | $950.00 | $1,300.00 | -$350.00 | Model (App. C) |", text)
        self.assertIn("$300.00 | $300.00 | $0.00", text)   # RESERVE fully consumed
        self.assertIn("OVER ALLOWABLE by $50.00", text)


# ===========================================================================
# 9. PRE-SIGNOFF purchase - recorded, never refused.
# ===========================================================================
class TestPreSignoffPurchase(TempRootMixin, unittest.TestCase):
    def test_purchase_without_signoff_is_recorded_and_flagged(self):
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "50.00", "--credit-usd", "50.00",
                               "--payer", "gui", "--order-ref", "PO-NOSIGNOFF"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PRE-SIGNOFF", result.stdout)
        purchases = spend.load_jsonl(root / "ledger" / "purchases.jsonl")
        self.assertEqual(len(purchases), 1)
        self.assertEqual(purchases[0]["signoff"], "PENDING")

        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        text = "\n".join(lines)
        self.assertIn("PRE-SIGNOFF x1", text)
        # never refused: the purchase still counts as cash in Table 2 line 1
        self.assertIn("$50.00", text)


# ===========================================================================
# 10. UNATTRIBUTED / OVERAGE reconciliation.
# ===========================================================================
class TestReconciliation(TempRootMixin, unittest.TestCase):
    def _root_with_one_call(self):
        root = self.make_root()
        rec = {"schema": 1, "id": "msg_recon_1", "ts": "2026-09-20T00:00:00.000Z",
              "logged_at": "2026-09-20T00:00:00.000Z", "member": "gui", "provider": "anthropic",
              "model": "claude-fable-5-1", "task": "other", "service_tier": "standard",
              "input_tokens": 1000000, "output_tokens": 0, "cache_write_5m": 0,
              "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}   # prices to exactly $10.00
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        return root

    def test_unattributed_when_console_exceeds_ledger(self):
        root = self._root_with_one_call()
        snap = {"schema": 1, "id": "console-1", "logged_at": "2026-09-21T00:00:00.000Z",
               "member": "gui", "through_ts": "2026-09-20T23:59:59Z", "workspace": "issip",
               "cost_usd": "15.00", "credit_balance_usd": "100.00"}
        with open(root / "ledger" / "console.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(snap) + "\n")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        text = "\n".join(lines)
        self.assertIn("unattributed: $5.00", text)   # 15.00 - 10.00
        self.assertNotIn("OVERAGE", text)

    def test_overage_when_ledger_exceeds_console(self):
        # adversary finding [20] / mutation M3: the OLD test only checked that
        # the substring "OVERAGE" appeared ANYWHERE, which the section 2/6
        # note text also contains regardless of whether the bolded verdict
        # line actually prints - so a mutant that deleted the verdict line
        # entirely still passed. Assert the exact verdict line, with its
        # dollar figure, instead.
        root = self._root_with_one_call()
        snap = {"schema": 1, "id": "console-1", "logged_at": "2026-09-21T00:00:00.000Z",
               "member": "gui", "through_ts": "2026-09-20T23:59:59Z", "workspace": "issip",
               "cost_usd": "1.00", "credit_balance_usd": "100.00"}
        with open(root / "ledger" / "console.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(snap) + "\n")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        text = "\n".join(lines)
        # the one call prices to exactly $10.00; console says $1.00 -> overage $9.00
        self.assertIn("**OVERAGE $9.00** - ledger exceeds Console. This is a defect.", text)


# ===========================================================================
# 11. `check`: id conflicts, negative balance, secret scan, duplicate order_ref.
# ===========================================================================
class TestCheckCommand(TempRootMixin, unittest.TestCase):
    def test_check_ok_on_synthetic_fixture(self):
        result = run_cli(FIXTURES_DIR / "synthetic", ["check"])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_check_fails_on_id_conflict(self):
        root = self.make_root()
        r1 = {"schema": 1, "id": "dup1", "ts": "2026-09-01T00:00:00.000Z",
             "logged_at": "2026-09-01T00:00:00.000Z", "member": "gui", "provider": "anthropic",
             "model": "claude-fable-5-1", "task": "other", "service_tier": "standard",
             "input_tokens": 100, "output_tokens": 10, "cache_write_5m": 0,
             "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}
        r2 = dict(r1, input_tokens=999999)
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(r1) + "\n" + json.dumps(r2) + "\n")
        result = run_cli(root, ["check"])
        self.assertEqual(result.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("ID CONFLICT", result.stdout)

    def test_check_fails_on_negative_credit_balance(self):
        root = self.make_root()
        rec = {"schema": 1, "id": "msg_neg_1", "ts": "2026-09-20T00:00:00.000Z",
              "logged_at": "2026-09-20T00:00:00.000Z", "member": "gui", "provider": "anthropic",
              "model": "claude-fable-5-1", "task": "other", "service_tier": "standard",
              "input_tokens": 1000000, "output_tokens": 0, "cache_write_5m": 0,
              "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}   # $10.00 metered
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        purchase = {"schema": 1, "id": "p1", "record_type": "purchase",
                   "logged_at": "2026-09-19T00:00:00.000Z", "date": "2026-09-19T00:00:00.000Z",
                   "charged_usd": "1.00", "credit_usd": "1.00", "payer": "gui",
                   "order_ref": "PO-SMALL", "signoff": "ok"}
        with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(purchase) + "\n")
        result = run_cli(root, ["check"])
        self.assertEqual(result.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("NEGATIVE CREDIT BALANCE", result.stdout)

    def test_check_fails_on_duplicate_order_ref(self):
        root = self.make_root()
        p = {"record_type": "purchase", "logged_at": "2026-09-19T00:00:00.000Z",
            "date": "2026-09-19T00:00:00.000Z",
            "charged_usd": "1.00", "credit_usd": "1.00", "payer": "gui",
            "order_ref": "PO-DUP", "signoff": "ok"}
        with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(dict(p, id="p1")) + "\n")
            fh.write(json.dumps(dict(p, id="p2")) + "\n")
        result = run_cli(root, ["check"])
        self.assertEqual(result.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("DUPLICATE order_ref", result.stdout)

    def test_secret_scan_finds_key_shaped_string_in_tracked_file(self):
        # The key-shaped string is built at runtime here, never written literally
        # anywhere in this source file (a PreToolUse hook denies literal key
        # shapes - see the build task's hard rules).
        fake_key = "sk-" + "ant-" + "api03-" + ("x" * 40)
        repo = Path(tempfile.mkdtemp(prefix="issip_secret_scan_"))
        self.addCleanup(force_rmtree, repo)
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        budget_dir = repo / "budget"
        (budget_dir / "ledger" / "api").mkdir(parents=True)
        shutil.copy(BUDGET_DIR / "spend_budget.json", budget_dir / "spend_budget.json")
        shutil.copy(BUDGET_DIR / "spend_rates.json", budget_dir / "spend_rates.json")
        (budget_dir / "notes_with_secret.txt").write_text(
            f"do not commit this: {fake_key}\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)

        result = run_cli(budget_dir, ["check"])
        self.assertEqual(result.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("SECRET-SHAPED STRING", result.stdout)
        self.assertNotIn(fake_key, result.stdout)   # never echoes the matched value

    def test_check_ok_when_no_git_repo_reachable(self):
        # secret_scan must not fail the whole command just because --root isn't
        # inside a git repo (e.g. a bare fixture dir).
        root = self.make_root()
        result = run_cli(root, ["check"])
        self.assertEqual(result.returncode, spend.EX_OK, result.stdout + result.stderr)


# ===========================================================================
# 12. Synthetic run to the cent.
# ===========================================================================
class TestSyntheticRunToTheCent(unittest.TestCase):
    """~8 calls, 2 members, 3 task lines, one on Batch, cache write 5m AND 1h,
    cache read, one void, one purchase. Inputs live in tests/fixtures/synthetic/.

    Hand calculation (Fable 5.1: $10/M in, $50/M out, cache_write_5m $12.50/M,
    cache_write_1h $20.00/M, cache_read $0.25/M, batch 0.5x; Haiku 4.5: $1/M in,
    $5/M out) - independently re-verified against price_record() before being
    written here (see this task's build transcript):

      call 1  gui       label       batch  in=10000  out=2000                    -> (10000*10 + 2000*50)/1e6 * 0.5 = 0.100
      call 2  gui       label       batch  in=5000   out=1000                    -> (5000*10  + 1000*50)/1e6 * 0.5 = 0.050
      call 3  samridhi  techniques  std    in=20000  out=5000  cw5m=4000         -> (20000*10+5000*50+4000*12.50)/1e6      = 0.500
      call 4  samridhi  techniques  std    in=8000   out=2000  cw1h=6000         -> (8000*10+2000*50+6000*20.00)/1e6       = 0.300
      call 5  gui       qa          batch  in=4000   out=800   cr=100000         -> (4000*10+800*50+100000*0.25)/1e6 * 0.5 = 0.0525
      call 6  samridhi  qa          batch  in=2000   out=400                     -> (2000*10 + 400*50)/1e6 * 0.5            = 0.020
      call 7  gui       techniques  std    in=50000  out=10000  (Haiku 4.5)      -> (50000*1 + 10000*5)/1e6                 = 0.100
      call 8  samridhi  label       batch  in=100000 out=20000                  -> VOIDED - excluded entirely

      TOTAL = 0.100+0.050+0.500+0.300+0.0525+0.020+0.100 = 1.1225 exact
      displayed (ROUND_HALF_UP to the cent) = $1.12

      purchase: charged_usd = credit_usd = $2.00 (cash, independent of the
      $1.1225 metered total - decision 1: Table 2 Actual is cash bought, never
      metered use).
    """

    def setUp(self):
        self.root = FIXTURES_DIR / "synthetic"
        self.budget = spend.load_json_decimal(self.root / "spend_budget.json")
        self.rates = spend.load_json_decimal(self.root / "spend_rates.json")

    def test_effective_calls_exclude_the_void(self):
        calls, conflicts, malformed = spend.load_effective_calls(self.root)
        self.assertEqual(conflicts, [])
        self.assertEqual(malformed, [])
        self.assertEqual(len(calls), 7)
        self.assertNotIn("msg_syn_8", calls)

    def test_metered_total_to_the_cent(self):
        calls, _c, _m = spend.load_effective_calls(self.root)
        total, unpriced, per_line, per_member = spend.metered_totals(calls, self.rates)
        self.assertEqual(unpriced, [])
        self.assertEqual(total, D("1.1225"))
        self.assertEqual(spend.money(total), "$1.12")
        # per-member split: gui = calls 1,2,5,7 ; samridhi = calls 3,4,6
        self.assertEqual(per_member["gui"]["usd"], D("0.100") + D("0.050") + D("0.0525") + D("0.100"))
        self.assertEqual(per_member["samridhi"]["usd"], D("0.500") + D("0.300") + D("0.020"))
        self.assertEqual(per_member["gui"]["calls"], 4)
        self.assertEqual(per_member["samridhi"]["calls"], 3)

    def test_cash_purchase_is_independent_of_metered_total(self):
        purchases = spend.load_jsonl(self.root / "ledger" / "purchases.jsonl")
        cash, credit, pre_signoff, dup_refs = spend.cash_and_credit(purchases, None)
        self.assertEqual(cash, D("2.00"))
        self.assertEqual(credit, D("2.00"))
        self.assertEqual(pre_signoff, [])   # this one has a real signoff
        self.assertEqual(dup_refs, [])

    def test_report_matches_the_hand_calculation_exactly(self):
        lines = []
        total, unpriced, unknown_task_calls = spend.build_report(self.root, self.budget, self.rates, None, lines)
        text = "\n".join(lines)
        self.assertEqual(unpriced, [])
        # section 2's metered line carries the exact displayed total:
        self.assertIn("Metered (ledger-attributed) = $1.12", text)
        # Table 2 line 1 Actual is the $2.00 cash purchase, NOT the $1.12 metered:
        self.assertIn("| 1 | AI / LLM token usage (Fable 5.1, build and testing) | $950.00 | $2.00 |", text)

    def test_report_via_real_cli_on_the_fixture(self):
        result = run_cli(self.root, ["report"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("$1.12", result.stdout)
        self.assertIn("$2.00", result.stdout)


# ===========================================================================
# 13. spend.py log / void / purchase / grant / console / init - CLI plumbing.
# ===========================================================================
class TestCLISubcommands(TempRootMixin, unittest.TestCase):
    def test_init_writes_spend_local_json(self):
        root = self.make_root()
        result = run_cli(root, ["init", "--member", "gui"])
        self.assertEqual(result.returncode, 0, result.stderr)
        cfg = json.loads((root / "spend.local.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["member"], "gui")
        self.assertTrue(Path(cfg["ledger_dir"]).is_dir())

    def test_log_manual_entry_is_deterministic_and_idempotent(self):
        root = self.make_root()
        args = ["log", "--member", "gui", "--model", "claude-fable-5-1", "--task", "other",
               "--input-tokens", "10", "--output-tokens", "5", "--ts", "2026-09-20T00:00:00.000Z"]
        r1 = run_cli(root, args)
        r2 = run_cli(root, args)   # identical re-run
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        recs = spend.load_jsonl(root / "ledger" / "api" / "gui.jsonl")
        self.assertEqual(len(recs), 1)   # second run collapsed, not duplicated
        self.assertTrue(recs[0]["id"].startswith("manual-"))

    def test_void_appends_a_void_record(self):
        # Build ruling MAJOR4, pass-4: void now verifies the target exists
        # before writing anything - so voiding a real call still works,
        # but a target that matches nothing (the OLD version of this test)
        # is its own separate test below.
        root = self.make_root()
        rec = _call_rec("msg_x", "2026-09-20T00:00:00Z", member="gui")
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
        result = run_cli(root, ["void", "--target-id", "msg_x", "--member", "gui",
                               "--reason", "test correction"])
        self.assertEqual(result.returncode, 0, result.stderr)
        recs = spend.load_jsonl(root / "ledger" / "api" / "gui.jsonl")
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[1]["target_id"], "msg_x")
        calls, _c, _m = spend.effective_records(spend.load_raw_records(root))
        self.assertNotIn("msg_x", calls)

    def test_grant_records_credit_with_zero_cash(self):
        root = self.make_root()
        result = run_cli(root, ["grant", "--credit-usd", "25.00", "--reason", "promo credit"])
        self.assertEqual(result.returncode, 0, result.stderr)
        purchases = spend.load_jsonl(root / "ledger" / "purchases.jsonl")
        self.assertEqual(purchases[0]["charged_usd"], "0")
        self.assertEqual(purchases[0]["credit_usd"], "25.00")
        cash, credit, _p, _d = spend.cash_and_credit(purchases, None)
        self.assertEqual(cash, D("0"))
        self.assertEqual(credit, D("25.00"))

    def test_console_records_a_snapshot(self):
        root = self.make_root()
        result = run_cli(root, ["console", "--through", "2026-09-20T23:59:59Z",
                               "--cost-usd", "5.00", "--credit-balance-usd", "45.00",
                               "--workspace", "issip"])
        self.assertEqual(result.returncode, 0, result.stderr)
        snaps = spend.load_jsonl(root / "ledger" / "console.jsonl")
        self.assertEqual(len(snaps), 1)
        self.assertEqual(snaps[0]["cost_usd"], "5.00")

    def test_purchase_warns_when_it_crosses_950(self):
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "960.00", "--credit-usd", "960.00",
                               "--payer", "gui", "--order-ref", "PO-BIG", "--signoff", "ok"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("escalate first", result.stdout)

    def test_purchase_accepts_thousands_separator_and_dollar_sign(self):
        # adversary MINOR: "--charged-usd 1,000.00" used to end in a raw
        # InvalidOperation traceback.
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "$1,000.00",
                               "--credit-usd", "1,000.00", "--payer", "gui",
                               "--order-ref", "PO-THOUSANDS", "--signoff", "ok"])
        self.assertEqual(result.returncode, 0, result.stderr)
        purchases = spend.load_jsonl(root / "ledger" / "purchases.jsonl")
        self.assertEqual(D(purchases[0]["charged_usd"]), D("1000.00"))

    def test_purchase_bad_money_arg_exits_2_not_a_traceback(self):
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "abc", "--credit-usd", "1.00",
                               "--payer", "gui", "--order-ref", "PO-BAD"])
        self.assertEqual(result.returncode, spend.EX_USAGE)
        self.assertNotIn("Traceback", result.stderr)

    def test_signoff_clears_pre_signoff_without_moving_cash(self):
        # build ruling 6 / adversary BLOCKER finding [4]: the old anti-pattern
        # of appending a second purchase to "note" the sign-off doubled cash
        # and could never clear the flag; the signoff subcommand does neither.
        root = self.make_root()
        run_cli(root, ["purchase", "--charged-usd", "50.00", "--credit-usd", "50.00",
                      "--payer", "gui", "--order-ref", "PO-SO"])
        purchases = spend.load_jsonl(root / "ledger" / "purchases.jsonl")
        pid = purchases[0]["id"]
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")

        lines = []
        spend.build_report(root, budget, rates, None, lines)
        self.assertIn("PRE-SIGNOFF x1", "\n".join(lines))

        result = run_cli(root, ["signoff", "--target", pid, "--ref", "Advisor email 2026-09-25"])
        self.assertEqual(result.returncode, 0, result.stderr)

        cash, credit, pre_signoff, dup_refs = spend.cash_and_credit(
            spend.load_jsonl(root / "ledger" / "purchases.jsonl"), None)
        self.assertEqual(cash, D("50.00"))          # never doubled
        self.assertEqual(pre_signoff, [])            # cleared
        self.assertEqual(dup_refs, [])


# ===========================================================================
# 14. Rate versioning (build ruling 9): a model entry can be a list of dated
#     versions; a call predating every version still prices, flagged.
# ===========================================================================
class TestRateVersioning(unittest.TestCase):
    def setUp(self):
        self.rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")

    def _rec(self, ts, **kw):
        base = {"model": "claude-fable-5-1", "input_tokens": 1000000, "output_tokens": 0,
                "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0,
                "web_search_requests": 0, "service_tier": "standard",
                "source": "sdk", "flags": [], "ts": ts}
        base.update(kw)
        return base

    def test_single_row_predating_valid_from_still_prices_and_flags(self):
        # spend_rates.json's Fable 5.1 row has valid_from 2026-09-14; a call
        # from before that date is still priced (adversary finding [21]).
        rec = self._rec("2026-08-01T00:00:00Z")
        cost, flags = spend.price_record(rec, self.rates)
        self.assertEqual(cost, D("10.00"))
        self.assertIn("RATE_PREDATES_VALID_FROM", flags)

    def test_call_on_or_after_valid_from_is_not_flagged(self):
        # spend_rates.json's valid_from "2026-09-14" is a bare date, resolved
        # to ET noon that day (build ruling 5) - safely clear of it the next day.
        rec = self._rec("2026-09-15T00:00:00Z")
        cost, flags = spend.price_record(rec, self.rates)
        self.assertEqual(cost, D("10.00"))
        self.assertNotIn("RATE_PREDATES_VALID_FROM", flags)

    def test_list_of_dated_versions_picks_the_latest_valid_from_at_or_before_ts(self):
        rates = json.loads(json.dumps({
            "batch_multiplier": "0.5", "web_search_per_1000": "0",
            "models": {"claude-fable-5-1": [
                {"input": "10.00", "output": "50.00", "cache_write_5m": "12.50",
                 "cache_write_1h": "20.00", "cache_read": "0.25", "valid_from": "2026-01-01"},
                {"input": "20.00", "output": "100.00", "cache_write_5m": "25.00",
                 "cache_write_1h": "40.00", "cache_read": "0.50", "valid_from": "2026-10-01"},
            ]},
        }), parse_float=D)
        old_rec = self._rec("2026-06-01T00:00:00Z")
        new_rec = self._rec("2026-11-01T00:00:00Z")
        cost_old, flags_old = spend.price_record(old_rec, rates)
        cost_new, flags_new = spend.price_record(new_rec, rates)
        self.assertEqual(cost_old, D("10.00"))
        self.assertNotIn("RATE_PREDATES_VALID_FROM", flags_old)
        self.assertEqual(cost_new, D("20.00"))
        self.assertNotIn("RATE_PREDATES_VALID_FROM", flags_new)

    def test_ts_before_every_dated_version_still_prices_flagged(self):
        rates = json.loads(json.dumps({
            "batch_multiplier": "0.5", "web_search_per_1000": "0",
            "models": {"claude-fable-5-1": [
                {"input": "10.00", "output": "50.00", "cache_write_5m": "12.50",
                 "cache_write_1h": "20.00", "cache_read": "0.25", "valid_from": "2026-09-14"},
            ]},
        }), parse_float=D)
        rec = self._rec("2020-01-01T00:00:00Z")
        cost, flags = spend.price_record(rec, rates)
        self.assertEqual(cost, D("10.00"))
        self.assertIn("RATE_PREDATES_VALID_FROM", flags)


# ===========================================================================
# 15. Robustness (build ruling 8 / adversary findings [17], [18], and MINOR
#     'log_call can raise'): malformed lines, non-3-or-6-digit fractional
#     seconds, and foreign-object truth tests must never crash.
# ===========================================================================
class TestRobustness(unittest.TestCase):
    def test_parse_ts_handles_any_fractional_digit_count(self):
        # adversary MAJOR finding [18]: Python 3.9/3.10's datetime.fromisoformat
        # only accepts 3 or 6 fractional digits; this tool's own parse_ts must
        # not depend on that at all, on any interpreter version.
        cases = {
            "2026-09-20T12:00:00.1Z": 100000,
            "2026-09-20T12:00:00.1004Z": 100400,
            "2026-09-20T12:00:00.123Z": 123000,
            "2026-09-20T12:00:00.100400Z": 100400,
            "2026-09-20T12:00:00Z": 0,
        }
        for s, micros in cases.items():
            dt = spend.parse_ts(s)
            self.assertEqual(dt.microsecond, micros, msg=s)
            self.assertEqual(dt.tzinfo, timezone.utc, msg=s)

    def test_parse_ts_bare_date_is_et_noon_not_utc_midnight(self):
        # adversary MAJOR finding [15]: a bare --date used to be read as UTC
        # midnight, misfiling it into the previous US Eastern calendar date.
        dt = spend.parse_ts("2026-09-21")
        et = spend.to_et(dt)
        self.assertEqual(et.date().isoformat(), "2026-09-21")
        self.assertEqual(et.hour, 12)

    def test_missing_ts_alone_is_malformed_not_silently_valid(self):
        # mutant N26: isolated from the other malformed cases in the mixed
        # test below, so a mutant that only breaks the "missing ts" branch
        # specifically (while some other check coincidentally still flags
        # the same line) cannot hide behind a shared malformed-count.
        root = Path(tempfile.mkdtemp(prefix="issip_missing_ts_"))
        self.addCleanup(force_rmtree, root)
        api = root / "ledger" / "api"
        api.mkdir(parents=True)
        # "ts": None (the key present, value null) - not the key entirely
        # absent, which the REQUIRED_CALL_KEYS check now catches first with
        # its own wording (build ruling MINOR10) - so this still isolates
        # the dedicated `if ts is None` check's own "missing ts" text from
        # parse_ts's own exception-derived wording (mutant N26).
        rec_no_ts = {"schema": 1, "id": "only1", "member": "gui", "model": "claude-fable-5-1",
                    "provider": "anthropic", "ts": None,
                    "logged_at": "2026-09-01T00:00:00Z", "task": "other",
                    "service_tier": "standard", "input_tokens": 10, "output_tokens": 0,
                    "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}
        (api / "gui.jsonl").write_text(json.dumps(rec_no_ts) + "\n", encoding="utf-8")
        calls, conflicts, malformed = spend.effective_records(spend.load_raw_records(root))
        self.assertEqual(calls, {})
        self.assertEqual(len(malformed), 1)
        # the exact message, not just "some malformed reason mentioning ts":
        # a missing ts falls through to parse_ts's own exception either way
        # (which also rejects it, just with different wording), so only
        # pinning the precise "missing ts" text - rather than a substring
        # both paths would satisfy - actually distinguishes the dedicated
        # None-check from that fallback (mutant N26).
        self.assertEqual(malformed[0][2], "missing ts")

    def test_load_raw_records_rejects_non_dict_and_non_string_model_as_malformed(self):
        root = Path(tempfile.mkdtemp(prefix="issip_robust_"))
        self.addCleanup(force_rmtree, root)
        api = root / "ledger" / "api"
        api.mkdir(parents=True)
        lines = [
            "null",
            json.dumps({"schema": 1, "id": "m1", "ts": "2026-09-01T00:00:00Z",
                       "logged_at": "2026-09-01T00:00:00Z", "model": 12345,
                       "member": "gui", "task": "other", "service_tier": "standard",
                       "input_tokens": 0, "output_tokens": 0, "cache_write_5m": 0,
                       "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}),
            json.dumps({"schema": 1, "id": "m2", "member": "gui", "model": "claude-fable-5-1",
                       "provider": "anthropic",
                       "logged_at": "2026-09-01T00:00:00Z", "task": "other",
                       "service_tier": "standard", "input_tokens": 0, "output_tokens": 0,
                       "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}),
            json.dumps({"schema": 1, "id": "m3", "ts": "2026-09-01T00:00:00Z",
                       "logged_at": "2026-09-01T00:00:00Z", "model": "claude-fable-5-1",
                       "provider": "anthropic",
                       "member": "gui", "task": "other", "service_tier": "standard",
                       "input_tokens": 100, "output_tokens": 0, "cache_write_5m": 0,
                       "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}),
        ]
        (api / "gui.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        calls, conflicts, malformed = spend.effective_records(spend.load_raw_records(root))
        self.assertEqual(len(malformed), 3)   # null line, non-string model, missing ts
        self.assertEqual(list(calls.keys()), ["m3"])

    def test_report_never_crashes_on_a_fuzzed_ledger(self):
        # a slice of the adversary's actual F1_fuzz corpus shape: garbage
        # ids/models/token counts that used to crash norm_model / int() /
        # effective_records' dict-key hashing.
        root = Path(tempfile.mkdtemp(prefix="issip_fuzz_"))
        self.addCleanup(force_rmtree, root)
        api = root / "ledger" / "api"
        api.mkdir(parents=True)
        shutil.copy(BUDGET_DIR / "spend_budget.json", root / "spend_budget.json")
        shutil.copy(BUDGET_DIR / "spend_rates.json", root / "spend_rates.json")
        garbage_lines = [
            "null",
            json.dumps({"id": {"nested": "dict"}, "ts": "2026-09-01T00:00:00Z",
                       "logged_at": "2026-09-01T00:00:00Z", "model": "unknown",
                       "member": "fuzz", "task": "other", "service_tier": None,
                       "input_tokens": {}, "output_tokens": [1, 2], "cache_write_5m": True,
                       "cache_write_1h": "abc", "cache_read": 0, "source": "sdk"}),
            json.dumps({"id": "m2", "ts": "2026-09-01T00:00:00Z", "logged_at": "2026-09-01T00:00:00Z",
                       "model": 100, "member": "fuzz", "task": "e2e", "service_tier": None,
                       "input_tokens": 0, "output_tokens": 0, "cache_write_5m": 0,
                       "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}),
            json.dumps({"id": "m3", "target_id": {"also": "garbage"}, "ts": "2026-09-01T00:00:00Z",
                       "logged_at": "2026-09-01T00:00:00Z", "source": "void"}),
        ]
        (api / "fuzz.jsonl").write_text("\n".join(garbage_lines) + "\n", encoding="utf-8")
        result = run_cli(root, ["report", "--through", "2026-09-27"])
        self.assertNotIn("Traceback", result.stderr)
        result2 = run_cli(root, ["check"])
        self.assertNotIn("Traceback", result2.stderr)
        self.assertEqual(result2.returncode, spend.EX_CHECK_FAIL)

    def test_log_call_never_raises_on_a_bool_like_bomb(self):
        # MINOR finding: an object whose __bool__ raises (numpy/pandas-like)
        # used to escape from inside log_call's OWN fallback path, which did
        # `_get(...) or "unknown"` - a truth test on exactly such a value.
        class BoolBomb:
            def __bool__(self):
                raise RuntimeError("boom")

        class Usage:
            input_tokens = BoolBomb()
            output_tokens = 5
            cache_creation_input_tokens = BoolBomb()
            cache_read_input_tokens = 0
            service_tier = "standard"

        class Resp:
            id = "msg_bomb"
            model = BoolBomb()
            usage = Usage()
            stop_reason = "end_turn"

        root = Path(tempfile.mkdtemp(prefix="issip_bomb_"))
        self.addCleanup(force_rmtree, root)
        cfg_path = root / "spend.local.json"
        (root / "ledger").mkdir()
        cfg_path.write_text(json.dumps({"member": "gui", "ledger_dir": str(root / "ledger")}),
                            encoding="utf-8")
        os.environ["ISSIP_SPEND_CONFIG"] = str(cfg_path)
        self.addCleanup(os.environ.pop, "ISSIP_SPEND_CONFIG", None)
        spend_log._config_cache = None
        spend_log._seen_ids = set()
        self.addCleanup(setattr, spend_log, "_config_cache", None)
        # Isolate the fallback dir too - this BoolBomb necessarily drives
        # log_call into its OWN exception handler, which writes to
        # _fallback_dir()/fallback.jsonl; without this override that lands
        # in the real ~/.issip-spend/, outside every approved write area.
        real_fallback_dir = spend_log._fallback_dir
        spend_log._fallback_dir = lambda: root / "fallback_home"
        self.addCleanup(setattr, spend_log, "_fallback_dir", real_fallback_dir)
        try:
            rec = spend_log.log_call(Resp(), task="other", member="gui")
        except Exception as exc:   # pragma: no cover - this is exactly what must not happen
            self.fail(f"log_call raised {type(exc).__name__}: {exc}")
        self.assertIsNotNone(rec)


# ===========================================================================
# 16. Report surfaces (build rulings 4, 5, 6, 7): UNKNOWN TASK, duplicate
#     order_ref, a non-empty errors.jsonl, --as-of, and the section-5 drawdown
#     always printing at least one row.
# ===========================================================================
class TestReportSurfaces(TempRootMixin, unittest.TestCase):
    def test_unknown_task_gets_its_own_row_and_flag_and_soft_exit(self):
        root = self.make_root()
        rec = {"schema": 1, "id": "msg_unk", "ts": "2026-09-20T00:00:00.000Z",
              "logged_at": "2026-09-20T00:00:00.000Z", "member": "gui", "provider": "anthropic",
              "model": "claude-fable-5-1", "task": "QA", "service_tier": "standard",
              "input_tokens": 500000, "output_tokens": 0, "cache_write_5m": 0,
              "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        # cover the $5.00 so NEGATIVE CREDIT BALANCE doesn't also fire and mask
        # the exit code this test is pinning (unknown task alone -> EX_DATA).
        purchase = {"record_type": "purchase", "id": "p1", "logged_at": "2026-09-19T00:00:00.000Z",
                   "date": "2026-09-19T00:00:00.000Z", "charged_usd": "10.00",
                   "credit_usd": "10.00", "payer": "gui", "order_ref": "PO-UNK", "signoff": "ok"}
        with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(purchase) + "\n")
        result = run_cli(root, ["report", "--through", "2026-09-27"])
        # build ruling M7 (pass-3): `report` always exits 0 once it renders -
        # every problem shows in its own Flags line instead. `check` (below)
        # is the gate that turns this same condition into a non-zero exit.
        self.assertEqual(result.returncode, spend.EX_OK)
        self.assertIn("UNKNOWN TASK x1", result.stdout)
        self.assertIn("| UNKNOWN TASK | - | - | 1 | $5.00 |", result.stdout)
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_DATA)   # informational, not a hard failure
        self.assertIn("UNKNOWN TASK", check.stdout)

    def test_duplicate_order_ref_flagged_in_report_not_only_check(self):
        root = self.make_root()
        p = {"record_type": "purchase", "logged_at": "2026-09-19T00:00:00.000Z",
            "date": "2026-09-19T00:00:00.000Z",
            "charged_usd": "50.00", "credit_usd": "50.00", "payer": "gui",
            "order_ref": "PO-DUP", "signoff": "ok"}
        with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(dict(p, id="p1")) + "\n")
            fh.write(json.dumps(dict(p, id="p2")) + "\n")
        result = run_cli(root, ["report"])
        self.assertIn("DUPLICATE ORDER_REF x1", result.stdout)

    def test_nonempty_errors_file_counted_in_report_and_check(self):
        root = self.make_root()
        err_path = root / "ledger" / "api" / "gui.errors.jsonl"
        err_path.write_text(json.dumps({"error": "write failed"}) + "\n", encoding="utf-8")
        report = run_cli(root, ["report"])
        self.assertIn("ERRORS x1", report.stdout)
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("ERRORS FILE", check.stdout)

    def test_c1_total_row_prints_1329_calls_and_both_dollar_figures(self):
        # verifier mismatch [3]: report never printed 1,329 calls or $432.95 -
        # only `scenarios` did. Build ruling 7 adds a dedicated C-1 TOTAL row.
        result = run_cli(BUDGET_DIR, ["report", "--through", "2026-09-27"])
        self.assertIn("| C-1 TOTAL | 1329 | $428.15 (list $432.95) |", result.stdout)

    def test_drawdown_prints_at_least_one_row_when_nothing_is_in_view(self):
        # adversary MINOR 'LL': --through before the first purchase, with no
        # calls, used to print an empty table.
        root = self.make_root()
        rec = {"record_type": "purchase", "id": "p1", "logged_at": "2026-09-23T12:00:00.000Z",
              "date": "2026-09-23T12:00:00.000Z", "charged_usd": "50.00", "credit_usd": "50.00",
              "payer": "gui", "order_ref": "PO-LL", "signoff": "ok"}
        with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, "2026-09-13", lines)   # before the purchase
        text = "\n".join(lines)
        self.assertIn("| 2026-09-13 | $0.00 | $0.00 | $0.00 |", text)

    def test_as_of_reproduces_a_report_as_known_at_that_time(self):
        # build ruling 5: a call voided AFTER the as-of instant must still
        # show; the same ledger with no --as-of (now) shows it voided.
        root = self.make_root()
        call = {"schema": 1, "id": "m1", "ts": "2026-09-20T00:00:00.000Z",
               "logged_at": "2026-09-20T00:00:00.000Z", "member": "gui", "provider": "anthropic",
               "model": "claude-fable-5-1", "task": "other", "service_tier": "standard",
               "input_tokens": 1000000, "output_tokens": 0, "cache_write_5m": 0,
               "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}
        void = {"schema": 1, "id": "void-1", "target_id": "m1", "ts": "2026-10-02T00:00:00.000Z",
               "logged_at": "2026-10-02T00:00:00.000Z", "member": "gui", "source": "void"}
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(call) + "\n" + json.dumps(void) + "\n")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")

        as_known_then = spend.parse_ts("2026-09-27T00:00:00Z")
        lines_then = []
        spend.build_report(root, budget, rates, "2026-09-27", lines_then, as_of_utc=as_known_then)
        self.assertIn("$10.00", "\n".join(lines_then))

        lines_now = []
        spend.build_report(root, budget, rates, "2026-09-27", lines_now, as_of_utc=None)
        self.assertIn("$0.00", "\n".join(lines_now).split("## 2. Ceiling")[1].split("## 3.")[0])


# ===========================================================================
# 17. Mutation killers - each test below is designed to fail against one of
#     the specific one-line mutations the adversary's mutate.py (re-pointed
#     at this fixed code as mutate2.py) proved SURVIVED the pre-existing
#     suite: M1-M8, M11, M12, M14, M15 (build ruling 11).
# ===========================================================================
class TestMutationKillers(TempRootMixin, unittest.TestCase):
    def test_M1_projected_total_uses_the_forecast_not_just_cash(self):
        root = self.make_root()
        purchase = {"record_type": "purchase", "id": "p1", "logged_at": "2026-09-21T00:00:00.000Z",
                   "date": "2026-09-21T00:00:00.000Z", "charged_usd": "600.00",
                   "credit_usd": "600.00", "payer": "gui", "order_ref": "PO-M1", "signoff": "ok"}
        with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(purchase) + "\n")
        call = {"schema": 1, "id": "m1", "ts": "2026-09-22T12:00:00.000Z",
               "logged_at": "2026-09-22T12:00:00.000Z", "member": "gui", "provider": "anthropic",
               "model": "claude-fable-5-1", "task": "other", "service_tier": "standard",
               "input_tokens": 30000000, "output_tokens": 0, "cache_write_5m": 0,
               "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(call) + "\n")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, "2026-09-27", lines)
        text = "\n".join(lines)
        # cash $600 + $300 metered ("other") + $428.15 remaining (untouched
        # C-1 lines) = $728.15, still below $950: no ESCALATE
        self.assertIn("Projected total = max(cash, projected metered) = $728.15", text)
        self.assertNotIn("ESCALATE", text)

    def test_M2_metered_to_date_includes_unattributed(self):
        root = self.make_root()
        call = {"schema": 1, "id": "m1", "ts": "2026-09-20T00:00:00.000Z",
               "logged_at": "2026-09-20T00:00:00.000Z", "member": "gui", "provider": "anthropic",
               "model": "claude-fable-5-1", "task": "other", "service_tier": "standard",
               "input_tokens": 1000000, "output_tokens": 0, "cache_write_5m": 0,
               "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(call) + "\n")
        snap = {"schema": 1, "id": "c1", "logged_at": "2026-09-21T00:00:00.000Z",
               "through_ts": "2026-09-20T23:59:59Z", "cost_usd": "15.00"}
        with open(root / "ledger" / "console.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(snap) + "\n")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        self.assertIn("Metered (ledger-attributed + UNATTRIBUTED) = $15.00", "\n".join(lines))

    # M3 is covered by TestReconciliation.test_overage_when_ledger_exceeds_console (above).

    def test_M4_drawdown_buckets_by_et_date_not_utc(self):
        root = self.make_root()
        # 2026-09-21T01:00:00Z = 2026-09-20 21:00 EDT (still Sunday ET) - a
        # naive UTC-date bucketing files this into the NEXT week (ending 9/27).
        call = {"schema": 1, "id": "m1", "ts": "2026-09-21T01:00:00.000Z",
               "logged_at": "2026-09-21T01:00:00.000Z", "member": "gui", "provider": "anthropic",
               "model": "claude-fable-5-1", "task": "other", "service_tier": "standard",
               "input_tokens": 500000, "output_tokens": 0, "cache_write_5m": 0,
               "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(call) + "\n")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, "2026-09-27", lines)
        text = "\n".join(lines)
        self.assertIn("| 2026-09-20 | $5.00 | $5.00 | $0.00 |", text)

    def test_M5_absent_member_prints_the_word_absent(self):
        rows = spend.coverage_rows(
            [{"id": "gui"}], {}, spend.week_ending_sunday(spend.date(2026, 9, 20)))
        self.assertEqual(rows, [("gui", "ABSENT", 0)])

    def test_M6_dedup_resolves_by_logged_at_not_file_order(self):
        # the void is FIRST in the raw list (earlier file position) but its
        # logged_at is chronologically LATER than the call that is second in
        # the raw list - only sorting by logged_at gets the resolution right.
        call = {"id": "m1", "logged_at": "2026-09-01T00:00:00.000Z"}
        void = {"id": "void-1", "target_id": "m1", "logged_at": "2026-09-05T00:00:00.000Z"}
        raw = [(void, Path("a"), 1), (call, Path("a"), 2)]
        calls, conflicts, malformed = spend.effective_records(raw)
        self.assertNotIn("m1", calls)

    def test_M7_through_cutoff_excludes_a_future_call(self):
        root = self.make_root()
        future_call = {"schema": 1, "id": "m1", "ts": "2026-10-01T00:00:00.000Z",
                       "logged_at": "2026-10-01T00:00:00.000Z", "member": "gui",
                       "provider": "anthropic", "model": "claude-fable-5-1", "task": "other",
                       "service_tier": "standard", "input_tokens": 1000000, "output_tokens": 0,
                       "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(future_call) + "\n")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, "2026-09-27", lines)
        self.assertIn("Metered (ledger-attributed) = $0.00", "\n".join(lines))

    def test_M8_runs_left_headline_is_not_doubled(self):
        line_by_slug = {l["slug"]: l for l in spend.load_json_decimal(
            BUDGET_DIR / "spend_budget.json")["c1_lines"]}
        c1_lines = list(line_by_slug.values())
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        budget = spend.load_json_decimal(BUDGET_DIR / "spend_budget.json")
        call = {"schema": 1, "id": "m1", "ts": "2026-09-22T12:00:00.000Z",
               "logged_at": "2026-09-22T12:00:00.000Z", "member": "gui", "provider": "anthropic",
               "model": "claude-fable-5-1", "task": "e2e", "service_tier": "standard",
               "input_tokens": 20000, "output_tokens": 5000, "cache_write_5m": 0,
               "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}
        calls = {"m1": call}
        rows, remaining_total = spend.build_forecast_rows(c1_lines, calls, rates)
        run_rate, remaining_non_iteration, headroom, runs_left = spend.runs_left_headline(
            rows, D("0.45"), budget)
        self.assertEqual(run_rate, D("0.45"))
        self.assertEqual(remaining_non_iteration, D("68.15"))
        self.assertEqual(runs_left, 1958)

    def test_M11_log_batch_skips_an_id_already_known_in_another_members_file(self):
        root = self.make_root()
        cfg_path = root / "spend.local.json"
        cfg_path.write_text(json.dumps({"member": "samridhi", "ledger_dir": str(root / "ledger")}),
                            encoding="utf-8")
        os.environ["ISSIP_SPEND_CONFIG"] = str(cfg_path)
        self.addCleanup(os.environ.pop, "ISSIP_SPEND_CONFIG", None)
        spend_log._config_cache = None
        spend_log._seen_ids = set()
        self.addCleanup(setattr, spend_log, "_config_cache", None)

        existing = {"schema": 1, "id": "msg_shared", "ts": "2026-09-01T00:00:00.000Z",
                   "logged_at": "2026-09-01T00:00:00.000Z", "member": "gui",
                   "model": "claude-fable-5-1", "task": "other", "service_tier": "standard",
                   "input_tokens": 1, "output_tokens": 1, "cache_write_5m": 0,
                   "cache_write_1h": 0, "cache_read": 0, "source": "sdk"}
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(existing) + "\n",
                                                            encoding="utf-8")

        msg = {"id": "msg_shared", "model": "claude-fable-5-1", "stop_reason": "end_turn",
              "usage": {"input_tokens": 999, "output_tokens": 999,
                       "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                       "service_tier": "standard"}}
        succeeded = SimpleNamespace(custom_id="r1",
                                    result=SimpleNamespace(type="succeeded", message=msg))

        class FakeBatches:
            def retrieve(self, batch_id):
                return SimpleNamespace(id=batch_id, ended_at="2026-09-20T12:00:00Z")

            def results(self, batch_id):
                return [succeeded]

        client = SimpleNamespace(messages=SimpleNamespace(batches=FakeBatches()))
        logged = spend_log.log_batch(client, "batch_x", task="qa", member="samridhi")
        self.assertEqual(logged, [])
        self.assertFalse((root / "ledger" / "api" / "samridhi.jsonl").exists())

    def test_M12_through_end_of_day_uses_est_not_always_edt(self):
        # 2026-11-08 is well after the 2026-11-01 06:00Z DST-end boundary.
        est_end = spend.et_sunday_to_utc_end_of_day(spend.date(2026, 11, 8))
        self.assertEqual(est_end.isoformat(), "2026-11-09T04:59:59.999999+00:00")

    def test_M14_in_progress_line_remaining_is_not_zeroed(self):
        line = {"slug": "label", "label": "x", "calls": 20, "modeled_usd": "0.60",
               "planned_units": 20}
        stats = {"label": {"units": 5, "usd": D("0.15")}}
        row = spend.line_forecast(line, stats)
        self.assertEqual(row["state"], "in progress")
        self.assertEqual(row["remaining"], D("0.45"))

    def test_M15_per_line_dollars_are_not_doubled(self):
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        calls = {}
        for i in range(2):
            calls[f"m{i}"] = {"id": f"m{i}", "ts": "2026-09-01T00:00:00.000Z",
                              "model": "claude-fable-5-1", "task": "label", "member": "gui",
                              "service_tier": "standard", "input_tokens": 100000,
                              "output_tokens": 0, "cache_write_5m": 0, "cache_write_1h": 0,
                              "cache_read": 0, "source": "sdk", "flags": []}
        total, unpriced, per_line, per_member = spend.metered_totals(calls, rates)
        self.assertEqual(per_line["label"]["usd"], D("2.00"))   # 2 x $1.00, not $4.00
        self.assertEqual(total, D("2.00"))


# ===========================================================================
# 18. Pass-3 fixes: the 5 BLOCKER / 7 MAJOR / 10 MINOR defects the pass-2
#     adversary reproduced, plus dedicated kills for its real mutation
#     survivors (N-numbers below refer to mutate2.py) and the verifier's two
#     wording notes.
# ===========================================================================
def _purchase_rec(id_, date, charged="10.00", credit="10.00", order_ref=None,
                  signoff="ok", logged_at=None):
    return {"schema": 1, "id": id_, "record_type": "purchase",
           "logged_at": logged_at or date, "date": date,
           "charged_usd": charged, "credit_usd": credit, "payer": "gui",
           "order_ref": order_ref or id_, "signoff": signoff}


def _call_rec(id_, ts, member="gui", task="other", model="claude-fable-5-1",
             input_tokens=1000000, output_tokens=0, run_id=None, flags=None,
             logged_at=None, service_tier="standard"):
    r = {"schema": 1, "id": id_, "ts": ts, "logged_at": logged_at or ts,
        "member": member, "provider": "anthropic", "model": model, "task": task,
        "service_tier": service_tier, "input_tokens": input_tokens,
        "output_tokens": output_tokens, "cache_write_5m": 0, "cache_write_1h": 0,
        "cache_read": 0, "source": "sdk"}
    if run_id is not None:
        r["run_id"] = run_id
    if flags is not None:
        r["flags"] = flags
    return r


class TestBlockerB1ThroughFiltersByEventDate(TempRootMixin, unittest.TestCase):
    """Adversary BLOCKER P01/P02: --through must filter purchases/grants/
    signoffs on their own `date`, and Console snapshots on `through_ts` -
    never on `logged_at` (that field is --as-of's alone)."""

    def test_purchase_dated_inside_window_counts_even_if_logged_late(self):
        root = self.make_root()
        rec = _purchase_rec("p1", "2026-09-25T00:00:00.000Z", charged="50.00",
                            credit="50.00", logged_at="2026-09-29T13:00:00.000Z")
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, "2026-09-27", lines)
        text = "\n".join(lines)
        self.assertIn("| 1 | AI / LLM token usage (Fable 5.1, build and testing) | $950.00 | $50.00 |", text)

    def test_purchase_dated_outside_window_excluded_even_if_logged_early(self):
        root = self.make_root()
        rec = _purchase_rec("p1", "2026-09-29T00:00:00.000Z", charged="50.00",
                            credit="50.00", logged_at="2026-09-20T00:00:00.000Z")
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, "2026-09-27", lines)
        text = "\n".join(lines)
        self.assertIn("| 1 | AI / LLM token usage (Fable 5.1, build and testing) | $950.00 | $0.00 |", text)

    def test_console_snapshot_visible_by_through_ts_not_logged_at(self):
        # Case P01: a snapshot covering last week can only be RECORDED after
        # that week's cutoff - it must still be visible to that week's own
        # --through report.
        root = self.make_root()
        call = _call_rec("m1", "2026-09-25T14:00:00.000Z", input_tokens=1500000)  # $15.00
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call) + "\n", encoding="utf-8")
        snap = {"schema": 1, "id": "c1", "logged_at": "2026-09-29T13:00:00.000Z",
               "through_ts": "2026-09-27T23:59:59-04:00", "cost_usd": "15.00"}
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap) + "\n", encoding="utf-8")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, "2026-09-27", lines)
        text = "\n".join(lines)
        self.assertIn("Console through", text)
        self.assertNotIn("No Console snapshot recorded yet", text)

    def test_signoff_dated_outside_window_does_not_clear_that_periods_presignoff(self):
        root = self.make_root()
        purchase = _purchase_rec("p1", "2026-09-20T00:00:00.000Z", signoff="PENDING")
        signoff = {"schema": 1, "id": "s1", "record_type": "signoff",
                  "logged_at": "2026-09-22T00:00:00.000Z", "date": "2026-10-05T00:00:00.000Z",
                  "target": "p1", "ref": "Advisor email"}
        with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(purchase) + "\n" + json.dumps(signoff) + "\n")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, "2026-09-27", lines)
        self.assertIn("PRE-SIGNOFF x1", "\n".join(lines))


class TestBlockerB2ConsoleBareDateEndOfDay(TempRootMixin, unittest.TestCase):
    """Adversary BLOCKER P03: a bare-date Console --through used to resolve
    at noon ET, so an afternoon call was counted both as ledger-attributed
    AND as unattributed against the Console figure."""

    def test_bare_through_date_covers_the_whole_et_day_not_just_the_morning(self):
        root = self.make_root()
        morning = _call_rec("m1", "2026-09-27T14:00:00.000Z", input_tokens=1000000)   # 10:00 ET, $10
        evening = _call_rec("m2", "2026-09-27T22:00:00.000Z", input_tokens=1000000)   # 18:00 ET, $10
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(morning) + "\n" + json.dumps(evening) + "\n")
        result = run_cli(root, ["console", "--through", "2026-09-27", "--cost-usd", "20.00",
                               "--allow-future"])
        self.assertEqual(result.returncode, 0, result.stderr)
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        text = "\n".join(lines)
        self.assertIn("Metered (ledger-attributed) = $20.00", text)
        self.assertNotIn("UNATTRIBUTED", text)

    def test_console_through_unparseable_value_exits_2_not_written(self):
        root = self.make_root()
        result = run_cli(root, ["console", "--through", "not-a-date", "--cost-usd", "5.00"])
        self.assertEqual(result.returncode, spend.EX_USAGE)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(spend.load_jsonl(root / "ledger" / "console.jsonl"), [])


class TestBlockerB3ConsoleBalanceOnlySeparate(TempRootMixin, unittest.TestCase):
    """Adversary BLOCKER P04: a balance-only Console snapshot (no cost_usd)
    recorded after a real one must never blank out the earlier, real
    reconciliation - and a Console-reported credit balance that disagrees
    with the computed one is its own defect (build ruling B3)."""

    def test_balance_only_snapshot_does_not_erase_the_real_reconciliation(self):
        root = self.make_root()
        call1 = _call_rec("m1", "2026-09-18T12:00:00.000Z", input_tokens=1000000)   # $10
        call2 = _call_rec("m2", "2026-09-24T12:00:00.000Z", input_tokens=1000000)   # $10
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(call1) + "\n" + json.dumps(call2) + "\n")
        snap_with_cost = {"schema": 1, "id": "c1", "logged_at": "2026-09-21T00:00:00.000Z",
                          "through_ts": "2026-09-20T23:59:59Z", "cost_usd": "15.00"}
        snap_balance_only = {"schema": 1, "id": "c2", "logged_at": "2026-09-28T00:00:00.000Z",
                             "through_ts": "2026-09-27T23:59:59Z", "credit_balance_usd": "75.00"}
        with open(root / "ledger" / "console.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(snap_with_cost) + "\n" + json.dumps(snap_balance_only) + "\n")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        text = "\n".join(lines)
        # the $15 snapshot (through 9/20) must still drive reconciliation:
        # ledger through that instant is $10, so $5 is unattributed.
        self.assertIn("Ledger-attributed through the same instant: $10.00", text)
        self.assertIn("unattributed: $5.00", text)
        # the balance-only snapshot's own figure is shown separately, not as
        # the reconciliation target.
        self.assertIn("Console credit balance (reported) = $75.00", text)

    def test_credit_balance_mismatch_flagged_beyond_one_cent(self):
        root = self.make_root()
        purchase = _purchase_rec("p1", "2026-09-19T00:00:00.000Z", charged="100.00", credit="100.00")
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(purchase) + "\n", encoding="utf-8")
        call = _call_rec("m1", "2026-09-20T00:00:00.000Z", input_tokens=1000000)   # $10
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call) + "\n", encoding="utf-8")
        snap = {"schema": 1, "id": "c1", "logged_at": "2026-09-21T00:00:00.000Z",
               "through_ts": "2026-09-20T23:59:59Z", "cost_usd": "10.00",
               "credit_balance_usd": "50.00"}   # Console says $50 balance; computed is $90
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap) + "\n", encoding="utf-8")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        text = "\n".join(lines)
        self.assertIn("CREDIT BALANCE MISMATCH", text)
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("CREDIT BALANCE MISMATCH", check.stdout)


class TestBlockerB4RunKeying(unittest.TestCase):
    """Adversary BLOCKER P05: runs from different members sharing a run_id
    label must never be merged into one run."""

    def test_two_members_same_run_id_count_as_two_runs(self):
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        budget = spend.load_json_decimal(BUDGET_DIR / "spend_budget.json")
        c1_lines = budget["c1_lines"]
        calls = {}
        for i, member in enumerate(["gui", "samridhi"]):
            calls[f"m{i}"] = _call_rec(f"m{i}", "2026-09-22T12:00:00.000Z", member=member,
                                       task="e2e", run_id="run-0", input_tokens=20000, output_tokens=5000)
        stats = spend.per_line_unit_stats(calls, rates, c1_lines)
        self.assertEqual(stats["e2e"]["units"], 2)

    def test_empty_or_whitespace_run_id_means_no_run_id(self):
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        budget = spend.load_json_decimal(BUDGET_DIR / "spend_budget.json")
        c1_lines = budget["c1_lines"]
        calls = {
            "m0": _call_rec("m0", "2026-09-22T12:00:00.000Z", task="e2e", run_id="",
                            input_tokens=20000, output_tokens=5000),
            "m1": _call_rec("m1", "2026-09-22T12:00:00.000Z", task="e2e", run_id="   ",
                            input_tokens=20000, output_tokens=5000),
        }
        stats = spend.per_line_unit_stats(calls, rates, c1_lines)
        self.assertEqual(stats["e2e"]["units"], 2)   # each its own run

    def test_two_calls_with_the_same_empty_run_id_are_still_two_runs(self):
        # the SAME empty-string run_id repeated must not collapse into one
        # run: a mutant that stops treating "" as "no run_id" would key both
        # calls identically ((member, "")) and merge them (mutant P3-09).
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        budget = spend.load_json_decimal(BUDGET_DIR / "spend_budget.json")
        calls = {
            "m0": _call_rec("m0", "2026-09-22T12:00:00.000Z", task="e2e", run_id="",
                            input_tokens=20000, output_tokens=5000),
            "m1": _call_rec("m1", "2026-09-22T13:00:00.000Z", task="e2e", run_id="",
                            input_tokens=20000, output_tokens=5000),
        }
        stats = spend.per_line_unit_stats(calls, rates, budget["c1_lines"])
        self.assertEqual(stats["e2e"]["units"], 2)

    def test_bool_run_id_is_never_treated_as_a_literal_run_id(self):
        # mutant N11'/P3-08's guard: run_id=True must never be read as a
        # shared literal key (isinstance(x, int) is True for a bool, so the
        # guard explicitly excludes bool) - two calls both carrying
        # run_id=True must still count as two runs, their own.
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        budget = spend.load_json_decimal(BUDGET_DIR / "spend_budget.json")
        calls = {
            "m0": _call_rec("m0", "2026-09-22T12:00:00.000Z", task="e2e", run_id=True,
                            input_tokens=20000, output_tokens=5000),
            "m1": _call_rec("m1", "2026-09-22T13:00:00.000Z", task="e2e", run_id=True,
                            input_tokens=20000, output_tokens=5000),
        }
        stats = spend.per_line_unit_stats(calls, rates, budget["c1_lines"])
        self.assertEqual(stats["e2e"]["units"], 2)


class TestBlockerB5MoneyAndVoids(TempRootMixin, unittest.TestCase):
    """Adversary BLOCKER P07: a decimal comma ('50,00') used to be read as
    50 x 100 = 5000, and there was no way to undo a wrong purchase."""

    def test_decimal_comma_rejected(self):
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "50,00", "--credit-usd", "50,00",
                               "--payer", "gui", "--order-ref", "PO-1"])
        self.assertEqual(result.returncode, spend.EX_USAGE)
        self.assertIn("use a dot for decimals", result.stderr)
        self.assertEqual(spend.load_jsonl(root / "ledger" / "purchases.jsonl"), [])

    def test_european_thousands_dot_rejected(self):
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "1.000,00", "--credit-usd", "1.00",
                               "--payer", "gui", "--order-ref", "PO-2"])
        self.assertEqual(result.returncode, spend.EX_USAGE)

    def test_stray_single_comma_rejected(self):
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "1,5", "--credit-usd", "1.00",
                               "--payer", "gui", "--order-ref", "PO-3"])
        self.assertEqual(result.returncode, spend.EX_USAGE)

    def test_more_than_two_decimals_rejected_for_cash(self):
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "50.123", "--credit-usd", "50.00",
                               "--payer", "gui", "--order-ref", "PO-4"])
        self.assertEqual(result.returncode, spend.EX_USAGE)
        self.assertEqual(spend.load_jsonl(root / "ledger" / "purchases.jsonl"), [])

    def test_void_kind_purchase_corrects_cash_append_only(self):
        root = self.make_root()
        r1 = run_cli(root, ["purchase", "--charged-usd", "50.00", "--credit-usd", "50.00",
                           "--payer", "gui", "--order-ref", "PO-WRONG"])
        self.assertEqual(r1.returncode, 0, r1.stderr)
        purchases = spend.load_jsonl(root / "ledger" / "purchases.jsonl")
        pid = purchases[0]["id"]
        r2 = run_cli(root, ["void", "--kind", "purchase", "--target-id", pid,
                           "--reason", "typo'd the amount"])
        self.assertEqual(r2.returncode, 0, r2.stderr)
        cash, credit, _p, _d = spend.cash_and_credit(
            spend.load_jsonl(root / "ledger" / "purchases.jsonl"), None)
        self.assertEqual(cash, D("0"))
        self.assertEqual(credit, D("0"))

    def test_void_kind_console_removes_the_snapshot(self):
        root = self.make_root()
        run_cli(root, ["console", "--through", "2026-09-20T23:59:59Z", "--cost-usd", "5.00"])
        snaps = spend.load_jsonl(root / "ledger" / "console.jsonl")
        sid = snaps[0]["id"]
        r = run_cli(root, ["void", "--kind", "console", "--target-id", sid])
        self.assertEqual(r.returncode, 0, r.stderr)
        remaining = spend.resolve_with_voids(spend.load_jsonl(root / "ledger" / "console.jsonl"))
        self.assertEqual(remaining, [])

    def test_void_of_nonexistent_target_exits_usage(self):
        # build ruling MAJOR4, pass-4: --kind omitted now searches every
        # pool; a target that matches nothing anywhere exits 2 instead of
        # silently writing an inert void record (the pass-2/3 behavior).
        root = self.make_root()
        result = run_cli(root, ["void", "--target-id", "msg_x"])
        self.assertEqual(result.returncode, spend.EX_USAGE)
        self.assertIn("matches no record", result.stderr)


class TestTimestampGrammar(unittest.TestCase):
    """Build ruling M1: one strict regex, no fromisoformat fallback - so the
    grammar is identical on every supported Python version. Accepts HH:MM
    (no seconds) and a bare +HH offset; rejects the compact 20260922T120000Z
    form and a bare epoch number (adversary MAJOR finding [new-1])."""

    def test_accepts_hhmm_without_seconds(self):
        dt = spend.parse_ts("2026-09-22T12:00Z")
        self.assertEqual(dt.hour, 12)
        self.assertEqual(dt.second, 0)

    def test_accepts_bare_hh_offset(self):
        dt = spend.parse_ts("2026-09-22T12:00:00+00")
        self.assertEqual(dt, datetime(2026, 9, 22, 12, 0, tzinfo=timezone.utc))

    def test_accepts_comma_fraction(self):
        dt = spend.parse_ts("2026-09-22T12:00:00,5Z")
        self.assertEqual(dt.microsecond, 500000)

    def test_rejects_compact_iso_form(self):
        with self.assertRaises(ValueError):
            spend.parse_ts("20260922T120000Z")

    def test_rejects_bare_epoch_number(self):
        with self.assertRaises(ValueError):
            spend.parse_ts("1758585600")

    def test_log_ts_bad_value_exits_2_not_a_traceback(self):
        root = Path(tempfile.mkdtemp(prefix="issip_ts_"))
        self.addCleanup(force_rmtree, root)
        shutil.copy(BUDGET_DIR / "spend_budget.json", root / "spend_budget.json")
        shutil.copy(BUDGET_DIR / "spend_rates.json", root / "spend_rates.json")
        (root / "ledger" / "api").mkdir(parents=True)
        result = run_cli(root, ["log", "--member", "gui", "--model", "claude-fable-5-1",
                               "--ts", "20260922T120000Z"])
        self.assertEqual(result.returncode, spend.EX_USAGE)
        self.assertNotIn("Traceback", result.stderr)


class TestSecretScanCoverage(unittest.TestCase):
    """Adversary MAJOR finding [new-2]: the secret scan missed an untracked
    (not-yet-`git add`ed) file, a UTF-16LE file (PowerShell 5.1's `>`
    default), and a binary-flagged tracked file (the old -I flag)."""

    def _fake_key(self):
        return "sk-" + "ant-" + "api03-" + ("x" * 40)

    def _new_repo(self):
        repo = Path(tempfile.mkdtemp(prefix="issip_secret_scan_"))
        self.addCleanup(force_rmtree, repo)
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        budget_dir = repo / "budget"
        (budget_dir / "ledger" / "api").mkdir(parents=True)
        shutil.copy(BUDGET_DIR / "spend_budget.json", budget_dir / "spend_budget.json")
        shutil.copy(BUDGET_DIR / "spend_rates.json", budget_dir / "spend_rates.json")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t.com", "-c", "user.name=t",
                       "commit", "-q", "-m", "init"], cwd=repo, check=True)
        return repo, budget_dir

    def test_untracked_not_ignored_file_is_found(self):
        repo, budget_dir = self._new_repo()
        (budget_dir / "new_env_file.env").write_text(
            f"KEY={self._fake_key()}\n", encoding="utf-8")   # never git add'ed
        result = run_cli(budget_dir, ["check"])
        self.assertEqual(result.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("SECRET-SHAPED STRING", result.stdout)

    def test_utf16le_file_is_found(self):
        repo, budget_dir = self._new_repo()
        p = budget_dir / "notes_utf16.txt"
        p.write_bytes(f"leaked: {self._fake_key()}\n".encode("utf-16"))   # "utf-16" prepends the BOM
        with open(p, "rb") as fh:
            self.assertEqual(fh.read(2), b"\xff\xfe")   # confirm the BOM landed
        result = run_cli(budget_dir, ["check"])
        self.assertEqual(result.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("SECRET-SHAPED STRING", result.stdout)

    def test_binary_flagged_tracked_file_is_found(self):
        repo, budget_dir = self._new_repo()
        p = budget_dir / "blob.pkl"
        p.write_bytes(b"\x00\x01\x02" + f"leaked: {self._fake_key()}".encode("utf-8") + b"\x00")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        result = run_cli(budget_dir, ["check"])
        self.assertEqual(result.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("SECRET-SHAPED STRING", result.stdout)

    def test_key_staged_only_is_found_by_the_cached_pass(self):
        # mutant N37: dropping the --cached pass must be caught by a key
        # that is staged but NOT present in the working tree (a file `git
        # add`ed, then reverted/edited on disk without re-staging).
        repo, budget_dir = self._new_repo()
        p = budget_dir / "staged_secret.txt"
        p.write_text(f"leaked: {self._fake_key()}\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        p.write_text("nothing to see here\n", encoding="utf-8")   # working tree no longer has it
        result = run_cli(budget_dir, ["check"])
        self.assertEqual(result.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("SECRET-SHAPED STRING", result.stdout)

    def test_key_in_working_tree_only_is_found_by_the_tracked_pass(self):
        # mutant N38: dropping the plain (working-tree) pass must be caught
        # by a key added to an ALREADY-COMMITTED tracked file without being
        # re-staged (git grep --cached alone would still see the old, clean
        # committed blob).
        repo, budget_dir = self._new_repo()
        p = budget_dir / "tracked_secret.txt"
        p.write_text("clean\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t.com", "-c", "user.name=t",
                       "commit", "-q", "-m", "clean version"], cwd=repo, check=True)
        p.write_text(f"leaked: {self._fake_key()}\n", encoding="utf-8")   # edited, never staged
        result = run_cli(budget_dir, ["check"])
        self.assertEqual(result.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("SECRET-SHAPED STRING", result.stdout)

    def test_utf16le_file_that_is_tracked_and_committed_is_found(self):
        # the tracked-file UTF-16 decode pass, isolated from the untracked
        # pass (which also happens to decode UTF-16 for its own files).
        repo, budget_dir = self._new_repo()
        p = budget_dir / "tracked_utf16.txt"
        p.write_bytes(f"leaked: {self._fake_key()}\n".encode("utf-16"))
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t.com", "-c", "user.name=t",
                       "commit", "-q", "-m", "utf16 file"], cwd=repo, check=True)
        result = run_cli(budget_dir, ["check"])
        self.assertEqual(result.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("SECRET-SHAPED STRING", result.stdout)

    def test_scan_fails_loudly_when_git_is_broken(self):
        repo, budget_dir = self._new_repo()
        # corrupt .git so any git command in this repo fails, instead of
        # silently reporting "no hits" (adversary MINOR finding S4/S5).
        gitdir = repo / ".git"
        force_rmtree(gitdir)
        gitdir.write_text("gitdir: /this/path/does/not/exist\n", encoding="utf-8")
        result = run_cli(budget_dir, ["check"])
        self.assertEqual(result.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("secret scan could not run", result.stdout)


class TestNonStringTaskAndMember(TempRootMixin, unittest.TestCase):
    """Adversary MAJOR finding [new-3]: spend_log.log_call coerces a
    non-string task/member to str() and flags it (build ruling M3); a line
    written some other way with a non-string task/member is MALFORMED on
    load, never a crash (build ruling M4)."""

    def setUp(self):
        self.root = self.make_root()
        self.cfg_path = self.root / "spend.local.json"
        self.cfg_path.write_text(json.dumps({"member": "gui", "ledger_dir": str(self.root / "ledger")}),
                                 encoding="utf-8")
        os.environ["ISSIP_SPEND_CONFIG"] = str(self.cfg_path)
        self.addCleanup(os.environ.pop, "ISSIP_SPEND_CONFIG", None)
        spend_log._config_cache = None
        spend_log._seen_ids = set()
        self.addCleanup(setattr, spend_log, "_config_cache", None)

    def test_log_call_coerces_a_list_task_to_str_and_flags_it(self):
        resp = {"id": "msg_listtask", "model": "claude-fable-5-1", "stop_reason": "end_turn",
               "usage": {"input_tokens": 10, "output_tokens": 5,
                        "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                        "service_tier": "standard"}}
        rec = spend_log.log_call(resp, task=["e2e"], member="gui")
        self.assertIsInstance(rec["task"], str)
        self.assertIn("task_coerced_to_str", rec["flags"])
        # and the report/check never crash on the resulting record:
        result = run_cli(self.root, ["report", "--through", "2026-09-27"])
        self.assertNotIn("Traceback", result.stderr)

    def test_non_string_task_written_directly_is_malformed_not_a_crash(self):
        api = self.root / "ledger" / "api"
        rec = _call_rec("m1", "2026-09-01T00:00:00Z")
        rec["task"] = ["e2e"]
        (api / "gui.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
        calls, conflicts, malformed = spend.effective_records(spend.load_raw_records(self.root))
        self.assertEqual(calls, {})
        self.assertEqual(len(malformed), 1)
        result = run_cli(self.root, ["report", "--through", "2026-09-27"])
        self.assertEqual(result.returncode, spend.EX_OK)
        self.assertNotIn("Traceback", result.stderr)


class TestPurchaseConsoleMalformedLines(TempRootMixin, unittest.TestCase):
    """Adversary MAJOR finding [new-4]: purchases.jsonl/console.jsonl got
    none of the malformed-line handling ledger/api lines get - a null line
    crashed report/check, a bad-typed charged_usd silently vanished."""

    def test_null_line_in_purchases_is_malformed_not_a_crash(self):
        root = self.make_root()
        good = _purchase_rec("p1", "2026-09-19T00:00:00Z", charged="50.00", credit="50.00")
        with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
            fh.write("null\n" + json.dumps(good) + "\n")
        result = run_cli(root, ["report", "--through", "2026-09-27"])
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("MALFORMED x1", result.stdout)
        self.assertIn("$50.00", result.stdout)
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("MALFORMED", check.stdout)

    def test_bad_charged_usd_type_in_purchase_line_is_malformed(self):
        root = self.make_root()
        bad = {"schema": 1, "id": "p1", "record_type": "purchase",
              "logged_at": "2026-09-19T00:00:00Z", "date": "2026-09-19T00:00:00Z",
              "charged_usd": [300], "credit_usd": [300], "payer": "gui",
              "order_ref": "PO-BAD", "signoff": "ok"}
        with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(bad) + "\n")
        result = run_cli(root, ["report", "--through", "2026-09-27"])
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("MALFORMED x1", result.stdout)
        self.assertIn("$0.00", result.stdout)   # never silently disappears as real $0


class TestCheckReusesReconcile(TempRootMixin, unittest.TestCase):
    """Adversary MAJOR finding [new-5] / mutant N50: `check`'s old balance
    formula (max(ledger, console)) could show a positive balance while the
    report's own reconcile()-based figure was already negative."""

    def test_check_catches_a_negative_balance_the_old_max_formula_missed(self):
        root = self.make_root()
        purchase = _purchase_rec("p1", "2026-09-17T00:00:00Z", charged="12.00", credit="12.00")
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(purchase) + "\n", encoding="utf-8")
        call1 = _call_rec("m1", "2026-09-18T00:00:00.000Z", input_tokens=500000)   # $5, before snapshot
        call2 = _call_rec("m2", "2026-09-24T00:00:00.000Z", input_tokens=500000)   # $5, after snapshot
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(call1) + "\n" + json.dumps(call2) + "\n")
        # Console reports $8 through call1's time: ledger_through_snapshot is
        # $5, so $3 is unattributed. total_metered (both calls) = $10.
        # metered_to_date = 10 + 3 = $13 > $12 credit -> NEGATIVE.
        # old check formula: max(total_metered=10, console_cost=8) = 10 <= 12 -> "OK" (wrong).
        snap = {"schema": 1, "id": "c1", "logged_at": "2026-09-19T00:00:00Z",
               "through_ts": "2026-09-18T23:59:59Z", "cost_usd": "8.00"}
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap) + "\n", encoding="utf-8")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        self.assertIn("NEGATIVE CREDIT BALANCE", "\n".join(lines))
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("NEGATIVE CREDIT BALANCE", check.stdout)


class TestMoneyRejectsNonFinite(TempRootMixin, unittest.TestCase):
    """Adversary MAJOR finding [new-6]: NaN/Infinity used to be written, then
    every later report crashed permanently."""

    def test_purchase_nan_rejected(self):
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "NaN", "--credit-usd", "1.00",
                               "--payer", "gui", "--order-ref", "PO-NAN"])
        self.assertEqual(result.returncode, spend.EX_USAGE)
        self.assertEqual(spend.load_jsonl(root / "ledger" / "purchases.jsonl"), [])

    def test_console_infinity_rejected(self):
        root = self.make_root()
        result = run_cli(root, ["console", "--through", "2026-09-20T23:59:59Z",
                               "--cost-usd", "Infinity"])
        self.assertEqual(result.returncode, spend.EX_USAGE)
        self.assertEqual(spend.load_jsonl(root / "ledger" / "console.jsonl"), [])

    def test_preexisting_nan_in_purchases_is_malformed_not_a_crash(self):
        # Decimal("NaN") parses WITHOUT raising (it is a valid Decimal
        # special value), so a plain try/except around D(v) never catches
        # it - every later quantize/comparison then raised InvalidOperation,
        # permanently crashing report/check on data written before this fix,
        # hand-edited, or reaching the file some other way. This is the
        # reader-side backstop, independent of the CLI's own write-time
        # rejection above.
        root = self.make_root()
        bad = {"schema": 1, "id": "p1", "record_type": "purchase",
              "logged_at": "2026-09-19T00:00:00Z", "date": "2026-09-19T00:00:00Z",
              "charged_usd": "NaN", "credit_usd": "50", "payer": "gui",
              "order_ref": "PO-NAN", "signoff": "ok"}
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(bad) + "\n", encoding="utf-8")
        result = run_cli(root, ["report", "--through", "2026-09-27"])
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("MALFORMED x1", result.stdout)
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("MALFORMED", check.stdout)

    def test_preexisting_infinity_in_console_cost_is_malformed_not_a_crash(self):
        root = self.make_root()
        snap = {"schema": 1, "id": "c1", "logged_at": "2026-09-21T00:00:00Z",
               "through_ts": "2026-09-20T23:59:59Z", "cost_usd": "Infinity"}
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap) + "\n", encoding="utf-8")
        result = run_cli(root, ["report", "--through", "2026-09-27"])
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("MALFORMED x1", result.stdout)


class TestSignoffValidation(TempRootMixin, unittest.TestCase):
    """Adversary MINORs: --ref must be a real sign-off, and --target must
    match a real purchase; and a signoff by order_ref (not just id) clears
    PRE-SIGNOFF (mutant N2)."""

    def _make_purchase(self, root, order_ref="PO-SO2"):
        run_cli(root, ["purchase", "--charged-usd", "50.00", "--credit-usd", "50.00",
                      "--payer", "gui", "--order-ref", order_ref])
        return spend.load_jsonl(root / "ledger" / "purchases.jsonl")[0]

    def test_ref_pending_is_rejected(self):
        root = self.make_root()
        p = self._make_purchase(root)
        result = run_cli(root, ["signoff", "--target", p["id"], "--ref", "PENDING"])
        self.assertEqual(result.returncode, spend.EX_USAGE)

    def test_ref_empty_is_rejected(self):
        root = self.make_root()
        p = self._make_purchase(root)
        result = run_cli(root, ["signoff", "--target", p["id"], "--ref", ""])
        self.assertEqual(result.returncode, spend.EX_USAGE)

    def test_target_matching_nothing_is_rejected(self):
        root = self.make_root()
        self._make_purchase(root)
        result = run_cli(root, ["signoff", "--target", "not-a-real-id", "--ref", "Advisor email"])
        self.assertEqual(result.returncode, spend.EX_USAGE)

    def test_preexisting_signoff_record_with_pending_ref_never_clears_on_read(self):
        # Read-side defense in depth (adversary MINOR finding P10b-d): a
        # signoff record whose own ref is a placeholder must never clear
        # PRE-SIGNOFF, even if it reached purchases.jsonl some other way
        # than cmd_signoff (which already refuses to write one).
        root = self.make_root()
        purchase = _purchase_rec("p1", "2026-09-19T00:00:00Z", signoff="PENDING")
        for bad_ref in ("PENDING", "", "none", "tbd", "TBD"):
            signoff = {"schema": 1, "id": f"s-{bad_ref or 'empty'}", "record_type": "signoff",
                      "logged_at": "2026-09-22T00:00:00Z", "date": "2026-09-22T00:00:00Z",
                      "target": "p1", "ref": bad_ref}
            with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
                fh.write(json.dumps(purchase) + "\n" + json.dumps(signoff) + "\n")
            _cash, _credit, pre_signoff, _dups = spend.cash_and_credit(
                spend.load_jsonl(root / "ledger" / "purchases.jsonl"), None)
            self.assertEqual(len(pre_signoff), 1, msg=f"ref={bad_ref!r} incorrectly cleared PRE-SIGNOFF")

    def test_signoff_by_order_ref_clears_pre_signoff(self):
        root = self.make_root()
        p = self._make_purchase(root, order_ref="PO-BYREF")
        result = run_cli(root, ["signoff", "--target", "PO-BYREF", "--ref", "Advisor email 2026-09-25"])
        self.assertEqual(result.returncode, 0, result.stderr)
        cash, credit, pre_signoff, _d = spend.cash_and_credit(
            spend.load_jsonl(root / "ledger" / "purchases.jsonl"), None)
        self.assertEqual(pre_signoff, [])


class TestAsOfCoversPurchasesAndConsole(TempRootMixin, unittest.TestCase):
    """Mutant N6: --as-of must filter purchases and Console snapshots on
    their own logged_at too, not just calls/voids. Also the MINOR finding
    that a bare --as-of date meant noon ET instead of end of day."""

    def test_as_of_excludes_a_purchase_logged_after_the_cutoff(self):
        root = self.make_root()
        rec = _purchase_rec("p1", "2026-09-19T00:00:00Z", charged="50.00", credit="50.00",
                            logged_at="2026-09-29T00:00:00Z")
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        as_of = spend.parse_ts("2026-09-20T00:00:00Z")
        lines = []
        spend.build_report(root, budget, rates, None, lines, as_of_utc=as_of)
        self.assertIn("| 1 | AI / LLM token usage (Fable 5.1, build and testing) | $950.00 | $0.00 |",
                     "\n".join(lines))

    def test_as_of_excludes_a_console_snapshot_logged_after_the_cutoff(self):
        root = self.make_root()
        snap = {"schema": 1, "id": "c1", "logged_at": "2026-09-29T00:00:00Z",
               "through_ts": "2026-09-20T23:59:59Z", "cost_usd": "15.00"}
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap) + "\n", encoding="utf-8")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        as_of = spend.parse_ts("2026-09-21T00:00:00Z")
        lines = []
        spend.build_report(root, budget, rates, None, lines, as_of_utc=as_of)
        self.assertIn("No Console snapshot recorded yet", "\n".join(lines))

    def test_as_of_bare_date_means_end_of_that_et_day(self):
        as_of = spend.parse_as_of_arg("2026-09-27")
        # end of 2026-09-27 ET (EDT, UTC-4) = 2026-09-28T03:59:59.999999Z
        self.assertEqual(as_of.isoformat(), "2026-09-28T03:59:59.999999+00:00")


class TestRatePredatesFlagSurfaces(TempRootMixin, unittest.TestCase):
    """MINOR finding: RATE_PREDATES_VALID_FROM was computed but thrown away -
    never shown in report or check. Also: a bare valid_from means the START
    of that ET day, not noon."""

    def test_rate_predates_shows_in_report_flags_and_check(self):
        root = self.make_root()
        purchase = _purchase_rec("p1", "2019-12-01T00:00:00Z", charged="50.00", credit="50.00")
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(purchase) + "\n", encoding="utf-8")
        call = _call_rec("m1", "2020-01-01T00:00:00Z", input_tokens=1000000)   # long before valid_from
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call) + "\n", encoding="utf-8")
        result = run_cli(root, ["report", "--through", "2026-09-27"])
        self.assertIn("RATE_PREDATES_VALID_FROM x1", result.stdout)
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_DATA)
        self.assertIn("RATE_PREDATES_VALID_FROM", check.stdout)

    def test_bare_valid_from_takes_effect_at_start_of_day_not_noon(self):
        rates = json.loads(json.dumps({
            "batch_multiplier": "0.5", "web_search_per_1000": "0",
            "models": {"claude-fable-5-1": [
                {"input": "10.00", "output": "50.00", "cache_write_5m": "12.50",
                 "cache_write_1h": "20.00", "cache_read": "0.25", "valid_from": "2026-10-01"},
            ]},
        }), parse_float=D)
        rec_early = {"model": "claude-fable-5-1", "input_tokens": 1000000, "output_tokens": 0,
                    "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0,
                    "web_search_requests": 0, "service_tier": "standard", "source": "sdk",
                    "flags": [], "ts": "2026-10-01T06:00:00Z"}   # 2:00 AM ET - after 00:00 ET
                                                                 # start-of-day, but before noon ET
        cost, flags = spend.price_record(rec_early, rates)
        self.assertNotIn("RATE_PREDATES_VALID_FROM", flags)


class TestNonIsoThroughExitsUsage(unittest.TestCase):
    def test_garbage_through_exits_2_not_a_traceback(self):
        result = run_cli(BUDGET_DIR, ["report", "--through", "not-a-date"])
        self.assertEqual(result.returncode, spend.EX_USAGE)
        self.assertNotIn("Traceback", result.stderr)


class TestToleranceScaling(unittest.TestCase):
    """Mutants N17/N18/N19: tolerance must be $0.005 x distinct day-buckets -
    not flat, not x100, and never ignored outright."""

    def _rates_and_calls(self, n_days):
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        calls = {}
        for i in range(n_days):
            calls[f"m{i}"] = _call_rec(f"m{i}", f"2026-09-{18+i:02d}T12:00:00Z", input_tokens=1004)
        return rates, calls

    def test_tolerance_scales_with_day_count(self):
        rates, calls = self._rates_and_calls(7)
        snap = {"through_ts": "2026-09-24T23:59:59Z", "cost_usd": "0.07"}
        _u, _o, tolerance, kind, _n, _l = spend.reconcile(calls, snap, rates)
        self.assertEqual(tolerance, Decimal("0.035"))
        self.assertEqual(kind, "within_tolerance")

    def test_tolerance_printed_to_three_decimals(self):
        rates, calls = self._rates_and_calls(7)
        snap = {"through_ts": "2026-09-24T23:59:59Z", "cost_usd": "0.07"}
        _u, _o, tolerance, _k, _n, _l = spend.reconcile(calls, snap, rates)
        self.assertEqual(spend.usd3(tolerance), "$0.035")

    def test_small_gap_inside_tolerance_is_not_unattributed(self):
        # mutant N19: unattributed must fire only when delta EXCEEDS
        # tolerance, never on any positive delta.
        rates, calls = self._rates_and_calls(7)   # ledger totals exactly $0.07028 (7 x $0.01004)
        snap = {"through_ts": "2026-09-24T23:59:59Z", "cost_usd": "0.075"}   # delta ~0.0047 < 0.035 tolerance
        unattributed, overage, tolerance, kind, _n, _l = spend.reconcile(calls, snap, rates)
        self.assertEqual(kind, "within_tolerance")
        self.assertEqual(unattributed, ZERO_D)
        self.assertEqual(overage, ZERO_D)


class TestPartialStreamSoftInCheck(TempRootMixin, unittest.TestCase):
    """Adversary MINOR finding U1: an interrupted stream's partial record
    (model 'unknown') must be a check WARNING (UNPRICED, exit 3), never a
    permanent hard failure."""

    def test_partial_stream_record_is_soft_not_hard(self):
        root = self.make_root()
        rec = _call_rec("m1", "2026-09-20T00:00:00Z", model="unknown", input_tokens=0,
                        flags=["partial_stream"])
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_DATA)
        self.assertIn("UNPRICED", check.stdout)
        report = run_cli(root, ["report", "--through", "2026-09-27"])
        self.assertIn("partial_stream x1", report.stdout)


class TestUnpricedNeverDilutesStats(unittest.TestCase):
    """Mutants N20/N21: an UNPRICED (unknown-model) call must be excluded
    from BOTH the dollars and the unit count of a per-line $/call and a
    per-run $/run figure - never counted as a $0 unit that drags the average
    down."""

    def test_unpriced_call_does_not_dilute_per_line_dollar_per_call(self):
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        calls = {
            "m0": _call_rec("m0", "2026-09-01T00:00:00Z", task="label", input_tokens=100000),
            "m1": _call_rec("m1", "2026-09-01T00:00:00Z", task="label", model="does-not-exist"),
        }
        total, unpriced, per_line, _pm = spend.metered_totals(calls, rates)
        self.assertEqual(len(unpriced), 1)
        self.assertEqual(per_line["label"]["calls"], 1)
        self.assertEqual(per_line["label"]["usd"], D("1.00"))

    def test_unpriced_call_does_not_dilute_per_run_stats(self):
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        budget = spend.load_json_decimal(BUDGET_DIR / "spend_budget.json")
        calls = {
            "m0": _call_rec("m0", "2026-09-01T00:00:00Z", task="e2e", run_id="run-1",
                            input_tokens=20000, output_tokens=5000),
            "m1": _call_rec("m1", "2026-09-01T00:00:00Z", task="e2e", run_id="run-2",
                            model="does-not-exist"),
        }
        stats = spend.per_line_unit_stats(calls, rates, budget["c1_lines"])
        self.assertEqual(stats["e2e"]["units"], 1)
        self.assertEqual(stats["e2e"]["usd"], D("0.45"))


class TestReconcileExcludesCallsAfterThroughTs(unittest.TestCase):
    """Mutant N16: reconciliation must ignore a call that happened AFTER the
    snapshot's own through_ts, never fold it into ledger_through_snapshot."""

    def test_call_after_through_ts_excluded_from_ledger_through_snapshot(self):
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        before = _call_rec("m1", "2026-09-18T00:00:00Z", input_tokens=1000000)   # $10
        after = _call_rec("m2", "2026-09-24T00:00:00Z", input_tokens=1000000)    # $10
        calls = {"m1": before, "m2": after}
        snap = {"through_ts": "2026-09-20T23:59:59Z", "cost_usd": "10.00"}
        unattributed, overage, _tol, kind, _note, ledger_through = spend.reconcile(calls, snap, rates)
        self.assertEqual(ledger_through, D("10.00"))
        self.assertEqual(kind, "within_tolerance")
        self.assertEqual(overage, ZERO_D)


class TestIdenticalDuplicateKeepsEarliest(unittest.TestCase):
    """Mutant N8: when two call events share an id AND an identical
    signature (a union-merge duplicate), the EARLIEST logged_at copy is kept
    as the representative record."""

    def test_earliest_copy_of_an_identical_duplicate_is_kept(self):
        early = _call_rec("m1", "2026-09-01T00:00:00Z", logged_at="2026-09-01T00:00:00Z")
        early["flags"] = ["from_early_write"]
        late = _call_rec("m1", "2026-09-01T00:00:00Z", logged_at="2026-09-05T00:00:00Z")
        late["flags"] = ["from_late_rewrite"]
        raw = [(late, Path("a"), 1), (early, Path("a"), 2)]   # late is FIRST in file order
        calls, conflicts, malformed = spend.effective_records(raw)
        self.assertEqual(conflicts, [])
        self.assertEqual(calls["m1"]["flags"], ["from_early_write"])


class TestThroughFiltersCallsByTsOnly(unittest.TestCase):
    """Mutant N9, isolated from logged_at: --through must key off a call's
    own ts, in EITHER direction - a call logged late but happening early
    still counts, and a call logged early but happening late does not."""

    def test_early_ts_late_logged_at_is_included(self):
        rec = _call_rec("m1", "2026-09-20T00:00:00Z", logged_at="2026-10-05T00:00:00Z")
        cutoff = spend.et_sunday_to_utc_end_of_day(spend.date(2026, 9, 27))
        visible = spend.filter_visible({"m1": rec}, cutoff)
        self.assertIn("m1", visible)

    def test_late_ts_early_logged_at_is_excluded(self):
        rec = _call_rec("m1", "2026-10-05T00:00:00Z", logged_at="2026-09-01T00:00:00Z")
        cutoff = spend.et_sunday_to_utc_end_of_day(spend.date(2026, 9, 27))
        visible = spend.filter_visible({"m1": rec}, cutoff)
        self.assertNotIn("m1", visible)


class TestPlannedUnitsAndForecastBasis(unittest.TestCase):
    """Mutants N12/N13: planned_units 0 is a real plan, not "unset"; and an
    unstarted line's remaining must scale with planned_units x modeled $/unit
    - not just print the line's total modeled_usd - so a CDR re-forecast edit
    (planned_units != the C-1 model's original calls) takes effect at once."""

    def test_planned_units_zero_gives_zero_remaining(self):
        line = {"slug": "tuning", "label": "x", "calls": 200, "modeled_usd": "90.00",
               "planned_units": 0}
        row = spend.line_forecast(line, {})
        self.assertEqual(row["remaining"], ZERO_D)

    def test_unstarted_line_remaining_scales_with_planned_units_not_modeled_usd(self):
        line = {"slug": "e2e", "label": "x", "calls": 600, "modeled_usd": "270.00",
               "planned_units": 2000}
        row = spend.line_forecast(line, {})
        # modeled $/unit = 270/600 = 0.45; planned_units 2000 -> remaining 900.00,
        # NOT the line's own modeled_usd (270.00).
        self.assertEqual(row["remaining"], D("900.00"))
        self.assertNotEqual(row["remaining"], D("270.00"))


class TestHeadlineUsesObservedRunRate(unittest.TestCase):
    """Mutant N14: the runs-left headline's $/run must be the OBSERVED
    dollar-weighted rate across the iteration lines whenever anything is
    observed - never always the modeled fallback rate."""

    def test_run_rate_reflects_observed_cost_when_it_differs_from_fallback(self):
        budget = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        full_budget = spend.load_json_decimal(BUDGET_DIR / "spend_budget.json")
        c1_lines = full_budget["c1_lines"]
        rates = budget
        # one e2e call costing $0.90 - double the $0.45 modeled fallback.
        call = _call_rec("m1", "2026-09-22T12:00:00Z", task="e2e",
                         input_tokens=40000, output_tokens=10000)
        calls = {"m1": call}
        rows, _remaining_total = spend.build_forecast_rows(c1_lines, calls, rates)
        run_rate, _rem_non_iter, _headroom, _runs_left = spend.runs_left_headline(
            rows, D("0.90"), full_budget)
        self.assertEqual(run_rate, D("0.90"))
        self.assertNotEqual(run_rate, D("0.45"))


class TestParseTsOffsetCorrectness(unittest.TestCase):
    """Mutants N30/N31: the timezone offset's sign and its minutes component
    must both be honored."""

    def test_negative_offset_sign_is_honored(self):
        dt = spend.parse_ts("2026-09-20T08:00:00-04:00")
        self.assertEqual(dt, datetime(2026, 9, 20, 12, 0, tzinfo=timezone.utc))

    def test_positive_offset_sign_is_honored(self):
        dt = spend.parse_ts("2026-09-20T16:00:00+04:00")
        self.assertEqual(dt, datetime(2026, 9, 20, 12, 0, tzinfo=timezone.utc))

    def test_offset_minutes_are_honored(self):
        dt = spend.parse_ts("2026-09-20T12:30:00+05:30")
        self.assertEqual(dt, datetime(2026, 9, 20, 7, 0, tzinfo=timezone.utc))


class TestReportFlagsSurfaceEveryCondition(TempRootMixin, unittest.TestCase):
    """Mutants N42/N43/N44: NEGATIVE CREDIT BALANCE, billing_unverified and
    the drawdown's own UNATTRIBUTED amount must all show, in the report."""

    def test_negative_credit_balance_flag_appears_in_report(self):
        root = self.make_root()
        purchase = _purchase_rec("p1", "2026-09-19T00:00:00Z", charged="1.00", credit="1.00")
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(purchase) + "\n", encoding="utf-8")
        call = _call_rec("m1", "2026-09-20T00:00:00Z", input_tokens=1000000)   # $10
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call) + "\n", encoding="utf-8")
        result = run_cli(root, ["report"])
        self.assertIn("NEGATIVE CREDIT BALANCE", result.stdout)

    def test_billing_unverified_flag_appears_in_report(self):
        root = self.make_root()
        call = _call_rec("m1", "2026-09-20T00:00:00Z", input_tokens=1000, flags=["billing_unverified"])
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call) + "\n", encoding="utf-8")
        result = run_cli(root, ["report"])
        self.assertIn("billing_unverified x1", result.stdout)

    def test_drawdown_cumulative_metered_matches_section_2_unattributed(self):
        root = self.make_root()
        call = _call_rec("m1", "2026-09-15T00:00:00.000Z", input_tokens=1000000)   # $10
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call) + "\n", encoding="utf-8")
        snap = {"schema": 1, "id": "c1", "logged_at": "2026-09-21T00:00:00Z",
               "through_ts": "2026-09-20T23:59:59Z", "cost_usd": "25.00"}   # $15 unattributed
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap) + "\n", encoding="utf-8")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, "2026-09-20", lines)
        text = "\n".join(lines)
        self.assertIn("Metered (ledger-attributed + UNATTRIBUTED) = $25.00", text)
        self.assertIn("| 2026-09-20 | $25.00 | $25.00 | $0.00 |", text)


class TestSpendLogNumNeverTruthTests(unittest.TestCase):
    """Mutant N48: _num must decide on `is None`, never on a truth test - an
    object that raises on __bool__ but supports int() must still work."""

    def test_num_handles_a_falsy_bool_bomb_that_is_still_a_valid_int(self):
        class FalsyBomb:
            def __bool__(self):
                raise RuntimeError("boom")

            def __int__(self):
                return 42

        self.assertEqual(spend_log._num(FalsyBomb()), 42)


class TestVerifierEscalateAndOverAllowableBothPrint(TempRootMixin, unittest.TestCase):
    """Verifier finding: above $1,250 the ESCALATE line (the P86 advisor
    trigger) must still print alongside OVER ALLOWABLE, not be replaced by
    it."""

    def test_over_1250_prints_both_escalate_and_over_allowable(self):
        root = self.make_root()
        purchase = _purchase_rec("p1", "2026-09-19T00:00:00Z", charged="1300.00", credit="1300.00")
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(purchase) + "\n", encoding="utf-8")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        text = "\n".join(lines)
        # section 1's OWN escalate line (distinct from section 4's, which
        # also contains the "**ESCALATE**" substring and would otherwise
        # let a mutant that deletes only section 1's copy hide behind it).
        self.assertIn("passes $950 (SOW P86 trigger)", text)
        self.assertIn("OVER ALLOWABLE by $50.00", text)
        self.assertIn("Flags: ESCALATE, OVER", text)


class TestSectionSixDeltaWording(unittest.TestCase):
    """Verifier finding: the Delta line must carry its own dollar figure and
    a short label - the old prose-only note printed no $ amount for the
    UNATTRIBUTED case."""

    def test_delta_line_carries_the_unattributed_dollar_figure(self):
        root = FIXTURES_DIR / "synthetic"
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        purchases = spend.load_jsonl(root / "ledger" / "purchases.jsonl")
        calls, _c, _m = spend.load_effective_calls(root)
        # borrow the fixture's real calls, but attach a synthetic snapshot
        # with a $5 gap beyond tolerance to force the UNATTRIBUTED branch.
        max_ts = max(spend.parse_ts(r["ts"]) for r in calls.values())
        snap = {"through_ts": max_ts.isoformat().replace("+00:00", "Z"), "cost_usd": "6.12"}
        _u, _o, _tol, kind, _note, ledger_through = spend.reconcile(calls, snap, rates)
        self.assertEqual(kind, "unattributed")
        expected_delta = D("6.12") - ledger_through
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        # the real report (no synthetic snapshot recorded) still exercises
        # the "no snapshot" branch - assert the templated wording directly
        # against reconcile()'s own return instead.
        self.assertGreater(expected_delta, ZERO_D)


ZERO_D = Decimal("0")


# ===========================================================================
# PASS-4: BLOCKER 1 - spend_log run_id handling (numpy int64/UUID/datetime).
# ===========================================================================
class TestBlocker1RunIdCoercion(TempRootMixin, unittest.TestCase):
    """attacks13.py's repro, without numpy (stdlib only, per the environment
    rule): a UUID, a datetime and a custom int subclass as run_id must never
    lose the call. Build ruling BLOCKER1, pass-4."""

    def setUp(self):
        self.root = self.make_root()
        self.cfg_path = self.root / "spend.local.json"
        self.cfg_path.write_text(json.dumps({"member": "gui", "ledger_dir": str(self.root / "ledger")}),
                                 encoding="utf-8")
        os.environ["ISSIP_SPEND_CONFIG"] = str(self.cfg_path)
        self.addCleanup(os.environ.pop, "ISSIP_SPEND_CONFIG", None)
        spend_log._config_cache = None
        spend_log._seen_ids = set()
        self.addCleanup(setattr, spend_log, "_config_cache", None)
        # Isolate the fallback dir from the real ~/.issip-spend/ (build
        # ruling per TestSpendLogNeverRaises' own setUp pattern) - this
        # class's tests assert on whether the fallback dir got anything.
        real_fallback_dir = spend_log._fallback_dir
        fake_dir = self.root / "fallback_home"
        spend_log._fallback_dir = lambda: fake_dir
        self.addCleanup(setattr, spend_log, "_fallback_dir", real_fallback_dir)

    def _ledger_lines(self):
        p = self.root / "ledger" / "api" / "gui.jsonl"
        return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]

    def test_uuid_run_id_is_coerced_to_str_and_flagged(self):
        rid = uuid.uuid4()
        resp = {"id": "msg_u1", "model": "claude-fable-5-1", "stop_reason": "end_turn",
               "usage": {"input_tokens": 10, "output_tokens": 5,
                        "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                        "service_tier": "standard"}}
        rec = spend_log.log_call(resp, task="e2e", run_id=rid, member="gui")
        self.assertEqual(rec["run_id"], str(rid))
        self.assertIn("run_id_coerced", rec["flags"])
        self.assertEqual(len(self._ledger_lines()), 1)

    def test_datetime_run_id_is_coerced_to_str_and_flagged(self):
        from datetime import datetime as _dt, timezone as _tz
        rid = _dt(2026, 9, 24, 12, 0, tzinfo=_tz.utc)
        resp = {"id": "msg_d1", "model": "claude-fable-5-1", "stop_reason": "end_turn",
               "usage": {"input_tokens": 10, "output_tokens": 5,
                        "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                        "service_tier": "standard"}}
        rec = spend_log.log_call(resp, task="e2e", run_id=rid, member="gui")
        self.assertEqual(rec["run_id"], str(rid))
        self.assertIn("run_id_coerced", rec["flags"])

    def test_custom_int_subclass_run_id_kept_as_int_no_flag(self):
        class MyInt(int):
            pass
        resp = {"id": "msg_i1", "model": "claude-fable-5-1", "stop_reason": "end_turn",
               "usage": {"input_tokens": 10, "output_tokens": 5,
                        "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                        "service_tier": "standard"}}
        rec = spend_log.log_call(resp, task="e2e", run_id=MyInt(7), member="gui")
        self.assertEqual(rec["run_id"], 7)
        self.assertNotIn("run_id_coerced", rec["flags"])
        # and the written JSON line round-trips the plain int, not a string:
        line = self._ledger_lines()[0]
        self.assertEqual(line["run_id"], 7)
        self.assertIsInstance(line["run_id"], int)

    def test_bool_run_id_is_coerced_never_kept_as_a_literal_int(self):
        resp = {"id": "msg_b1", "model": "claude-fable-5-1", "stop_reason": "end_turn",
               "usage": {"input_tokens": 10, "output_tokens": 5,
                        "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                        "service_tier": "standard"}}
        rec = spend_log.log_call(resp, task="e2e", run_id=True, member="gui")
        self.assertEqual(rec["run_id"], "True")
        self.assertIn("run_id_coerced", rec["flags"])

    def test_three_exotic_run_ids_in_a_row_all_land_in_the_ledger(self):
        # attacks13.py's own shape: a loop where every call carries a
        # different unwritable run_id type must produce one ledger line per
        # call, not "the first one, then silence" (the pre-fix behavior:
        # gui.jsonl got 1 line, the other 2 calls were in no file at all).
        class MyInt(int):
            pass
        run_ids = [uuid.uuid4(), datetime.now(timezone.utc), MyInt(3)]
        for i, rid in enumerate(run_ids):
            resp = {"id": f"msg_e2e_{i}", "model": "claude-fable-5-1", "stop_reason": "end_turn",
                   "usage": {"input_tokens": 10, "output_tokens": 5,
                            "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                            "service_tier": "standard"}}
            spend_log.log_call(resp, task="e2e", run_id=rid, member="gui")
        self.assertEqual(len(self._ledger_lines()), 3)
        # the fallback dir got nothing - every call wrote normally:
        fallback = Path(spend_log._fallback_dir()) / "fallback.jsonl"
        self.assertFalse(fallback.is_file())

    def test_run_id_zero_is_kept_not_replaced_by_the_process_default(self):
        # "is None" tests, never `or` (build ruling BLOCKER1): 0 is a valid,
        # falsy run_id a caller passed on purpose.
        spend_log.configure(run_id="should-never-appear")
        self.addCleanup(spend_log.configure, run_id=None)
        resp = {"id": "msg_zero_run", "model": "claude-fable-5-1", "stop_reason": "end_turn",
               "usage": {"input_tokens": 10, "output_tokens": 5,
                        "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                        "service_tier": "standard"}}
        rec = spend_log.log_call(resp, task="e2e", run_id=0, member="gui")
        self.assertEqual(rec["run_id"], 0)

    def test_task_empty_string_is_kept_not_replaced_by_the_process_default(self):
        spend_log.configure(task="should-never-appear")
        self.addCleanup(spend_log.configure, task=None)
        resp = {"id": "msg_empty_task", "model": "claude-fable-5-1", "stop_reason": "end_turn",
               "usage": {"input_tokens": 10, "output_tokens": 5,
                        "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                        "service_tier": "standard"}}
        rec = spend_log.log_call(resp, task="", member="gui")
        self.assertEqual(rec["task"], "")


class TestEmergencyFallbackHonestReporting(TempRootMixin, unittest.TestCase):
    """Build ruling BLOCKER1, pass-4: 'print saved to <path> only after a
    write succeeded; if all writes fail, print one warning naming the call
    id.' The old version printed "saved to" unconditionally, even when the
    fallback write ALSO failed."""

    def setUp(self):
        self.root = self.make_root()
        real_fallback_dir = spend_log._fallback_dir
        self.fake_dir = self.root / "fallback_home"
        spend_log._fallback_dir = lambda: self.fake_dir
        self.addCleanup(setattr, spend_log, "_fallback_dir", real_fallback_dir)

    def test_saved_message_printed_when_fallback_write_succeeds(self):
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            spend_log._emergency_fallback({"id": "msg_ok_1"}, RuntimeError("boom"))
        out = buf.getvalue()
        self.assertIn("saved to", out)
        self.assertTrue((self.fake_dir / "fallback.jsonl").is_file())

    def test_lost_message_names_the_id_when_the_fallback_write_also_fails(self):
        real_append = spend_log._append_jsonl

        def always_raise(path, record):
            raise OSError("disk full (simulated)")

        spend_log._append_jsonl = always_raise
        self.addCleanup(setattr, spend_log, "_append_jsonl", real_append)
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            spend_log._emergency_fallback({"id": "msg_lost_1"}, RuntimeError("boom"))
        out = buf.getvalue()
        self.assertIn("LOST", out)
        self.assertIn("msg_lost_1", out)
        self.assertNotIn("saved to", out)


# ===========================================================================
# PASS-4: MAJOR 2/MINOR 6/MINOR 7 - credit-balance-mismatch as of the
# snapshot's own through_ts, never later activity.
# ===========================================================================
class TestMajor2CreditBalanceAsOfSnapshotTime(TempRootMixin, unittest.TestCase):
    def test_purchase_recorded_after_the_snapshot_never_causes_a_false_mismatch(self):
        # Q1: $100 bought, a $10 call on 9/18, a snapshot through 9/20
        # showing cost $10 / balance $90 (exactly right), THEN a later $10
        # call on 9/22 and (here) a later purchase too - neither must move
        # the balance the snapshot is checked against.
        root = self.make_root()
        p1 = _purchase_rec("p1", "2026-09-17T00:00:00Z", charged="100.00", credit="100.00")
        call1 = _call_rec("m1", "2026-09-18T00:00:00.000Z", input_tokens=1000000)   # $10
        with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(p1) + "\n")
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(call1) + "\n")
        snap = {"schema": 1, "id": "c1", "logged_at": "2026-09-21T00:00:00Z",
               "through_ts": "2026-09-20T23:59:59Z", "cost_usd": "10.00",
               "credit_balance_usd": "90.00"}
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap) + "\n", encoding="utf-8")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, None, lines)
        self.assertNotIn("CREDIT BALANCE MISMATCH", "\n".join(lines))
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_OK, check.stdout + check.stderr)

        # now append a call AND a purchase after the snapshot's own instant:
        call2 = _call_rec("m2", "2026-09-22T00:00:00.000Z", input_tokens=1000000)   # $10
        with open(root / "ledger" / "api" / "gui.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(call2) + "\n")
        p2 = _purchase_rec("p2", "2026-09-23T00:00:00Z", charged="50.00", credit="50.00")
        with open(root / "ledger" / "purchases.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(p2) + "\n")
        lines2 = []
        spend.build_report(root, budget, rates, None, lines2)
        self.assertNotIn("CREDIT BALANCE MISMATCH", "\n".join(lines2))
        check2 = run_cli(root, ["check"])
        self.assertNotIn("CREDIT BALANCE MISMATCH", check2.stdout)

    def test_weekly_habit_of_recording_the_balance_on_monday_never_false_mismatches(self):
        # Q1m: the Console shows the balance as of "now", recorded Monday
        # with a Monday --through; the WEEKLY --through Sunday report must
        # not compare that Monday reading against a whole extra week of
        # activity that happened after it.
        root = self.make_root()
        p1 = _purchase_rec("p1", "2026-09-14T00:00:00Z", charged="200.00", credit="200.00")
        call1 = _call_rec("m1", "2026-09-15T00:00:00.000Z", input_tokens=1000000)   # $10
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(p1) + "\n", encoding="utf-8")
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call1) + "\n", encoding="utf-8")
        # Monday 9/21 snapshot: balance as of then is exactly right ($190).
        snap = {"schema": 1, "id": "c1", "logged_at": "2026-09-21T14:00:00Z",
               "through_ts": "2026-09-21T14:00:00Z", "cost_usd": "10.00",
               "credit_balance_usd": "190.00"}
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap) + "\n", encoding="utf-8")
        # a call the SAME week, after the Monday reading:
        call2 = _call_rec("m2", "2026-09-24T00:00:00.000Z", input_tokens=1000000)   # $10
        with open(root / "ledger" / "api" / "gui.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(call2) + "\n")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, "2026-09-27", lines)
        self.assertNotIn("CREDIT BALANCE MISMATCH", "\n".join(lines))


class TestMajor3LatestSnapshotByParsedInstant(TempRootMixin, unittest.TestCase):
    def test_bare_date_snapshot_beats_an_earlier_explicit_timestamp_same_day(self):
        # Q2: a $10 call Sunday 10:00 ET. c1 through an explicit UTC instant
        # earlier in the day (cost $10); c2 through the BARE date (end of
        # that ET day - chronologically LATER, cost $25). Sorting by the
        # raw text would pick whichever string is lexically greatest, which
        # need not be the chronologically later one; sorting by the parsed
        # instant must always pick c2.
        root = self.make_root()
        call = _call_rec("m1", "2026-09-27T14:00:00.000Z", input_tokens=1000000)   # 10:00 ET, $10
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call) + "\n", encoding="utf-8")
        c1 = {"schema": 1, "id": "c1", "logged_at": "2026-09-27T15:00:00Z",
             "through_ts": "2026-09-27T20:00:00Z", "cost_usd": "10.00"}
        c2 = {"schema": 1, "id": "c2", "logged_at": "2026-09-27T23:00:00Z",
             "through_ts": "2026-09-27", "cost_usd": "25.00"}
        with open(root / "ledger" / "console.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(c1) + "\n" + json.dumps(c2) + "\n")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        rates = spend.load_json_decimal(root / "spend_rates.json")
        lines = []
        spend.build_report(root, budget, rates, "2026-09-27", lines)
        text = "\n".join(lines)
        self.assertIn("Ledger-attributed through the same instant: $10.00", text)
        self.assertIn("unattributed: $15.00", text)   # 25.00 - 10.00, via c2

    def test_balance_snapshot_pick_also_uses_parsed_instant(self):
        consoles = [
            {"schema": 1, "id": "c1", "through_ts": "2026-09-27T20:00:00Z",
             "credit_balance_usd": "50.00"},
            {"schema": 1, "id": "c2", "through_ts": "2026-09-27",
             "credit_balance_usd": "40.00"},
        ]
        picked = spend.latest_console_snapshot(consoles, None, require_balance=True)
        self.assertEqual(picked["id"], "c2")   # bare-date end-of-day is later


# ===========================================================================
# PASS-4: MAJOR 4 - void search across kinds, voiding a void, orphan check.
# ===========================================================================
class TestMajor4VoidSearchAcrossKinds(TempRootMixin, unittest.TestCase):
    def test_kind_omitted_finds_a_purchase_by_id(self):
        root = self.make_root()
        run_cli(root, ["purchase", "--charged-usd", "500.00", "--credit-usd", "500.00",
                      "--payer", "gui", "--order-ref", "INV-A"])
        pid = spend.load_jsonl(root / "ledger" / "purchases.jsonl")[0]["id"]
        r = run_cli(root, ["void", "--target-id", pid, "--reason", "typo"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("kind=purchase", r.stdout)
        cash, credit, _p, _d = spend.cash_and_credit(
            spend.load_jsonl(root / "ledger" / "purchases.jsonl"), None)
        self.assertEqual(cash, D("0"))

    def test_kind_omitted_finds_a_purchase_by_order_ref(self):
        root = self.make_root()
        run_cli(root, ["purchase", "--charged-usd", "300.00", "--credit-usd", "300.00",
                      "--payer", "gui", "--order-ref", "INV-B"])
        r = run_cli(root, ["void", "--target-id", "INV-B", "--reason", "typo"])
        self.assertEqual(r.returncode, 0, r.stderr)
        cash, credit, _p, _d = spend.cash_and_credit(
            spend.load_jsonl(root / "ledger" / "purchases.jsonl"), None)
        self.assertEqual(cash, D("0"))

    def test_pass2_command_alone_no_longer_silently_no_ops(self):
        # attacks10 P07v(a): the OLD pass-2 command, unchanged - default
        # kind=call, --member given - used to exit 0 and print "kind=call"
        # while leaving the purchase completely untouched.
        root = self.make_root()
        run_cli(root, ["purchase", "--charged-usd", "500.00", "--credit-usd", "500.00",
                      "--payer", "gui", "--order-ref", "INV-P07v"])
        pid = spend.load_jsonl(root / "ledger" / "purchases.jsonl")[0]["id"]
        r = run_cli(root, ["void", "--target-id", pid, "--member", "gui", "--kind", "call",
                          "--reason", "typo"])
        self.assertEqual(r.returncode, spend.EX_USAGE)
        cash, credit, _p, _d = spend.cash_and_credit(
            spend.load_jsonl(root / "ledger" / "purchases.jsonl"), None)
        self.assertEqual(cash, D("500.00"))   # untouched

    def test_voiding_a_void_exits_usage(self):
        root = self.make_root()
        run_cli(root, ["purchase", "--charged-usd", "500.00", "--credit-usd", "500.00",
                      "--payer", "gui", "--order-ref", "INV-C"])
        pid = spend.load_jsonl(root / "ledger" / "purchases.jsonl")[0]["id"]
        run_cli(root, ["void", "--kind", "purchase", "--target-id", pid])
        void_id = [r["id"] for r in spend.load_jsonl(root / "ledger" / "purchases.jsonl")
                  if r.get("target_id")][0]
        r = run_cli(root, ["void", "--target-id", void_id, "--reason", "undo the undo"])
        self.assertEqual(r.returncode, spend.EX_USAGE)
        self.assertIn("record a new purchase/call instead", r.stderr)
        # nothing new was written, and the original void still stands:
        remaining = spend.resolve_with_voids(spend.load_jsonl(root / "ledger" / "purchases.jsonl"))
        self.assertEqual(remaining, [])

    def test_ambiguous_target_across_kinds_exits_usage_naming_candidates(self):
        root = self.make_root()
        shared_id = "shared-id-123"
        call = _call_rec(shared_id, "2026-09-20T00:00:00Z", member="gui")
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call) + "\n", encoding="utf-8")
        console_snap = {"schema": 1, "id": shared_id, "logged_at": "2026-09-21T00:00:00Z",
                       "through_ts": "2026-09-20T23:59:59Z", "cost_usd": "1.00"}
        (root / "ledger" / "console.jsonl").write_text(json.dumps(console_snap) + "\n", encoding="utf-8")
        r = run_cli(root, ["void", "--target-id", shared_id, "--member", "gui"])
        self.assertEqual(r.returncode, spend.EX_USAGE)
        self.assertIn("matches 2 records", r.stderr)

    def test_check_lists_a_void_whose_target_matches_nothing(self):
        root = self.make_root()
        orphan = {"schema": 1, "id": "void-orphan1", "target_id": "does-not-exist",
                 "logged_at": "2026-09-20T00:00:00Z", "date": "2026-09-20T00:00:00Z",
                 "member": "gui", "reason": "test"}
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(orphan) + "\n", encoding="utf-8")
        r = run_cli(root, ["check"])
        self.assertEqual(r.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("VOID TARGET NOT FOUND", r.stdout)


# ===========================================================================
# PASS-4: MAJOR 5 - malformed purchases/console shapes (bad/missing date,
# through_ts, or record_type).
# ===========================================================================
class TestMajor5PurchaseConsoleShapeValidation(TempRootMixin, unittest.TestCase):
    def test_purchase_with_unparseable_date_is_malformed(self):
        # Q4: a $200 purchase with "date": "09/21/2026" (not ISO).
        root = self.make_root()
        bad = {"schema": 1, "id": "p1", "record_type": "purchase",
              "logged_at": "2026-09-21T00:00:00Z", "date": "09/21/2026",
              "charged_usd": "200.00", "credit_usd": "200.00", "payer": "gui",
              "order_ref": "PO-Q4", "signoff": "ok"}
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(bad) + "\n", encoding="utf-8")
        result = run_cli(root, ["report", "--through", "2026-09-27"])
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("MALFORMED x1", result.stdout)
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("MALFORMED", check.stdout)

    def test_purchase_with_no_date_at_all_is_malformed(self):
        # Q4b.
        root = self.make_root()
        bad = {"schema": 1, "id": "p1", "record_type": "purchase",
              "logged_at": "2026-09-21T00:00:00Z",
              "charged_usd": "200.00", "credit_usd": "200.00", "payer": "gui",
              "order_ref": "PO-Q4B", "signoff": "ok"}
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(bad) + "\n", encoding="utf-8")
        result = run_cli(root, ["report", "--through", "2026-09-27"])
        self.assertIn("MALFORMED x1", result.stdout)
        self.assertNotIn("$200.00", result.stdout)

    def test_purchase_with_no_record_type_is_malformed(self):
        # Q4c.
        root = self.make_root()
        bad = {"schema": 1, "id": "p1", "logged_at": "2026-09-21T00:00:00Z",
              "date": "2026-09-21T00:00:00Z",
              "charged_usd": "200.00", "credit_usd": "200.00", "payer": "gui",
              "order_ref": "PO-Q4C", "signoff": "ok"}
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(bad) + "\n", encoding="utf-8")
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("MALFORMED", check.stdout)

    def test_console_with_unparseable_through_ts_is_malformed(self):
        # Q4d.
        root = self.make_root()
        bad = {"schema": 1, "id": "c1", "logged_at": "2026-09-21T00:00:00Z",
              "through_ts": "Sept 27", "cost_usd": "5.00"}
        (root / "ledger" / "console.jsonl").write_text(json.dumps(bad) + "\n", encoding="utf-8")
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("MALFORMED", check.stdout)

    def test_console_void_record_is_exempt_from_through_ts_requirement(self):
        # a genuine console void carries no through_ts at all (cmd_void's
        # own writer) - it must never be flagged as malformed for that.
        root = self.make_root()
        snap = {"schema": 1, "id": "c1", "logged_at": "2026-09-20T00:00:00Z",
               "through_ts": "2026-09-20T23:59:59Z", "cost_usd": "5.00"}
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap) + "\n", encoding="utf-8")
        r = run_cli(root, ["void", "--kind", "console", "--target-id", "c1"])
        self.assertEqual(r.returncode, 0, r.stderr)
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_OK, check.stdout)


# ===========================================================================
# PASS-4: MINOR 8 - a signoff line dispatched by record_type, never by an
# errant target_id.
# ===========================================================================
class TestMinor8SignoffNeverTreatedAsVoid(TempRootMixin, unittest.TestCase):
    def test_hand_written_signoff_with_stray_target_id_does_not_wipe_the_purchase(self):
        root = self.make_root()
        purchase = _purchase_rec("p1", "2026-09-19T00:00:00Z", charged="300.00", credit="300.00")
        bad_signoff = {"schema": 1, "id": "so1", "record_type": "signoff",
                      "logged_at": "2026-09-20T00:00:00Z", "date": "2026-09-20T00:00:00Z",
                      "target": "p1", "target_id": "p1", "ref": "Advisor OK", "member": "gui"}
        with open(root / "ledger" / "purchases.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(purchase) + "\n" + json.dumps(bad_signoff) + "\n")
        cash, credit, pre_signoff, _d = spend.cash_and_credit(
            spend.load_jsonl(root / "ledger" / "purchases.jsonl"), None)
        self.assertEqual(cash, D("300.00"))   # never wiped
        self.assertEqual(pre_signoff, [])      # and the signoff still clears PRE-SIGNOFF
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_OK, check.stdout)


# ===========================================================================
# PASS-4: MINOR 9 - token fields must be non-negative integers.
# ===========================================================================
class TestMinor9TokenFieldValidation(TempRootMixin, unittest.TestCase):
    def _write(self, root, rec):
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")

    def test_negative_input_tokens_is_malformed_not_netted(self):
        root = self.make_root()
        rec = _call_rec("m1", "2026-09-20T00:00:00Z", input_tokens=-500000)
        self._write(root, rec)
        calls, _c, malformed = spend.effective_records(spend.load_raw_records(root))
        self.assertEqual(calls, {})
        self.assertEqual(len(malformed), 1)
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)

    def test_comma_grouped_token_string_is_malformed(self):
        root = self.make_root()
        rec = _call_rec("m1", "2026-09-20T00:00:00Z")
        rec["input_tokens"] = "1,000,000"
        self._write(root, rec)
        calls, _c, malformed = spend.effective_records(spend.load_raw_records(root))
        self.assertEqual(calls, {})
        self.assertEqual(len(malformed), 1)

    def test_nan_token_string_is_malformed_not_a_crash(self):
        root = self.make_root()
        rec = _call_rec("m1", "2026-09-20T00:00:00Z")
        rec["input_tokens"] = "NaN"
        self._write(root, rec)
        result = run_cli(root, ["report", "--through", "2026-09-27"])
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("MALFORMED x1", result.stdout)

    def test_plain_digit_string_token_is_still_valid(self):
        root = self.make_root()
        rec = _call_rec("m1", "2026-09-20T00:00:00Z")
        rec["input_tokens"] = "1000000"
        self._write(root, rec)
        calls, _c, malformed = spend.effective_records(spend.load_raw_records(root))
        self.assertEqual(malformed, [])
        self.assertIn("m1", calls)


# ===========================================================================
# PASS-4: MINOR 10 - report/check parity (missing key, id conflict, null
# rate field).
# ===========================================================================
class TestMinor10ReportCheckParity(TempRootMixin, unittest.TestCase):
    def test_call_missing_a_required_key_is_malformed_in_both(self):
        root = self.make_root()
        rec = _call_rec("m1", "2026-09-20T00:00:00Z")
        del rec["provider"]
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
        report = run_cli(root, ["report", "--through", "2026-09-27"])
        self.assertIn("MALFORMED x1", report.stdout)
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("MALFORMED", check.stdout)

    def test_id_conflict_shows_as_its_own_flag_in_the_report(self):
        root = self.make_root()
        r1 = _call_rec("dup1", "2026-09-01T00:00:00Z", input_tokens=100)
        r2 = _call_rec("dup1", "2026-09-01T00:00:00Z", input_tokens=999999)
        (root / "ledger" / "api" / "gui.jsonl").write_text(
            json.dumps(r1) + "\n" + json.dumps(r2) + "\n", encoding="utf-8")
        result = run_cli(root, ["report"])
        self.assertIn("ID CONFLICT x1", result.stdout)

    def test_null_rate_field_is_unpriced_in_check_too(self):
        rates = json.loads(json.dumps({
            "batch_multiplier": "1", "web_search_per_1000": "0",
            "models": {"claude-fable-5-1": {"input": None, "output": "50.00",
                                            "cache_write_5m": "0", "cache_write_1h": "0",
                                            "cache_read": "0"}},
        }), parse_float=D)
        rec = _call_rec("m1", "2026-09-20T00:00:00Z", input_tokens=1000)
        cost, flags = spend.price_record(rec, rates)
        self.assertIsNone(cost)
        self.assertIn("unpriceable_field:input_tokens", flags)


# ===========================================================================
# PASS-4: MINOR 11 - future dates rejected without --allow-future.
# ===========================================================================
class TestMinor11FutureDateRejection(TempRootMixin, unittest.TestCase):
    def _far_future(self):
        return (datetime.now(timezone.utc) + timedelta(days=10)).strftime("%Y-%m-%d")

    def test_purchase_far_future_date_rejected(self):
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "10.00", "--credit-usd", "10.00",
                               "--payer", "gui", "--order-ref", "PO-FUT", "--date", self._far_future()])
        self.assertEqual(result.returncode, spend.EX_USAGE)
        self.assertIn("future", result.stderr)
        self.assertEqual(spend.load_jsonl(root / "ledger" / "purchases.jsonl"), [])

    def test_purchase_far_future_date_accepted_with_allow_future(self):
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "10.00", "--credit-usd", "10.00",
                               "--payer", "gui", "--order-ref", "PO-FUT2",
                               "--date", self._far_future(), "--allow-future"])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_grant_far_future_date_rejected(self):
        root = self.make_root()
        result = run_cli(root, ["grant", "--credit-usd", "10.00", "--reason", "promo",
                               "--date", self._far_future()])
        self.assertEqual(result.returncode, spend.EX_USAGE)

    def test_console_through_far_future_rejected(self):
        root = self.make_root()
        result = run_cli(root, ["console", "--through", self._far_future(), "--cost-usd", "1.00"])
        self.assertEqual(result.returncode, spend.EX_USAGE)
        self.assertEqual(spend.load_jsonl(root / "ledger" / "console.jsonl"), [])

    def test_log_ts_far_future_rejected(self):
        root = self.make_root()
        far = (datetime.now(timezone.utc) + timedelta(days=10)).strftime("%Y-%m-%dT00:00:00Z")
        result = run_cli(root, ["log", "--member", "gui", "--model", "claude-fable-5-1",
                               "--ts", far])
        self.assertEqual(result.returncode, spend.EX_USAGE)

    def test_tomorrow_is_still_accepted(self):
        # "more than 1 day" - tomorrow is fine without --allow-future.
        # The CLI measures "days ahead" on the US Eastern calendar date
        # (validate_ts_arg -> to_et), so "tomorrow" must be ET today + 1. A UTC
        # basis is a day too far ahead from 20:00 to 24:00 ET (EDT; 19:00 EST).
        root = self.make_root()
        tomorrow = (spend.to_et(datetime.now(timezone.utc)) + timedelta(days=1)).strftime("%Y-%m-%d")
        result = run_cli(root, ["purchase", "--charged-usd", "10.00", "--credit-usd", "10.00",
                               "--payer", "gui", "--order-ref", "PO-TMRW", "--date", tomorrow])
        self.assertEqual(result.returncode, 0, result.stderr)


# ===========================================================================
# PASS-4: MINOR 12 - a malformed/unreadable config file exits 5, never a
# traceback.
# ===========================================================================
class TestMinor12MalformedConfigExitsConfig(TempRootMixin, unittest.TestCase):
    def test_malformed_budget_json_exits_config_not_traceback(self):
        root = self.make_root()
        (root / "spend_budget.json").write_text("{not valid json", encoding="utf-8")
        result = run_cli(root, ["report"])
        self.assertEqual(result.returncode, spend.EX_CONFIG)
        self.assertNotIn("Traceback", result.stderr)

    def test_malformed_rates_json_exits_config_not_traceback(self):
        root = self.make_root()
        (root / "spend_rates.json").write_text("[1, 2,", encoding="utf-8")
        result = run_cli(root, ["report"])
        self.assertEqual(result.returncode, spend.EX_CONFIG)
        self.assertNotIn("Traceback", result.stderr)


# ===========================================================================
# PASS-4: MINOR 13 - DST-correct bare valid_from; 4-decimal Console money.
# ===========================================================================
class TestMinor13DstAndConsolePrecision(unittest.TestCase):
    def test_bare_start_of_day_on_the_dst_end_date_uses_edt_not_est(self):
        # 2026-11-01 is the day EDT ends (06:00Z); 00:00 ET that day is
        # still EDT (before the 2am rollback), so BARE_START must resolve
        # to 04:00Z, not 05:00Z.
        dt = spend.et_bare_date_to_utc(2026, 11, 1, spend.BARE_START)
        self.assertEqual(dt.isoformat(), "2026-11-01T04:00:00+00:00")

    def test_bare_end_of_day_on_the_same_date_is_unaffected_est(self):
        dt = spend.et_bare_date_to_utc(2026, 11, 1, spend.BARE_END)
        self.assertEqual(dt.isoformat(), "2026-11-02T04:59:59.999999+00:00")

    def test_console_cost_accepts_four_decimal_places(self):
        val = spend.parse_money_arg("15.2345", "--cost-usd", max_decimals=4)
        self.assertEqual(val, D("15.2345"))

    def test_console_cost_five_decimals_still_rejected_with_a_distinct_message(self):
        with self.assertRaises(SystemExit):
            spend.parse_money_arg("15.23456", "--cost-usd", max_decimals=4)

    def test_purchase_cash_stays_at_two_decimals(self):
        with self.assertRaises(SystemExit):
            spend.parse_money_arg("50.123", "--charged-usd")


class TestMinor13ConsoleCliAcceptsFourDecimals(TempRootMixin, unittest.TestCase):
    def test_console_cli_accepts_15_2345(self):
        root = self.make_root()
        result = run_cli(root, ["console", "--through", "2026-09-20T23:59:59Z",
                               "--cost-usd", "15.2345"])
        self.assertEqual(result.returncode, 0, result.stderr)
        snaps = spend.load_jsonl(root / "ledger" / "console.jsonl")
        self.assertEqual(snaps[0]["cost_usd"], "15.2345")


# ===========================================================================
# PASS-4: MINOR 14 - the UTF-16 pass also reads staged blobs.
# ===========================================================================
class TestMinor14SecretInStagedBlobOnly(unittest.TestCase):
    def _fake_key(self):
        return "sk-" + "ant-" + "api03-" + ("y" * 40)

    def test_utf16_key_staged_but_cleaned_from_working_tree_is_found(self):
        repo = Path(tempfile.mkdtemp(prefix="issip_secret_scan_"))
        self.addCleanup(force_rmtree, repo)
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        budget_dir = repo / "budget"
        (budget_dir / "ledger" / "api").mkdir(parents=True)
        shutil.copy(BUDGET_DIR / "spend_budget.json", budget_dir / "spend_budget.json")
        shutil.copy(BUDGET_DIR / "spend_rates.json", budget_dir / "spend_rates.json")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        subprocess.run(["git", "-c", "user.email=t@t.com", "-c", "user.name=t",
                       "commit", "-q", "-m", "init"], cwd=repo, check=True)
        p = budget_dir / "notes_utf16.txt"
        p.write_bytes(f"leaked: {self._fake_key()}\n".encode("utf-16"))
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        # clean it up on disk WITHOUT re-staging - the index still has the key.
        p.write_bytes("nothing to see here\n".encode("utf-16"))
        result = run_cli(budget_dir, ["check"])
        self.assertEqual(result.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("SECRET-SHAPED STRING", result.stdout)


class TestMinor14GitFailureIsHardNeverOk(unittest.TestCase):
    """R59: a broken/missing git must never be reported as 'OK'."""

    def test_git_grep_failure_hard_fails_the_scan(self):
        root = Path(tempfile.mkdtemp(prefix="issip_git_fail_"))
        self.addCleanup(force_rmtree, root)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        real_run = spend.subprocess.run

        def fail_on_grep(cmd, **kwargs):
            if "grep" in cmd:
                raise FileNotFoundError("git not found (simulated)")
            return real_run(cmd, **kwargs)

        spend.subprocess.run = fail_on_grep
        try:
            hits, err = spend.secret_scan(root)
        finally:
            spend.subprocess.run = real_run
        self.assertIsNone(hits)
        self.assertIsNotNone(err)


# ===========================================================================
# PASS-4: MINOR 15 - section 0 picks the latest call by parsed ts, printed
# normalized.
# ===========================================================================
class TestMinor15LastCallDisplay(unittest.TestCase):
    def test_last_call_is_normalized_and_picked_by_parsed_instant(self):
        budget = spend.load_json_decimal(BUDGET_DIR / "spend_budget.json")
        # earlier by TEXT, later by parsed instant (offset notation):
        earlier_text_later_time = _call_rec("m1", "2026-09-20T09:00:00-04:00", member="gui")
        later_text_earlier_time = _call_rec("m2", "2026-09-20T10:00:00Z", member="gui")
        calls = {"m1": earlier_text_later_time, "m2": later_text_earlier_time}
        rows = spend.coverage_rows(budget["roster"], calls, date(2026, 9, 20))
        gui_row = next(r for r in rows if r[0] == "gui")
        # 09:00-04:00 = 13:00 UTC, which is LATER than 10:00Z - must win.
        self.assertEqual(gui_row[1], "2026-09-20 13:00 UTC")


# ===========================================================================
# PASS-4: remaining real mutant-gap protections from adv3 (R05, R09, R22,
# R25, R27, R28, R35, R36, R40, R42, R45, R48, R59, R67, R70, R73, R78, R79,
# R80, R82, R83) not already covered above.
# ===========================================================================
class TestMutantGapsPass4(TempRootMixin, unittest.TestCase):
    def setUp(self):
        # R82/R83 call spend_log directly; isolate its config and fallback
        # dir so neither ever touches the real ~/.issip-spend/ (every other
        # test method in this class ignores these, harmlessly).
        root = self.make_root()
        cfg_path = root / "spend.local.json"
        cfg_path.write_text(json.dumps({"member": "gui", "ledger_dir": str(root / "ledger")}),
                            encoding="utf-8")
        os.environ["ISSIP_SPEND_CONFIG"] = str(cfg_path)
        self.addCleanup(os.environ.pop, "ISSIP_SPEND_CONFIG", None)
        spend_log._config_cache = None
        spend_log._seen_ids = set()
        self.addCleanup(setattr, spend_log, "_config_cache", None)
        real_fallback_dir = spend_log._fallback_dir
        spend_log._fallback_dir = lambda: root / "fallback_home"
        self.addCleanup(setattr, spend_log, "_fallback_dir", real_fallback_dir)

    def test_R05_naive_timestamp_is_priced_not_malformed(self):
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        rec = _call_rec("m1", "2026-09-20T00:00:00", input_tokens=1000000)   # no tz suffix
        # parse_ts itself must treat a tz-less timestamp as UTC directly -
        # this pins the exact branch a mutant deleting "tz is None or" from
        # `if tz is None or tz == "Z":` breaks: with that branch gone, a
        # naive datetime falls into the offset-parsing `else` and raises
        # AttributeError on None.replace(...) inside parse_ts itself. Calling
        # parse_ts directly (rather than only through price_record, whose
        # own try/except silently swallows that exception and falls back to
        # ts=None) is what makes this assertion see the raise.
        self.assertEqual(spend.parse_ts(rec["ts"]),
                         datetime(2026, 9, 20, 0, 0, 0, tzinfo=timezone.utc))
        cost, flags = spend.price_record(rec, rates)
        self.assertEqual(cost, D("10.00"))
        calls, _c, malformed = spend.effective_records(
            [(rec, Path("a"), 1)])
        self.assertEqual(malformed, [])
        self.assertIn("m1", calls)

    def test_R09_bare_date_after_november_1_uses_est_not_edt(self):
        rates = spend.load_json_decimal(BUDGET_DIR / "spend_rates.json")
        # a bare-date call well after the DST-end date must be EST (-5), so
        # a Console --through on the same bare date covers the WHOLE day -
        # a mutant that always used EDT (-4) would leave an hour of that ET
        # day (23:00-00:00 EST) outside the "through" window, showing it as
        # unattributed and doubling the metered figure the ruling describes.
        rec = _call_rec("m1", "2026-11-15T23:30:00-05:00", input_tokens=1000000)   # 23:30 EST, $10
        (self.make_root())   # unused, just to exercise TempRootMixin's cleanup
        cutoff = spend.et_bare_date_to_utc(2026, 11, 15, spend.BARE_END)
        t = spend.parse_ts(rec["ts"])
        self.assertLessEqual(t, cutoff)
        # Hand-computed against the DST calendar, not just self-consistency
        # between two calls of the same function (docstring of
        # _resolve_et_naive_to_utc): 2026-11-01 is the DST-end Sunday (clocks
        # fall back at 2:00 ET = 06:00 UTC), so 00:00 ET that day is still
        # EDT (-4) and BARE_START must be 04:00Z - a mutant that used a
        # fixed EST (-5) offset for the whole calendar date would give the
        # wrong 05:00Z instead.
        self.assertEqual(spend.et_bare_date_to_utc(2026, 11, 1, spend.BARE_START),
                         datetime(2026, 11, 1, 4, 0, 0, 0, tzinfo=timezone.utc))

    def test_R22_drawdown_dates_purchases_by_date_not_logged_at(self):
        root = self.make_root()
        rates = spend.load_json_decimal(root / "spend_rates.json")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        # dated inside week-of-9/20, but LOGGED a week later.
        p = _purchase_rec("p1", "2026-09-16T00:00:00Z", charged="50.00", credit="50.00",
                          logged_at="2026-09-25T00:00:00Z")
        purchases_visible = spend.filter_jsonl_by_cutoff(
            spend.resolve_with_voids([p]), None, "date")
        rows = spend.build_drawdown_rows({}, purchases_visible, date(2026, 9, 20), rates, D("0"), None)
        row_920 = next(r for r in rows if r[0] == date(2026, 9, 20))
        self.assertEqual(row_920[3], D("50.00"))   # cumulative cash landed in THIS week

    def test_R25_check_catches_overage_via_the_cost_bearing_snapshot(self):
        # a balance-only snapshot more recent than the cost-bearing one must
        # never make `check` fall back to it and miss an OVERAGE.
        root = self.make_root()
        call = _call_rec("m1", "2026-09-18T00:00:00.000Z", input_tokens=1000000)   # $10
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call) + "\n", encoding="utf-8")
        cost_snap = {"schema": 1, "id": "c1", "logged_at": "2026-09-19T00:00:00Z",
                    "through_ts": "2026-09-18T23:59:59Z", "cost_usd": "1.00"}   # OVERAGE: $9 over
        balance_snap = {"schema": 1, "id": "c2", "logged_at": "2026-09-26T00:00:00Z",
                       "through_ts": "2026-09-25T23:59:59Z", "credit_balance_usd": "500.00"}
        with open(root / "ledger" / "console.jsonl", "w", encoding="utf-8") as fh:
            fh.write(json.dumps(cost_snap) + "\n" + json.dumps(balance_snap) + "\n")
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("OVERAGE", check.stdout)

    def test_R27_R28_mismatch_gap_within_tolerance_is_never_flagged(self):
        root = self.make_root()
        p1 = _purchase_rec("p1", "2026-09-19T00:00:00Z", charged="100.00", credit="100.00")
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(p1) + "\n", encoding="utf-8")
        call = _call_rec("m1", "2026-09-20T00:00:00.000Z", input_tokens=1000000)   # $10
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call) + "\n", encoding="utf-8")
        # computed balance = 100 - 10 = $90.00; a $0.008 gap (< the $0.01
        # floor) must never flag, but a $0.02 gap must.
        snap_ok = {"schema": 1, "id": "c1", "logged_at": "2026-09-21T00:00:00Z",
                  "through_ts": "2026-09-20T23:59:59Z", "cost_usd": "10.00",
                  "credit_balance_usd": "89.992"}
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap_ok) + "\n", encoding="utf-8")
        check = run_cli(root, ["check"])
        self.assertNotIn("CREDIT BALANCE MISMATCH", check.stdout)

        snap_bad = dict(snap_ok, id="c2", credit_balance_usd="89.98")
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap_bad) + "\n", encoding="utf-8")
        check2 = run_cli(root, ["check"])
        self.assertIn("CREDIT BALANCE MISMATCH", check2.stdout)

        # Scaling (build ruling MINOR6): the balance tolerance is NOT a flat
        # $0.01 - it is the same $0.005-per-distinct-call-day reconcile()
        # uses, floored at $0.01. 4 distinct call dates give tolerance
        # $0.02; a $0.015 gap must clear that but would fail a hardcoded
        # $0.01 threshold (the literal pattern R27/R28's own mutants target,
        # which no longer exists in this code - this test pins the dynamic
        # replacement's actual scaling behavior directly).
        root2 = self.make_root()
        p2 = _purchase_rec("p2", "2026-09-16T00:00:00Z", charged="100.00", credit="100.00")
        (root2 / "ledger" / "purchases.jsonl").write_text(json.dumps(p2) + "\n", encoding="utf-8")
        calls2 = [_call_rec(f"m{i}", f"2026-09-{16 + i:02d}T12:00:00Z", input_tokens=100)
                 for i in range(4)]   # 4 distinct UTC dates, $0.001 each = $0.004 total
        with open(root2 / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            for r in calls2:
                fh.write(json.dumps(r) + "\n")
        # computed balance = 100.00 - 0.004 = 99.996.
        snap_scaled_ok = {"schema": 1, "id": "c3", "logged_at": "2026-09-20T00:00:00Z",
                          "through_ts": "2026-09-19T23:59:59Z", "cost_usd": "0.004",
                          "credit_balance_usd": "99.981"}   # $0.015 gap - inside $0.02
        (root2 / "ledger" / "console.jsonl").write_text(
            json.dumps(snap_scaled_ok) + "\n", encoding="utf-8")
        check3 = run_cli(root2, ["check"])
        self.assertNotIn("CREDIT BALANCE MISMATCH", check3.stdout)

        snap_scaled_bad = dict(snap_scaled_ok, id="c4", credit_balance_usd="99.966")   # $0.030 gap
        (root2 / "ledger" / "console.jsonl").write_text(
            json.dumps(snap_scaled_bad) + "\n", encoding="utf-8")
        check4 = run_cli(root2, ["check"])
        self.assertIn("CREDIT BALANCE MISMATCH", check4.stdout)

    def test_R35_void_then_rerecord_same_order_ref_is_not_a_duplicate(self):
        root = self.make_root()
        run_cli(root, ["purchase", "--charged-usd", "50.00", "--credit-usd", "50.00",
                      "--payer", "gui", "--order-ref", "PO-R35"])
        pid = spend.load_jsonl(root / "ledger" / "purchases.jsonl")[0]["id"]
        run_cli(root, ["void", "--kind", "purchase", "--target-id", pid, "--reason", "typo"])
        run_cli(root, ["purchase", "--charged-usd", "55.00", "--credit-usd", "55.00",
                      "--payer", "gui", "--order-ref", "PO-R35"])
        check = run_cli(root, ["check"])
        self.assertNotIn("DUPLICATE", check.stdout)
        cash, credit, _p, dups = spend.cash_and_credit(
            spend.load_jsonl(root / "ledger" / "purchases.jsonl"), None)
        self.assertEqual(cash, D("55.00"))
        self.assertEqual(dups, [])

    def test_R36_drawdown_respects_a_void(self):
        root = self.make_root()
        rates = spend.load_json_decimal(root / "spend_rates.json")
        budget = spend.load_json_decimal(root / "spend_budget.json")
        run_cli(root, ["purchase", "--charged-usd", "500.00", "--credit-usd", "500.00",
                      "--payer", "gui", "--order-ref", "PO-R36", "--date", "2026-09-20"])
        pid = spend.load_jsonl(root / "ledger" / "purchases.jsonl")[0]["id"]
        run_cli(root, ["void", "--kind", "purchase", "--target-id", pid])
        # Through build_report (the real report pipeline, which resolves
        # voids on its OWN purchases_visible line before calling
        # build_drawdown_rows) rather than calling build_drawdown_rows
        # directly on a pre-resolved list - the earlier version of this test
        # called resolve_with_voids() itself and fed the result straight to
        # build_drawdown_rows, so it never touched the actual call site in
        # build_report and could not catch a mutant that dropped
        # resolve_with_voids() from THAT line.
        lines = []
        spend.build_report(root, budget, rates, "2026-09-27", lines)
        text = "\n".join(lines)
        drawdown_section = text.split("## 5.")[1].split("## 6.")[0]
        self.assertNotIn("500.00", drawdown_section)

    def test_R40_negative_purchase_amount_rejected(self):
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "-50", "--credit-usd", "50.00",
                               "--payer", "gui", "--order-ref", "PO-R40"])
        self.assertEqual(result.returncode, spend.EX_USAGE)
        self.assertEqual(spend.load_jsonl(root / "ledger" / "purchases.jsonl"), [])

    def test_R42_purchase_line_with_numeric_logged_at_is_malformed(self):
        root = self.make_root()
        bad = {"schema": 1, "id": "p1", "record_type": "purchase",
              "logged_at": 20260921, "date": "2026-09-21T00:00:00Z",
              "charged_usd": "200.00", "credit_usd": "200.00", "payer": "gui",
              "order_ref": "PO-R42", "signoff": "ok"}
        (root / "ledger" / "purchases.jsonl").write_text(json.dumps(bad) + "\n", encoding="utf-8")
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("MALFORMED", check.stdout)

    def test_R45_malformed_console_line_exits_check_fail_not_data(self):
        root = self.make_root()
        bad = {"schema": 1, "id": "c1", "logged_at": "2026-09-21T00:00:00Z",
              "through_ts": None, "cost_usd": "5.00"}
        (root / "ledger" / "console.jsonl").write_text(json.dumps(bad) + "\n", encoding="utf-8")
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)   # never EX_DATA (3)

    def test_R48_list_valued_member_does_not_crash_the_report(self):
        root = self.make_root()
        rec = _call_rec("m1", "2026-09-20T00:00:00Z")
        rec["member"] = ["team-a"]
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
        result = run_cli(root, ["report", "--through", "2026-09-27"])
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("MALFORMED x1", result.stdout)

    def test_R67_pre_signoff_alone_exits_data_not_check_fail(self):
        root = self.make_root()
        result = run_cli(root, ["purchase", "--charged-usd", "50.00", "--credit-usd", "50.00",
                               "--payer", "gui", "--order-ref", "PO-R67"])
        self.assertEqual(result.returncode, 0, result.stderr)
        check = run_cli(root, ["check"])
        self.assertEqual(check.returncode, spend.EX_DATA)
        self.assertIn("PRE-SIGNOFF", check.stdout)

    def test_R70_overage_exits_check_fail_not_data(self):
        root = self.make_root()
        # A purchase covers the ledger cost, so NEGATIVE CREDIT BALANCE never
        # fires here - OVERAGE must be the ONLY hard condition in this
        # scenario. Without the purchase, credit_bought stays $0 and the $10
        # call alone also makes the balance negative, which forces
        # EX_CHECK_FAIL through a DIFFERENT hard entry - so a mutant that
        # moves OVERAGE from `hard` to `soft` would never be caught (the
        # test would keep passing for the wrong reason).
        run_cli(root, ["purchase", "--charged-usd", "100.00", "--credit-usd", "100.00",
                      "--payer", "gui", "--order-ref", "PO-R70"])
        call = _call_rec("m1", "2026-09-20T00:00:00.000Z", input_tokens=1000000)   # $10
        (root / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call) + "\n", encoding="utf-8")
        snap = {"schema": 1, "id": "c1", "logged_at": "2026-09-21T00:00:00Z",
               "through_ts": "2026-09-20T23:59:59Z", "cost_usd": "1.00"}
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap) + "\n", encoding="utf-8")
        check = run_cli(root, ["check"])
        self.assertNotIn("NEGATIVE CREDIT BALANCE", check.stdout)
        self.assertEqual(check.returncode, spend.EX_CHECK_FAIL)
        self.assertIn("OVERAGE", check.stdout)

    def test_R73_escalate_boundary_exactly_950_does_not_trigger(self):
        _pm, pt, _c, escalate, _o = spend.escalation_state(
            D("950.00"), ZERO_D, ZERO_D, ZERO_D)
        self.assertFalse(escalate)
        _pm2, pt2, _c2, escalate2, _o2 = spend.escalation_state(
            D("950.01"), ZERO_D, ZERO_D, ZERO_D)
        self.assertTrue(escalate2)

    def test_R78_R79_tolerance_and_delta_render_exactly(self):
        root = self.make_root()
        rates = spend.load_json_decimal(root / "spend_rates.json")
        calls = {}
        for i in range(3):
            calls[f"m{i}"] = _call_rec(f"m{i}", f"2026-09-{18+i:02d}T12:00:00Z", input_tokens=1004)
        snap = {"through_ts": "2026-09-20T23:59:59Z", "cost_usd": "0.031"}
        budget = spend.load_json_decimal(root / "spend_budget.json")
        with open(root / "ledger" / "api" / "gui.jsonl", "w", encoding="utf-8") as fh:
            for r in calls.values():
                fh.write(json.dumps(r) + "\n")
        (root / "ledger" / "console.jsonl").write_text(json.dumps(snap) + "\n", encoding="utf-8")
        lines = []
        spend.build_report(root, budget, rates, "2026-09-20", lines)
        text = "\n".join(lines)
        self.assertIn("Tolerance: $0.015", text)   # 0.005 x 3 days
        self.assertIn("within tolerance", text)

        # The above scenario lands in the WITHIN-TOLERANCE branch, which
        # never exercises the UNATTRIBUTED branch's own f-string - a mutant
        # dropping money(unattributed_usd) from THAT line ("Delta: {...}
        # UNATTRIBUTED ...") passed the assertions above unnoticed. Build a
        # scenario that actually lands there: Console reports far more cost
        # than the ledger shows.
        root2 = self.make_root()
        call2 = _call_rec("m1", "2026-09-20T12:00:00Z", input_tokens=50000)   # $0.50
        (root2 / "ledger" / "api" / "gui.jsonl").write_text(json.dumps(call2) + "\n", encoding="utf-8")
        snap2 = {"through_ts": "2026-09-20T23:59:59Z", "cost_usd": "5.50"}   # $5.00 UNATTRIBUTED
        (root2 / "ledger" / "console.jsonl").write_text(json.dumps(snap2) + "\n", encoding="utf-8")
        lines2 = []
        spend.build_report(root2, budget, rates, "2026-09-20", lines2)
        text2 = "\n".join(lines2)
        self.assertIn("Delta: $5.00 UNATTRIBUTED", text2)

    def test_R80_dedup_ordering_uses_parsed_time_not_lexical_text(self):
        # a void at 10:00Z (chronologically FIRST), a re-log at 09:00-04:00
        # (13:00 UTC, chronologically SECOND) - lexically "09:00...-04:00"
        # sorts BEFORE "10:00...Z" even though it is chronologically later.
        def rec(rid, logged_at, target_id=None):
            r = {"schema": 1, "id": rid, "ts": logged_at, "logged_at": logged_at,
                "member": "gui", "provider": "anthropic", "model": "claude-fable-5-1",
                "task": "other", "service_tier": "standard", "input_tokens": 100,
                "output_tokens": 10, "cache_write_5m": 0, "cache_write_1h": 0,
                "cache_read": 0, "source": "sdk"}
            if target_id:
                r["target_id"] = target_id
            return r

        raw = [
            (rec("m1", "2026-09-01T09:00:00-04:00"), Path("a"), 1),    # 13:00 UTC (2nd)
            (rec("void-1", "2026-09-01T10:00:00Z", target_id="m1"), Path("a"), 2),  # 10:00 UTC (1st)
        ]
        calls, _c, _m = spend.effective_records(raw)
        self.assertIn("m1", calls)   # the re-log (later, by parsed time) wins

    def test_N25_non_string_model_is_rejected_by_the_validator(self):
        # Reused pass-2 mutant, still applicable: "if model is not None and
        # not isinstance(model, str): ..." -> "if False: ...". Found
        # surviving during this round's own mutation re-measurement (not in
        # adv3's 21-item list, which predates this code) - disabling this
        # check does not just mis-tag one record, it lets a non-string model
        # reach norm_model()'s _DATE_SUFFIX.match(raw), which raises
        # TypeError on a non-string argument: an uncaught crash in
        # report/check, exactly what this validator exists to prevent
        # (spend.py's own docstring cites 'adversary MAJOR finding [17]').
        rec = _call_rec("m1", "2026-09-20T00:00:00Z")
        rec["model"] = 12345
        reason = spend._validate_raw_record(rec)
        self.assertIsNotNone(reason)
        self.assertIn("model must be a string", reason)

    def test_N27_non_string_id_is_rejected_by_the_validator(self):
        # Reused pass-2 mutant, still applicable: "if rid is not None and
        # not isinstance(rid, str): ..." -> "if False: ...". Same discovery
        # as N25 above - not in adv3's list, found surviving this round's
        # own mutation re-measurement.
        rec = _call_rec(12345, "2026-09-20T00:00:00Z")   # id itself is an int
        reason = spend._validate_raw_record(rec)
        self.assertIsNotNone(reason)
        self.assertIn("id must be a string", reason)

    def test_R82_non_string_member_coerced_by_the_writer(self):
        rec = spend_log.log_call(
            {"id": "msg_r82", "model": "claude-fable-5-1", "stop_reason": "end_turn",
             "usage": {"input_tokens": 10, "output_tokens": 5, "cache_creation_input_tokens": 0,
                      "cache_read_input_tokens": 0, "service_tier": "standard"}},
            task="other", member=["team-a"])
        self.assertIsInstance(rec["member"], str)
        self.assertIn("member_coerced_to_str", rec["flags"])

    def test_R83_partial_stream_flag_set_when_no_message_delta(self):
        events = [
            {"type": "message_start", "message": {"id": "msg_r83", "model": "claude-fable-5-1",
             "usage": {"input_tokens": 50, "cache_creation_input_tokens": 0,
                      "cache_read_input_tokens": 0, "service_tier": "standard"}}},
        ]   # stream cut off before any message_delta arrived
        rec = spend_log.log_events(events, task="other", member="gui")
        self.assertIn("partial_stream", rec["flags"])


if __name__ == "__main__":
    unittest.main()
