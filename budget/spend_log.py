#!/usr/bin/env python
"""spend_log.py - append-only call logging for the ISSIP capstone spend tracker.

Import this from your own script or notebook:

    import spend_log
    resp = client.messages.create(...)
    spend_log.log_call(resp, task="e2e", run_id="run-012")

CONTRACT (do not change without re-reading budget/tests/test_spend.py):
  * Imports NOTHING from spend.py and nothing from the anthropic SDK. Duck-typed:
    accepts a real SDK Message object, a plain dict (batch result, manual import,
    JS-written JSON line), or garbage.
  * log_call, log_events, log_batch, tracked_create and tracked_stream NEVER RAISE.
    Every code path is wrapped; on internal failure the record (or whatever of it
    could be salvaged) is appended to a fallback file and one warning line is
    printed to stderr. A teammate's generation loop must never crash because this
    file had a bug.
  * NO PRICING HAPPENS HERE. This module writes raw usage fields exactly as the API
    reported them. spend.py prices, validates and refuses to run totals it cannot
    price - never this module (accounting critic finding [2]: refusing inside
    log_call loses a record for output that was already billed).
  * NEVER stores prompt or response text/content - only ids, model, token counts,
    and control-flow metadata (stop_reason, service_tier, flags).
  * Dedup: in-process (a set of ids already written this process) AND on-disk (the
    target member's own ledger file is checked for the id before appending). A
    repeat id is skipped silently - this is the common notebook-rerun / retry case,
    not a data-quality problem; cross-file/cross-member id conflicts are `check`'s
    job, not this module's (it would need a full-repo scan on every call, which
    does not belong in a hot path a teammate's loop calls per turn).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
HERE = Path(__file__).resolve().parent

# Sanctioned task outside the 11 C-1 lines (accounting critic adoption[1] fix).
# Duplicated as a literal here (not read from spend_budget.json) because this
# module must stay import-light and never touch spend.py's config-loading path;
# spend.py's own validation is the source of truth for the FULL task list.
_DEFAULT_TASK = "other"

_seen_ids = set()          # in-process dedup, this interpreter only
_printed_path = False      # print the resolved ledger path once per process
_config_cache = None       # resolved {"member":..., "ledger_dir": Path} for this process
_defaults = {"task": None, "run_id": None, "member": None}


def configure(**kwargs):
    """Set process-wide defaults (task=, run_id=, member=) so call sites can stay
    one line. Per-call arguments to log_call/log_events/log_batch still win."""
    for k in ("task", "run_id", "member"):
        if k in kwargs:
            _defaults[k] = kwargs[k]


# --------------------------------------------------------------------- utilities
def _get(obj, key, default=None):
    """Duck-typed field access: dict.get, or getattr, or default. Never raises."""
    try:
        if obj is None:
            return default
        if isinstance(obj, dict):
            val = obj.get(key, default)
        else:
            val = getattr(obj, key, default)
        return default if val is None else val
    except Exception:
        return default


def _num(x, default=0):
    """Coerce a duck-typed usage field to a plain int, using only 'is None'
    checks - never a truth test on a foreign object (a numpy/pandas-like
    value's __bool__ can raise; build ruling 8 / MINOR 'log_call can raise').
    Garbage that cannot be read as a number becomes `default`, never a crash."""
    if x is None:
        return default
    try:
        return int(x)
    except Exception:
        return default


def _str_or(x, default):
    """`x` if it is already a string, else `default` - never `x or default`,
    which would truth-test x (build ruling 8)."""
    return x if isinstance(x, str) else default


def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _to_iso(dt_or_str):
    """Accept a datetime, an epoch-like string, or an already-ISO string."""
    if dt_or_str is None:
        return _now_iso()
    if isinstance(dt_or_str, datetime):
        d = dt_or_str if dt_or_str.tzinfo else dt_or_str.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    s = str(dt_or_str)
    return s


def _json_safe(value, _depth=0):
    """Best-effort recursive conversion of an SDK object / dict / list into plain
    JSON-safe data, for iterations_raw. Never raises - unconvertible leaves become
    their str(). Depth-limited so a cyclic or deeply-nested object cannot hang."""
    if _depth > 6:
        return "<truncated>"
    try:
        json.dumps(value)
        return value
    except Exception:
        pass
    try:
        if isinstance(value, dict):
            return {str(k): _json_safe(v, _depth + 1) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [_json_safe(v, _depth + 1) for v in value]
        # pydantic-style SDK objects
        for method in ("model_dump", "dict", "to_dict"):
            fn = getattr(value, method, None)
            if callable(fn):
                return _json_safe(fn(), _depth + 1)
        d = getattr(value, "__dict__", None)
        if isinstance(d, dict) and d:
            return {str(k): _json_safe(v, _depth + 1) for k, v in d.items()
                    if not str(k).startswith("_")}
    except Exception:
        pass
    try:
        return str(value)
    except Exception:
        return "<unrepresentable>"


# ------------------------------------------------------------------------ config
def _fallback_dir():
    return Path.home() / ".issip-spend"


def _resolve_config():
    """Lookup order (build plan, 'Teammate integration'):
    1. ISSIP_SPEND_CONFIG env var -> path to a JSON file {"member":.., "ledger_dir":..}
    2. spend.local.json next to this file (what `spend.py init` writes, in budget/)
    3. ~/.issip-spend/unfiled/ , with a printed warning (never raises)
    Cached for the process. Returns {"member": str, "ledger_dir": Path}."""
    global _config_cache
    if _config_cache is not None:
        return _config_cache

    candidates = []
    env = os.environ.get("ISSIP_SPEND_CONFIG")
    if env:
        candidates.append(Path(env).expanduser())
    candidates.append(HERE / "spend.local.json")

    for p in candidates:
        try:
            if p.is_file():
                data = json.loads(p.read_text(encoding="utf-8"))
                member = data.get("member") or "unassigned"
                ledger_dir = data.get("ledger_dir")
                ledger_dir = Path(ledger_dir) if ledger_dir else (HERE / "ledger")
                _config_cache = {"member": member, "ledger_dir": ledger_dir}
                return _config_cache
        except Exception:
            continue

    # 3. fallback - never raise, just warn once
    fb = _fallback_dir() / "unfiled"
    print("spend_log: WARNING - no spend.local.json found (checked "
          "ISSIP_SPEND_CONFIG and the folder next to spend_log.py). Run "
          "`python spend.py init --member <your-roster-id>` from the budget/ "
          f"folder. Logging to {fb} until then.", file=sys.stderr)
    _config_cache = {"member": "unfiled", "ledger_dir": fb}
    return _config_cache


def _member_and_dir(member_override=None):
    cfg = _resolve_config()
    # "is None" tests, never `or` (build ruling BLOCKER1): a falsy-but-real
    # member_override (0, an empty string a caller passed on purpose) must
    # never be silently replaced by the process default.
    member = member_override if member_override is not None else _defaults.get("member")
    if member is None:
        member = cfg["member"]
    return member, Path(cfg["ledger_dir"])


# ------------------------------------------------------------------- ledger I/O
def _api_ledger_path(member, ledger_dir):
    return ledger_dir / "api" / f"{member}.jsonl"


def _fallback_path():
    return _fallback_dir() / "fallback.jsonl"


def _errors_path(member, ledger_dir):
    return ledger_dir / "api" / f"{member}.errors.jsonl"


def _ids_in_file(path):
    ids = set()
    try:
        if path.is_file():
            with open(path, "r", encoding="utf-8", newline="") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                        rid = rec.get("id")
                        if rid:
                            ids.add(rid)
                    except Exception:
                        continue
    except Exception:
        pass
    return ids


def _append_jsonl(path, record):
    """Create parent dirs, append one JSON line, UTF-8, '\\n' newline, no BOM.
    Raises on genuine I/O failure - callers catch and reroute to the fallback.
    `default=str` (build ruling BLOCKER1, pass-4): no value still in a record
    at this point - however it got there - can make the write itself raise;
    the old call here had no `default=`, so an unserializable field (a numpy
    integer, a UUID, a datetime) defeated not just the normal write but the
    FALLBACK write too (the same function, the same missing `default=`),
    losing the record with no fallback file and no errors file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=True, sort_keys=True, default=str)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(line + "\n")


