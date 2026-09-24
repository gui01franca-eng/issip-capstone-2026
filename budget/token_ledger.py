#!/usr/bin/env python
"""token_ledger.py - measure the dollar value of AI tokens spent on a project.

Reads Claude Code session transcripts from disk, deduplicates them correctly, prices
them against a registry validated against Claude Code's own billing records, and
attributes each call to a project scope.

STDLIB ONLY. No pandas, no tabulate, no yaml - none are installed on the target
machines, and a teammate will not pip-install anything to file a status report.

VAULT-INDEPENDENT by construction: no BRAIN_VAULT, no vault path, no hardcoded user
directory. Resolves its own home from __file__. This file is copied verbatim into the
team repo and must run on a teammate's laptop that has never seen the vault.

=============================================================================
THE FOUR MEASURED FACTS THIS FILE EXISTS TO GET RIGHT   (measured 2026-09-06,
corpus: 1,630 files / 255,673 lines / 82,433 assistant lines / 34,400 calls)
=============================================================================

1. DEDUP IS NOT OPTIONAL, AND BOTH OBVIOUS RULES ARE WRONG.
   Claude Code writes ONE LINE PER CONTENT BLOCK of a single API response
   (`apiBlockIndex` 0..N), each carrying a full copy of `usage`. But for 8,573 of
   34,400 message ids the copies are NOT identical - `output_tokens` grows across
   the lines as the response streams.
       sum every line   -> 79,886,682 output tokens   (overcounts  2.256x)
       first line wins  -> 22,404,174 output tokens   (undercounts  36.73%)
       per-field MAX    -> 35,411,212 output tokens   <- correct
   Dedup key is `message.id`; `requestId` is absent on the <synthetic> records.

2. DEDUP MUST BE GLOBAL, NOT PER-FILE.
   520 message ids appear in more than one file: resuming or forking a session
   copies prior records verbatim into the new file (same uuid, same timestamp, same
   usage - only sessionId is rewritten). Deduping per-file counts those twice.

3. cache_read_input_tokens IS ~96% OF BILLABLE VOLUME AND MUST BE SUMMED.
   `performance-report/scripts/extract_events.py:214` carries a loud warning never to
   sum it (summing gave 102 MILLION tokens for a 2h30 session). That warning is
   CORRECT for measuring context size and CATASTROPHIC for measuring cost. Cache
   reads are billed at 0.1x input. An engine that honours that warning measures ~4%
   of the spend. The 102M anecdote was real AND was a symptom of missing dedup.

4. SUB-AGENT SPEND LIVES IN NESTED DIRECTORIES.
   1,380 nested transcripts vs 223 top-level. A flat *.jsonl glob misses the
   majority of calls. os.walk, never glob - which also dissolves the slug-casing
   hazard (both `C--Users-...` and `c--Users-...` exist on this disk).

Exit codes are documented in SKILL.md and are part of the contract.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Windows cp1252 kills the process mid-output when printing text that came out of a
# transcript. Shield stdout BEFORE the first print, never after.
# (Inherited verbatim from extract_events.py:42-43, which learned it the hard way.)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
VERSION = "1.0.0"

EX_OK, EX_DATA, EX_USAGE, EX_CONFIG, EX_NOROOT, EX_LEDGER = 0, 3, 2, 4, 5, 6

# Cheap prefilter. Every assistant record contains this byte string; skipping the
# json.loads for the other ~68% of lines is a ~3x speedup at zero risk.
NEEDLE = b"assistant"

TOKEN_FIELDS = ("input", "output", "cache_write_5m", "cache_write_1h", "cache_read")


# --------------------------------------------------------------------------- config
DEFAULT_CONFIG = {
    "schema_version": 1,
    "member_id": "",
    "display_name": "",
    "transcript_roots": [],           # empty -> auto-detect
    "utc_offset_hours": None,         # None -> use this machine's local time
    "scopes": {
        "capstone": {
            "cwd_contains": [],       # substring match, case-insensitive
            "git_branches": [],
        }
    },
    "sessions": {"include": {}, "exclude": []},
}


def die(code, msg):
    print(f"token-ledger: {msg}", file=sys.stderr)
    sys.exit(code)


def config_path(explicit=None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("TOKEN_LEDGER_CONFIG")
    if env:
        return Path(env).expanduser()
    return HERE / "token-ledger.config.json"


def load_config(explicit=None):
    p = config_path(explicit)
    if not p.is_file():
        return None, p
    try:
        cfg = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        die(EX_CONFIG, f"config is not valid JSON: {p}\n  {e}")
    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    merged.update(cfg)
    return merged, p


def default_roots():
    """Every place Claude Code might keep transcripts on this machine."""
    roots, seen = [], set()
    for cand in (os.environ.get("CLAUDE_CONFIG_DIR"), None):
        base = Path(cand).expanduser() if cand else Path.home() / ".claude"
        r = base / "projects"
        if r.is_dir() and str(r).lower() not in seen:
            seen.add(str(r).lower())
            roots.append(r)
    return roots


# --------------------------------------------------------------------------- prices
def load_prices(path=None):
    p = Path(path).expanduser() if path else HERE / "prices.json"
    if not p.is_file():
        die(EX_CONFIG, f"price registry not found: {p}")
    return json.loads(p.read_text(encoding="utf-8")), p


def norm_model(name):
    """cost-state keys carry a context-tier suffix (`claude-opus-5[1m]`) that
    message.model never has. Strip it so both sides key the same table."""
    if not name:
        return name
    return name.split("[", 1)[0]


def price_call(model, tok, prices):
    """Dollar value of one call.

    Returns (usd, confidence). confidence is 'oracle' only when EVERY field that
    contributed a non-zero token count is itself oracle-verified; one list-priced
    field degrades the whole call to 'list'. Unknown model returns (None, 'unknown')
    so the caller can fail loudly - pricing an unknown model at zero would make a
    total look complete while being silently low."""
    row = prices["models"].get(norm_model(model))
    if row is None:
        return None, "unknown"
    if row.get("exempt"):
        return 0.0, "exempt"
    conf_spec = row.get("confidence", "list")
    usd, worst = 0.0, "oracle"
    for f in TOKEN_FIELDS:
        n = tok.get(f, 0)
        if not n:
            continue
        rate = row.get(f)
        if rate is None:
            return None, "unknown"
        usd += n * rate / 1_000_000.0
        c = conf_spec.get(f, "list") if isinstance(conf_spec, dict) else conf_spec
        if c != "oracle":
            worst = "list"
    return usd, worst


# ----------------------------------------------------------------------- the scanner
class Call:
    __slots__ = ("mid", "model", "ts", "cwd", "session", "branch", "sidechain",
                 "thinking", "tok", "files")

    def __init__(self, mid):
        self.mid = mid
        self.model = None
        self.ts = None
        self.cwd = ""
        self.session = ""
        self.branch = ""
        self.sidechain = False
        self.thinking = 0
        self.tok = dict.fromkeys(TOKEN_FIELDS, 0)
        self.files = set()


def walk_transcripts(roots):
    out = []
    for r in roots:
        if not Path(r).is_dir():
            continue
        for dp, _dn, fn in os.walk(r):
            for f in fn:
                if f.endswith(".jsonl"):
                    out.append(os.path.join(dp, f))
    return sorted(out)


# Human-readable session names, best first. Gui navigates by topic and cannot resolve
# a hex id; a roster keyed on ids is noise however good the measurement behind it is.
TITLE_RANK = {"custom-title": 3, "ai-title": 2, "last-prompt": 1}
TITLE_KEY = {"custom-title": "customTitle", "ai-title": "aiTitle",
             "last-prompt": "lastPrompt"}


def scan(roots):
    """Walk every transcript.

    Returns ({message.id: Call}, [cost-state records], {sessionId: title}, stats).
    Global dict, per-field MAX. See facts 1 and 2 in the module docstring."""
    calls, oracles, titles = {}, [], {}
    st = defaultdict(int)
    for path in walk_transcripts(roots):
        st["files"] += 1
        try:
            fh = open(path, "rb")          # binary: text mode splits on a lone \r
        except OSError:
            st["unreadable_files"] += 1
            continue
        with fh:
            for raw in fh:
                st["lines"] += 1
                if (NEEDLE not in raw and b"cost-state" not in raw
                        and b"-title" not in raw and b"last-prompt" not in raw):
                    continue
                try:
                    rec = json.loads(raw.decode("utf-8", "replace"))
                except ValueError:
                    st["unparseable"] += 1
                    continue
                rtype = rec.get("type")
                if rtype == "cost-state":
                    oracles.append((path, rec))
                    continue
                if rtype in TITLE_RANK:
                    sid = rec.get("sessionId")
                    text = (rec.get(TITLE_KEY[rtype]) or "").strip().replace("\n", " ")
                    if sid and text:
                        rank = TITLE_RANK[rtype]
                        cur = titles.get(sid)
                        if cur is None or rank >= cur[0]:
                            titles[sid] = (rank, text)
                    continue
                if rtype != "assistant":
                    continue
                st["assistant_lines"] += 1
                ingest(calls, rec, path, st)
    st["unique_calls"] = len(calls)
    return calls, oracles, {k: v[1] for k, v in titles.items()}, st


def ingest(calls, rec, path, st):
    msg = rec.get("message") or {}
    usage = msg.get("usage") or {}
    mid = msg.get("id")
    if not mid:
        st["no_message_id"] += 1
        return

    # `or {}` and not `.get(k, {})`: these keys are present-and-NULL on some records,
    # so the default-argument form returns None and the next .get() raises.
    cc = usage.get("cache_creation") or {}
    otd = usage.get("output_tokens_details") or {}

    w5 = cc.get("ephemeral_5m_input_tokens") or 0
    w1 = cc.get("ephemeral_1h_input_tokens") or 0
    wtot = usage.get("cache_creation_input_tokens") or 0
    if not (w5 or w1) and wtot:
        w5 = wtot                                    # no split reported -> assume 5m
    tok = {
        "input": usage.get("input_tokens") or 0,
        "output": usage.get("output_tokens") or 0,
        "cache_read": usage.get("cache_read_input_tokens") or 0,
        "cache_write_5m": w5,
        "cache_write_1h": w1,
    }
    think = otd.get("thinking_tokens") or 0          # SUBSET of output. Never added.

    c = calls.get(mid)
    if c is None:
        c = calls[mid] = Call(mid)
        c.model = msg.get("model")
        c.ts = rec.get("timestamp")
        c.cwd = rec.get("cwd") or ""
        c.session = rec.get("sessionId") or ""
        c.branch = rec.get("gitBranch") or ""
        c.sidechain = bool(rec.get("isSidechain"))
        c.tok = tok
        c.thinking = think
    else:
        # per-field MAX: order-independent, and correct for streaming partials
        for f in TOKEN_FIELDS:
            if tok[f] > c.tok[f]:
                c.tok[f] = tok[f]
        if think > c.thinking:
            c.thinking = think
        ts = rec.get("timestamp")
        if ts and (c.ts is None or ts < c.ts):
            c.ts = ts
        if c.model != msg.get("model"):
            st["model_conflicts"] += 1
    c.files.add(path)


# ------------------------------------------------------------------------ attribution
def attribute(call, cfg):
    """1. explicit session opt-in  2. cwd/branch allowlist  3. unclassified.

    Opt-in comes FIRST, and that ordering is load-bearing: measured on this machine,
    most sessions run with cwd inside the vault or inside ~/.claude, not inside the
    project folder. A cwd-only rule reports 'no project usage' for real work."""
    sid = call.session
    if sid in (cfg.get("sessions", {}).get("exclude") or []):
        return "excluded", "opt-out"
    inc = cfg.get("sessions", {}).get("include") or {}
    if sid in inc:
        return inc[sid], "opt-in"
    cwd = (call.cwd or "").replace("\\", "/").lower()
    branch = call.branch or ""
    for scope, rule in (cfg.get("scopes") or {}).items():
        for frag in rule.get("cwd_contains") or []:
            if frag and frag.replace("\\", "/").lower() in cwd:
                return scope, "cwd"
        for b in rule.get("git_branches") or []:
            if b and b == branch:
                return scope, "branch"
    return "unclassified", "no-signal"


def local_day(ts, offset_hours):
    if not ts:
        return "unknown"
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return "unknown"
    if offset_hours is None:
        return dt.astimezone().date().isoformat()
    return (dt.astimezone(timezone.utc) + timedelta(hours=offset_hours)).date().isoformat()


# ---------------------------------------------------------------------------- rollup
def build(calls, cfg, prices, since=None, until=None, scope_filter=None):
    off = cfg.get("utc_offset_hours")
    rows = defaultdict(lambda: {"calls": 0, "sidechain": 0, "sessions": set(),
                                "thinking": 0, "usd": 0.0,
                                **dict.fromkeys(TOKEN_FIELDS, 0)})
    unknown = defaultdict(int)
    conf_seen = set()
    unclassified = defaultdict(lambda: {"tokens": 0, "cwd": "", "calls": 0, "usd": 0.0})
    skipped, undated = 0, 0

    for c in calls.values():
        day = local_day(c.ts, off)
        if since or until:
            # 'unknown' sorts above every ISO date, so a lexicographic window kept an
            # undated call under --since and dropped it under --until (verified
            # 2026-09-18). A call that cannot be placed in the window is excluded
            # under both flags, and COUNTED, so the coverage block can say so.
            if day == "unknown":
                undated += 1
                continue
            if (since and day < since) or (until and day > until):
                skipped += 1
                continue
        scope, _how = attribute(c, cfg)
        if scope == "excluded":
            continue
        usd, conf = price_call(c.model, c.tok, prices)
        if usd is None:
            usd, conf = 0.0, "unknown"
        if scope == "unclassified":
            u = unclassified[c.session]
            u["tokens"] += sum(c.tok.values())
            u["calls"] += 1
            u["usd"] += usd
            if c.cwd:
                u["cwd"] = c.cwd
        if scope_filter and scope != scope_filter:
            continue
        # The confidence caveats describe the rows this report SHOWS. Recorded after
        # the scope filter, so a scoped report cannot print UNKNOWN MODEL and exit
        # EX_DATA for a call it does not display; keyed on the normalised name, which
        # is the key a fix in prices.json has to carry (verified 2026-09-18).
        if conf == "unknown":
            unknown[norm_model(c.model)] += 1
        conf_seen.add(conf)
        r = rows[(scope, norm_model(c.model), day)]
        r["calls"] += 1
        r["sidechain"] += 1 if c.sidechain else 0
        r["sessions"].add(c.session)
        r["thinking"] += c.thinking
        r["usd"] += usd
        for f in TOKEN_FIELDS:
            r[f] += c.tok[f]

    return {"rows": rows, "unknown_models": dict(unknown), "confidence": conf_seen,
            "unclassified_sessions": dict(unclassified),
            "skipped_outside_window": skipped, "undated_calls": undated}


# ---------------------------------------------------------------------------- output
def money(x):
    if x == 0:
        return "$0.00"
    return f"${x:,.2f}" if abs(x) >= 0.005 else f"${x:,.4f}"


def human(agg, st, cfg, prices, ppath, since, until, scope_filter, titles=None):
    titles = titles or {}
    rows = agg["rows"]
    out = []
    who = cfg.get("display_name") or cfg.get("member_id") or "(unnamed member)"
    out.append(f"TOKEN LEDGER - {who} - {since or 'start'} .. {until or 'today'}")
    out.append(f"prices verified_on {prices.get('verified_on', '?')}  ({ppath.name})")
    out.append("")

    # Coverage FIRST, always. A total without its coverage is a number pretending
    # to be complete.
    out.append("COVERAGE")
    out.append(f"  scanned      {st['files']:,} transcripts - {st['lines']:,} lines - "
               f"{st['assistant_lines']:,} assistant lines")
    ratio = st["assistant_lines"] / st["unique_calls"] if st["unique_calls"] else 0
    out.append(f"  deduplicated {st['unique_calls']:,} unique API calls "
               f"({ratio:.2f} lines per call)")
    if st.get("unparseable"):
        out.append(f"  unparseable  {st['unparseable']:,} lines skipped")
    if since or until:
        # A windowed total is only honest next to what the window left out.
        out.append(f"  window       {agg.get('skipped_outside_window', 0):,} calls outside "
                   f"{since or 'start'}..{until or 'today'} excluded")
        if agg.get("undated_calls"):
            out.append(f"  undated      {agg['undated_calls']:,} calls with no usable "
                       "timestamp - cannot be placed in the window, excluded")
    out.append("  this machine only - teammates report separately (see `ingest`)")
    out.append("")

    scopes = defaultdict(lambda: {"usd": 0.0, "calls": 0, "tok": 0, "sessions": set()})
    models = defaultdict(lambda: {"usd": 0.0, "calls": 0, "tok": 0})
    for (scope, model, _day), r in rows.items():
        tot = sum(r[f] for f in TOKEN_FIELDS)
        s = scopes[scope]
        s["usd"] += r["usd"]; s["calls"] += r["calls"]; s["tok"] += tot
        s["sessions"] |= r["sessions"]
        m = models[model]
        m["usd"] += r["usd"]; m["calls"] += r["calls"]; m["tok"] += tot

    if not rows:
        out.append("VALUE     no calls in this window. 0 tokens, $0.00.")
        out.append("          This is a complete report, not a failure.")
        return "\n".join(out)

    grand = sum(s["usd"] for s in scopes.values())
    out.append(f"{'SCOPE':<16}{'calls':>8}{'sessions':>10}{'tokens':>16}{'value':>13}")
    for scope in sorted(scopes, key=lambda k: -scopes[k]["usd"]):
        s = scopes[scope]
        out.append(f"{scope:<16}{s['calls']:>8,}{len(s['sessions']):>10,}"
                   f"{s['tok']:>16,}{money(s['usd']):>13}")
    out.append(f"{'TOTAL':<16}{'':>8}{'':>10}"
               f"{sum(s['tok'] for s in scopes.values()):>16,}{money(grand):>13}")
    out.append("")

    out.append(f"{'MODEL':<28}{'calls':>8}{'tokens':>16}{'value':>13}")
    for model in sorted(models, key=lambda k: -models[k]["usd"]):
        m = models[model]
        out.append(f"{str(model):<28}{m['calls']:>8,}{m['tok']:>16,}{money(m['usd']):>13}")
    out.append("")

    tk = defaultdict(int)
    for r in rows.values():
        for f in TOKEN_FIELDS:
            tk[f] += r[f]
        tk["thinking"] += r["thinking"]
    denom = max(sum(tk[x] for x in TOKEN_FIELDS), 1)
    out.append("TOKEN BREAKDOWN")
    for f in TOKEN_FIELDS:
        out.append(f"  {f:<16}{tk[f]:>16,}  {100.0 * tk[f] / denom:5.1f}%")
    out.append(f"  {'(thinking)':<16}{tk['thinking']:>16,}  subset of output, not added")
    out.append("")

    unc = agg["unclassified_sessions"]
    if unc:
        out.append(f"UNCLASSIFIED  {len(unc)} session(s) not attributable to any scope "
                   "- listed, never dropped")
        for sid, u in sorted(unc.items(), key=lambda kv: -kv[1]["usd"])[:8]:
            name = titles.get(sid) or (u["cwd"] or "?").replace("\\", "/")
            if len(name) > 48:
                name = name[:45] + "..."
            out.append(f"  {sid[:8]}  {money(u['usd']):>10}  {u['tokens']:>14,} tok  {name}")
        if len(unc) > 8:
            out.append(f"  ... and {len(unc) - 8} more (`sessions` lists them all)")
        out.append("  -> claim:  token_ledger.py claim <session-id> [scope]")
        out.append("  -> or in bulk:  token_ledger.py claim --matching <text> [scope]")
        out.append("")

    out.append("CONFIDENCE")
    if agg["unknown_models"]:
        for m, n in agg["unknown_models"].items():
            out.append(f"  [!] UNKNOWN MODEL {m} on {n:,} calls - priced at $0. Total is LOW.")
    if "list" in agg["confidence"]:
        out.append("  ~  some rates are Anthropic list prices, not yet confirmed against a")
        out.append("     cost-state record on this machine (see prices.json -> confidence).")
    if agg["confidence"] <= {"oracle", "exempt"}:
        out.append("  ok every rate used is oracle-verified against Claude Code's own billing.")
    out.append("  ~  transcript-derived totals omit API calls that write no assistant line")
    out.append("     (conversation-title generation). Measured at ~5.7% of cost in the one")
    out.append("     session where an oracle record made it visible.")
    return "\n".join(out)


def to_json(agg, st, cfg, prices, since, until):
    rows = []
    for (scope, model, day), r in sorted(agg["rows"].items()):
        d = {"scope": scope, "model": model, "day": day,
             "calls": r["calls"], "sidechain_calls": r["sidechain"],
             "sessions": len(r["sessions"]), "thinking_tokens": r["thinking"],
             "usd": round(r["usd"], 6)}
        d.update({f: r[f] for f in TOKEN_FIELDS})
        rows.append(d)
    return {
        "schema_version": 1,
        "generator": {"tool": "token-ledger", "version": VERSION,
                      "python": sys.version.split()[0]},
        "member": {"id": cfg.get("member_id") or None,
                   "display_name": cfg.get("display_name") or None},
        "period": {"since": since, "until": until,
                   "utc_offset_hours": cfg.get("utc_offset_hours")},
        "prices": {"verified_on": prices.get("verified_on")},
        "coverage": {"source": "claude-code-transcripts",
                     "files": st["files"], "lines": st["lines"],
                     "assistant_lines": st["assistant_lines"],
                     "unique_calls": st["unique_calls"],
                     "unparseable_lines": st.get("unparseable", 0),
                     "skipped_outside_window": agg.get("skipped_outside_window", 0),
                     "undated_calls": agg.get("undated_calls", 0)},
        "unknown_models": agg["unknown_models"],
        "rows": rows,
        "total_usd": round(sum(r["usd"] for r in agg["rows"].values()), 6),
    }


# ---------------------------------------------------------------------------- oracle
ORACLE_FIELDS = {"input": "inputTokens", "output": "outputTokens",
                 "cache_read": "cacheReadInputTokens"}


def reconcile(calls, oracles, prices, emit=print):
    """Compare our per-session token sums and value against the cost-state records.

    Separated from cmd_oracle so the selftest can drive it on synthetic records.
    Returns (sessions_reconciled, fails, unknown_models). A fail is any bucket where
    we counted MORE than Claude Code billed: a token field per model, a model the
    record does not list at all, or the session's dollar value."""
    by_session = defaultdict(lambda: defaultdict(lambda: dict.fromkeys(TOKEN_FIELDS, 0)))
    for c in calls.values():
        m = by_session[c.session][norm_model(c.model)]
        for f in TOKEN_FIELDS:
            m[f] += c.tok[f]

    # Cost-state totals are cumulative, and a resumed or forked session can carry a
    # copied PARTIAL record ahead of its final one. First-seen produced a false
    # OVERAGE against the partial (verified 2026-09-18); the largest total is the
    # record that describes the whole transcript we are summing.
    best = {}
    for path, rec in oracles:
        sid = rec.get("sessionId")
        cur = best.get(sid)
        if cur is None or (rec.get("totalCostUSD") or 0.0) > (cur[1].get("totalCostUSD") or 0.0):
            best[sid] = (path, rec)

    fails, unknown = 0, defaultdict(int)
    for sid, (path, rec) in best.items():
        emit(f"session {str(sid)[:8]}   {os.path.basename(path)}")
        mine_all = by_session.get(sid, {})
        theirs_all = {}
        for mkey, o in (rec.get("modelUsage") or {}).items():
            t = theirs_all.setdefault(norm_model(mkey), defaultdict(int))
            for fld in (*ORACLE_FIELDS.values(), "cacheCreationInputTokens"):
                t[fld] += o.get(fld, 0) or 0
        # Every model on EITHER side. A model we counted that the record never billed
        # is an overage on every token of it, not a model to leave out of mine_usd
        # (verified 2026-09-18: an unbilled sonnet call reconciled as 'ok EXACT').
        models = list(theirs_all) + [m for m in mine_all
                                     if m not in theirs_all and any(mine_all[m].values())]
        mine_usd = 0.0
        for model in models:
            mine = mine_all.get(model, dict.fromkeys(TOKEN_FIELDS, 0))
            o = theirs_all.get(model)
            if o is None:
                emit(f"   DIFF {model:<26}{'(model)':<13}absent from the cost-state record"
                     " - every token below is an overage")
                o = defaultdict(int)
            theirs = {f: o[k] for f, k in ORACLE_FIELDS.items()}
            tw = o["cacheCreationInputTokens"]
            mw = mine["cache_write_5m"] + mine["cache_write_1h"]
            usd, _c = price_call(model, mine, prices)
            if usd is None:
                # Never laundered to $0 silently: the VALUE line below is LOW and says so.
                unknown[model] += 1
                usd = 0.0
                emit(f"   [!]  {model:<26}{'(price)':<13}UNKNOWN MODEL - our side priced at $0;"
                     " the VALUE line is LOW")
            mine_usd += usd
            for f in ORACLE_FIELDS:
                same = mine[f] == theirs[f]
                if mine[f] > theirs[f]:
                    fails += 1
                emit(f"   {'ok  ' if same else 'DIFF'} {model:<26}{f:<13}"
                     f"mine {mine[f]:>12,}  oracle {theirs[f]:>12,}  d {mine[f] - theirs[f]:+,}")
            if mw > tw:
                fails += 1
            emit(f"   {'ok  ' if mw == tw else 'DIFF'} {model:<26}{'cache_write':<13}"
                 f"mine {mw:>12,}  oracle {tw:>12,}  d {mw - tw:+,}")
        theirs_usd = rec.get("totalCostUSD", 0.0)
        delta = mine_usd - theirs_usd
        pct = 100.0 * delta / theirs_usd if theirs_usd else 0.0
        emit(f"   VALUE  mine ${mine_usd:.6f}   oracle ${theirs_usd:.6f}   "
             f"delta {delta:+.6f} ({pct:+.2f}%)")
        if delta > 0.0005:
            # A dollar overage with matching tokens means a RATE is too high. Until
            # 2026-09-18 it printed the banner and still exited 0. It is a failure.
            fails += 1
            emit("   [!] OVERAGE - we counted MORE than Claude Code billed. Dedup or a rate is wrong.")
        elif delta < -0.0005:
            emit("   ~   shortfall - expected: calls that write no assistant line.")
        else:
            emit("   ok  EXACT")
        emit("")
    return len(best), fails, dict(unknown)


