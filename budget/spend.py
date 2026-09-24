#!/usr/bin/env python
"""spend.py - the ISSIP capstone cash spend tracker (Treasurer's instrument).

Cash only (Gui, decision 1, 2026-09-23): Table 2 Actual is prepaid API credit
BOUGHT, never metered use. Metered use is shown against that credit. Free-tier
and Claude Code subscription use are $0 and are never valued here (see
ClaudeBrain/_skills/token-ledger for that separate, value-only meter).

Usage:
    python spend.py [--root PATH] [--as-of TIMESTAMP] <subcommand> [options]

Subcommands:
    init        write budget/spend.local.json (member identity + ledger dir)
    log         append one manual call record (non-Python code, backfills)
    purchase    record a cash outflow for prepaid API credit
    grant       record credit received at $0 cash (promo credit, opening balance)
    void        correct a prior record without rewriting it (own id, target_id)
    signoff     record a written sign-off that clears PRE-SIGNOFF; moves no cash
    console     record an Anthropic Console usage/balance snapshot
    report      render the WSU markdown report (sections 0-6)
    scenarios   render the sign-off scenarios page (S0-S3)
    check       validate the ledger; non-zero exit on any hard failure

--as-of TIMESTAMP: filters every raw record (calls, voids, purchases, grants,
    signoffs, console snapshots) on its own logged_at, BEFORE dedup/void
    resolution - so a published report can be reproduced exactly as it looked
    at that moment, even after later corrections land. Default: everything
    known now (no filter). This is orthogonal to --through, which filters by
    each call's own event time (ts), never by when it was logged.

Exit codes (build ruling M7, pass-3 - `report` is for pasting into slides and
is NEVER the gate; `check` is):
    0  EX_OK           success. `report`/`scenarios` return this whenever they
                        rendered at all - every problem they found shows in
                        the report's own Flags line (including MALFORMED xN),
                        never in the exit code.
    2  EX_USAGE        bad command-line arguments, or a CLI timestamp/money
                        argument that failed validation AT WRITE TIME (never
                        stored, never a traceback)
    3  EX_DATA         `check` found a DATA WARNING, not an error: UNPRICED
                        (unknown model, including an interrupted stream's
                        partial record), UNKNOWN TASK, PRE-SIGNOFF, or
                        RATE_PREDATES_VALID_FROM
    4  EX_CHECK_FAIL   `check` found a hard failure: MALFORMED record (calls,
                        purchases or console snapshots), id conflict, a
                        non-empty <member>.errors.jsonl, negative credit
                        balance, OVERAGE, CREDIT BALANCE MISMATCH, or a
                        secret-shaped string found (or the scan itself
                        failing to run - never reported as "OK")
    5  EX_CONFIG       could not find/read a required file (spend_budget.json,
                        spend_rates.json) or a required argument's target file

Money: Decimal everywhere. JSON is loaded with parse_float=Decimal so no float
ever enters a dollar computation. Internal totals stay exact Decimal; rounding
(ROUND_HALF_UP) happens ONLY when a number is formatted for display, stated in
every report's footer. $/call and $/run figures display to 4 decimals; plain
dollar figures display to 2 (cents).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import uuid
from collections import defaultdict, OrderedDict
from datetime import datetime, date, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP, ROUND_FLOOR, InvalidOperation
from pathlib import Path

SCHEMA_VERSION = 1
HERE = Path(__file__).resolve().parent

EX_OK, EX_USAGE, EX_DATA, EX_CHECK_FAIL, EX_CONFIG = 0, 2, 3, 4, 5

CENT = Decimal("0.01")
THREE_PL = Decimal("0.001")
FOUR_PL = Decimal("0.0001")
ZERO = Decimal("0")

# Bare-date resolution modes for parse_ts (build ruling B2, pass-3): a bare
# YYYY-MM-DD means a different ET instant depending on WHERE it is used -
# never one blanket rule. noon: purchase/grant/log --date (unchanged from
# pass-2). end: Console --through, --as-of. start: a rate card's valid_from.
BARE_NOON, BARE_START, BARE_END = "noon", "start", "end"

# Lines whose "run" (not "call") counts drive the runs-left headline (build
# ruling 3). Kept as a code constant, not a spend_budget.json field: the JSON
# is a read-only input this task may not restructure, and the CLI already
# hard-codes these two slugs (tuning, e2e) throughout the forecast.
ITERATION_SLUGS = ("tuning", "e2e")

_MISSING_SIGNOFF_VALUES = {"", "none", "pending", "tbd"}


# =========================================================================
# Decimal / display helpers
# =========================================================================
def D(x):
    """Coerce anything JSON-ish into an exact Decimal. Never via float()."""
    if isinstance(x, Decimal):
        return x
    if x is None:
        return ZERO
    if isinstance(x, bool):
        return Decimal(1) if x else ZERO
    if isinstance(x, int):
        return Decimal(x)
    return Decimal(str(x))


def safe_tok(x):
    """Coerce a token-count-ish field on a CALL RECORD to a Decimal, defaulting
    to 0 for anything that is not a clean number. Ledger lines can be hand-
    edited or come from a fuzzed/garbage caller (spend_log never raises, but a
    line written some other way might carry anything); pricing must never
    crash on it (adversary findings [17], MINOR 'log_call can raise' and the
    general 'never a crash' robustness ruling) - a value this cannot make
    sense of prices as 0 tokens, it is never a reason to abort the report."""
    if x is None:
        return ZERO
    if isinstance(x, bool):
        return Decimal(1) if x else ZERO
    if isinstance(x, (int, Decimal)):
        return D(x)
    if isinstance(x, str):
        try:
            return D(x)
        except InvalidOperation:
            return ZERO
    return ZERO  # dict, list, or anything else - never crash


def safe_int(x):
    try:
        return int(safe_tok(x))
    except Exception:
        return 0


def money(x):
    """Round HALF_UP to the cent for display only. Never used for internal math."""
    q = D(x).quantize(CENT, rounding=ROUND_HALF_UP)
    neg = q < 0
    q = abs(q)
    s = f"${q:,.2f}"
    return "-" + s if neg else s


def usd4(x):
    q = D(x).quantize(FOUR_PL, rounding=ROUND_HALF_UP)
    neg = q < 0
    q = abs(q)
    s = f"${q:,.4f}"
    return "-" + s if neg else s


def usd3(x):
    """3-decimal display, used only for the reconciliation Tolerance line
    (adversary MINOR finding T1: displaying the real $0.005 x N tolerance
    rounded to the cent made a genuine within-tolerance case read as a
    bigger, wrong-looking number)."""
    q = D(x).quantize(THREE_PL, rounding=ROUND_HALF_UP)
    neg = q < 0
    q = abs(q)
    s = f"${q:,.3f}"
    return "-" + s if neg else s


def pct(numer, denom):
    if not denom:
        return "n/a"
    return f"{(numer / denom * 100):.1f}%"


def load_json_decimal(path):
    """Never a raw traceback (build ruling MINOR12): an unreadable file (bad
    permissions, gone between the is_file() check and the read) or malformed
    JSON both exit 5 (EX_CONFIG) with one line - the module's docstring has
    always promised this exit code for a broken config file, but the old
    version let json.JSONDecodeError/OSError propagate straight out of
    main(), an uncaught traceback at exit code 1."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        die(EX_CONFIG, f"could not read {path}: {exc}")
    try:
        return json.loads(text, parse_float=Decimal)
    except Exception as exc:
        die(EX_CONFIG, f"malformed JSON in {path}: {exc}")


def signoff_missing(v):
    """True when a signoff value counts as "no written sign-off yet" (build
    ruling 6): "", None, and "none"/"pending"/"tbd" in any case."""
    if v is None:
        return True
    return str(v).strip().lower() in _MISSING_SIGNOFF_VALUES


# =========================================================================
# US Eastern week bucketing - stdlib only, computed (not zoneinfo: no tzdata
# on this machine per the build plan / critic finding [10]).
# =========================================================================
def _nth_sunday_utc(year, month, n, hour_utc):
    """The n-th Sunday of `month` in `year`, as a UTC datetime at `hour_utc`."""
    d = date(year, month, 1)
    offset = (6 - d.weekday()) % 7          # weekday(): Mon=0 .. Sun=6
    d = d + timedelta(days=offset + 7 * (n - 1))
    return datetime(d.year, d.month, d.day, hour_utc, 0, tzinfo=timezone.utc)


def us_eastern_offset_hours(dt_utc):
    """UTC-4 (EDT) from the 2nd Sunday of March 07:00 UTC (= 2:00 AM EST) through
    the 1st Sunday of November 06:00 UTC (= 2:00 AM EDT); UTC-5 (EST) otherwise.
    Computed per year, not hard-coded to 2026 - the 2026 boundary the build plan
    names (2026-11-01T06:00Z) falls out of this formula, it is not looked up."""
    year = dt_utc.year
    dst_start = _nth_sunday_utc(year, 3, 2, 7)
    dst_end = _nth_sunday_utc(year, 11, 1, 6)
    return -4 if dst_start <= dt_utc < dst_end else -5


def to_et(dt_utc):
    off = us_eastern_offset_hours(dt_utc)
    return dt_utc + timedelta(hours=off)


def week_ending_sunday(d):
    """The Sunday that ends the ET week containing calendar date `d`."""
    days_to_sun = (6 - d.weekday()) % 7
    return d + timedelta(days=days_to_sun)


def week_start_monday(sunday_d):
    return sunday_d - timedelta(days=6)


# ISO-8601-ish timestamp: date, optional time+frac+tz. ONE strict regex, no
# datetime.fromisoformat fallback of any kind (build ruling M1, pass-3): the
# fallback was itself the residual cross-version bug (adversary MAJOR finding
# [new-1] on top of the original [18]) - fromisoformat's accepted grammar
# differs between Python versions AND accepts forms (bare "T" separators,
# compact "20260922T120000Z") this tool never promises to support, so calls
# written in one of those forms priced differently depending on which
# interpreter happened to run the report. Accepted here, identically on every
# supported version: YYYY-MM-DD, optionally + T/space + HH:MM or HH:MM:SS,
# optionally + a '.' or ',' fraction of any digit count, optionally + Z /
# +HH / +HHMM / +HH:MM. Anything else - including a bare epoch number, which
# has no '-' at all - fails to match and raises: MALFORMED, per ruling M1.
_TS_RE = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2})"
    r"(?:[T ](?P<time>\d{2}:\d{2}(?::\d{2})?)"
    r"(?:[.,](?P<frac>\d+))?"
    r"(?P<tz>Z|[+-]\d{2}(?::?\d{2})?)?)?$"
)


def parse_ts(s, bare=BARE_NOON):
    """Parse an ISO-8601-ish UTC timestamp. A bare YYYY-MM-DD date (no time
    part) is resolved per `bare` (BARE_NOON/BARE_START/BARE_END, build ruling
    B2, pass-3) - never one universal rule: a purchase/grant/log --date stays
    ET noon (pass-2 default, unchanged), a Console --through or --as-of means
    the END of that ET day, and a rate card's valid_from means the START of
    that ET day. Raises ValueError on anything the regex does not match -
    callers decide what that means (MALFORMED, a CLI exit 2, etc.)."""
    s = str(s).strip()
    m = _TS_RE.match(s)
    if not m:
        raise ValueError(f"unparseable timestamp: {s!r}")
    y, mo, d = (int(x) for x in m.group("date").split("-"))
    if m.group("time") is None:
        return et_bare_date_to_utc(y, mo, d, bare)
    time_parts = m.group("time").split(":")
    hh, mm = int(time_parts[0]), int(time_parts[1])
    ss = int(time_parts[2]) if len(time_parts) > 2 else 0
    frac = (m.group("frac") or "").ljust(6, "0")[:6]
    micros = int(frac) if frac else 0
    dt = datetime(y, mo, d, hh, mm, ss, micros)
    tz = m.group("tz")
    if tz is None or tz == "Z":
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        tzs = tz.replace(":", "")
        sign = 1 if tzs[0] == "+" else -1
        thh = int(tzs[1:3])
        tmm = int(tzs[3:5]) if len(tzs) >= 5 else 0
        dt = dt.replace(tzinfo=timezone(sign * timedelta(hours=thh, minutes=tmm)))
    return dt.astimezone(timezone.utc)


def _resolve_et_naive_to_utc(naive):
    """A naive ET wall-clock datetime -> UTC, self-consistently: try each
    candidate offset (-4 EDT, -5 EST), convert, and keep the one whose
    resulting UTC instant is ITSELF in that offset's own window. Never a
    single anchor instant borrowed from elsewhere in the same calendar day
    (build ruling MINOR13, pass-4): the old anchor - a fixed 16:00 UTC on
    that date, used to pick ONE offset for start/noon/end alike - was wrong
    for BARE_START on the very date DST changes, because 00:00 ET and the
    anchor can straddle the transition. On 2026-11-01 (EDT ends 06:00 UTC
    that day) the old code picked EST for the whole day, so 00:00 ET (still
    EDT, before the 2am rollback) resolved to 05:00Z instead of the correct
    04:00Z. This self-consistent search gets every one of start/noon/end
    right even on a transition date; on any ordinary day both branches would
    agree, since only a transition date's early hours can differ."""
    for off in (-4, -5):
        candidate = naive.replace(tzinfo=timezone.utc) - timedelta(hours=off)
        if us_eastern_offset_hours(candidate) == off:
            return candidate
    # Wall-clock time skipped by the spring-forward jump (2:00-3:00 ET on the
    # DST-start Sunday) has no self-consistent answer either way; EST is the
    # nearest defensible fallback (no bare valid_from/date/through in this
    # tool's real data falls in that 1-hour gap).
    return naive.replace(tzinfo=timezone.utc) - timedelta(hours=-5)


def et_bare_date_to_utc(y, mo, d, which):
    """A bare calendar date's ET wall-clock instant, converted to UTC. `which`
    is BARE_START (00:00:00.000000 ET), BARE_NOON (12:00:00 ET, the pass-2
    default) or BARE_END (23:59:59.999999 ET), resolved self-consistently
    (see `_resolve_et_naive_to_utc`) rather than via one borrowed anchor."""
    if which == BARE_START:
        naive = datetime(y, mo, d, 0, 0, 0, 0)
    elif which == BARE_END:
        naive = datetime(y, mo, d, 23, 59, 59, 999999)
    else:
        naive = datetime(y, mo, d, 12, 0, 0, 0)
    return _resolve_et_naive_to_utc(naive)


def et_week_end_of_utc_instant(dt_utc):
    return week_ending_sunday(to_et(dt_utc).date())


def et_sunday_to_utc_end_of_day(sunday_d):
    """The UTC instant that is 23:59:59.999999 ET on `sunday_d` - the cutoff a
    --through <week-ending Sunday> resolves to."""
    off = us_eastern_offset_hours(datetime(sunday_d.year, sunday_d.month,
                                            sunday_d.day, 12, 0, tzinfo=timezone.utc))
    # end of day ET = 23:59:59.999999 ET = next day 00:00 ET minus 1us
    naive_end = datetime(sunday_d.year, sunday_d.month, sunday_d.day, 23, 59, 59, 999999)
    return (naive_end - timedelta(hours=off)).replace(tzinfo=timezone.utc)