def _print_path_once(path):
    global _printed_path
    if not _printed_path:
        print(f"spend_log: writing to {path}", file=sys.stderr)
        _printed_path = True


def _emergency_fallback(record, exc):
    """Last resort: something in the normal write path raised. Never let that
    escape to the caller. Append to ~/.issip-spend/fallback.jsonl and warn
    once. Prints "saved to <path>" ONLY when that fallback write actually
    succeeded (build ruling BLOCKER1, pass-4) - the old version printed it
    unconditionally, claiming success even when the fallback write ALSO
    failed (the same unwritable value defeated both `_append_jsonl` calls,
    before either used `default=str`), silently losing the record with no
    fallback file, no errors file, and a false "saved" message on stderr.
    When even the fallback write fails, this prints one warning naming the
    call's own id instead, so the loss is at least visible."""
    saved = False
    try:
        rec = dict(record) if isinstance(record, dict) else {"raw": _json_safe(record)}
        rec["_fallback_reason"] = f"{type(exc).__name__}: {exc}"
        rec["_fallback_at"] = _now_iso()
        _append_jsonl(_fallback_path(), rec)
        saved = True
    except Exception:
        pass  # truly nothing more we can do without raising
    try:
        if saved:
            print(f"spend_log: WARNING - could not write a call record normally "
                  f"({type(exc).__name__}: {exc}); saved to {_fallback_path()}",
                  file=sys.stderr)
        else:
            rid = record.get("id") if isinstance(record, dict) else None
            print(f"spend_log: WARNING - call record (id={rid!r}) could not be "
                  f"written ANYWHERE - it is LOST ({type(exc).__name__}: {exc})",
                  file=sys.stderr)
    except Exception:
        pass