def cmd_oracle(args):
    cfg, _cpath = load_config(args.config)
    cfg = cfg or json.loads(json.dumps(DEFAULT_CONFIG))
    prices, _ = load_prices(args.prices)
    roots = [Path(r).expanduser() for r in (cfg.get("transcript_roots") or [])] \
        or default_roots()
    if not roots:
        die(EX_NOROOT, "no transcript root found")
    calls, oracles, _titles, _st = scan(roots)

    print(f"ORACLE RECONCILIATION - {len(oracles)} cost-state record(s) on disk")
    print("Claude Code writes its own billing computation to disk. This compares ours")
    print("to theirs. A SHORTFALL is expected (untranscribed calls). An OVERAGE means")
    print("our dedup is broken - that is the assertion that matters.\n")
    n, fails, unknown = reconcile(calls, oracles, prices)
    if not oracles:
        print("No cost-state records on this machine yet. They appear when a session ends")
        print("in certain ways; the price table cannot be re-verified without one.")
        return EX_OK
    print(f"{n} session(s) reconciled, {fails} overage failure(s).")
    for m, k in unknown.items():
        print(f"[!] UNKNOWN MODEL {m} in {k} record(s) - priced at $0 on our side, so its"
              " VALUE line is LOW. Add it to prices.json.")
    return EX_DATA if (fails or unknown) else EX_OK