# =========================================================================
# root / config
# =========================================================================
def resolve_root(args_root):
    return Path(args_root).resolve() if args_root else HERE


def load_rates(root):
    p = Path(root) / "spend_rates.json"
    if not p.is_file():
        die(EX_CONFIG, f"rate card not found: {p}")
    return load_json_decimal(p)


def load_budget(root):
    p = Path(root) / "spend_budget.json"
    if not p.is_file():
        die(EX_CONFIG, f"budget file not found: {p}")
    return load_json_decimal(p)


def die(code, msg):
    print(f"spend.py: {msg}", file=sys.stderr)
    sys.exit(code)


# Build ruling B5, pass-3: digits, at most one '.' decimal point, an optional
# leading '$', and commas ONLY as strict US thousands separators (groups of
# exactly 3). A decimal comma ("50,00"), European "1.000,00", a stray "1,5",
# NaN, Infinity, and a leading '-' all fail this and are rejected - the old
# `.replace(",", "")` accepted every one of those and silently recorded the
# wrong amount (adversary BLOCKER finding: money parsing strips every comma).
_MONEY_RE = re.compile(r"^\$?(\d{1,3}(,\d{3})*|\d+)(\.\d+)?$")
_MONEY_BAD_MSG = " - use a dot for decimals, e.g. 50.00"


def parse_money_arg(s, argname="amount", max_decimals=2):
    """CLI money arguments accept plain numbers or '$1,000.00' style. Exits 2
    with a one-line error on genuine garbage - never a traceback, and never
    a stored bad value. Rejects NaN/Infinity/negatives (none of those match
    _MONEY_RE - there is no letter, sign or exponent in it). `max_decimals`
    is 2 for cash figures (purchase/grant), 4 for Console cost/balance
    figures (build ruling MINOR13: those are read straight off the Console
    UI, which shows 4 decimal places, and '15.2345' used to be rejected with
    the same "use a dot" message a genuinely malformed string gets - the two
    failure modes now get their own distinct message, per the ruling's
    'the error message says which rule failed')."""
    if s is None:
        return None
    t = str(s).strip()
    if not _MONEY_RE.match(t):
        die(EX_USAGE, f"invalid {argname}: {s!r} is not a valid money amount"
                      f"{_MONEY_BAD_MSG}")
    body = t[1:] if t.startswith("$") else t
    body = body.replace(",", "")
    try:
        val = Decimal(body)
    except InvalidOperation:
        die(EX_USAGE, f"invalid {argname}: {s!r} is not a valid money amount"
                      f"{_MONEY_BAD_MSG}")
    exponent = val.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -max_decimals:
        die(EX_USAGE, f"invalid {argname}: {s!r} has {-exponent} decimal place(s) "
                      f"- at most {max_decimals} allowed here")
    return val


def parse_as_of_arg(s):
    """--as-of: a bare date means the END of that ET day (build ruling B2),
    same as a Console --through - both are 'as it stood by the end of this
    day', never noon."""
    if not s:
        return None
    try:
        return parse_ts(s, bare=BARE_END)
    except Exception:
        die(EX_USAGE, f"invalid --as-of timestamp: {s!r}")


def validate_ts_arg(s, argname, bare=BARE_NOON, default_now=True, allow_future=True):
    """Parse & validate a CLI timestamp argument AT WRITE TIME (build ruling
    B2: 'every time argument is validated when written; an unparseable value
    exits 2 with one line, never a traceback, never a stored bad value').
    Returns the ORIGINAL string (unchanged) on success, so a human-entered
    bare date like '2026-09-21' stays readable in the ledger - every later
    reader re-parses it with the SAME `bare` mode this function used, so the
    resolved instant stays consistent. `s` is None -> now() (never validated,
    always well-formed). `allow_future=False` (build ruling MINOR11) rejects
    a date more than 1 US-Eastern calendar day ahead of now, unless the
    caller passed --allow-future - a typo'd year exits 2 instead of quietly
    reporting no data for the actual period until someone notices."""
    if s is None:
        return now_iso() if default_now else None
    try:
        parsed = parse_ts(s, bare=bare)
    except Exception:
        die(EX_USAGE, f"invalid {argname}: {s!r} - expected YYYY-MM-DD or a full "
                      "ISO-8601 timestamp (YYYY-MM-DDTHH:MM[:SS[.ffffff]][Z|+HH:MM])")
    if not allow_future:
        today_et = to_et(datetime.now(timezone.utc)).date()
        given_et = to_et(parsed).date()
        if (given_et - today_et).days > 1:
            die(EX_USAGE, f"invalid {argname}: {s!r} is more than 1 day in the future "
                          "(US Eastern) - pass --allow-future to record it anyway")
    return s


# =========================================================================
# pricing
# =========================================================================
_DATE_SUFFIX = re.compile(r"^(.*)-(\d{8})$")


def norm_model(raw, rates):
    """(normalized_name, flags). Does not itself decide unknown - caller checks
    membership in rates['models']. `raw` must already be a string or falsy -
    callers are responsible for rejecting a non-string model as malformed
    before it reaches here (adversary MAJOR finding [17])."""
    if not raw:
        return raw, ["unknown_model"]
    alias = rates.get("alias_map", {}) or {}
    if raw in alias:
        return alias[raw], []
    models = rates.get("models", {}) or {}
    if raw in models:
        return raw, []
    m = _DATE_SUFFIX.match(raw)
    if m and m.group(1) in models:
        return m.group(1), ["model_normalized_by_date_strip"]
    return raw, []


TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_write_5m",
                "cache_write_1h", "cache_read")
_RATE_KEY = {"input_tokens": "input", "output_tokens": "output",
             "cache_write_5m": "cache_write_5m", "cache_write_1h": "cache_write_1h",
             "cache_read": "cache_read"}


def select_rate_row(entry, ts):
    """A model's rate-card entry is either one rate-row dict, or a list of
    dated versions (build ruling 9). Picks the latest valid_from <= ts; if
    the call predates every version, still prices it (using the earliest
    version) but flags RATE_PREDATES_VALID_FROM. Returns (row, flags)."""
    rows = [entry] if isinstance(entry, dict) else list(entry)

    def vf(row):
        v = row.get("valid_from")
        if not v:
            return None
        try:
            # a bare valid_from means the START of that ET day (build ruling
            # B2) - MINOR finding: it used to resolve at noon ET, the generic
            # default, which could misprice a call in the first half of the
            # day the new rate actually took effect.
            return parse_ts(v, bare=BARE_START)
        except Exception:
            return None

    rows_sorted = sorted(rows, key=lambda r: (vf(r) is None, vf(r) or datetime.min.replace(tzinfo=timezone.utc)))
    chosen = None
    for row in rows_sorted:
        rvf = vf(row)
        if ts is None or rvf is None or rvf <= ts:
            chosen = row
        else:
            break
    flags = []
    if chosen is None:
        chosen = rows_sorted[0]
        flags.append("RATE_PREDATES_VALID_FROM")
    return chosen, flags


def price_record(rec, rates):
    """(cost: Decimal|None, flags: list[str]). None means unpriceable (unknown
    model) - caller must show it as UNPRICED, never silently as $0."""
    raw_model = rec.get("model")
    norm, flags = norm_model(raw_model, rates)
    models = rates.get("models", {}) or {}
    if norm not in models:
        return None, ["unknown_model"] + flags
    try:
        ts = parse_ts(rec.get("ts")) if rec.get("ts") else None
    except Exception:
        ts = None
    row, vf_flags = select_rate_row(models[norm], ts)
    flags = flags + vf_flags

    token_cost = ZERO
    for f in TOKEN_FIELDS:
        n = safe_tok(rec.get(f))
        if not n:
            continue
        rate = row.get(_RATE_KEY[f])
        if rate is None:
            return None, ["unpriceable_field:" + f] + flags
        token_cost += n * D(rate) / Decimal(1000000)

    is_batch = (rec.get("service_tier") == "batch") or (rec.get("source") == "batch")
    if is_batch:
        token_cost = token_cost * D(rates.get("batch_multiplier", "1"))

    web = safe_tok(rec.get("web_search_requests"))
    web_cost = ZERO
    if web:
        web_cost = web / Decimal(1000) * D(rates.get("web_search_per_1000", "0"))

    cost = token_cost + web_cost
    rec_flags = rec.get("flags") or []
    if isinstance(rec_flags, list):
        for f in ("cache_split_assumed", "billing_unverified"):
            if f in rec_flags:
                flags.append(f)
    return cost, flags


# =========================================================================
# ledger loading
# =========================================================================
REQUIRED_CALL_KEYS = ("schema", "id", "ts", "logged_at", "member", "provider",
                      "model", "task", "service_tier", "input_tokens",
                      "output_tokens", "cache_write_5m", "cache_write_1h",
                      "cache_read", "source")


def ledger_api_dir(root):
    return Path(root) / "ledger" / "api"


def iter_ledger_files(root):
    d = ledger_api_dir(root)
    if not d.is_dir():
        return []
    return sorted(p for p in d.glob("*.jsonl") if not p.name.endswith(".errors.jsonl"))


def errors_files(root):
    """Non-empty <member>.errors.jsonl files (spend_log's write-failure
    fallback). These are invisible to iter_ledger_files on purpose - a record
    that failed to write normally never pretends to be a normal call - but a
    non-empty one means data spend_log tried and failed to log, so `check`
    and `report` both surface it (build ruling 7 / adversary finding [16])."""
    d = ledger_api_dir(root)
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.glob("*.errors.jsonl")):
        try:
            if p.stat().st_size > 0:
                out.append(p)
        except OSError:
            continue
    return out


def count_jsonl_lines(path):
    n = 0
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.strip():
                    n += 1
    except OSError:
        pass
    return n


_TOKEN_DIGITS_RE = re.compile(r"^\d+$")


def _valid_token_field(v):
    """True for a valid non-negative token count: None (absent, callers
    treat it as 0), a non-negative int (bool excluded), or a string of
    ASCII digits only. Anything else - a negative number, a decimal, a
    comma-grouped string, "NaN" - is invalid (build ruling MINOR9, pass-4:
    'token fields must be non-negative integers... anything else ->
    MALFORMED, never a crash, never netting' - a negative int used to net
    silently against the total, and a comma/NaN string priced as 0 instead
    of flagging the record)."""
    if v is None:
        return True
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return v >= 0
    if isinstance(v, str):
        return bool(_TOKEN_DIGITS_RE.match(v.strip()))
    return False


def _validate_raw_record(rec):
    """None if `rec` is a well-shaped call or void record; else a short
    reason string. Never raises. Catches exactly the shapes that used to
    crash effective_records/norm_model/price_record on fuzzed input
    (adversary MAJOR finding [17], and the general 'never a crash' rule):
    a line that isn't a JSON object, a non-string id/target_id/logged_at
    (each is used as a dict/set key or sort key downstream - a non-string
    here is a a crash, not just a type mismatch), a non-string model, and a
    missing or unparseable ts. Also catches a call missing one of the
    REQUIRED_CALL_KEYS (build ruling MINOR10, pass-4: this used to be
    checked only inside `check`'s own loop, so `report` counted such a line
    as a normal call with 'Flags: none' while `check` hard-failed on it -
    moving the check here makes both agree, MALFORMED in both) and a
    non-integer/negative token field (build ruling MINOR9)."""
    if not isinstance(rec, dict):
        return f"record is not a JSON object (got {type(rec).__name__})"
    rid = rec.get("id")
    if rid is not None and not isinstance(rid, str):
        return f"id must be a string (got {type(rid).__name__})"
    target = rec.get("target_id")
    if target is not None and not isinstance(target, str):
        return f"target_id must be a string (got {type(target).__name__})"
    la = rec.get("logged_at")
    if la is not None and not isinstance(la, str):
        return f"logged_at must be a string (got {type(la).__name__})"
    if target:
        return None  # a void record - the smaller field set below doesn't apply
    model = rec.get("model")
    if model is not None and not isinstance(model, str):
        return f"model must be a string (got {type(model).__name__})"
    task = rec.get("task")
    if task is not None and not isinstance(task, str):
        return f"task must be a string (got {type(task).__name__})"
    member = rec.get("member")
    if member is not None and not isinstance(member, str):
        return f"member must be a string (got {type(member).__name__})"
    missing = [k for k in REQUIRED_CALL_KEYS if k not in rec]
    if missing:
        return f"missing required key(s): {', '.join(missing)}"
    for f in TOKEN_FIELDS + ("web_search_requests",):
        if not _valid_token_field(rec.get(f)):
            return f"{f} must be a non-negative integer (got {rec.get(f)!r})"
    ts = rec.get("ts")
    if ts is None:
        return "missing ts"
    try:
        parse_ts(ts)
    except Exception:
        return f"invalid ts {ts!r}"
    return None


def load_raw_records(root):
    """[(record dict, file Path, line no)] across every ledger/api/*.jsonl,
    malformed lines reported via a special {'_malformed': True, ...} entry
    rather than raising, so `check` can report them instead of crashing."""
    out = []
    for path in iter_ledger_files(root):
        try:
            with open(path, "r", encoding="utf-8", newline="") as fh:
                for lineno, line in enumerate(fh, 1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line, parse_float=Decimal)
                    except Exception as exc:
                        out.append(({"_malformed": True, "_error": f"JSON decode error: {exc}"}, path, lineno))
                        continue
                    err = _validate_raw_record(rec)
                    if err:
                        out.append(({"_malformed": True, "_error": err}, path, lineno))
                        continue
                    out.append((rec, path, lineno))
        except OSError:
            continue
    return out


def filter_raw_by_as_of(raw, as_of_utc):
    """--as-of: keep only raw (call/void) events whose OWN logged_at is at or
    before the cutoff, applied BEFORE dedup/void resolution (build ruling 5).
    A malformed entry has no reliable logged_at to filter on, so it always
    passes through (it will still be reported by `check` regardless)."""
    if as_of_utc is None:
        return raw
    out = []
    for rec, path, lineno in raw:
        if rec.get("_malformed"):
            out.append((rec, path, lineno))
            continue
        la = rec.get("logged_at")
        try:
            la_dt = parse_ts(la) if la else None
        except Exception:
            la_dt = None
        if la_dt is None or la_dt <= as_of_utc:
            out.append((rec, path, lineno))
    return out


CALL_SIGNATURE_FIELDS = ("model", "input_tokens", "output_tokens", "cache_write_5m",
                          "cache_write_1h", "cache_read", "service_tier", "task",
                          "member", "source")


def _signature(rec):
    out = []
    for f in CALL_SIGNATURE_FIELDS:
        v = rec.get(f)
        if isinstance(v, (dict, list)):
            v = repr(v)   # keep the tuple hashable no matter what a line carries
        out.append(v)
    return tuple(out)