def _write_record(record, member, ledger_dir, dest="api"):
    """Shared write path for call/void records: in-process dedup, on-disk dedup
    (api records only), append, print path once. Never raises."""
    rid = record.get("id")
    try:
        if dest == "api":
            if rid and rid in _seen_ids:
                return record
            path = _api_ledger_path(member, ledger_dir)
            if rid:
                existing = _ids_in_file(path)
                if rid in existing:
                    _seen_ids.add(rid)
                    return record
            _append_jsonl(path, record)
            if rid:
                _seen_ids.add(rid)
            _print_path_once(path)
        else:
            path = dest
            _append_jsonl(path, record)
            _print_path_once(path)
        return record
    except Exception as exc:
        _emergency_fallback(record, exc)
        try:
            _append_jsonl(_errors_path(member, ledger_dir), record)
        except Exception:
            pass
        return record


# --------------------------------------------------------------- field extraction
def _extract_usage_fields(usage):
    cc = _get(usage, "cache_creation")
    w5 = _get(cc, "ephemeral_5m_input_tokens")
    w1 = _get(cc, "ephemeral_1h_input_tokens")
    wtot = _num(_get(usage, "cache_creation_input_tokens"), 0)
    flags = []
    if w5 is None and w1 is None:
        if wtot:
            # No 5m/1h split reported. Accounting critic finding [15]: price at the
            # UPPER bound (1h) here, not the 5m default token_ledger.py uses - this
            # is a budget-risk tool, and assuming the cheap tier could understate
            # how close we are to $950.
            w5, w1 = 0, wtot
            flags.append("cache_split_assumed")
        else:
            w5, w1 = 0, 0
    else:
        w5, w1 = _num(w5, 0), _num(w1, 0)

    stu = _get(usage, "server_tool_use")
    web_search = _num(_get(stu, "web_search_requests"), 0)

    iterations = _get(usage, "iterations")
    iterations_raw = None
    if iterations is not None:
        try:
            has_items = len(iterations) > 0
        except Exception:
            has_items = True   # unknown shape - be conservative, treat as present
        if has_items:
            iterations_raw = _json_safe(iterations)
            flags.append("billing_unverified")
        # Per-iteration model/token fields are NOT documented on the official
        # Messages API reference (platform.claude.com/docs/en/api/messages,
        # verified 2026-09-23: the expanded `Usage` schema there lists
        # cache_creation, cache_creation_input_tokens, cache_read_input_tokens,
        # inference_geo, input_tokens, output_tokens, output_tokens_details,
        # server_tool_use, service_tier - nine fields, no `iterations` among
        # them, and a page-wide search for "iterations" found nothing). Per the
        # build task's own branching rule: store iterations_raw verbatim and
        # flag billing_unverified; never guess a per-entry field shape. Pricing
        # falls back to the top-level `usage` fields extracted below, which is
        # exactly what platform.claude.com/docs documents and what
        # shared/model-migration.md says top-level usage covers (the attempt
        # that produced the returned message).

    return {
        "input_tokens": _num(_get(usage, "input_tokens"), 0),
        "output_tokens": _num(_get(usage, "output_tokens"), 0),
        "cache_write_5m": w5,
        "cache_write_1h": w1,
        "cache_read": _num(_get(usage, "cache_read_input_tokens"), 0),
        "web_search_requests": web_search,
        "iterations_raw": iterations_raw,
        "flags": flags,
    }