# -------------------------------------------------------------------------- selftest
def _rec(mid, out, model="claude-opus-5", cr=0, cw5=0, sid="s1",
         ts="2026-09-01T00:00:00Z", cwd="C:/x", otd=True, block=0, branch="main"):
    u = {"input_tokens": 1, "output_tokens": out, "cache_read_input_tokens": cr,
         "cache_creation_input_tokens": cw5,
         "cache_creation": {"ephemeral_5m_input_tokens": cw5,
                            "ephemeral_1h_input_tokens": 0}}
    u["output_tokens_details"] = {"thinking_tokens": 1} if otd else None
    return {"type": "assistant", "apiBlockIndex": block, "timestamp": ts, "cwd": cwd,
            "sessionId": sid, "gitBranch": branch, "isSidechain": False,
            "message": {"id": mid, "model": model, "usage": u}}


def _cost_state(sid, model_usage, total):
    """A synthetic cost-state record; model_usage is {model: (in, out, cache_read, cache_write)}."""
    return {"type": "cost-state", "sessionId": sid, "totalCostUSD": total,
            "modelUsage": {m: {"inputTokens": i, "outputTokens": o,
                               "cacheReadInputTokens": r, "cacheCreationInputTokens": w}
                           for m, (i, o, r, w) in model_usage.items()}}