def _logged_at_sort_key(logged_at_str):
    """Parse a logged_at for ordering purposes; an unparseable/empty value
    sorts first (datetime.min), never crashes the sort (adversary MINOR
    finding P17 - dedup/void ordering must compare parsed instants)."""
    try:
        return parse_ts(logged_at_str)
    except Exception:
        return datetime.min.replace(tzinfo=timezone.utc)


def effective_records(raw):
    """Reduce raw (record, file, line) tuples to:
      calls: {id: effective record dict}   (voided ids excluded)
      conflicts: [(id, [(file, line, signature), ...])]   call-vs-call payload mismatches
      malformed: [(file, line, error)]
    Semantics: events sharing an id are ordered by logged_at; the LAST event
    decides the id's status - a void event drops it, a call event's payload
    (re-logged after a void, or simply repeated) is what shows. All call-type
    events sharing an id must carry an identical signature; if not, it is a
    conflict (reported, not silently resolved). When several call events for
    the same id ARE identical (a union-merge duplicate, adversary BLOCKER
    finding [3]), the EARLIEST logged_at copy is kept as the representative
    record - re-writing identical content later must not change which
    reporting period the call is later found to belong to."""
    malformed = []
    by_id = defaultdict(list)   # id -> [(logged_at, kind, rec, file, line)]
    for rec, path, lineno in raw:
        if rec.get("_malformed"):
            malformed.append((path, lineno, rec.get("_error")))
            continue
        rid = rec.get("id")
        if not rid:
            malformed.append((path, lineno, "record has no id"))
            continue
        target = rec.get("target_id")
        logged_at = rec.get("logged_at") or rec.get("ts") or ""
        if target:
            # A void's OWN id is not a call id - it must be grouped under the id
            # it targets, or it would never affect that id's status at all.
            by_id[target].append((logged_at, "void", rec, path, lineno))
        else:
            by_id[rid].append((logged_at, "call", rec, path, lineno))

    calls = {}
    conflicts = []
    for rid, events in by_id.items():
        # Sort by the PARSED instant, never the raw text (adversary MINOR
        # finding P17): "09:00:00-04:00" and "12:30:00Z" sort correctly by
        # chronological order (13:00 UTC vs 12:30 UTC) only if parsed first -
        # lexical string order gets it backwards whenever two events use
        # different offset notations.
        events.sort(key=lambda e: _logged_at_sort_key(e[0]))
        call_events = [e for e in events if e[1] == "call"]
        identical = True
        if len(call_events) > 1:
            sigs = {_signature(e[2]) for e in call_events}
            if len(sigs) > 1:
                conflicts.append((rid, [(str(e[3]), e[4], _signature(e[2])) for e in call_events]))
                identical = False
        last_logged_at, last_kind, last_rec, _p, _l = events[-1]
        if last_kind == "call":
            if len(call_events) > 1 and identical:
                calls[rid] = call_events[0][2]   # earliest logged_at of the identical set
            else:
                calls[rid] = last_rec
    return calls, conflicts, malformed


def load_effective_calls(root, as_of_utc=None):
    raw = load_raw_records(root)
    raw = filter_raw_by_as_of(raw, as_of_utc)
    return effective_records(raw)


# =========================================================================
# purchases / grants / signoffs / console
# =========================================================================
def purchases_path(root):
    return Path(root) / "ledger" / "purchases.jsonl"


def console_path(root):
    return Path(root) / "ledger" / "console.jsonl"


def load_jsonl(path):
    out = []
    p = Path(path)
    if not p.is_file():
        return out
    with open(p, "r", encoding="utf-8", newline="") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line, parse_float=Decimal))
            except Exception:
                continue
    return out


_KNOWN_PURCHASE_RECORD_TYPES = {"purchase", "grant", "signoff"}


def _purchase_console_shape_error(rec, kind):
    """None if a NON-VOID `rec` from the `kind` pool ('purchases' or
    'console') has the shape that pool requires; else a short reason (build
    ruling MAJOR5, pass-4): a purchase/grant/signoff line needs a known
    record_type and a parseable `date` (noon rule); a console line needs a
    parseable `through_ts` (end-of-day rule) - a missing/unparseable one of
    either, or an unrecognized/missing record_type in the purchases pool,
    used to pass through unflagged: a bad `date` vanished the record from
    every --through-filtered view with no warning, and a Console line with
    no through_ts silently dropped out of every 'latest snapshot' pick.
    Only hand-edited or merge-resolved lines can fail this - the CLI
    validates both at write time, and a genuine void (is_void_rec) never
    carries either field the way a real purchase/console line does, so
    voids are checked by the caller before this ever runs."""
    if kind == "purchases":
        rt = rec.get("record_type")
        if rt not in _KNOWN_PURCHASE_RECORD_TYPES:
            return f"unknown or missing record_type {rt!r}"
        date_v = rec.get("date")
        if date_v is None:
            return "missing date"
        try:
            parse_ts(date_v, bare=BARE_NOON)
        except Exception:
            return f"invalid date {date_v!r}"
    elif kind == "console":
        through_v = rec.get("through_ts")
        if through_v is None:
            return "missing through_ts"
        try:
            parse_ts(through_v, bare=BARE_END)
        except Exception:
            return f"invalid through_ts {through_v!r}"
    return None


def load_jsonl_validated(path, kind=None):
    """Like load_jsonl, but returns (records, malformed) where malformed is
    [(path, lineno, error)] for a line that is not valid JSON, is not a JSON
    object, has a non-string logged_at, has a charged_usd/credit_usd/cost_usd/
    credit_balance_usd that is not a valid number, or - when `kind` is
    'purchases' or 'console' - fails `_purchase_console_shape_error` - never
    silently dropped and never a crash downstream (adversary MAJOR finding:
    lines in purchases.jsonl/console.jsonl get none of the malformed-line
    handling ledger/api lines get - a null line crashed report/check, a
    truncated purchase line just vanished with no warning)."""
    out, malformed = [], []
    p = Path(path)
    if not p.is_file():
        return out, malformed
    with open(p, "r", encoding="utf-8", newline="") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line, parse_float=Decimal)
            except Exception as exc:
                malformed.append((p, lineno, f"JSON decode error: {exc}"))
                continue
            if not isinstance(rec, dict):
                malformed.append((p, lineno, f"record is not a JSON object (got {type(rec).__name__})"))
                continue
            la = rec.get("logged_at")
            if la is not None and not isinstance(la, str):
                malformed.append((p, lineno, "logged_at must be a string"))
                continue
            # Checked on every record, not gated on record_type: a console
            # snapshot (no record_type field at all) carries cost_usd /
            # credit_balance_usd, and these field names are unambiguous
            # money fields in this schema regardless of record shape.
            bad_field = None
            for k in ("charged_usd", "credit_usd", "cost_usd", "credit_balance_usd"):
                v = rec.get(k)
                if v is not None:
                    try:
                        dv = D(v)
                        # Decimal("NaN") / Decimal("Infinity") parse WITHOUT
                        # raising - they are valid Decimal special values - so
                        # a plain try/except never catches them. Every later
                        # comparison/quantize on a NaN/Infinity total raises
                        # InvalidOperation, permanently crashing report/check
                        # (adversary MAJOR finding: money parsing accepts NaN/
                        # Infinity). The CLI itself already rejects these at
                        # write time; this is the reader-side backstop for
                        # data written any other way (hand-edited, pre-fix,
                        # a future writer).
                        if not dv.is_finite():
                            bad_field = k
                    except Exception:
                        bad_field = k
            if bad_field:
                malformed.append((p, lineno, f"{bad_field} is not a valid finite number"))
                continue
            if kind is not None and not is_void_rec(rec):
                shape_err = _purchase_console_shape_error(rec, kind)
                if shape_err:
                    malformed.append((p, lineno, shape_err))
                    continue
            out.append(rec)
    return out, malformed


def load_jsonl_as_of(path, as_of_utc, kind=None):
    """load_jsonl_validated, then --as-of filtering by the record's own
    logged_at (build ruling 5: --as-of covers purchases/grants/signoffs/
    console snapshots too, not just calls/voids). Returns (records,
    malformed)."""
    records, malformed = load_jsonl_validated(path, kind=kind)
    if as_of_utc is None:
        return records, malformed
    out = []
    for r in records:
        la = r.get("logged_at")
        try:
            la_dt = parse_ts(la) if la else None
        except Exception:
            la_dt = None
        if la_dt is None or la_dt <= as_of_utc:
            out.append(r)
    return out, malformed


def append_jsonl(path, record):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(record, ensure_ascii=True, sort_keys=True, default=str) + "\n")


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def new_id(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:16]}"


# =========================================================================
# cutoff / filtering
# =========================================================================
def cutoff_from_through(through_str):
    """--through YYYY-MM-DD (a week-ending Sunday, ET) -> the UTC instant at the
    end of that ET day. None means no cutoff (everything visible). Exits 2
    with one line on a non-YYYY-MM-DD value - never a raw traceback (adversary
    MINOR finding: a non-ISO --through used to exit 1 with a strptime
    ValueError, though the module's own docstring promises exit 2)."""
    if not through_str:
        return None
    try:
        d = datetime.strptime(through_str, "%Y-%m-%d").date()
    except ValueError:
        die(EX_USAGE, f"invalid --through: {through_str!r} - expected YYYY-MM-DD "
                      "(a week-ending Sunday, US Eastern)")
    return et_sunday_to_utc_end_of_day(d)


def filter_visible(calls_by_id, cutoff_utc):
    """--through filtering: keep calls whose own EVENT TIME (ts) falls at or
    before the cutoff - never logged_at (build ruling 5). Filtering on
    logged_at meant a duplicate written late, or simply logged later than
    usual, could vanish from a --through report despite happening well
    within the period (adversary BLOCKER finding [3])."""
    if cutoff_utc is None:
        return dict(calls_by_id)
    out = {}
    for rid, rec in calls_by_id.items():
        try:
            t = parse_ts(rec.get("ts"))
        except Exception:
            continue
        if t <= cutoff_utc:
            out[rid] = rec
    return out


def filter_jsonl_by_cutoff(records, cutoff_utc, ts_field="logged_at", bare=BARE_NOON):
    if cutoff_utc is None:
        return list(records)
    out = []
    for r in records:
        try:
            t = parse_ts(r.get(ts_field) or r.get("ts") or r.get("date"), bare=bare)
        except Exception:
            continue
        if t <= cutoff_utc:
            out.append(r)
    return out


def is_void_rec(r):
    """True when `r` is itself a void record: it carries a target_id AND has
    no record_type. A record IS dispatched by its own record_type BEFORE any
    void logic (build ruling MINOR8, pass-4): a purchase/grant/signoff never
    has target_id set by any current writer, but a hand-edited or merge-
    resolved signoff line that happens to carry a stray target_id must still
    be read as a signoff, never as a void that silently wipes whatever it
    names (adversary MINOR finding: 'a sign-off line that carries target_id
    is treated as a void and wipes the purchase'). A genuine void (written
    by `void --kind purchase/grant/signoff/console`) never has record_type,
    which is exactly what makes this dispatch safe."""
    return bool(r.get("target_id")) and not r.get("record_type")


def resolve_with_voids(records):
    """Build ruling B5, pass-3: a void now applies to purchases, grants,
    sign-offs and Console snapshots too, not just calls (so a wrong purchase
    can be corrected append-only, per the fix for the money-parsing BLOCKER -
    'void --target-id <purchase id>' used to exit 0 while doing nothing,
    because the void landed in ledger/api/<member>.jsonl, a file nothing here
    ever reads for cash). Any record whose id is targeted by a genuine void
    record (is_void_rec) anywhere in `records` is dropped; resolution
    happens on the FULL list, before any --through cutoff, so a correction
    is never itself period-sensitive. Void records themselves never appear
    in the returned list."""
    voided_ids = {r.get("target_id") for r in records if is_void_rec(r)}
    return [r for r in records if not is_void_rec(r) and r.get("id") not in voided_ids]


# =========================================================================
# aggregate computations shared by report/scenarios/check
# =========================================================================
def cash_and_credit(purchases, cutoff_utc):
    """(cash_usd, credit_usd, pre_signoff_rows, dup_order_refs). `purchases` is
    the purchases.jsonl records, which since build ruling 6 can also include
    record_type 'signoff' entries: a signoff moves no cash/credit, it only
    clears PRE-SIGNOFF on the purchase (by id or order_ref) it targets.
    Filtered on each record's own EVENT date (build ruling B1, pass-3) -
    never logged_at, which is --as-of's field alone - so a purchase/grant/
    signoff dated inside the period but recorded (typed) after it still
    shows in that period's report, and one dated outside it does not, even
    if it happened to be typed in during the period."""
    active = resolve_with_voids(purchases)
    visible = filter_jsonl_by_cutoff(active, cutoff_utc, "date", bare=BARE_NOON)
    cash = ZERO
    credit = ZERO
    seen_refs = {}
    dup_refs = []
    purchase_rows = []
    signoff_targets = set()
    for r in visible:
        rt = r.get("record_type")
        if rt == "signoff":
            # Re-validate the ref's own content on READ, not just at the
            # CLI's write time (adversary MINOR finding P10b-d): a signoff
            # record whose own ref is itself a missing-value placeholder
            # ('', none, pending, tbd) must never clear PRE-SIGNOFF, no
            # matter how it reached the file (hand-edited, pre-fix, a
            # future writer that skips cmd_signoff's validation).
            tgt = r.get("target") or r.get("target_id")
            if tgt and not signoff_missing(r.get("ref")):
                signoff_targets.add(tgt)
            continue
        ref = r.get("order_ref")
        if ref:
            if ref in seen_refs:
                dup_refs.append(ref)
            else:
                seen_refs[ref] = True
        if rt == "purchase":
            cash += D(r.get("charged_usd"))
            credit += D(r.get("credit_usd"))
            purchase_rows.append(r)
        elif rt == "grant":
            credit += D(r.get("credit_usd"))
    pre_signoff = []
    for r in purchase_rows:
        cleared = (r.get("id") in signoff_targets) or (
            r.get("order_ref") and r.get("order_ref") in signoff_targets)
        if signoff_missing(r.get("signoff")) and not cleared:
            pre_signoff.append(r)
    return cash, credit, pre_signoff, dup_refs