def _coerce_task(task):
    """(task_str, extra_flag_or_None). None -> the default task, no flag. A
    non-string, truthy task (e.g. a caller passing a list by mistake) is
    coerced to its str() and flagged, rather than written verbatim - spend.py
    cannot use a non-string task as a dict key/report-row slug without
    crashing (adversary MAJOR finding: 'a non-string task crashes report and
    check'; build ruling M3/M4: spend_log coerces, spend.py also rejects a
    non-string task/member on load as a defense-in-depth MALFORMED)."""
    if task is None:
        return _DEFAULT_TASK, None
    if isinstance(task, str):
        return task, None
    return str(task), "task_coerced_to_str"


def _coerce_member(member):
    if member is None:
        return member, None
    if isinstance(member, str):
        return member, None
    return str(member), "member_coerced_to_str"


def _coerce_run_id(run_id):
    """(run_id, extra_flag_or_None). None -> None, no flag (no run_id).
    A str or int (excluding bool - a bool is int's subclass but must never
    be read as a literal run_id key) passes through unchanged. Anything
    else - a numpy integer, a uuid.UUID, a datetime, a custom object - is
    coerced to str() and flagged 'run_id_coerced' (build ruling BLOCKER1,
    pass-4: the writer used to store a numpy int64/UUID/datetime run_id
    as-is, which `json.dumps` (no `default=`) could not serialize; the
    write raised, and - before every json.dumps in this module used
    default=str - the fallback write raised on the SAME value too, so the
    call was lost with no fallback file, no errors file, and nothing
    flagging the loss. adversary repro: attacks13.py, a numpy.arange loop
    counter passed as run_id)."""
    if run_id is None:
        return None, None
    if isinstance(run_id, bool):
        return str(run_id), "run_id_coerced"
    if isinstance(run_id, (str, int)):
        return run_id, None
    return str(run_id), "run_id_coerced"


def _record_from_response(response, task, run_id, member, source):
    usage = _get(response, "usage")
    fields = _extract_usage_fields(usage)
    stop_details = _get(response, "stop_details")
    stop_category = _get(stop_details, "category")
    mid = _str_or(_get(response, "id"), "manual-" + uuid.uuid4().hex[:16])
    created_at = _get(response, "created_at")
    ts = _to_iso(created_at) if created_at is not None else _now_iso()
    task, task_flag = _coerce_task(task)
    member, member_flag = _coerce_member(member)
    run_id, run_id_flag = _coerce_run_id(run_id)
    flags = list(fields["flags"])
    if task_flag:
        flags.append(task_flag)
    if member_flag:
        flags.append(member_flag)
    if run_id_flag:
        flags.append(run_id_flag)
    return {
        "schema": SCHEMA_VERSION,
        "id": mid,
        "ts": ts,
        "logged_at": _now_iso(),
        "member": member,
        "provider": "anthropic",
        "model": _str_or(_get(response, "model"), "unknown"),
        "task": task,
        "run_id": run_id,
        "service_tier": _get(usage, "service_tier"),
        "input_tokens": fields["input_tokens"],
        "output_tokens": fields["output_tokens"],
        "cache_write_5m": fields["cache_write_5m"],
        "cache_write_1h": fields["cache_write_1h"],
        "cache_read": fields["cache_read"],
        "web_search_requests": fields["web_search_requests"],
        "stop_reason": _get(response, "stop_reason"),
        "stop_category": stop_category,
        "iterations_raw": fields["iterations_raw"],
        "flags": flags,
        "source": source,
    }