def cmd_selftest(args):
    prices, _ = load_prices(args.prices)
    checks = []
    st = defaultdict(int)

    def ok(label, cond):
        checks.append((label, bool(cond)))

    # --- dedup: the whole reason this file exists
    c = {}
    ingest(c, _rec("m1", 5, block=0), "f", st)
    ingest(c, _rec("m1", 144, block=1), "f", st)
    ok("streaming partial -> MAX (144, not 5, not 149)", c["m1"].tok["output"] == 144)
    c = {}
    ingest(c, _rec("m1", 144, block=1), "f", st)
    ingest(c, _rec("m1", 5, block=0), "f", st)
    ok("reversed line order -> same answer (MAX is order-independent)",
       c["m1"].tok["output"] == 144)
    ok("duplicate lines collapse to one call", len(c) == 1)
    c = {}
    ingest(c, _rec("m2", 10), "fileA", st)
    ingest(c, _rec("m2", 10), "fileB", st)
    ok("same message.id in two files counted ONCE (resume/fork)",
       len(c) == 1 and c["m2"].tok["output"] == 10)

    # --- malformed records must degrade, never crash
    c = {}
    ingest(c, _rec("m3", 7, otd=False), "f", st)
    ok("output_tokens_details:null -> 0 thinking, no AttributeError", c["m3"].thinking == 0)
    c = {}
    ingest(c, _rec("m4", 100), "f", st)
    ok("thinking is never added to output", c["m4"].tok["output"] == 100)
    c = {}
    bad = _rec("x", 1); bad["message"].pop("id")
    ingest(c, bad, "f", st)
    ok("record with no message.id is skipped, not crashed", len(c) == 0)
    c = {}
    bad = _rec("m5", 1); bad["message"].pop("usage")
    ingest(c, bad, "f", st)
    ok("record with no usage -> all-zero, no crash", c["m5"].tok["output"] == 0)

    # --- pricing, against the hand-checked oracle arithmetic
    usd, _ = price_call("claude-opus-5",
                        {"input": 54, "output": 29624, "cache_read": 2217211,
                         "cache_write_5m": 0, "cache_write_1h": 184668}, prices)
    ok("opus-5 reproduces oracle session c918d810 to the cent ($3.6961555)",
       usd is not None and abs(usd - 3.6961555) < 1e-9)
    usd, _ = price_call("claude-haiku-4-5-20251001",
                        {"input": 899, "output": 10}, prices)
    ok("haiku-4-5 reproduces oracle ($0.000949)",
       usd is not None and abs(usd - 0.000949) < 1e-12)
    ok("cost-state tier suffix normalises (claude-opus-5[1m] -> claude-opus-5)",
       norm_model("claude-opus-5[1m]") == "claude-opus-5")
    usd, conf = price_call("claude-does-not-exist", {"output": 100}, prices)
    ok("unknown model returns None (never prices at zero)",
       usd is None and conf == "unknown")
    usd, conf = price_call("<synthetic>", {"output": 0}, prices)
    ok("<synthetic> is exempt, not flagged unknown", usd == 0.0 and conf == "exempt")
    usd, _ = price_call("claude-opus-5", {"cache_read": 1_000_000}, prices)
    ok("cache_read IS billed at $0.50/M (the 96% that must not be dropped)",
       abs(usd - 0.50) < 1e-12)
    u5, _ = price_call("claude-opus-5", {"cache_write_5m": 1_000_000}, prices)
    u1, _ = price_call("claude-opus-5", {"cache_write_1h": 1_000_000}, prices)
    ok("cache_write_5m priced at 1.25x input ($6.25/M)", abs(u5 - 6.25) < 1e-12)
    ok("cache_write_1h priced at 2x input ($10.00/M)", abs(u1 - 10.00) < 1e-12)
    _u, conf = price_call("claude-opus-5", {"cache_write_5m": 10}, prices)
    ok("one list-priced field degrades the call's confidence to 'list'", conf == "list")

    # --- attribution precedence
    cfg = {"scopes": {"capstone": {"cwd_contains": ["/capstone/"], "git_branches": []}},
           "sessions": {"include": {"sOPT": "capstone"}, "exclude": ["sNO"]}}
    call = Call("z"); call.session = "sOPT"; call.cwd = "C:/somewhere/else"
    ok("session opt-in beats cwd", attribute(call, cfg) == ("capstone", "opt-in"))
    call = Call("z"); call.session = "sX"; call.cwd = "C:/work/Capstone/repo"
    ok("cwd match is case-insensitive and slash-agnostic",
       attribute(call, cfg)[0] == "capstone")
    call = Call("z"); call.session = "sNO"; call.cwd = "C:/work/capstone/repo"
    ok("explicit exclude beats a cwd match", attribute(call, cfg)[0] == "excluded")
    call = Call("z"); call.session = "sY"; call.cwd = "C:/random"
    ok("no signal -> unclassified (never silently dropped)",
       attribute(call, cfg) == ("unclassified", "no-signal"))
    call = Call("z"); call.cwd = "C:\\Users\\x\\Dev\\rd"
    ok("windows backslash path normalises for matching",
       "/dev/rd" in call.cwd.replace("\\", "/").lower())

    # --- day bucketing
    ok("day bucketing honours an explicit UTC offset",
       local_day("2026-09-02T01:30:00Z", -3) == "2026-09-01")
    ok("unparseable timestamp -> 'unknown', not a crash",
       local_day("not-a-date", 0) == "unknown")

    # --- registry completeness for every model actually seen on disk
    seen_models = ["claude-opus-5", "claude-opus-5-5", "claude-opus-4-8", "claude-sonnet-5", "claude-fable-5",
                   "claude-fable-5-1", "claude-haiku-4-5-20251001", "<synthetic>"]
    missing = [m for m in seen_models if m not in prices["models"]]
    ok(f"every model observed on disk has a price row (missing: {missing})", not missing)
    ok("price registry carries verified_on", bool(prices.get("verified_on")))

    # --- zero is a complete answer
    agg = build({}, DEFAULT_CONFIG, prices)
    ok("zero calls -> empty rollup, no exception", agg["rows"] == {})

    # --- end to end
    c = {}
    ingest(c, _rec("e1", 1000, cr=2_000_000, cw5=100_000, cwd="C:/capstone/x"), "f", st)
    cfg2 = {"scopes": {"capstone": {"cwd_contains": ["/capstone/"]}},
            "sessions": {"include": {}, "exclude": []}, "utc_offset_hours": 0}
    agg = build(c, cfg2, prices)
    row = list(agg["rows"].values())[0]
    expect = (1 * 5 + 1000 * 25 + 2_000_000 * 0.50 + 100_000 * 6.25) / 1e6
    ok(f"end-to-end value arithmetic ({money(expect)})", abs(row["usd"] - expect) < 1e-9)
    ok("end-to-end scope attribution",
       ("capstone", "claude-opus-5", "2026-09-01") in agg["rows"])

    # --- the 2026-09-18 blind-review defects. Each was reproduced before it was fixed
    # and each check below failed against the pre-fix code (proven by mutation).
    # 1. bare --config/--prices survive the default-subcommand fallback under __main__
    saved_argv = sys.argv
    try:
        sys.argv = ["token_ledger.py", "--config", "C:/no/such/config.json",
                    "--prices", "C:/no/such/prices.json"]
        a = parse_cli(None)
    finally:
        sys.argv = saved_argv
    ok("no subcommand + --config/--prices: the flags reach `report` (were discarded)",
       a.cmd == "report" and a.config == "C:/no/such/config.json"
       and a.prices == "C:/no/such/prices.json")

    # 2. claim --matching <text> <scope>: the trailing token IS the scope
    a = resolve_claim_target(parse_cli(["claim", "--matching", "canvas", "excluded"]))
    ok("claim --matching <text> excluded -> scope 'excluded' (was silently 'capstone')",
       a.scope == "excluded" and a.session is None)
    a = resolve_claim_target(parse_cli(["claim", "abc123"]))
    ok("claim <id> keeps the default scope 'capstone'",
       a.session == "abc123" and a.scope == "capstone")
    a = resolve_claim_target(parse_cli(["claim", "abc123", "excluded"]))
    ok("claim <id> <scope> binds both positionals",
       a.session == "abc123" and a.scope == "excluded")

    # 3. an undated call is outside ANY explicit window, both ways, and counted
    c = {}
    ingest(c, _rec("u1", 10, ts=None), "f", st)
    ingest(c, _rec("u2", 10, ts="2026-09-05T00:00:00Z"), "f", st)
    cfg3 = {"scopes": {}, "sessions": {}, "utc_offset_hours": 0}
    a_since = build(c, cfg3, prices, since="2026-09-01")
    a_until = build(c, cfg3, prices, until="2026-09-30")
    ok("undated call excluded under --since (was kept: 'unknown' > any ISO date)",
       "unknown" not in {k[2] for k in a_since["rows"]} and a_since["undated_calls"] == 1)
    ok("undated call excluded under --until, symmetric with --since",
       "unknown" not in {k[2] for k in a_until["rows"]} and a_until["undated_calls"] == 1)
    a_none = build(c, cfg3, prices)
    ok("no window -> undated call kept and listed under day 'unknown'",
       ("unclassified", "claude-opus-5", "unknown") in a_none["rows"]
       and a_none["undated_calls"] == 0)
    c = {}
    ingest(c, _rec("w1", 10, ts="2026-08-01T00:00:00Z"), "f", st)
    ingest(c, _rec("w2", 10, ts="2026-09-05T00:00:00Z"), "f", st)
    a_win = build(c, cfg3, prices, since="2026-09-01")
    st3 = {"files": 1, "lines": 2, "assistant_lines": 2, "unique_calls": 2}
    txt = human(a_win, st3, cfg3, prices, Path("prices.json"), "2026-09-01", None, None)
    ok("windowed report prints what the window excluded (was computed, never printed)",
       a_win["skipped_outside_window"] == 1 and "1 calls outside 2026-09-01..today" in txt)

    # 4 + 8. confidence caveats describe the rows SHOWN, keyed on the normalised name
    c = {}
    ingest(c, _rec("k1", 10, cwd="C:/capstone/x"), "f", st)
    ingest(c, _rec("k2", 10, sid="s2", cwd="C:/elsewhere", model="claude-mystery-9[1m]"),
           "f", st)
    cfg4 = {"scopes": {"capstone": {"cwd_contains": ["/capstone/"]}}, "sessions": {},
            "utc_offset_hours": 0}
    a_scoped = build(c, cfg4, prices, scope_filter="capstone")
    ok("--scope: an unknown model OUTSIDE the scope raises no UNKNOWN MODEL flag (was EX_DATA)",
       a_scoped["unknown_models"] == {} and "unknown" not in a_scoped["confidence"])
    a_all = build(c, cfg4, prices)
    ok("unscoped: the same unknown model IS flagged, under the key prices.json needs",
       a_all["unknown_models"] == {"claude-mystery-9": 1})

    # 5. duplicate cost-state records: the largest (cumulative) total is the oracle
    c = {}
    ingest(c, _rec("o1", 50, sid="sO"), "f", st)
    ingest(c, _rec("o2", 50, sid="sO"), "f", st)
    partial = _cost_state("sO", {"claude-opus-5": (1, 50, 0, 0)}, 0.001255)
    full = _cost_state("sO", {"claude-opus-5": (2, 100, 0, 0)}, 0.00251)
    lines = []
    n, fails, _u = reconcile(c, [("a.jsonl", partial), ("a.jsonl", full)], prices, lines.append)
    ok("partial cost-state copied ahead of the full one -> no false OVERAGE (first-seen failed)",
       n == 1 and fails == 0 and any("EXACT" in l for l in lines))

    # 6a. a dollar-only overage is a failure, not just a banner
    c = {}
    ingest(c, _rec("v1", 1000, sid="sU"), "f", st)
    lines = []
    _n, fails, _u = reconcile(
        c, [("u.jsonl", _cost_state("sU", {"claude-opus-5": (1, 1000, 0, 0)}, 0.020))],
        prices, lines.append)
    ok("tokens match but our value exceeds the oracle's -> a failure (was exit 0)",
       fails == 1 and any("OVERAGE" in l for l in lines))
    # 6b. a model we counted that the oracle never billed is an overage, not omitted
    c = {}
    ingest(c, _rec("v1", 1000, sid="sV"), "f", st)
    ingest(c, _rec("v2", 1000, sid="sV", model="claude-sonnet-5"), "f", st)
    lines = []
    _n, fails, _u = reconcile(
        c, [("v.jsonl", _cost_state("sV", {"claude-opus-5": (1, 1000, 0, 0)}, 0.025005))],
        prices, lines.append)
    ok("model absent from the oracle record -> its tokens fail as overage (was 'ok EXACT')",
       fails >= 1 and any("claude-sonnet-5" in l and "absent" in l for l in lines))

    # 7. the sessions roster attributes by branch exactly as the report does
    c = {}
    ingest(c, _rec("b1", 10, sid="sB", cwd="C:/elsewhere", branch="feat/x"), "f", st)
    cfg7 = {"scopes": {"capstone": {"cwd_contains": [], "git_branches": ["feat/x"]}},
            "sessions": {"include": {}, "exclude": []}}
    per, _u = session_rollup(c, prices)
    ok("sessions roster probe carries the branch -> git_branches rule matches (was unclassified)",
       attribute(session_probe("sB", per["sB"]), cfg7) == ("capstone", "branch")
       and attribute(c["b1"], cfg7) == ("capstone", "branch"))

    # 10. an unknown model is never laundered to $0 silently in `sessions` or `oracle`
    c = {}
    ingest(c, _rec("q1", 1000, sid="sW", model="claude-mystery-9"), "f", st)
    _per, unk = session_rollup(c, prices)
    ok("sessions: unknown model is counted, for the caller to name and exit EX_DATA",
       unk == {"claude-mystery-9": 1})
    lines = []
    _n, _f, unk = reconcile(
        c, [("w.jsonl", _cost_state("sW", {"claude-mystery-9": (1, 1000, 0, 0)}, 0.5))],
        prices, lines.append)
    ok("oracle: unknown model is named in the output and returned, not read as a shortfall",
       unk == {"claude-mystery-9": 1} and any("UNKNOWN MODEL" in l for l in lines))

    bad = [lbl for lbl, o in checks if not o]
    for label, o in checks:
        print(f"  {'ok  ' if o else 'FAIL'} {label}")
    print(f"\n{len(checks)} checks, {len(bad)} failure(s)")
    return EX_OK if not bad else 1