def _snapshot_sort_key(rec):
    """(parsed through_ts, parsed logged_at) - every 'latest snapshot' choice
    sorts by the PARSED instant, never the raw text (build ruling MAJOR3,
    pass-4): '2026-09-27' (bare, resolved end-of-day) and
    '2026-09-27T20:00:00Z' sort correctly by chronological order only when
    parsed first - lexical string order can pick the wrong one whenever two
    snapshots within a day of each other use different notations. Ties
    (two snapshots with the same through_ts) break on parsed logged_at, so
    the one entered later wins - matching the P17 fix already applied to
    call/void dedup ordering, now applied here too."""
    try:
        through_dt = parse_ts(rec.get("through_ts"), bare=BARE_END)
    except Exception:
        through_dt = datetime.min.replace(tzinfo=timezone.utc)
    try:
        logged_dt = parse_ts(rec.get("logged_at")) if rec.get("logged_at") else datetime.min.replace(tzinfo=timezone.utc)
    except Exception:
        logged_dt = datetime.min.replace(tzinfo=timezone.utc)
    return (through_dt, logged_dt)


def latest_console_snapshot(snapshots, cutoff_utc, require_cost=False, require_balance=False):
    """Filtered/sorted on the snapshot's own through_ts (build ruling B1),
    never logged_at. `require_cost=True` restricts to snapshots that carry a
    cost_usd - reconcile() must never fall back to a balance-only snapshot
    that happens to be more recent and silently drop an earlier, real
    reconciliation (adversary BLOCKER finding: 'a Console snapshot recorded
    without a cost wipes out the earlier reconciliation'). `require_balance=
    True` restricts to snapshots that carry a credit_balance_usd - the
    credit-balance-mismatch check must pick the latest snapshot that HAS a
    balance, independent of a later cost-only snapshot (build ruling
    MINOR7, pass-4: the old caller took the overall-latest snapshot and
    only THEN checked whether it happened to carry a balance, so a later
    cost-only snapshot silently hid a real mismatch a balance-carrying one
    would have shown). Call with the flag that job needs, rather than
    picking one snapshot for every job."""
    active = resolve_with_voids(snapshots)
    visible = filter_jsonl_by_cutoff(active, cutoff_utc, "through_ts", bare=BARE_END)
    if require_cost:
        visible = [s for s in visible if s.get("cost_usd") is not None]
    if require_balance:
        visible = [s for s in visible if s.get("credit_balance_usd") is not None]
    if not visible:
        return None
    return sorted(visible, key=_snapshot_sort_key)[-1]


def metered_totals(calls, rates):
    """(total_usd, unpriced_list, per_line dict, per_member dict).
    per_line keyed by task slug -> {'calls':n,'usd':Decimal,'input_tokens':n,
    'output_tokens':n}. UNPRICED calls are excluded entirely from per_line and
    per_member (build ruling 2 / adversary BLOCKER finding [5]: an unknown
    model must never dilute a line's or a member's observed $/call)."""
    total = ZERO
    unpriced = []
    per_line = defaultdict(lambda: {"calls": 0, "usd": ZERO, "input_tokens": 0, "output_tokens": 0})
    per_member = defaultdict(lambda: {"calls": 0, "usd": ZERO})
    for rid, rec in calls.items():
        cost, flags = price_record(rec, rates)
        task = rec.get("task") or "other"
        member = rec.get("member") or "unassigned"
        if cost is None:
            unpriced.append((rid, rec, flags))
            continue
        total += cost
        per_line[task]["calls"] += 1
        per_line[task]["usd"] += cost
        per_line[task]["input_tokens"] += safe_int(rec.get("input_tokens"))
        per_line[task]["output_tokens"] += safe_int(rec.get("output_tokens"))
        per_member[member]["calls"] += 1
        per_member[member]["usd"] += cost
    return total, unpriced, per_line, per_member


def call_flag_counts(calls):
    """Counts of the informational flags that must surface in the report
    (build ruling 7 / MINOR 'some flags never appear in the report')."""
    counts = defaultdict(int)
    for rec in calls.values():
        flags = rec.get("flags")
        if not isinstance(flags, list):
            continue
        for f in ("billing_unverified", "cache_split_assumed", "partial_stream"):
            if f in flags:
                counts[f] += 1
    return counts


def price_flag_counts(calls, rates):
    """Counts of the flags price_record itself computes at report time (never
    stored on the record, unlike call_flag_counts' set) - currently just
    RATE_PREDATES_VALID_FROM (adversary MINOR finding: it never shows in
    report or check, though it is set at select_rate_row)."""
    counts = defaultdict(int)
    for rec in calls.values():
        _cost, flags = price_record(rec, rates)
        if "RATE_PREDATES_VALID_FROM" in flags:
            counts["RATE_PREDATES_VALID_FROM"] += 1
    return counts


def _run_id_key(rec, rid):
    """Build ruling B4, pass-3: runs are keyed by (member, run_id) - two
    members using the same run_id label (e.g. both calling their run 'run-0')
    are NOT the same run (adversary BLOCKER finding: runs from different
    members were merged into one, halving the observed $/run and doubling
    the forecasted remaining). An empty or whitespace-only run_id means no
    run_id: the call is its own run, exactly like a missing run_id - `rid`
    (the call's own ledger id, always unique) makes that run's key unique."""
    member = rec.get("member") if isinstance(rec.get("member"), str) else "unassigned"
    run_id_val = rec.get("run_id")
    if isinstance(run_id_val, str) and run_id_val.strip() == "":
        run_id_val = None
    if isinstance(run_id_val, (str, int)) and not isinstance(run_id_val, bool):
        return (member, run_id_val)
    return (member, "_no_run_id_" + str(rid))


def per_line_unit_stats(calls, rates, c1_lines):
    """{slug: {'units': int, 'usd': Decimal}}, PRICED calls only, unit-aware
    per build ruling 2: a 'call'-unit line counts one unit per priced call; a
    'run'-unit line (tuning, e2e) counts DISTINCT (member, run_id) pairs, and
    a call with no run_id counts as its own run. UNPRICED calls are excluded
    from both the dollars and the unit count here too."""
    unit_by_slug = {l["slug"]: l.get("unit", "call") for l in c1_lines}
    usd = defaultdict(lambda: ZERO)
    run_ids_seen = defaultdict(set)
    call_units = defaultdict(int)
    for rid, rec in calls.items():
        task = rec.get("task") or "other"
        if task not in unit_by_slug:
            continue
        cost, _flags = price_record(rec, rates)
        if cost is None:
            continue
        usd[task] += cost
        if unit_by_slug[task] == "run":
            run_ids_seen[task].add(_run_id_key(rec, rid))
        else:
            call_units[task] += 1
    out = {}
    for slug, unit in unit_by_slug.items():
        units = len(run_ids_seen.get(slug, ())) if unit == "run" else call_units.get(slug, 0)
        out[slug] = {"units": units, "usd": usd.get(slug, ZERO)}
    return out


def line_forecast(line, stats):
    """One section-4 forecast row (build ruling 2):
      nothing observed  -> remaining = planned_units x (modeled $ / C-1 calls)
                            (so a CDR planned_units edit takes effect at once)
      observed           -> remaining = max(0, planned_units - observed_units)
                            x observed $/unit
    planned_units uses an "is None" test - 0 is a valid plan (adversary
    BLOCKER finding [8])."""
    slug = line["slug"]
    modeled_usd = D(line["modeled_usd"])
    modeled_per_unit = modeled_usd / D(line["calls"]) if line["calls"] else ZERO
    pu = line.get("planned_units")
    planned_units = int(line["calls"]) if pu is None else int(pu)
    st = stats.get(slug, {"units": 0, "usd": ZERO})
    observed_units = st["units"]
    observed_usd = st["usd"]
    if observed_units == 0:
        remaining = D(planned_units) * modeled_per_unit
        observed_per_unit = None
        state = "not started"
    else:
        observed_per_unit = observed_usd / observed_units
        remaining_units = max(0, planned_units - observed_units)
        remaining = D(remaining_units) * observed_per_unit
        if observed_units > planned_units:
            state = "OVER MODEL"
        elif remaining_units == 0:
            state = "at model"
        else:
            state = "in progress"
    return {
        "slug": slug, "label": line["label"], "modeled_usd": modeled_usd,
        "modeled_per_unit": modeled_per_unit, "planned_units": planned_units,
        "observed_units": observed_units, "observed_usd": observed_usd,
        "observed_per_unit": observed_per_unit, "remaining": remaining, "state": state,
    }


def build_forecast_rows(c1_lines, calls, rates):
    stats = per_line_unit_stats(calls, rates, c1_lines)
    rows = [line_forecast(line, stats) for line in c1_lines]
    remaining_total = sum((r["remaining"] for r in rows), ZERO)
    return rows, remaining_total


def runs_left_headline(rows, metered_to_date, budget):
    """Build ruling 3: $/run = dollar-weighted average over the ITERATION
    lines' own observed $ and units (never an average of two per-line
    averages - adversary BLOCKER finding [6]), falling back to the modeled
    uncached $/run when nothing is observed on either line. remaining
    non-iteration = the sum of THIS SAME forecast's rows for the other 9
    lines (adversary BLOCKER finding [7] - the headline must not use its own,
    disconnected notion of 'non-scaling remaining'). Returns
    (run_rate, remaining_non_iteration, headroom, runs_left)."""
    iter_rows = [r for r in rows if r["slug"] in ITERATION_SLUGS]
    non_iter_rows = [r for r in rows if r["slug"] not in ITERATION_SLUGS]
    iter_usd = sum((r["observed_usd"] for r in iter_rows), ZERO)
    iter_units = sum((r["observed_units"] for r in iter_rows), 0)
    fallback = D(budget["per_run"]["uncached_usd"])
    run_rate = (iter_usd / iter_units) if iter_units > 0 else fallback
    remaining_non_iteration = sum((r["remaining"] for r in non_iter_rows), ZERO)
    headroom = Decimal("950.00") - metered_to_date - remaining_non_iteration
    if run_rate > 0:
        runs_left = max(0, int((headroom / run_rate).to_integral_value(rounding=ROUND_FLOOR)))
    else:
        runs_left = None
    return run_rate, remaining_non_iteration, headroom, runs_left


def escalation_state(cash, metered_to_date, credit_bought, remaining_total):
    """Build ruling 1:
      projected_metered = metered_to_date + remaining (all lines + other + unknown)
      projected_total    = max(cash, projected_metered)
      ESCALATE           when projected_total > 950.00
      OVER ALLOWABLE      when projected_total > 1,250.00
      credit_still_to_buy = max(0, projected_metered - credit_bought)  (info only,
                            never added into projected_total)
    metered_to_date already includes 'other'/unknown-task spend (it is the
    full metered total); remaining is the sum of the 11 C-1 lines' own
    forecast rows only - there is nothing to forecast for other/unknown, so
    their contribution to `remaining` is implicitly zero, per the ruling text
    ('remaining (all lines + other + unknown)'). This replaces the old
    formula, which double-counted metered spend into the cash figure and let
    OVER ALLOWABLE see only cash (adversary BLOCKER finding [1] / MAJOR [11],
    verifier mismatches 1 and 2). The pass-2 fix's separate 'or cash alone >
    1,250' arm is removed here (MINOR ruling, pass-3): since
    projected_total = max(cash, ...) is always >= cash, that arm could never
    change the result - dead code the adversary's mutation testing confirmed
    (M18/N45), not a second real condition."""
    projected_metered = metered_to_date + remaining_total
    projected_total = max(cash, projected_metered)
    credit_still_to_buy = max(ZERO, projected_metered - credit_bought)
    escalate = projected_total.quantize(CENT, rounding=ROUND_HALF_UP) > Decimal("950.00")
    over_allowable = projected_total.quantize(CENT, rounding=ROUND_HALF_UP) > Decimal("1250.00")
    return projected_metered, projected_total, credit_still_to_buy, escalate, over_allowable


def reconcile(calls, snap, rates):
    """Build ruling B3/M5:
      ledger_through_snapshot = priced ledger calls with ts <= the snapshot's
                                 own UTC through-time (never the whole ledger -
                                 adversary BLOCKER finding [2])
      unattributed = max(0, console - ledger_through_snapshot) when outside tolerance
      OVERAGE      = ledger_through_snapshot - console, when THAT exceeds tolerance
      tolerance    = $0.005 x distinct UTC dates with a ledger call through the
                     snapshot (minimum 1 day) - not a flat $0.005 (adversary
                     MAJOR finding [12])
    `snap` must already be the caller's require_cost=True pick (a balance-only
    snapshot is never passed in here - that's a separate display, adversary
    BLOCKER finding: 'a Console snapshot recorded without a cost wipes out the
    earlier reconciliation'). through_ts is read as end-of-ET-day when bare
    (build ruling B2), same as it was validated when written.
    Returns (unattributed, overage, tolerance, kind, note, ledger_through_snapshot).
    `kind` is one of 'no_snapshot' / 'unattributed' / 'overage' / 'within_tolerance' -
    used by the report to print a templated Delta line with its own dollar
    figure (verifier finding: the old prose-only note carried no $ amount)."""
    if snap is None or snap.get("cost_usd") is None:
        return (ZERO, ZERO, Decimal("0.005"), "no_snapshot",
                "no Console snapshot yet - metered figure below is ledger-attributed only", None)
    try:
        through_ts = parse_ts(snap.get("through_ts"), bare=BARE_END)
    except Exception:
        through_ts = None
    ledger_through_snapshot = ZERO
    dates_seen = set()
    for rid, rec in calls.items():
        try:
            t = parse_ts(rec.get("ts"))
        except Exception:
            continue
        if through_ts is not None and t > through_ts:
            continue
        cost, _f = price_record(rec, rates)
        if cost is not None:
            ledger_through_snapshot += cost
            dates_seen.add(t.date())
    tolerance = Decimal("0.005") * max(1, len(dates_seen))
    console_cost = D(snap.get("cost_usd"))
    delta = console_cost - ledger_through_snapshot
    unattributed = ZERO
    overage = ZERO
    if delta > tolerance:
        unattributed = delta
        kind = "unattributed"
        note = "Console minus ledger-attributed, included in metered-to-date (section 2)"
    elif delta < -tolerance:
        overage = -delta
        kind = "overage"
        note = ("OVERAGE: ledger-attributed metered use exceeds the latest Console "
                "snapshot by more than tolerance - this is a defect, investigate before trusting the total")
    else:
        kind = "within_tolerance"
        note = "within tolerance of the latest Console snapshot"
    return unattributed, overage, tolerance, kind, note, ledger_through_snapshot


def _metered_through(calls, through_ts, rates):
    """(total priced $, {UTC dates seen}) for calls with ts <= through_ts
    (None -> no cutoff). Unlike reconcile()'s ledger_through_snapshot, this
    never requires the snapshot itself to carry a cost_usd - the credit-
    balance-mismatch check needs the ledger total as of a BALANCE-only
    snapshot's own through_ts too (build ruling MAJOR2, pass-4)."""
    total = ZERO
    dates_seen = set()
    for rec in calls.values():
        try:
            t = parse_ts(rec.get("ts"))
        except Exception:
            continue
        if through_ts is not None and t > through_ts:
            continue
        cost, _f = price_record(rec, rates)
        if cost is not None:
            total += cost
            dates_seen.add(t.date())
    return total, dates_seen