# --------------------------------------------------------------------------- API
def log_call(response_or_dict, task=None, run_id=None, member=None, source="sdk"):
    """Log one completed call (a real SDK Message, stream.get_final_message(), a
    batch result's .result.message, or a plain dict of the same shape). Duck-typed,
    never raises. Returns the record written (or attempted). `source` defaults to
    "sdk"; spend.py's own `log` (manual entry) subcommand passes source="manual".

    Two layers of defence against ever raising (build ruling 8 / MINOR finding
    'log_call can raise'): the normal path is one try/except, and the fallback
    path used when that fails is ALSO wrapped - the previous version's fallback
    itself used `_get(...) or "unknown"`, a truth test on a duck-typed value
    that could raise on an object whose __bool__ raises (e.g. numpy/pandas-
    like), which escaped from inside the except block with nothing left to
    catch it. If even the fallback fails, a minimal record is still returned,
    never an exception."""
    try:
        m, ledger_dir = _member_and_dir(member)
        # "is None" tests, never `or` (build ruling BLOCKER1): a falsy-but-
        # real task/run_id (0, "") a caller passed on purpose must never be
        # silently replaced by the process default - and a numpy/duck-typed
        # run_id's __bool__ could raise, which `or` would trigger and this
        # function never raises.
        t = task if task is not None else _defaults.get("task")
        r = run_id if run_id is not None else _defaults.get("run_id")
        record = _record_from_response(response_or_dict, t, r, m, source=source)
        # _record_from_response coerces a non-string member to str(); use ITS
        # coerced value for the write path too, so the ledger filename and
        # the record's own "member" field never disagree.
        return _write_record(record, record.get("member"), ledger_dir, dest="api")
    except Exception as exc:
        try:
            try:
                m, ledger_dir = _member_and_dir(member)
            except Exception:
                m, ledger_dir = "unassigned", _fallback_dir() / "unfiled"
            run_id_c, _rf = _coerce_run_id(run_id)
            partial = {
                "schema": SCHEMA_VERSION, "id": "manual-" + uuid.uuid4().hex[:16],
                "ts": _now_iso(), "logged_at": _now_iso(), "member": m,
                "provider": "anthropic", "model": _str_or(_get(response_or_dict, "model"), "unknown"),
                "task": task if isinstance(task, str) else _DEFAULT_TASK,
                "run_id": run_id_c, "service_tier": None,
                "input_tokens": 0, "output_tokens": 0, "cache_write_5m": 0,
                "cache_write_1h": 0, "cache_read": 0, "web_search_requests": 0,
                "stop_reason": None, "stop_category": None, "iterations_raw": None,
                "flags": ["log_call_error"], "source": "sdk",
            }
            _emergency_fallback(partial, exc)
            return partial
        except Exception:
            # absolute last resort - must not raise no matter what went wrong above
            return {
                "schema": SCHEMA_VERSION, "id": "manual-" + uuid.uuid4().hex[:16],
                "member": "unassigned", "flags": ["log_call_error"], "source": "sdk",
            }