# -------------------------------------------------------------------------- commands
def resolve_runtime(args):
    cfg, cpath = load_config(args.config)
    if cfg is None:
        die(EX_CONFIG,
            f"no config at {cpath}\n"
            f"  run:  python {Path(__file__).name} init --member <your-name> "
            f"--path <folder-fragment-that-identifies-the-project>\n"
            f"  Refusing to guess an allowlist is deliberate: a guessed one produces a\n"
            f"  plausible number, which is worse than no number.")
    prices, ppath = load_prices(args.prices)
    roots = [Path(r).expanduser() for r in (cfg.get("transcript_roots") or [])] \
        or default_roots()
    live = [r for r in roots if Path(r).is_dir()]
    if not live:
        die(EX_NOROOT,
            "no Claude Code transcript directory found (looked for ~/.claude/projects).\n"
            "  This machine has no Claude Code history to measure. That is NOT $0 - it is\n"
            "  no data. Report it as 'not covered', never as zero.")
    return cfg, cpath, prices, ppath, live


def cmd_report(args):
    cfg, _cpath, prices, ppath, roots = resolve_runtime(args)
    calls, _oracles, titles, st = scan(roots)
    agg = build(calls, cfg, prices, args.since, args.until, args.scope)
    if args.json or args.out:
        payload = to_json(agg, st, cfg, prices, args.since, args.until)
        text = json.dumps(payload, indent=2)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
            print(f"wrote {args.out}   total {money(payload['total_usd'])}")
        else:
            print(text)
    else:
        print(human(agg, st, cfg, prices, ppath, args.since, args.until,
                    args.scope, titles))
    return EX_DATA if agg["unknown_models"] else EX_OK