def credit_balance_asof(purchases, calls, balance_snap, rates):
    """(computed_balance, tolerance) as of balance_snap's OWN through_ts -
    (None, None) when there is nothing to compare. Build ruling MAJOR2,
    pass-4: the credit-balance-mismatch check used to compare the Console-
    reported balance against the REPORT'S OWN --through-cutoff balance,
    which included every purchase and call recorded after the snapshot was
    taken - a purchase made the week after a snapshot, or simply the normal
    passage of time before the next weekly report, manufactured a false
    mismatch every week. The comparison now uses:
      computed = credit bought (date <= through_ts)
                 - priced ledger calls (ts <= through_ts)
                 - unattributed-as-of-that-instant (only when the SAME
                   snapshot record also carries its own cost_usd - a
                   balance-only snapshot has nothing to reconcile a cost
                   against, so this term is 0 for one)
    tolerance is the SAME $0.005-per-distinct-call-day reconcile() uses,
    floored at $0.01 (build ruling MINOR6, pass-4: a flat $0.01 flagged a
    within-tolerance reconciliation gap - e.g. $0.028 on a week with several
    call-days - as a MISMATCH; the floor instead protects a gap smaller than
    even one day's tolerance from a false positive on the other side)."""
    if balance_snap is None or balance_snap.get("credit_balance_usd") is None:
        return None, None
    try:
        through_ts = parse_ts(balance_snap.get("through_ts"), bare=BARE_END)
    except Exception:
        return None, None
    _cash_asof, credit_asof, _ps, _dr = cash_and_credit(purchases, through_ts)
    metered_asof, dates_seen = _metered_through(calls, through_ts, rates)
    unattributed = ZERO
    if balance_snap.get("cost_usd") is not None:
        unattributed, _overage, _tol, _kind, _note, _lts = reconcile(calls, balance_snap, rates)
    tolerance = max(Decimal("0.005") * max(1, len(dates_seen)), Decimal("0.01"))
    computed = credit_asof - (metered_asof + unattributed)
    return computed, tolerance


def _call_ts_key(rec):
    """Parsed `ts`, or datetime.min if missing/unparseable - never crashes,
    never sorts by the raw text."""
    try:
        return parse_ts(rec.get("ts"))
    except Exception:
        return datetime.min.replace(tzinfo=timezone.utc)


def coverage_rows(roster, calls, ref_week_end_et):
    week_start = week_start_monday(ref_week_end_et)
    rows = []
    by_member = defaultdict(list)
    for rec in calls.values():
        by_member[rec.get("member") or "unassigned"].append(rec)
    for person in roster:
        mid = person["id"]
        recs = by_member.get(mid, [])
        if not recs:
            rows.append((mid, "ABSENT", 0))
            continue
        # Section 0 picks the latest call by its PARSED ts, and prints that
        # parsed instant normalized - never the raw stored text, and never
        # a lexical-text max (build ruling MINOR15, pass-4): two calls
        # written in different notations ("2026-09-20T09:00:00-04:00" vs
        # "2026-09-20T12:30:00Z") sort correctly by chronological order only
        # when parsed first, and a normalized display reads the same
        # regardless of which notation the winning call happened to use.
        last_dt = max(recs, key=_call_ts_key)
        last_dt = _call_ts_key(last_dt)
        if last_dt == datetime.min.replace(tzinfo=timezone.utc):
            last_display = "unknown"
        else:
            last_display = last_dt.strftime("%Y-%m-%d %H:%M UTC")
        this_week = 0
        for r in recs:
            try:
                d_et = to_et(parse_ts(r.get("ts"))).date()
            except Exception:
                continue
            if week_start <= d_et <= ref_week_end_et:
                this_week += 1
        rows.append((mid, last_display, this_week))
    return rows


def build_drawdown_rows(calls, purchases_visible, ref_week_end, rates, unattributed_usd, snap):
    """Section 5. Always returns at least one row, even when nothing at all
    falls in view (adversary MINOR 'LL' - --through before the first
    purchase, with no calls, used to print an empty table). Injects
    `unattributed_usd` into the week that contains the latest Console
    snapshot's through_ts, so cumulative metered converges on the same
    metered-to-date figure section 2 and section 6 print (build ruling 4 /
    adversary MINOR 'W2')."""
    all_dates = []
    for rec in calls.values():
        try:
            all_dates.append(to_et(parse_ts(rec["ts"])).date())
        except Exception:
            pass
    for p in purchases_visible:
        if p.get("record_type") not in ("purchase", "grant", None):
            continue
        try:
            all_dates.append(to_et(parse_ts(p.get("date") or p.get("logged_at"))).date())
        except Exception:
            pass

    unattr_week = None
    if snap is not None and snap.get("through_ts"):
        try:
            unattr_week = week_ending_sunday(to_et(parse_ts(snap["through_ts"], bare=BARE_END)).date())
        except Exception:
            unattr_week = None

    if not all_dates and unattr_week is None:
        return [(ref_week_end, ZERO, ZERO, ZERO)]

    first_week = week_ending_sunday(min(all_dates)) if all_dates else ref_week_end
    if unattr_week is not None:
        first_week = min(first_week, unattr_week)
    last_week = ref_week_end

    weeks = []
    w = first_week
    while w <= last_week:
        weeks.append(w)
        w = w + timedelta(days=7)
    if not weeks:
        weeks = [ref_week_end]

    rows = []
    cum_metered = ZERO
    cum_cash = ZERO
    for w in weeks:
        w_start = week_start_monday(w)
        week_usd = ZERO
        for rec in calls.values():
            try:
                d_et = to_et(parse_ts(rec["ts"])).date()
            except Exception:
                continue
            if w_start <= d_et <= w:
                cost, _f = price_record(rec, rates)
                if cost is not None:
                    week_usd += cost
        if unattr_week is not None and w == unattr_week and unattributed_usd > ZERO:
            week_usd += unattributed_usd
        week_cash = ZERO
        for pr in purchases_visible:
            if pr.get("record_type") != "purchase":
                continue
            try:
                d_et = to_et(parse_ts(pr.get("date") or pr.get("logged_at"))).date()
            except Exception:
                continue
            if w_start <= d_et <= w:
                week_cash += D(pr.get("charged_usd"))
        cum_metered += week_usd
        cum_cash += week_cash
        rows.append((w, week_usd, cum_metered, cum_cash))
    return rows