def log_events(events, task=None, run_id=None, member=None):
    """Log from a raw stream.iterator (raw_stream=True events, or a list of them):
    message_start carries id/model/initial usage; message_delta carries cumulative
    output usage and the final stop_reason. Never raises. If the stream never
    produced a message_delta with a stop_reason, the record is flagged partial=true
    (interrupted stream, per accounting critic finding [3])."""
    try:
        m, ledger_dir = _member_and_dir(member)
        # "is None" tests, never `or` (build ruling BLOCKER1) - see log_call.
        t = task if task is not None else _defaults.get("task")
        r = run_id if run_id is not None else _defaults.get("run_id")

        mid, model = None, "unknown"
        usage_obj = {}
        stop_reason, stop_category = None, None
        saw_delta = False

        for ev in (events or []):
            etype = _get(ev, "type")
            if etype == "message_start":
                msg = _get(ev, "message")
                mid = _str_or(_get(msg, "id"), mid)
                model = _str_or(_get(msg, "model"), model)
                u = _get(msg, "usage")
                if u is not None:
                    usage_obj = {
                        "input_tokens": _num(_get(u, "input_tokens"), 0),
                        "cache_creation_input_tokens": _num(_get(u, "cache_creation_input_tokens"), 0),
                        "cache_read_input_tokens": _num(_get(u, "cache_read_input_tokens"), 0),
                        "cache_creation": _get(u, "cache_creation"),
                        "server_tool_use": _get(u, "server_tool_use"),
                        "service_tier": _get(u, "service_tier"),
                        "output_tokens": 0,
                        "iterations": _get(u, "iterations"),
                    }
            elif etype == "message_delta":
                saw_delta = True
                u = _get(ev, "usage")
                if u is not None:
                    ot = _get(u, "output_tokens")
                    if ot is not None:
                        usage_obj["output_tokens"] = _num(ot, 0)
                    for k in ("input_tokens", "cache_creation_input_tokens",
                              "cache_read_input_tokens"):
                        v = _get(u, k)
                        if v is not None:
                            usage_obj[k] = _num(v, 0)
                delta = _get(ev, "delta")
                sr = _get(delta, "stop_reason")
                if sr is not None:
                    stop_reason = sr

        usage_obj.setdefault("cache_creation_input_tokens", 0)
        fields = _extract_usage_fields(usage_obj)
        flags = list(fields["flags"])
        flags.append("from_stream_events")
        if not saw_delta or stop_reason is None:
            # 'partial_stream', not just 'partial' (build ruling M7 wording):
            # an interrupted-stream record must read as UNPRICED with this
            # exact flag - a check WARNING (exit 3), never a permanent error.
            flags.append("partial_stream")

        t, t_flag = _coerce_task(t)
        m_coerced, m_flag = _coerce_member(m)
        r, r_flag = _coerce_run_id(r)
        if t_flag:
            flags.append(t_flag)
        if m_flag:
            flags.append(m_flag)
        if r_flag:
            flags.append(r_flag)
        record = {
            "schema": SCHEMA_VERSION,
            "id": mid or ("manual-" + uuid.uuid4().hex[:16]),
            "ts": _now_iso(),
            "logged_at": _now_iso(),
            "member": m_coerced,
            "provider": "anthropic",
            "model": model,
            "task": t,
            "run_id": r,
            "service_tier": usage_obj.get("service_tier"),
            "input_tokens": fields["input_tokens"],
            "output_tokens": fields["output_tokens"],
            "cache_write_5m": fields["cache_write_5m"],
            "cache_write_1h": fields["cache_write_1h"],
            "cache_read": fields["cache_read"],
            "web_search_requests": fields["web_search_requests"],
            "stop_reason": stop_reason,
            "stop_category": stop_category,
            "iterations_raw": fields["iterations_raw"],
            "flags": flags,
            "source": "sdk",
        }
        return _write_record(record, m_coerced, ledger_dir, dest="api")
    except Exception as exc:
        _emergency_fallback({"_from": "log_events"}, exc)
        return None


class tracked_stream:
    """Context manager wrapping client.messages.stream(...). Pass-through to the
    inner stream for iteration; on exit, logs the final message (or a partial
    record on interruption). Never raises from its own bookkeeping - only the
    wrapped stream's own exceptions propagate normally.

        with spend_log.tracked_stream(client.messages.stream(...), task="e2e") as s:
            for text in s.text_stream:
                ...
    """

    def __init__(self, stream_cm, task=None, run_id=None, member=None):
        self._cm = stream_cm
        self._task, self._run_id, self._member = task, run_id, member
        self._stream = None

    def __enter__(self):
        self._stream = self._cm.__enter__()
        return self._stream

    def __exit__(self, exc_type, exc, tb):
        try:
            if self._stream is not None:
                try:
                    final = self._stream.get_final_message()
                    log_call(final, task=self._task, run_id=self._run_id,
                              member=self._member)
                except Exception as inner_exc:
                    m, ledger_dir = _member_and_dir(self._member)
                    task_c, _tf = _coerce_task(self._task)
                    m_c, _mf = _coerce_member(m)
                    run_id_c, _rf = _coerce_run_id(self._run_id)
                    partial = {
                        "schema": SCHEMA_VERSION,
                        "id": "manual-" + uuid.uuid4().hex[:16],
                        "ts": _now_iso(), "logged_at": _now_iso(), "member": m_c,
                        "provider": "anthropic", "model": "unknown",
                        "task": task_c, "run_id": run_id_c,
                        "service_tier": None, "input_tokens": 0, "output_tokens": 0,
                        "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0,
                        "web_search_requests": 0, "stop_reason": None,
                        "stop_category": None, "iterations_raw": None,
                        "flags": ["partial_stream", "stream_interrupted",
                                  f"{type(inner_exc).__name__}"],
                        "source": "sdk",
                    }
                    _write_record(partial, m_c, ledger_dir, dest="api")
        except Exception:
            pass
        # propagate the wrapped context manager's own __exit__ (and any exception
        # from the caller's `with` body) exactly as it would without this wrapper
        return self._cm.__exit__(exc_type, exc, tb)