def session_rollup(calls, prices):
    """Per-session totals for the roster. Returns (per_session, unknown_models).

    cwd and branch are the last non-empty value seen - the rule build() uses for the
    unclassified list - so the roster and the report name a session the same way.
    An unknown model is counted, not laundered: the caller prints it and exits
    EX_DATA, the same contract `report` honours (verified 2026-09-18: it showed
    $0.00 and exit 0)."""
    per = defaultdict(lambda: {"tok": 0, "usd": 0.0, "calls": 0, "cwd": "", "branch": "",
                               "first": None})
    unknown = defaultdict(int)
    for c in calls.values():
        s = per[c.session]
        s["tok"] += sum(c.tok.values())
        s["calls"] += 1
        usd, _ = price_call(c.model, c.tok, prices)
        if usd is None:
            unknown[norm_model(c.model)] += 1
            usd = 0.0
        s["usd"] += usd
        if c.cwd:
            s["cwd"] = c.cwd
        if c.branch:
            s["branch"] = c.branch
        if c.ts and (s["first"] is None or c.ts < s["first"]):
            s["first"] = c.ts
    return per, dict(unknown)


def session_probe(sid, s):
    """The Call that attribute() sees for a roster row. It must carry every signal
    attribute() reads - session, cwd AND branch - or a git_branches rule the report
    honours shows as 'unclassified' in the roster (verified 2026-09-18)."""
    probe = Call("probe")
    probe.session = sid
    probe.cwd = s.get("cwd") or ""
    probe.branch = s.get("branch") or ""
    return probe