# =========================================================================
# report
# =========================================================================
def build_report(root, budget, rates, through_str, out_lines, as_of_utc=None):
    cutoff = cutoff_from_through(through_str)
    calls_raw, conflicts, malformed = load_effective_calls(root, as_of_utc)
    calls = filter_visible(calls_raw, cutoff)
    purchases, purchases_malformed = load_jsonl_as_of(purchases_path(root), as_of_utc, kind="purchases")
    consoles, console_malformed = load_jsonl_as_of(console_path(root), as_of_utc, kind="console")
    cash, credit_bought, pre_signoff, dup_refs = cash_and_credit(purchases, cutoff)
    # Two different snapshot picks (build ruling B3/MINOR7): reconcile() must
    # never see a balance-only snapshot even if it is the most recent one;
    # the balance display/mismatch check below wants the latest snapshot
    # that HAS a balance, independent of a later cost-only one.
    snap = latest_console_snapshot(consoles, cutoff, require_cost=True)
    balance_snap = latest_console_snapshot(consoles, cutoff, require_balance=True)
    all_malformed_n = len(malformed) + len(purchases_malformed) + len(console_malformed)

    total_metered, unpriced, per_line, per_member = metered_totals(calls, rates)
    flag_counts = call_flag_counts(calls)
    price_flags = price_flag_counts(calls, rates)

    ref_dt = cutoff if cutoff else datetime.now(timezone.utc)
    ref_week_end = et_week_end_of_utc_instant(ref_dt)

    roster = budget["roster"]
    c1_lines = budget["c1_lines"]
    unmod_slug = budget["unmodeled_task"]["slug"]
    valid_tasks = {l["slug"] for l in c1_lines} | {unmod_slug}

    unknown_task_calls = {rid: rec for rid, rec in calls.items()
                          if (rec.get("task") or "other") not in valid_tasks}
    unknown_total = ZERO
    if unknown_task_calls:
        unknown_total, _u, _pl, _pm = metered_totals(unknown_task_calls, rates)

    unattributed_usd, overage_usd, tolerance, recon_kind, recon_note, ledger_through_snapshot = reconcile(calls, snap, rates)
    metered_to_date = total_metered + unattributed_usd
    credit_available = credit_bought - metered_to_date

    # CREDIT BALANCE MISMATCH (build ruling B3/MAJOR2/MINOR6): compare the
    # Console-reported credit balance with the computed balance AS OF THAT
    # SNAPSHOT'S OWN through_ts, never against the report's own later
    # --through cutoff - a purchase or call recorded after the snapshot was
    # taken must never manufacture a false mismatch. A gap beyond that
    # snapshot's own reconciliation tolerance (floored at $0.01) means a
    # purchase/grant is missing from the ledger or usage was billed
    # somewhere this tool cannot see - never silently accepted.
    computed_balance_asof, balance_tolerance = credit_balance_asof(purchases, calls, balance_snap, rates)
    credit_balance_mismatch = None
    if computed_balance_asof is not None:
        console_balance = D(balance_snap.get("credit_balance_usd"))
        gap = computed_balance_asof - console_balance
        if abs(gap) > balance_tolerance:
            credit_balance_mismatch = gap

    # ---- section 4 forecast (computed early - section 1/2 need 'remaining') ----
    forecast_rows, remaining_total = build_forecast_rows(c1_lines, calls, rates)
    run_rate, remaining_non_iteration, headroom, runs_left = runs_left_headline(
        forecast_rows, metered_to_date, budget)

    projected_metered, projected_total, credit_still_to_buy, escalate, over_allowable = escalation_state(
        cash, metered_to_date, credit_bought, remaining_total)

    err_files = errors_files(root)
    err_lines_total = sum(count_jsonl_lines(p) for p in err_files)

    # ================================================================ 0
    out_lines.append("## 0. Coverage")
    out_lines.append("")
    out_lines.append("| Member | Last call (UTC) | Calls this week |")
    out_lines.append("|---|---|---|")
    for mid, last, wk in coverage_rows(roster, calls, ref_week_end):
        out_lines.append(f"| {mid} | {last} | {wk} |")
    out_lines.append("")
    out_lines.append("ABSENT = this member has no call in the ledger (not the same as $0 spent).")
    out_lines.append("")

    # ================================================================ 1
    out_lines.append("## 1. Material Budget (slide 12)")
    out_lines.append("")
    out_lines.append("| # | Budget Item | Proposed | Actual | Remainder | Basis |")
    out_lines.append("|---|---|---|---|---|---|")
    for row in budget["table2"]:
        n = row["n"]
        if n == 1:
            actual = cash
            remainder = D(row["proposed_usd"]) - actual
        else:
            actual = ZERO
            remainder = D(row["proposed_usd"]) - actual
        out_lines.append(f"| {n} | {row['item']} | {money(row['proposed_usd'])} | "
                         f"{money(actual)} | {money(remainder)} | {row['basis']} |")
    out_lines.append(f"| | TOTAL PROPOSED | {money(budget['table2_total_proposed_usd'])} | "
                     f"{money(cash)} | {money(D(budget['table2_total_proposed_usd']) - cash)} | "
                     f"{budget['table2_total_proposed_basis']} |")
    reserve = D(budget["budget"]["reserve_usd"])
    reserve_used = min(reserve, max(ZERO, cash - Decimal("950.00")))
    out_lines.append(f"| | RESERVE | {money(reserve)} | {money(reserve_used)} | "
                     f"{money(reserve - reserve_used)} | |")
    out_lines.append("")
    # Both lines print when both are true (verifier finding, pass-3): the
    # ruling is "ESCALATE when projected passes $950", which OVER ALLOWABLE
    # (>$1,250) always also satisfies - pass-2 printed only the higher state
    # and silently dropped the P86 advisor-escalation trigger above $1,250.
    if escalate:
        out_lines.append(f"**ESCALATE** - projected spending ({money(projected_total)}) "
                         f"passes $950 (SOW P86 trigger).")
        out_lines.append("")
    if over_allowable:
        over_by = projected_total - D(budget["budget"]["allowable_usd"])
        out_lines.append(f"**OVER ALLOWABLE by {money(over_by)}** ({money(projected_total)} > "
                         f"allowable {money(budget['budget']['allowable_usd'])}, SOW P85 R-17)")
        out_lines.append("")

    # ================================================================ 2
    out_lines.append("## 2. Ceiling")
    out_lines.append("")
    pct_950 = (cash / Decimal("950.00") * 100) if cash else ZERO
    out_lines.append(f"- Cash = {money(cash)} = {pct_950:.1f}% of $950")
    out_lines.append(f"- Reserve left = {money(reserve - reserve_used)}")
    out_lines.append(f"- Credit bought = {money(credit_bought)}")
    out_lines.append(f"- Metered (ledger-attributed{' + UNATTRIBUTED' if unattributed_usd > ZERO else ''}) "
                     f"= {money(metered_to_date)}")
    out_lines.append(f"  - ledger-attributed: {money(total_metered)}")
    out_lines.append(f"  - unattributed: {money(max(ZERO, unattributed_usd))} ({recon_note})")
    out_lines.append(f"- Credit balance = {money(credit_available)}")
    out_lines.append(f"- Credit still to buy at this forecast = {money(credit_still_to_buy)} "
                     "(information only, not added to the projected total)")
    if balance_snap is not None and balance_snap.get("credit_balance_usd") is not None:
        out_lines.append(f"- Console credit balance (reported) = {money(balance_snap.get('credit_balance_usd'))}"
                         + (f" - MISMATCH vs computed {money(credit_available)}" if credit_balance_mismatch is not None else ""))
    flags_line = []
    if pre_signoff:
        flags_line.append(f"PRE-SIGNOFF x{len(pre_signoff)}")
    if unpriced:
        flags_line.append(f"UNPRICED x{len(unpriced)}")
    if unknown_task_calls:
        flags_line.append(f"UNKNOWN TASK x{len(unknown_task_calls)}")
    if dup_refs:
        flags_line.append(f"DUPLICATE ORDER_REF x{len(dup_refs)}")
    if conflicts:
        # build ruling MINOR10, pass-4: `check` hard-fails on an id conflict
        # but the report used to show it only as a footer WARNING, never as
        # its own Flags entry - the one place a reader skimming the report
        # (rather than running `check`) would see any problem at all.
        flags_line.append(f"ID CONFLICT x{len(conflicts)}")
    if flag_counts.get("billing_unverified"):
        flags_line.append(f"billing_unverified x{flag_counts['billing_unverified']}")
    if flag_counts.get("cache_split_assumed"):
        flags_line.append(f"cache_split_assumed x{flag_counts['cache_split_assumed']}")
    if flag_counts.get("partial_stream"):
        flags_line.append(f"partial_stream x{flag_counts['partial_stream']}")
    if price_flags.get("RATE_PREDATES_VALID_FROM"):
        flags_line.append(f"RATE_PREDATES_VALID_FROM x{price_flags['RATE_PREDATES_VALID_FROM']}")
    if credit_available < ZERO:
        flags_line.append("NEGATIVE CREDIT BALANCE")
    if credit_balance_mismatch is not None:
        flags_line.append(f"CREDIT BALANCE MISMATCH {money(credit_balance_mismatch)}")
    if overage_usd > ZERO:
        flags_line.append(f"OVERAGE {money(overage_usd)}")
    if err_files:
        flags_line.append(f"ERRORS x{err_lines_total}")
    if all_malformed_n:
        flags_line.append(f"MALFORMED x{all_malformed_n}")
    if escalate:
        flags_line.append("ESCALATE")
    if over_allowable:
        flags_line.append("OVER")
    out_lines.append(f"- Flags: {', '.join(flags_line) if flags_line else 'none'}")
    out_lines.append("")

    # ================================================================ 3
    out_lines.append("## 3. Actual vs model, by C-1 line")
    out_lines.append("")
    out_lines.append("| Line | Modeled calls | Modeled $ | Logged calls | Metered $ | % of line | "
                     "Modeled $/call | Observed $/call |")
    out_lines.append("|---|---|---|---|---|---|---|---|")
    for line in c1_lines:
        slug = line["slug"]
        obs = per_line.get(slug, {"calls": 0, "usd": ZERO})
        modeled_usd = D(line["modeled_usd"])
        modeled_per_call = modeled_usd / line["calls"] if line["calls"] else ZERO
        observed_per_call = (obs["usd"] / obs["calls"]) if obs["calls"] else None
        out_lines.append(
            f"| {slug} | {line['calls']} | {money(modeled_usd)} | {obs['calls']} | "
            f"{money(obs['usd'])} | {pct(obs['usd'], modeled_usd)} | {usd4(modeled_per_call)} | "
            f"{usd4(observed_per_call) if observed_per_call is not None else 'n/a'} |")
    c1_total_calls = sum(l["calls"] for l in c1_lines)
    c1_total_modeled = sum((D(l["modeled_usd"]) for l in c1_lines), ZERO)
    c1_total_list = D(budget["c1_total"]["list_usd"])
    c1_total_logged = sum(per_line.get(l["slug"], {"calls": 0})["calls"] for l in c1_lines)
    c1_total_metered_usd = sum((per_line.get(l["slug"], {"usd": ZERO})["usd"] for l in c1_lines), ZERO)
    out_lines.append(
        f"| C-1 TOTAL | {c1_total_calls} | {money(c1_total_modeled)} (list {money(c1_total_list)}) | "
        f"{c1_total_logged} | {money(c1_total_metered_usd)} | {pct(c1_total_metered_usd, c1_total_modeled)} | "
        f"- | - |")
    other = per_line.get(unmod_slug, {"calls": 0, "usd": ZERO})
    out_lines.append(f"| other | - | - | {other['calls']} | {money(other['usd'])} | - | - | "
                     f"{usd4(other['usd']/other['calls']) if other['calls'] else 'n/a'} |")
    if unknown_task_calls:
        out_lines.append(f"| UNKNOWN TASK | - | - | {len(unknown_task_calls)} | {money(unknown_total)} | "
                         "- | - | - |")
    out_lines.append(f"| unattributed | - | - | - | {money(max(ZERO, unattributed_usd))} | - | - | - |")
    out_lines.append("")
    if unpriced:
        up_tok = sum((safe_int(r.get("input_tokens")) + safe_int(r.get("output_tokens"))
                     for _rid, r, _f in unpriced), 0)
        out_lines.append(f"UNPRICED: {len(unpriced)} calls, {up_tok:,} tokens - unknown model, "
                         "excluded from the totals above, never priced at $0.")
        out_lines.append("")
    if unknown_task_calls:
        out_lines.append(f"UNKNOWN TASK: {len(unknown_task_calls)} call(s) reference a task not among "
                         "the 11 C-1 lines or 'other' - metered above but shown in their own row, not "
                         "silently folded into a line.")
        out_lines.append("")
    if err_files:
        out_lines.append(f"ERRORS: {len(err_files)} member(s) have a non-empty .errors.jsonl "
                         f"({err_lines_total} record(s) that failed to write normally) - run "
                         "`spend.py check` for detail; these are NOT included in the totals above.")
        out_lines.append("")

    # ================================================================ 4
    out_lines.append("## 4. Forecast")
    out_lines.append("")
    out_lines.append("| Line | State | Remaining (this basis) |")
    out_lines.append("|---|---|---|")
    for r in forecast_rows:
        out_lines.append(f"| {r['slug']} | {r['state']} | {money(r['remaining'])} |")
    out_lines.append("")
    out_lines.append(f"Projected metered total = metered-to-date + remaining = {money(projected_metered)}")
    out_lines.append(f"Projected total = max(cash, projected metered) = {money(projected_total)}")
    out_lines.append(f"Credit still to buy at this forecast = {money(credit_still_to_buy)}")
    if runs_left is not None:
        out_lines.append(
            f"Runs left under $950 = (950.00 - {money(metered_to_date)[1:]} - "
            f"{money(remaining_non_iteration)[1:]}) / {usd4(run_rate)} = {runs_left}")
    else:
        out_lines.append("Runs left under $950 = n/a (no run rate available)")
    if escalate:
        out_lines.append("**ESCALATE** (projected > $950, SOW P86)")
    if over_allowable:
        out_lines.append(f"**OVER ALLOWABLE by {money(projected_total - D(budget['budget']['allowable_usd']))}**")
    out_lines.append("")

    # ================================================================ 5
    out_lines.append("## 5. Weekly drawdown (Sunday-ending weeks, US Eastern)")
    out_lines.append("")
    out_lines.append("| Week ending (ET) | Metered this week | Cumulative metered | Cumulative cash |")
    out_lines.append("|---|---|---|---|")
    purchases_visible = filter_jsonl_by_cutoff(resolve_with_voids(purchases), cutoff, "date")
    for w, week_usd, cum_metered, cum_cash in build_drawdown_rows(
            calls, purchases_visible, ref_week_end, rates, unattributed_usd, snap):
        out_lines.append(f"| {w.isoformat()} | {money(week_usd)} | {money(cum_metered)} | "
                         f"{money(cum_cash)} |")
    out_lines.append("")

    # ================================================================ 6
    out_lines.append("## 6. Reconciliation (latest Console snapshot vs ledger)")
    out_lines.append("")
    if snap is None:
        out_lines.append("No Console snapshot recorded yet. Run `spend.py console --through <ISO> "
                         "--cost-usd <X>` after the first purchase; until then this section has "
                         "nothing to reconcile against.")
    else:
        out_lines.append(f"Console through {snap.get('through_ts')}: cost = "
                         f"{money(snap.get('cost_usd')) if snap.get('cost_usd') is not None else 'n/a'}, "
                         f"credit balance = "
                         f"{money(snap.get('credit_balance_usd')) if snap.get('credit_balance_usd') is not None else 'n/a'}")
        out_lines.append(f"Ledger-attributed through the same instant: {money(ledger_through_snapshot)}")
        # 3 decimals (build ruling M7 wording, pass-3): $0.005 x N day-buckets
        # used to round to the cent for display, so a genuine $0.035
        # tolerance printed as "$0.04" - misleadingly bigger than the real
        # arithmetic that decided whether a given delta was within it.
        out_lines.append(f"Tolerance: {usd3(tolerance)}")
        # Delta always carries its own $ figure and a short label (verifier
        # finding: the old prose-only note printed no dollar amount at all
        # for the UNATTRIBUTED case, and claimed to be "the last section"
        # while pointing forward to section 2).
        if recon_kind == "unattributed":
            out_lines.append(f"Delta: {money(unattributed_usd)} UNATTRIBUTED "
                             "(counted in metered-to-date, section 2)")
        elif recon_kind == "overage":
            out_lines.append(f"Delta: {money(overage_usd)} OVERAGE")
        else:
            out_lines.append(f"Delta: {money(D(snap.get('cost_usd')) - ledger_through_snapshot)} within tolerance")
        if overage_usd > ZERO:
            out_lines.append(f"**OVERAGE {money(overage_usd)}** - ledger exceeds Console. This is a defect.")
    out_lines.append("")

    out_lines.append("---")
    out_lines.append("Rounding: every dollar figure above is exact Decimal internally; ROUND_HALF_UP "
                     "to the cent happens only for display in this report (4 decimals for $/call and "
                     "$/run figures). Displayed rows may not sum to a displayed total by up to $0.01 "
                     "per row for this reason.")
    if conflicts:
        out_lines.append("")
        out_lines.append(f"WARNING: {len(conflicts)} id conflict(s) found in the ledger (same id, "
                         "different payload) - run `spend.py check` for detail. Totals above use the "
                         "most recently logged version of each.")
    if all_malformed_n:
        out_lines.append("")
        out_lines.append(f"WARNING: {all_malformed_n} malformed ledger/purchases/console line(s) "
                         "skipped - run `spend.py check` for detail.")
    return metered_to_date, unpriced, unknown_task_calls


def cmd_report(args, root, budget, rates):
    as_of_utc = parse_as_of_arg(getattr(args, "as_of", None))
    lines = [f"# ISSIP capstone spend report{' - through ' + args.through if args.through else ''}",
             "", f"Generated {now_iso()} by spend.py.", ""]
    _total, unpriced, unknown_task_calls = build_report(root, budget, rates, args.through, lines, as_of_utc)
    text = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text)
    # Build ruling M7, pass-3: `report` exits 0 whenever it rendered - it is
    # for pasting into slides, and every problem shows in its own Flags line
    # (including MALFORMED xN) rather than in the exit code. `check` is the
    # gate that turns the SAME conditions into a non-zero exit.
    return EX_OK


# =========================================================================
# scenarios
# =========================================================================
def cmd_scenarios(args, root, budget, rates):
    s = budget["scenarios"]
    lines = []
    lines.append("# ISSIP capstone - sign-off scenarios (2026-09-30)")
    lines.append("")
    lines.append(f"Generated {now_iso()} by spend.py, from spend_budget.json only.")
    lines.append("")
    lines.append("## S0 - " + s["S0"]["label"])
    lines.append("")
    lines.append(f"Cash = {money(s['S0']['cash_usd'])} (not achievable as modeled - see note).")
    lines.append("")
    lines.append(s["S0"]["note"])
    lines.append("")
    lines.append("## S1 - " + s["S1"]["label"])
    lines.append("")
    lines.append(f"Effective {money(s['S1']['effective_usd'])} / list {money(s['S1']['list_usd'])} / "
                 f"{s['S1']['calls']:,} calls.")
    lines.append("")
    lines.append("## S2 - " + s["S2"]["label"])
    lines.append("")
    lines.append(f"Fixed {money(s['S2']['fixed_usd'])} + {s['S2']['uncached_runs']:,} runs at "
                 f"{usd4(s['S2']['uncached_run_usd'])}, or {s['S2']['cached_runs']:,} runs at "
                 f"{usd4(s['S2']['cached_run_usd'])} cached.")
    lines.append("")
    lines.append(s["S2"]["derivation"])
    lines.append("")
    lines.append(s["S2"]["note"])
    lines.append("")
    lines.append("## S3 - " + s["S3"]["label"])
    lines.append("")
    lines.append(f"Allowable {money(s['S3']['allowable_usd'])}, including the "
                 f"{money(s['S3']['reserve_usd'])} reserve.")
    lines.append("")
    lines.append("## Purchase note")
    lines.append("")
    lines.append(budget["purchase_note"])
    lines.append("")
    lines.append("## Zajac's question - why paid API credit, not the free PSU tools")
    lines.append("")
    lines.append(budget["zajac_facts"]["summary"])
    lines.append("")
    for src in budget["zajac_facts"]["sources"]:
        lines.append(f"- {src}")
    lines.append("")
    text = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text)
    return EX_OK


# =========================================================================
# init / log / purchase / grant / void / signoff / console
# =========================================================================
def cmd_init(args, root, budget, rates):
    ledger_dir = (Path(root) / "ledger").resolve()
    cfg = {"schema_version": 1, "member": args.member, "ledger_dir": str(ledger_dir)}
    p = Path(root) / "spend.local.json"
    p.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    # test write, per adoption[3] fix
    test_file = ledger_dir / "api" / f"{args.member}.jsonl"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.touch(exist_ok=True)
    print(f"wrote {p}")
    print(f"ledger dir: {ledger_dir}")
    if args.member not in [r["id"] for r in budget["roster"]]:
        print(f"[!] {args.member!r} is not in spend_budget.json's roster - "
              "`check` will flag records under this member id.")
    return EX_OK


def cmd_log(args, root, budget, rates):
    ts = validate_ts_arg(args.ts, "--ts", bare=BARE_NOON,
                         allow_future=getattr(args, "allow_future", False))
    sig = "|".join([args.member, ts, args.model, str(args.input_tokens),
                    str(args.output_tokens), str(args.cache_write_5m),
                    str(args.cache_write_1h), str(args.cache_read)])
    mid = "manual-" + hashlib.sha256(sig.encode("utf-8")).hexdigest()[:16]
    record = {
        "schema": SCHEMA_VERSION, "id": mid, "ts": ts, "logged_at": now_iso(),
        "member": args.member, "provider": "anthropic", "model": args.model,
        "task": args.task or budget["unmodeled_task"]["slug"], "run_id": args.run_id,
        "service_tier": args.service_tier, "input_tokens": args.input_tokens,
        "output_tokens": args.output_tokens, "cache_write_5m": args.cache_write_5m,
        "cache_write_1h": args.cache_write_1h, "cache_read": args.cache_read,
        "web_search_requests": args.web_search_requests, "stop_reason": args.stop_reason,
        "stop_category": None, "iterations_raw": None, "flags": [], "source": "manual",
    }
    path = ledger_api_dir(root) / f"{args.member}.jsonl"
    existing = set()
    if path.is_file():
        for rec, _p, _l in load_raw_records(root):
            if not rec.get("_malformed"):
                existing.add(rec.get("id"))
    if mid in existing:
        print(f"spend.py: id {mid} already logged (deterministic manual id) - skipped.")
        return EX_OK
    append_jsonl(path, record)
    print(f"logged {mid} to {path}")
    return EX_OK