def tracked_create(client, task=None, run_id=None, member=None, **create_kwargs):
    """response = spend_log.tracked_create(client, task="e2e", model=..., ...)
    Thin wrapper around client.messages.create(...): logs on success, and on an
    API-level exception (nothing was billed, or we cannot tell) logs a best-effort
    failure note before RE-RAISING - unlike log_call, a create() that genuinely
    failed is the caller's problem to handle, not something to swallow silently."""
    try:
        response = client.messages.create(**create_kwargs)
    except Exception as exc:
        try:
            m, ledger_dir = _member_and_dir(member)
            _append_jsonl(_errors_path(m, ledger_dir), {
                "schema": SCHEMA_VERSION, "logged_at": _now_iso(), "member": m,
                "task": task or _DEFAULT_TASK, "run_id": run_id,
                "error": f"{type(exc).__name__}: {exc}", "source": "tracked_create",
            })
        except Exception:
            pass
        raise
    log_call(response, task=task, run_id=run_id, member=member)
    return response


def log_batch(client, batch_id, task=None, member=None):
    """Iterate a completed batch's results and log every SUCCEEDED one (errored /
    canceled / expired results were never billed). Idempotent: skips ids already
    present in any member's ledger file. ts is the batch's ended_at (when the
    work was actually billed), never the collection time; logged_at is now.
    Forces service_tier context via source='batch' regardless of what the nested
    message.usage.service_tier says (accounting critic finding [4]).
    Never raises - a failure logs to the errors file and returns what it logged."""
    logged = []
    try:
        m, ledger_dir = _member_and_dir(member)
        t = task or _defaults.get("task")

        try:
            batch = client.messages.batches.retrieve(batch_id)
            ended_at = _get(batch, "ended_at")
        except Exception:
            ended_at = None
        ts = _to_iso(ended_at) if ended_at else _now_iso()

        # global on-disk dedup: batch backfills can be re-run and can target a
        # different member than the one who originally logged interactively.
        known_ids = set()
        api_dir = ledger_dir / "api"
        try:
            if api_dir.is_dir():
                for p in api_dir.glob("*.jsonl"):
                    known_ids |= _ids_in_file(p)
        except Exception:
            pass

        for result in client.messages.batches.results(batch_id):
            try:
                rtype = _get(_get(result, "result"), "type")
                if rtype != "succeeded":
                    continue
                msg = _get(_get(result, "result"), "message")
                mid = _get(msg, "id")
                if mid and (mid in known_ids or mid in _seen_ids):
                    continue
                record = _record_from_response(msg, t, None, m, source="batch")
                record["ts"] = ts
                if not record.get("service_tier"):
                    record["service_tier"] = "batch"
                _write_record(record, record.get("member"), ledger_dir, dest="api")
                if mid:
                    known_ids.add(mid)
                logged.append(record)
            except Exception as exc:
                _emergency_fallback({"_from": "log_batch", "batch_id": batch_id,
                                      "custom_id": _get(result, "custom_id")}, exc)
    except Exception as exc:
        _emergency_fallback({"_from": "log_batch", "batch_id": batch_id}, exc)
    return logged