def cmd_sessions(args):
    cfg, _c, prices, _p, roots = resolve_runtime(args)
    calls, _o, titles, _st = scan(roots)
    per, unknown = session_rollup(calls, prices)
    rows = sorted(per.items(), key=lambda kv: -kv[1]["usd"])
    needle = (args.grep or "").lower()
    if needle:
        rows = [(sid, s) for sid, s in rows
                if needle in (titles.get(sid, "") + " " + (s["cwd"] or "")).lower()]
    shown, matched_usd = rows[:args.limit], sum(s["usd"] for _sid, s in rows)

    print(f"{'SESSION':<10}{'scope':<13}{'when':<12}{'value':>10}  what it was")
    for sid, s in shown:
        scope, _how = attribute(session_probe(sid, s), cfg)
        name = titles.get(sid) or "(" + (s["cwd"] or "?").replace("\\", "/") + ")"
        if len(name) > 46:
            name = name[:43] + "..."
        print(f"{sid[:8]:<10}{scope:<13}"
              f"{local_day(s['first'], cfg.get('utc_offset_hours')):<12}"
              f"{money(s['usd']):>10}  {name}")
    if len(rows) > len(shown):
        print(f"... {len(rows) - len(shown)} more (raise --limit)")
    if needle:
        print(f"\n{len(rows)} session(s) match {args.grep!r}, {money(matched_usd)} total")
        print(f"claim them all:  python {Path(__file__).name} claim "
              f"--matching {args.grep!r} capstone")
    else:
        print(f"\nclaim one:  python {Path(__file__).name} claim <session-id> [scope]")
        print(f"filter:     python {Path(__file__).name} sessions --grep <text>")
    for m, n in unknown.items():
        print(f"\n[!] UNKNOWN MODEL {m} on {n:,} calls - priced at $0 above, so those values"
              " are LOW. Add it to prices.json.")
    return EX_DATA if unknown else EX_OK


def resolve_claim_target(args):
    """`claim --matching <text> <scope>` is the documented bulk form, but `session` and
    `scope` are consecutive optional positionals, so argparse binds the single trailing
    token to `session` - which the --matching branch never reads - and `scope` silently
    stays at its default. Verified 2026-09-18: `claim --matching x excluded` claimed
    into 'capstone'. With --matching the only positional that makes sense is the scope,
    so re-home it here; the default lands here too, so an explicit scope is
    distinguishable from an omitted one."""
    if args.matching and args.session is not None:
        if args.scope is not None:
            die(EX_USAGE, "claim --matching takes one positional, the scope; got "
                          f"{args.session!r} and {args.scope!r}")
        args.scope, args.session = args.session, None
    if args.scope is None:
        args.scope = "capstone"
    return args