def _void_pool_hits(root, target_id):
    """[{'kind', 'member', 'record', 'is_void'}] - every record across every
    ledger pool (calls, purchases/grants/signoffs, Console snapshots) whose
    id equals target_id; a purchase is ALSO matched by its order_ref (build
    ruling MAJOR4, pass-4: 'if --kind is omitted, search all record kinds by
    id (and purchases also by order_ref)'). A hit that is itself a void
    record (is_void_rec) is included with is_void=True, so the caller can
    refuse voiding a void."""
    hits = []
    for path in iter_ledger_files(root):
        member = path.stem
        try:
            with open(path, "r", encoding="utf-8", newline="") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line, parse_float=Decimal)
                    except Exception:
                        continue
                    if not isinstance(rec, dict) or _validate_raw_record(rec):
                        continue
                    if rec.get("id") == target_id:
                        hits.append({"kind": "call", "member": member, "record": rec,
                                     "is_void": is_void_rec(rec)})
        except OSError:
            continue

    purchases, _mal1 = load_jsonl_validated(purchases_path(root))
    for rec in purchases:
        rt = rec.get("record_type")
        void_here = is_void_rec(rec)
        matched = rec.get("id") == target_id
        if not matched and rt == "purchase" and rec.get("order_ref") == target_id:
            matched = True
        if matched:
            hits.append({"kind": rt or "purchase", "member": rec.get("member"),
                        "record": rec, "is_void": void_here})

    consoles, _mal2 = load_jsonl_validated(console_path(root))
    for rec in consoles:
        if rec.get("id") == target_id:
            hits.append({"kind": "console", "member": rec.get("member"),
                        "record": rec, "is_void": is_void_rec(rec)})
    return hits


def cmd_void(args, root, budget, rates):
    """Build ruling B5/MAJOR4, pass-3/4: a void applies to purchases, grants,
    sign-offs and Console snapshots too, not just calls. With --kind given,
    the search is restricted to that pool and a zero-match target exits 2
    (the old version wrote the void unconditionally, so 'void --target-id
    <purchase id>' with the default kind='call' exited 0 while doing
    nothing - the void landed in ledger/api/<member>.jsonl, a file
    cash_and_credit() never reads). With --kind omitted, every pool is
    searched by id (and, for a purchase, also by order_ref): exactly one
    match voids it, zero or several exits 2 naming the candidates. Voiding
    a record that is ITSELF a void always exits 2 - a correction has no
    state of its own to correct; the fix is a new purchase/call record."""
    kind = getattr(args, "kind", None)
    hits = _void_pool_hits(root, args.target_id)
    if kind:
        hits = [h for h in hits if h["kind"] == kind]
        if kind == "call" and args.member:
            hits = [h for h in hits if h["member"] == args.member]
    if not hits:
        die(EX_USAGE, f"void: {args.target_id!r} matches no record"
                      + (f" of kind {kind!r}" if kind else " of any kind")
                      + " - nothing was voided")
    void_hits = [h for h in hits if h["is_void"]]
    if void_hits:
        die(EX_USAGE, f"void: {args.target_id!r} is itself a void record - "
                      "record a new purchase/call instead")
    if len(hits) > 1:
        candidates = ", ".join(f"{h['kind']}:{h['record'].get('id')}"
                               + (f"@{h['member']}" if h['member'] else "")
                               for h in hits)
        die(EX_USAGE, f"void: {args.target_id!r} matches {len(hits)} records "
                      f"({candidates}) - pass --kind to disambiguate")
    hit = hits[0]
    real_kind = hit["kind"]
    # The STORED target_id is always the hit's own real id, never the raw
    # search term the user typed - resolve_with_voids()/cash_and_credit()
    # only ever compare a void's target_id against a record's own "id", so
    # a void written with an order_ref as target_id would silently never
    # exclude anything. Matching by order_ref (build ruling MAJOR4: "and
    # purchases also by order_ref") is a SEARCH convenience, not a second
    # kind of target_id this ledger schema understands.
    resolved_id = hit["record"].get("id")
    now = now_iso()
    if real_kind == "call":
        member = args.member or hit["member"]
        record = {"schema": SCHEMA_VERSION, "id": new_id("void"), "target_id": resolved_id,
                  "ts": now, "logged_at": now, "member": member,
                  "reason": args.reason, "source": "void"}
        path = ledger_api_dir(root) / f"{member}.jsonl"
    elif real_kind == "console":
        record = {"schema": SCHEMA_VERSION, "id": new_id("void"), "target_id": resolved_id,
                  "logged_at": now, "member": args.member, "reason": args.reason}
        path = console_path(root)
    else:   # purchase, grant, signoff - all live in purchases.jsonl
        record = {"schema": SCHEMA_VERSION, "id": new_id("void"), "target_id": resolved_id,
                  "logged_at": now, "date": now, "member": args.member, "reason": args.reason}
        path = purchases_path(root)
    append_jsonl(path, record)
    print(f"voided {args.target_id} via {record['id']} in {path} (kind={real_kind})")
    return EX_OK