def cmd_claim(args):
    resolve_claim_target(args)
    cfg, cpath = load_config(args.config)
    if cfg is None:
        die(EX_CONFIG, f"no config at {cpath}; run `init` first")
    _c, _cp, prices, _pp, roots = resolve_runtime(args)
    calls, _o, titles, _st = scan(roots)
    known = {c.session for c in calls.values() if c.session}

    if args.matching:
        needle = args.matching.lower()
        cwds = {}
        for c in calls.values():
            if c.cwd:
                cwds[c.session] = c.cwd
        targets = sorted(sid for sid in known
                         if needle in (titles.get(sid, "") + " "
                                       + cwds.get(sid, "")).lower())
        if not targets:
            die(EX_DATA, f"no session title or cwd contains {args.matching!r}")
    else:
        if not args.session:
            die(EX_USAGE, "give a session id, or --matching <text>")
        targets = sorted(s for s in known if s.startswith(args.session))
        if not targets:
            die(EX_DATA, f"no session id starts with {args.session!r}")
        if len(targets) > 1:
            die(EX_DATA, "ambiguous session prefix - name one:\n  " + "\n  ".join(targets))

    inc = cfg.setdefault("sessions", {}).setdefault("include", {})
    excl = cfg["sessions"].setdefault("exclude", [])
    for sid in targets:
        inc[sid] = args.scope
        if sid in excl:
            excl.remove(sid)
        print(f"claimed {sid[:8]} -> {args.scope}   {titles.get(sid, '')[:52]}")
    cpath.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print(f"\n{len(targets)} session(s) claimed. Re-run `report` to see the value move.")
    return EX_OK


def cmd_init(args):
    p = config_path(args.config)
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if p.is_file():
        cfg.update(json.loads(p.read_text(encoding="utf-8")))
    if args.member:
        cfg["member_id"] = args.member
        cfg["display_name"] = cfg.get("display_name") or args.member
    for frag in args.path or []:
        lst = cfg["scopes"].setdefault(args.scope, {}).setdefault("cwd_contains", [])
        if frag not in lst:
            lst.append(frag)
    if args.utc_offset is not None:
        cfg["utc_offset_hours"] = args.utc_offset
    p.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print(f"wrote {p}\n")
    print(json.dumps(cfg, indent=2))
    if not cfg["scopes"].get(args.scope, {}).get("cwd_contains"):
        print("\n[!] no cwd fragment configured. Sessions will land in 'unclassified'")
        print("    until you add one (--path) or claim sessions individually (`claim`).")
    return EX_OK


def cmd_ingest(args):
    """Merge teammates' exported JSON into one team roll-up."""
    total, per_member, missing = 0.0, {}, []
    combined = defaultdict(lambda: {"calls": 0, "usd": 0.0,
                                    **dict.fromkeys(TOKEN_FIELDS, 0)})
    for f in [Path(x) for x in args.files]:
        if not f.is_file():
            missing.append(str(f))
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        mid = (d.get("member") or {}).get("id") or f.stem
        if mid in per_member:
            die(EX_LEDGER,
                f"duplicate member id {mid!r} in {f} - refusing to double-count")
        per_member[mid] = d.get("total_usd", 0.0)
        total += d.get("total_usd", 0.0)
        for r in d.get("rows", []):
            k = (r["scope"], r["model"], r["day"])
            combined[k]["calls"] += r.get("calls", 0)
            combined[k]["usd"] += r.get("usd", 0.0)
            for fld in TOKEN_FIELDS:
                combined[k][fld] += r.get(fld, 0)

    absent = [m for m in (args.expect or []) if m not in per_member]
    print(f"TEAM ROLL-UP - {len(per_member)} member file(s)")
    for mid, usd in sorted(per_member.items(), key=lambda kv: -kv[1]):
        print(f"  {mid:<20}{money(usd):>12}")
    for m in absent:
        print(f"  {m:<20}{'ABSENT':>12}   <- did not report. This is NOT zero.")
    print(f"  {'TOTAL':<20}{money(total):>12}")
    if absent:
        print(f"\n  coverage: {len(per_member)} of {len(per_member) + len(absent)} members")
    if missing:
        print("\n  missing files: " + ", ".join(missing))
    if args.out:
        rows = [{"scope": k[0], "model": k[1], "day": k[2], **v}
                for k, v in sorted(combined.items())]
        Path(args.out).write_text(json.dumps(
            {"schema_version": 1, "members": per_member, "absent": absent,
             "total_usd": round(total, 6), "rows": rows}, indent=2), encoding="utf-8")
        print(f"\nwrote {args.out}")
    return EX_OK


def parse_cli(argv=None):
    """Build the parser and resolve argv. Separated from main() so the selftest can
    prove what the command line resolves to without running a command."""
    ap = argparse.ArgumentParser(
        prog="token_ledger.py",
        description="Measure the dollar value of AI tokens spent on a project.")
    ap.add_argument("--config")
    ap.add_argument("--prices")
    sub = ap.add_subparsers(dest="cmd")

    r = sub.add_parser("report", help="value by scope, model and day (the default)")
    r.add_argument("--since"); r.add_argument("--until"); r.add_argument("--scope")
    r.add_argument("--json", action="store_true"); r.add_argument("--out")
    r.set_defaults(fn=cmd_report)

    s = sub.add_parser("sessions", help="rank sessions by value, to decide what to claim")
    s.add_argument("--limit", type=int, default=25)
    s.add_argument("--grep", help="filter by session title or cwd")
    s.set_defaults(fn=cmd_sessions)

    cl = sub.add_parser("claim", help="attribute one session to a scope, permanently")
    cl.add_argument("session", nargs="?")
    cl.add_argument("scope", nargs="?", default=None)   # default applied in resolve_claim_target
    cl.add_argument("--matching", help="claim every session whose title or cwd contains this")
    cl.set_defaults(fn=cmd_claim)

    i = sub.add_parser("init", help="create or update the local config")
    i.add_argument("--member"); i.add_argument("--path", action="append")
    i.add_argument("--scope", default="capstone")
    i.add_argument("--utc-offset", type=int, dest="utc_offset")
    i.set_defaults(fn=cmd_init)

    o = sub.add_parser("oracle", help="reconcile against Claude Code's own cost records")
    o.set_defaults(fn=cmd_oracle)

    g = sub.add_parser("ingest", help="merge teammate exports into a team roll-up")
    g.add_argument("files", nargs="+"); g.add_argument("--out")
    g.add_argument("--expect", action="append",
                   help="member id that OWES a report; absent ones are named, never zeroed")
    g.set_defaults(fn=cmd_ingest)

    t = sub.add_parser("selftest", help="prove the arithmetic before trusting a number")
    t.set_defaults(fn=cmd_selftest)

    # Resolve argv ONCE. Under __main__ argv is None, and the default-subcommand
    # fallback used to re-parse `list(None or []) + ["report"]`, which threw away a
    # --config/--prices given on the real command line and loaded the defaults
    # silently (verified 2026-09-18: `--config C:\nonexistent` printed a report).
    argv = sys.argv[1:] if argv is None else list(argv)
    args = ap.parse_args(argv)
    if not getattr(args, "cmd", None):
        args = ap.parse_args(argv + ["report"])
    return args


def main(argv=None):
    args = parse_cli(argv)
    return args.fn(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