def cmd_purchase(args, root, budget, rates):
    charged = parse_money_arg(args.charged_usd, "--charged-usd")
    credit = parse_money_arg(args.credit_usd, "--credit-usd")
    date_s = validate_ts_arg(args.date, "--date", bare=BARE_NOON,
                             allow_future=getattr(args, "allow_future", False))
    # date_s is now guaranteed to parse (validate_ts_arg already died on
    # exit 2 otherwise), so this never silently drops expires_on again.
    expires = (parse_ts(date_s) + timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    signoff_val = args.signoff if args.signoff is not None else "PENDING"
    record = {
        "schema": SCHEMA_VERSION, "id": new_id("purchase"), "record_type": "purchase",
        "logged_at": now_iso(), "date": date_s, "charged_usd": str(charged),
        "credit_usd": str(credit), "payer": args.payer,
        "order_ref": args.order_ref, "signoff": signoff_val,
        "expires_on": expires,
    }
    purchases = resolve_with_voids(load_jsonl(purchases_path(root)))
    if any(p.get("order_ref") == args.order_ref for p in purchases):
        print(f"spend.py: WARNING - order_ref {args.order_ref!r} already recorded; "
              "appending anyway (append-only), `check` will flag the duplicate.",
              file=sys.stderr)
    append_jsonl(purchases_path(root), record)
    cash_to_date = sum((D(p.get("charged_usd")) for p in purchases
                       if p.get("record_type") == "purchase"), ZERO) + charged
    if cash_to_date > Decimal("950.00"):
        print(f"NOTE: this purchase takes cash to {money(cash_to_date)} > $950: "
              "escalate first (SOW P86).")
    if signoff_missing(signoff_val):
        print("Recorded as PRE-SIGNOFF (no written sign-off on the $950 ceiling yet, "
              "PIR #8 = V17 item 34). Never refused. Once the sign-off lands, clear the "
              f"flag with `spend.py signoff --target {record['id']} --ref \"<sign-off text>\"` "
              "- that moves no cash; do NOT record another purchase to note the sign-off, "
              "this one is never rewritten.")
    print(f"recorded purchase {record['id']}: {money(charged)} cash / "
         f"{money(credit)} credit -> {purchases_path(root)}")
    return EX_OK


def cmd_grant(args, root, budget, rates):
    credit = parse_money_arg(args.credit_usd, "--credit-usd")
    date_s = validate_ts_arg(args.date, "--date", bare=BARE_NOON,
                             allow_future=getattr(args, "allow_future", False))
    record = {
        "schema": SCHEMA_VERSION, "id": new_id("grant"), "record_type": "grant",
        "logged_at": now_iso(), "date": date_s,
        "charged_usd": "0", "credit_usd": str(credit),
        "reason": args.reason,
    }
    append_jsonl(purchases_path(root), record)
    print(f"recorded grant {record['id']}: {money(credit)} credit, $0 cash")
    return EX_OK


def cmd_signoff(args, root, budget, rates):
    """Build ruling 6 / B5 MINORs: a dedicated record type that clears
    PRE-SIGNOFF for the purchase it targets (by id or order_ref) and moves no
    cash. Fixes the doubled-cash anti-pattern of 'append another purchase to
    note the sign-off' (adversary BLOCKER finding [4]). Two write-time
    validations added in pass-3 (adversary MINORs): --ref must not itself be
    one of the missing-signoff placeholder values ('', none, pending, tbd,
    any case) - accepting one of those as a "real" sign-off would silently
    clear PRE-SIGNOFF without an actual written sign-off ever landing; and
    --target must match an existing purchase's id or order_ref, so a typo
    does not silently no-op."""
    if signoff_missing(args.ref):
        die(EX_USAGE, f"invalid --ref: {args.ref!r} - a real sign-off reference is "
                      "required (not '', none, pending or tbd) to clear PRE-SIGNOFF")
    purchases = resolve_with_voids(load_jsonl(purchases_path(root)))
    known = {p.get("id") for p in purchases if p.get("record_type") == "purchase"} | \
            {p.get("order_ref") for p in purchases if p.get("record_type") == "purchase" and p.get("order_ref")}
    if args.target not in known:
        die(EX_USAGE, f"invalid --target: {args.target!r} - matches no purchase id "
                      "or order_ref on record")
    date_s = validate_ts_arg(args.date, "--date", bare=BARE_NOON)
    record = {
        "schema": SCHEMA_VERSION, "id": new_id("signoff"), "record_type": "signoff",
        "logged_at": now_iso(), "date": date_s,
        "target": args.target, "ref": args.ref, "member": args.member,
    }
    append_jsonl(purchases_path(root), record)
    print(f"recorded signoff {record['id']}: clears PRE-SIGNOFF on {args.target!r} "
         f"({args.ref}); moves no cash")
    return EX_OK


def cmd_console(args, root, budget, rates):
    cost = parse_money_arg(args.cost_usd, "--cost-usd", max_decimals=4) if args.cost_usd is not None else None
    balance = parse_money_arg(args.credit_balance_usd, "--credit-balance-usd", max_decimals=4) if args.credit_balance_usd is not None else None
    # --through is required and validated/checked HERE, at write time (build
    # ruling B2): a bare date means the END of that ET day, and it is never
    # stored unvalidated (adversary BLOCKER finding: 'console stores
    # --through without checking it', which let a bare-date afternoon call
    # get counted twice against a noon-ET cutoff).
    through_s = validate_ts_arg(args.through, "--through", bare=BARE_END, default_now=False,
                                allow_future=getattr(args, "allow_future", False))
    record = {
        "schema": SCHEMA_VERSION, "id": new_id("console"), "logged_at": now_iso(),
        "member": args.member, "through_ts": through_s,
        "workspace": args.workspace,
        "cost_usd": str(cost) if cost is not None else None,
        "credit_balance_usd": str(balance) if balance is not None else None,
        "auto_reload": args.auto_reload,
        "csv_path": args.csv,
    }
    append_jsonl(console_path(root), record)
    print(f"recorded Console snapshot {record['id']} through {through_s}")
    return EX_OK


# =========================================================================
# check
# =========================================================================
def _find_git_root(root):
    d = Path(root).resolve()
    for _ in range(12):
        if (d / ".git").exists():
            return d
        if d.parent == d:
            return None
        d = d.parent
    return None


def _git_list_z(git_root, args):
    """Run a git subcommand that emits -z separated paths. Returns None on
    ANY failure (git not runnable, non-zero unexpected exit, timeout) - the
    caller must treat None as 'the scan could not run', never as 'no hits'
    (build ruling M2, pass-3: 'if git cannot run or the repo is broken, check
    fails loudly - exit 4 - never OK')."""
    try:
        r = subprocess.run(["git", "-C", str(git_root)] + args,
                           capture_output=True, timeout=60)
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"
    if r.returncode not in (0, 1):
        return None, f"git {' '.join(args)} exited {r.returncode}: " \
                     f"{r.stderr.decode('utf-8', errors='replace')[:200]}"
    out = r.stdout.decode("utf-8", errors="replace")
    return [n for n in out.split("\x00") if n.strip()], None


def _git_show_staged(git_root, rel):
    """Bytes of the INDEX (staged) version of `rel`, or None if it cannot be
    read - never raises. Used for the UTF-16 pass's staged-blob check (build
    ruling MINOR14, pass-4): a file `git add`ed while it still held a
    UTF-16-BOM'd key, then cleaned up on disk WITHOUT re-staging, leaves the
    key sitting in the index - `git show :path` reads exactly that blob,
    which the working-tree read a few lines below never sees."""
    try:
        r = subprocess.run(["git", "-C", str(git_root), "show", f":{rel}"],
                           capture_output=True, timeout=60)
    except Exception:
        return None
    if r.returncode != 0:
        return None
    return r.stdout


def _scan_utf16_for_needle(data, needle):
    """A file that starts with a UTF-16 BOM (what PowerShell 5.1's `>` writes
    by default) has its ASCII needle interleaved with null bytes, so a plain
    byte/UTF-8 search never finds it - decode explicitly and check the text
    (adversary MAJOR finding: 'the secret scan skips ... a key in a UTF-16LE
    file')."""
    if len(data) < 2 or data[:2] not in (b"\xff\xfe", b"\xfe\xff"):
        return False
    encoding = "utf-16-le" if data[:2] == b"\xff\xfe" else "utf-16-be"
    try:
        return needle in data.decode(encoding, errors="replace")
    except Exception:
        return False


def secret_scan(root):
    """(hits, error). `error` is None on a clean scan (hits may still be
    non-empty); a non-None error string means the scan itself could not run
    and the caller must treat that as a hard failure, never as 'no secrets
    found' (build ruling M2). Four passes, key prefix built at runtime so its
    literal shape never appears in this source file (build ruling 10):
      1. `git grep --cached`, no -I - so binary-flagged files ARE searched
         (adversary MAJOR finding: a key in a tracked .pkl-style file was
         skipped by the old -I flag).
      2. `git grep` over the tracked working tree, same fix.
      3. untracked-but-not-git-ignored files (`git ls-files --others
         --exclude-standard`) read directly - these are never in the index or
         a commit, so passes 1-2 never see them (adversary MAJOR finding: a
         key in a new, not-yet-`git add`ed .env, the usual git-add-A leak).
      4. a UTF-16-BOM decode pass over every tracked + untracked working-tree
         file (adversary MAJOR finding: PowerShell 5.1's `>` redirection),
         PLUS the same decode pass over every tracked file's STAGED (index)
         blob via `git show :path` (build ruling MINOR14, pass-4: a file
         `git add`ed while UTF-16-BOM'd, then cleaned up on disk without
         re-staging, left the key sitting in the index with `check` exiting
         0 - the working-tree read of a tracked path is not the same bytes
         as its staged version).
    Read-only: never writes, stages or commits anything."""
    git_root = _find_git_root(root)
    if git_root is None:
        return [], None   # no repo reachable at all is not "broken git"
    needle = "sk-" + "ant-"
    hits = set()

    for extra_args in (["--cached"], []):
        found, err = _git_list_z(git_root, ["grep"] + extra_args +
                                 ["-l", "-z", "--no-color", "-F", needle, "--"])
        if err is not None:
            return None, f"git grep failed: {err}"
        for name in found:
            hits.add(name)

    tracked, err = _git_list_z(git_root, ["ls-files", "-z"])
    if err is not None:
        return None, f"git ls-files failed: {err}"
    untracked, err = _git_list_z(git_root, ["ls-files", "--others", "--exclude-standard", "-z"])
    if err is not None:
        return None, f"git ls-files --others failed: {err}"

    for rel in untracked:
        try:
            data = (git_root / rel).read_bytes()
        except OSError:
            continue
        if needle.encode("utf-8") in data:
            hits.add(rel)
        elif _scan_utf16_for_needle(data, needle):
            hits.add(rel)

    for rel in tracked:
        try:
            data = (git_root / rel).read_bytes()
        except OSError:
            data = None
        if data is not None and _scan_utf16_for_needle(data, needle):
            hits.add(rel)
        staged_data = _git_show_staged(git_root, rel)
        if staged_data is not None and _scan_utf16_for_needle(staged_data, needle):
            hits.add(rel)

    return sorted(hits), None


def void_orphans(root):
    """[str] - one line per void record whose target_id (or, for a
    purchase-pool void, order_ref) matches nothing in its OWN pool (build
    ruling MAJOR4, pass-4: 'check lists any void whose target matches
    nothing'). Checked per pool, since a void's target only ever lives in
    the same pool the void itself does: a call void's target is another
    ledger/api/*.jsonl record, a purchases.jsonl void's target is a
    purchase/grant/signoff (by id or order_ref), a console.jsonl void's
    target is another console.jsonl snapshot."""
    problems = []
    raw = load_raw_records(root)
    call_ids = {rec.get("id") for rec, _p, _l in raw
               if not rec.get("_malformed") and not rec.get("target_id")}
    for rec, path, lineno in raw:
        if rec.get("_malformed"):
            continue
        tid = rec.get("target_id")
        if tid and tid not in call_ids:
            problems.append(f"VOID TARGET NOT FOUND: {path}:{lineno}: void {rec.get('id')} "
                            f"targets {tid!r}, no matching call")

    purchases, _mal1 = load_jsonl_validated(purchases_path(root))
    purchase_ids = {r.get("id") for r in purchases if not is_void_rec(r)}
    purchase_refs = {r.get("order_ref") for r in purchases
                     if r.get("record_type") == "purchase" and r.get("order_ref")}
    for r in purchases:
        if not is_void_rec(r):
            continue
        tid = r.get("target_id")
        if tid and tid not in purchase_ids and tid not in purchase_refs:
            problems.append(f"VOID TARGET NOT FOUND: {purchases_path(root)}: void {r.get('id')} "
                            f"targets {tid!r}, no matching purchase/grant/signoff")

    consoles, _mal2 = load_jsonl_validated(console_path(root))
    console_ids = {r.get("id") for r in consoles if not is_void_rec(r)}
    for r in consoles:
        if not is_void_rec(r):
            continue
        tid = r.get("target_id")
        if tid and tid not in console_ids:
            problems.append(f"VOID TARGET NOT FOUND: {console_path(root)}: void {r.get('id')} "
                            f"targets {tid!r}, no matching Console snapshot")
    return problems


def cmd_check(args, root, budget, rates):
    """Build ruling M7 (pass-3): `check` is the strict gate, `report` never is
    (report always exits 0 once it renders). Soft (exit 3, EX_DATA): UNPRICED
    (includes an unknown model AND an interrupted-stream partial record -
    adversary MINOR finding U1: those used to fail check for good), UNKNOWN
    TASK, PRE-SIGNOFF, RATE_PREDATES_VALID_FROM. Hard (exit 4,
    EX_CHECK_FAIL): MALFORMED (schema errors in calls/purchases/console),
    id conflict, a non-empty ERRORS file, negative balance, OVERAGE,
    CREDIT BALANCE MISMATCH, a secret found or the scan failing to run.
    `check` reuses reconcile() and the same balance computation `report`
    does (build ruling M5, adversary MAJOR finding: check used to pass while
    the report showed a negative credit balance, because check compared
    ledger vs Console with max() instead of ledger + unattributed)."""
    as_of_utc = parse_as_of_arg(getattr(args, "as_of", None))
    hard = []
    soft = []
    raw = load_raw_records(root)
    raw = filter_raw_by_as_of(raw, as_of_utc)
    calls, conflicts, malformed = effective_records(raw)

    for path, lineno, err in malformed:
        hard.append(f"MALFORMED: {path}:{lineno}: {err}")

    for rid, occurrences in conflicts:
        where = "; ".join(f"{f}:{l}" for f, l, _sig in occurrences)
        hard.append(f"ID CONFLICT: {rid} logged with different payloads at {where}")

    valid_tasks = {l["slug"] for l in budget["c1_lines"]} | {budget["unmodeled_task"]["slug"]}
    unknown_model_n, unknown_task_n, rate_predates_n = 0, 0, 0
    for rid, rec in calls.items():
        # cost is None is the SAME criterion `report`'s own UNPRICED note
        # uses (build ruling MINOR10, pass-4): the old check here only asked
        # whether the model was entirely absent from spend_rates.json, so a
        # model that IS in the rate card but is missing one priced field
        # (price_record's own "unpriceable_field:" case, e.g. a null rate)
        # showed as UNPRICED in `report` while `check` said OK.
        cost, pflags = price_record(rec, rates)
        if cost is None:
            unknown_model_n += 1
        if (rec.get("task") or "other") not in valid_tasks:
            unknown_task_n += 1
        if "RATE_PREDATES_VALID_FROM" in pflags:
            rate_predates_n += 1
    if unknown_model_n:
        # UNPRICED, not a hard failure (build ruling M7): this is exactly the
        # report's own UNPRICED row - an unknown model (including "unknown",
        # the model an interrupted stream's partial record carries) must be a
        # data WARNING, never a permanent hard failure (adversary MINOR U1).
        soft.append(f"UNPRICED: {unknown_model_n} call(s) reference a model "
                    "not in spend_rates.json - shown in the report's own UNPRICED note")
    if unknown_task_n:
        soft.append(f"UNKNOWN TASK: {unknown_task_n} call(s) reference a task not "
                    "in spend_budget.json's 11 C-1 lines or 'other' - shown in "
                    "the report's own UNKNOWN TASK row")
    if rate_predates_n:
        soft.append(f"RATE_PREDATES_VALID_FROM: {rate_predates_n} call(s) predate every "
                    "dated rate-card version for their model - priced at the earliest one")

    purchases, purchases_malformed = load_jsonl_as_of(purchases_path(root), as_of_utc, kind="purchases")
    consoles, console_malformed = load_jsonl_as_of(console_path(root), as_of_utc, kind="console")
    for p, lineno, err in purchases_malformed:
        hard.append(f"MALFORMED: {p}:{lineno}: {err}")
    for p, lineno, err in console_malformed:
        hard.append(f"MALFORMED: {p}:{lineno}: {err}")

    seen_refs = defaultdict(int)
    for p in resolve_with_voids(purchases):
        ref = p.get("order_ref")
        if ref:
            seen_refs[ref] += 1
    for ref, n in seen_refs.items():
        if n > 1:
            hard.append(f"DUPLICATE order_ref: {ref!r} appears {n} times in purchases.jsonl")

    cash, credit_bought, pre_signoff, _dups = cash_and_credit(purchases, None)
    if pre_signoff:
        soft.append(f"PRE-SIGNOFF: {len(pre_signoff)} purchase(s) recorded without a "
                    "written sign-off yet on the $950 ceiling")
    total_metered, unpriced, _pl, _pm = metered_totals(calls, rates)
    snap = latest_console_snapshot(consoles, None, require_cost=True)
    balance_snap = latest_console_snapshot(consoles, None, require_balance=True)
    unattributed_usd, overage_usd, _tol, _kind, _note, _lts = reconcile(calls, snap, rates)
    metered_to_date = total_metered + unattributed_usd
    balance = credit_bought - metered_to_date
    if balance < ZERO:
        hard.append(f"NEGATIVE CREDIT BALANCE: {money(balance)} - a purchase is missing "
                    "or usage was billed elsewhere")
    if overage_usd > ZERO:
        hard.append(f"OVERAGE: ledger-attributed metered use exceeds the latest Console "
                    f"snapshot by {money(overage_usd)} beyond tolerance - this is a defect")
    # Build ruling MAJOR2/MINOR6/MINOR7 (pass-4): the SAME as-of-the-
    # snapshot's-own-through_ts comparison `report` uses (see
    # credit_balance_asof) - never the report/check's overall balance, which
    # includes activity recorded after the snapshot was taken.
    computed_balance_asof, balance_tolerance = credit_balance_asof(purchases, calls, balance_snap, rates)
    if computed_balance_asof is not None:
        console_balance = D(balance_snap.get("credit_balance_usd"))
        gap = computed_balance_asof - console_balance
        if abs(gap) > balance_tolerance:
            hard.append(f"CREDIT BALANCE MISMATCH: computed {money(computed_balance_asof)} (as of the "
                        f"snapshot's own through_ts) vs Console-reported {money(console_balance)} "
                        f"(gap {money(gap)}, beyond tolerance {usd3(balance_tolerance)})")

    for p in errors_files(root):
        n = count_jsonl_lines(p)
        if n:
            hard.append(f"ERRORS FILE: {p} has {n} record(s) that failed to write "
                        "normally - investigate before trusting totals")

    for line in void_orphans(root):
        hard.append(line)

    hits, scan_err = secret_scan(root)
    if scan_err is not None:
        hard.append(f"secret scan could not run: {scan_err}")
    else:
        for rel in hits:
            hard.append(f"SECRET-SHAPED STRING found in tracked/staged/untracked file: {rel}")

    if hard:
        for p in hard + soft:
            print(p)
        print(f"\n{len(hard) + len(soft)} problem(s) ({len(hard)} hard).")
        return EX_CHECK_FAIL
    if soft:
        for p in soft:
            print(p)
        print(f"\n{len(soft)} informational problem(s) - not a hard failure.")
        return EX_DATA
    print("check: OK - no schema errors, no id conflicts, no negative balance, no "
         "overage, no secret-shaped strings in tracked/staged/untracked files.")
    return EX_OK


# =========================================================================
# CLI
# =========================================================================
def build_parser():
    ap = argparse.ArgumentParser(prog="spend.py",
                                 description="ISSIP capstone cash spend tracker.")
    ap.add_argument("--root", help="budget root (default: the folder containing spend.py)")
    ap.add_argument("--as-of", dest="as_of", help="ISO UTC timestamp: reproduce the ledger "
                    "as it was known at this instant (filters every record on its own "
                    "logged_at, before dedup/void resolution). Default: everything known now.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    i = sub.add_parser("init", help="write spend.local.json (member identity)")
    i.add_argument("--member", required=True)
    i.set_defaults(fn=cmd_init)

    lg = sub.add_parser("log", help="append one manual call record")
    lg.add_argument("--member", required=True)
    lg.add_argument("--model", required=True)
    lg.add_argument("--task")
    lg.add_argument("--run-id")
    lg.add_argument("--service-tier")
    lg.add_argument("--input-tokens", type=int, default=0)
    lg.add_argument("--output-tokens", type=int, default=0)
    lg.add_argument("--cache-write-5m", type=int, default=0)
    lg.add_argument("--cache-write-1h", type=int, default=0)
    lg.add_argument("--cache-read", type=int, default=0)
    lg.add_argument("--web-search-requests", type=int, default=0)
    lg.add_argument("--stop-reason")
    lg.add_argument("--ts", help="ISO UTC timestamp; default now")
    lg.add_argument("--allow-future", action="store_true", help="allow --ts more "
                    "than 1 day in the future (US Eastern)")
    lg.set_defaults(fn=cmd_log)

    v = sub.add_parser("void", help="correct a prior record without rewriting it")
    v.add_argument("--target-id", required=True)
    v.add_argument("--member")
    v.add_argument("--reason")
    v.add_argument("--kind", choices=["call", "purchase", "grant", "signoff", "console"],
                   default=None, help="which ledger the target-id (or, for a "
                   "purchase, the order_ref) lives in; omit to search every "
                   "kind and auto-detect (exactly one match required)")
    v.set_defaults(fn=cmd_void)

    pu = sub.add_parser("purchase", help="record a cash outflow for prepaid API credit")
    pu.add_argument("--charged-usd", required=True)
    pu.add_argument("--credit-usd", required=True)
    pu.add_argument("--payer", required=True)
    pu.add_argument("--order-ref", required=True)
    pu.add_argument("--signoff", help="omit or PENDING/none/tbd -> recorded as "
                    "PRE-SIGNOFF, never refused; clear it later with the signoff subcommand")
    pu.add_argument("--date", help="ISO timestamp, or a bare YYYY-MM-DD (read as that "
                    "US Eastern calendar date at noon ET); default now")
    pu.add_argument("--allow-future", action="store_true", help="allow --date more "
                    "than 1 day in the future (US Eastern)")
    pu.set_defaults(fn=cmd_purchase)

    gr = sub.add_parser("grant", help="record credit received at $0 cash")
    gr.add_argument("--credit-usd", required=True)
    gr.add_argument("--reason", required=True)
    gr.add_argument("--date")
    gr.add_argument("--allow-future", action="store_true", help="allow --date more "
                    "than 1 day in the future (US Eastern)")
    gr.set_defaults(fn=cmd_grant)

    so = sub.add_parser("signoff", help="record a written sign-off; clears PRE-SIGNOFF, moves no cash")
    so.add_argument("--target", required=True, help="the purchase's id or order_ref to clear")
    so.add_argument("--ref", required=True, help="sign-off reference text, e.g. an email date")
    so.add_argument("--member")
    so.add_argument("--date")
    so.set_defaults(fn=cmd_signoff)

    co = sub.add_parser("console", help="record an Anthropic Console snapshot")
    co.add_argument("--through", required=True, help="UTC ISO timestamp the snapshot covers")
    co.add_argument("--cost-usd")
    co.add_argument("--credit-balance-usd")
    co.add_argument("--csv")
    co.add_argument("--auto-reload", choices=["yes", "no"])
    co.add_argument("--workspace")
    co.add_argument("--member")
    co.add_argument("--allow-future", action="store_true", help="allow --through "
                    "more than 1 day in the future (US Eastern)")
    co.set_defaults(fn=cmd_console)

    rp = sub.add_parser("report", help="render the WSU markdown report")
    rp.add_argument("--through", help="week-ending Sunday, ET, e.g. 2026-09-27")
    rp.add_argument("--out")
    rp.set_defaults(fn=cmd_report)

    sc = sub.add_parser("scenarios", help="render the sign-off scenarios page")
    sc.add_argument("--out")
    sc.set_defaults(fn=cmd_scenarios)

    ch = sub.add_parser("check", help="validate the ledger; non-zero on any hard failure")
    ch.set_defaults(fn=cmd_check)

    return ap


def main(argv=None):
    # UTF-8 shield, main() only (never at import time - this file is a library too).
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

    ap = build_parser()
    args = ap.parse_args(argv)
    root = resolve_root(args.root)
    try:
        budget = load_budget(root)
        rates = load_rates(root)
    except SystemExit as e:
        return e.code
    try:
        return args.fn(args, root, budget, rates)
    except SystemExit as e:
        return e.code


if __name__ == "__main__":
    sys.exit(main())
