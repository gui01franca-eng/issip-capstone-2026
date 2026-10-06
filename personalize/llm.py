# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""llm.py — the Provider interface, MockProvider (deterministic, no network), and
AnthropicProvider (live calls, opt-in only — see cli.py's --allow-spend guard).

Every live call goes through budget/spend_log.py (imported by path, never by package
name) so the Treasurer can track spend against the SOW's $950 ceiling. Logging never
raises and never blocks a run — see `log_call_safe` below and budget/spend_log.py's own
contract docstring.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import uuid
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Protocol, Tuple

_REPO_ROOT = Path(__file__).resolve().parent.parent
_BUDGET_DIR = _REPO_ROOT / "budget"
_PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"

# The API key env var name — see budget/INSTALL-api.md. Never ANTHROPIC_API_KEY (that
# would silently bill the team's Claude Code sessions), and never a default value.
API_KEY_ENV = "ISSIP_ANTHROPIC_API_KEY"


class ProviderError(Exception):
    """Raised for an unrecoverable provider failure (bad model id, exhausted retries,
    malformed schema-constrained output, missing API key)."""


def render_prompt(template_name: str, **kwargs) -> str:
    text = (_PROMPTS_DIR / template_name).read_text(encoding="utf-8")
    for key, value in kwargs.items():
        text = text.replace("{" + key + "}", str(value))
    return text


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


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


@dataclass
class CallMeta:
    provider: str
    model_requested: str
    model_served: str
    response_id: str
    stop_reason: Optional[str]
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    refused: bool
    refusal_category: Optional[str]
    prompt_sha256: str
    ts: str
    # Extension beyond the spec's listed fields: control-flow flags worth keeping on the
    # provenance record (e.g. "fallbacks_unsupported"). Never prompt/response text.
    flags: List[str] = field(default_factory=list)


class Provider(Protocol):
    name: str

    def generate_json(
        self, *, system: str, user: str, schema: dict, task: str, run_id: str,
        max_tokens: int = 4096,
    ) -> Tuple[dict, CallMeta]: ...

    def generate_batch(
        self, requests: List[Tuple[str, str, str, dict]], task: str,
    ) -> Dict[str, Tuple[Optional[dict], CallMeta]]: ...


# ------------------------------------------------------------------- spend_log wiring
def _import_spend_log():
    """Import budget/spend_log.py by inserting budget/ onto sys.path, per
    budget/INSTALL-api.md section 3. Never raises — returns None on failure so the
    caller can fall back (spec section 0: logging must never crash a run)."""
    try:
        if str(_BUDGET_DIR) not in sys.path:
            sys.path.insert(0, str(_BUDGET_DIR))
        import spend_log  # type: ignore
        return spend_log
    except Exception:
        return None


def _fallback_log(record: dict) -> None:
    out_dir = _REPO_ROOT / "personalize" / "out"
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "spend-fallback.jsonl"
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, default=str) + "\n")
        print(f"WARNING: spend_log unavailable; call logged to {path}", file=sys.stderr)
    except Exception:
        print("WARNING: spend_log unavailable and the fallback log could not be "
              "written either; this call's spend is UNRECORDED.", file=sys.stderr)


def log_call_safe(resp, *, task: str, run_id: Optional[str]) -> None:
    """spend_log.log_call never raises on its own, but an import failure or a
    monkeypatched module in a test can still fail — wrap defensively anyway, per the
    same 'never crash a run because logging failed' contract."""
    sl = _import_spend_log()
    if sl is None:
        _fallback_log({"task": task, "run_id": run_id, "ts": _now_iso(),
                        "reason": "spend_log import failed"})
        return
    try:
        sl.log_call(resp, task=task, run_id=run_id)
    except Exception as exc:
        _fallback_log({"task": task, "run_id": run_id, "ts": _now_iso(),
                        "reason": f"log_call raised: {exc!r}"})


def log_batch_safe(client, batch_id: str, *, task: str) -> None:
    sl = _import_spend_log()
    if sl is None:
        _fallback_log({"task": task, "batch_id": batch_id, "ts": _now_iso(),
                        "reason": "spend_log import failed"})
        return
    try:
        sl.log_batch(client, batch_id, task=task)
    except Exception as exc:
        _fallback_log({"task": task, "batch_id": batch_id, "ts": _now_iso(),
                        "reason": f"log_batch raised: {exc!r}"})


# ------------------------------------------------------------------------- providers
def _field_from_prompt(user: str, label: str) -> str:
    prefix = label + ": "
    for line in user.splitlines():
        if line.startswith(prefix):
            return line[len(prefix):]
    return ""


class MockProvider:
    """Deterministic, offline, no network and no key. Used for development and for
    `build --allow-mock` smoke runs. Output carries source=mock (export.py's MOCK
    banner) and is refused by `build` unless --allow-mock is passed."""

    name = "mock"

    def generate_json(self, *, system, user, schema, task, run_id=None, max_tokens=4096):
        prompt_sha = hashlib.sha256((system + "\n" + user).encode("utf-8")).hexdigest()
        meta = CallMeta(
            provider="mock", model_requested="mock", model_served="mock",
            response_id="mock-" + uuid.uuid4().hex[:12], stop_reason="end_turn",
            input_tokens=0, output_tokens=0, cache_read_tokens=0, cache_write_tokens=0,
            refused=False, refusal_category=None, prompt_sha256=prompt_sha, ts=_now_iso(),
        )
        return self._mock_result(task, user, schema), meta

    def generate_batch(self, requests, task):
        out = {}
        for custom_id, system, user, schema in requests:
            data, meta = self.generate_json(system=system, user=user, schema=schema,
                                              task=task, run_id=None)
            out[custom_id] = (data, meta)
        return out

    def _mock_result(self, task: str, user: str, schema: Optional[dict] = None) -> dict:
        # Dispatch by SCHEMA SHAPE first, not by `task`: `task` is the C-1 spend slug
        # (e.g. "e2e" for scenario_reset, "regional" for regional_variant — spec
        # section 6's c1_line, not the technique id), so it cannot tell a label call
        # from a variant call. The schema's property set always can. `task` is kept
        # only as a fallback for direct unit tests that call generate_json with the
        # technique id as `task` and an empty schema.
        props = (schema or {}).get("properties") or {}
        is_label = "adaptable" in props or task == "label"
        is_difficulty = (not is_label) and ("difficulty" in props or task == "difficulty")
        is_variant = (not is_label and not is_difficulty) and (
            "stem" in props or task in ("scenario_reset", "regional_variant")
        )

        if is_label:
            # Deterministic — "for labels returns the heuristic result" (spec section 7).
            from personalize.labels import classify_heuristic
            stem = _field_from_prompt(user, "Original stem")
            adaptable, confidence, _note = classify_heuristic(stem)
            return {"adaptable": adaptable, "rationale": "mock: heuristic result",
                     "confidence": confidence}
        if is_difficulty:
            return {"difficulty": 3, "rationale": "mock: fixed midpoint"}
        if is_variant:
            stem = _field_from_prompt(user, "Original stem")
            correct = _field_from_prompt(user, "Original correct answer")
            distractors_raw = _field_from_prompt(user, "Original distractors")
            distractors = [d for d in distractors_raw.split(" | ") if d]
            hint = _field_from_prompt(user, "Original hint")
            persona = _field_from_prompt(user, "Persona")
            region = _field_from_prompt(user, "Region")
            tag = persona or region
            return {
                "stem": f"[{tag} context] {stem}", "correct": correct,
                "distractors": distractors, "hint": hint, "change_note": "mock",
                "competency_unchanged": True, "correct_answer_unchanged": True,
            }
        return {}


class AnthropicProvider:
    """Live provider. Constructed only when the CLI gets `--provider anthropic
    --allow-spend` (cli.py enforces this; this class itself has no opinion on the
    flag). `client=` is a test-only injection point for a fake/duck-typed client
    object — the API-key-by-name check still runs even when a client is injected, so
    the key-presence contract is never bypassed."""

    name = "anthropic"

    def __init__(self, model="claude-fable-5-1", effort="medium", fallbacks=True,
                 client=None, api_key_env: str = API_KEY_ENV):
        self.model = model
        self.effort = effort
        self.fallbacks = fallbacks
        self.api_key_env = api_key_env
        self._client = client

    def _ensure_client(self):
        # F11 (correctness, MINOR, 2026-09-30 fix round): `is None` let an EMPTY
        # string (ISSIP_ANTHROPIC_API_KEY="") pass this check and reach the SDK,
        # which would then fall back to the SDK's own ANTHROPIC_API_KEY/
        # default-env lookup — exactly the "never a default-env client" rule
        # this check exists to enforce. `not os.environ.get(...)` catches unset,
        # empty, and (defensively) any other falsy value in one test.
        if not os.environ.get(self.api_key_env):
            raise ProviderError(
                f"{self.api_key_env} is not set (or is empty). The Anthropic key is "
                f"read by name only — never ANTHROPIC_API_KEY, never a default-env "
                f"client. See budget/INSTALL-api.md."
            )
        if self._client is not None:
            return self._client
        import anthropic  # lazy import — stdlib core must not require this package
        # F11: pin base_url explicitly. The SDK otherwise also honours
        # ANTHROPIC_BASE_URL and ANTHROPIC_CUSTOM_HEADERS from the environment —
        # an env var neither this module nor the Treasurer's rules ever
        # sanctioned could silently redirect every call (and its API key) to a
        # third party. Warn (never crash the run) if either is set, so the
        # override is visible even though this client ignores it.
        if os.environ.get("ANTHROPIC_BASE_URL"):
            print(
                "WARNING: ANTHROPIC_BASE_URL is set in the environment; "
                "AnthropicProvider ignores it and always calls https://api.anthropic.com.",
                file=sys.stderr,
            )
        if os.environ.get("ANTHROPIC_CUSTOM_HEADERS"):
            print(
                "WARNING: ANTHROPIC_CUSTOM_HEADERS is set in the environment and will "
                "be sent by the SDK on every call from this process.", file=sys.stderr,
            )
        self._client = anthropic.Anthropic(
            api_key=os.environ[self.api_key_env], base_url="https://api.anthropic.com",
        )
        return self._client

    def _first_text(self, resp) -> str:
        for block in _get(resp, "content", []) or []:
            if _get(block, "type") == "text":
                return _get(block, "text", "")
        return ""

    def _meta_from_response(self, resp, prompt_sha, flags) -> CallMeta:
        usage = _get(resp, "usage")
        return CallMeta(
            provider="anthropic", model_requested=self.model,
            model_served=_get(resp, "model", self.model) or self.model,
            response_id=_get(resp, "id", "") or "",
            stop_reason=_get(resp, "stop_reason"),
            input_tokens=int(_get(usage, "input_tokens", 0) or 0),
            output_tokens=int(_get(usage, "output_tokens", 0) or 0),
            cache_read_tokens=int(_get(usage, "cache_read_input_tokens", 0) or 0),
            cache_write_tokens=int(_get(usage, "cache_creation_input_tokens", 0) or 0),
            refused=False, refusal_category=None, prompt_sha256=prompt_sha,
            ts=_now_iso(), flags=list(flags),
        )

    def _classify_and_raise(self, exc: Exception) -> None:
        anthropic_mod = None
        try:
            import anthropic as anthropic_mod
        except Exception:
            pass
        name = exc.__class__.__name__
        if (anthropic_mod and isinstance(exc, anthropic_mod.NotFoundError)) or name == "NotFoundError":
            raise ProviderError(f"model not found: {self.model!r} ({exc})") from exc
        if (anthropic_mod and isinstance(exc, anthropic_mod.RateLimitError)) or name == "RateLimitError":
            raise ProviderError(f"rate limited (SDK retries exhausted): {exc}") from exc
        if (anthropic_mod and isinstance(exc, anthropic_mod.APIStatusError)) or name == "APIStatusError":
            raise ProviderError(f"API status error: {exc}") from exc
        if (anthropic_mod and isinstance(exc, anthropic_mod.APIConnectionError)) or name == "APIConnectionError":
            raise ProviderError(f"API connection error: {exc}") from exc
        raise ProviderError(f"{name}: {exc}") from exc

    def _is_bad_request(self, exc: Exception) -> bool:
        try:
            import anthropic as anthropic_mod
            if isinstance(exc, anthropic_mod.BadRequestError):
                return True
        except Exception:
            pass
        return exc.__class__.__name__ == "BadRequestError"

    def generate_json(self, *, system, user, schema, task, run_id=None, max_tokens=4096):
        client = self._ensure_client()
        prompt_sha = hashlib.sha256((system + "\n" + user).encode("utf-8")).hexdigest()
        kwargs = dict(
            model=self.model, max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            output_config={"effort": self.effort,
                            "format": {"type": "json_schema", "schema": schema}},
        )
        flags: List[str] = []
        use_fallbacks = self.fallbacks
        resp = None
        try:
            if use_fallbacks:
                resp = client.beta.messages.create(
                    betas=["server-side-fallback-2026-06-01"],
                    fallbacks=[{"model": "claude-opus-4-8"}], **kwargs,
                )
            else:
                resp = client.messages.create(**kwargs)
        except Exception as exc:
            msg = str(_get(exc, "message", None) or exc)
            if use_fallbacks and self._is_bad_request(exc) and (
                "fallback" in msg.lower() or "beta" in msg.lower()
            ):
                flags.append("fallbacks_unsupported")
                try:
                    resp = client.messages.create(**kwargs)
                except Exception as exc2:
                    self._classify_and_raise(exc2)
            else:
                self._classify_and_raise(exc)

        meta = self._meta_from_response(resp, prompt_sha, flags)
        # After EVERY response, including refusals (spec section 7).
        log_call_safe(resp, task=task, run_id=run_id)

        if _get(resp, "stop_reason") == "refusal":
            stop_details = _get(resp, "stop_details")
            meta.refused = True
            meta.refusal_category = _get(stop_details, "category") if stop_details else None
            return {}, meta

        text = self._first_text(resp)
        try:
            data = json.loads(text)
        except Exception as exc:
            raise ProviderError(
                f"schema-constrained output was not valid JSON for task {task!r}: {exc}"
            ) from exc
        return data, meta

    def generate_batch(self, requests, task):
        if self.fallbacks:
            # Fallbacks are rejected on the Batches API (spec section 7) — this
            # provider instance's fallbacks setting is simply not sent here.
            pass
        client = self._ensure_client()
        try:
            from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
            from anthropic.types.messages.batch_create_params import Request as BatchRequest
        except Exception as exc:
            raise ProviderError(f"anthropic batch types unavailable: {exc}") from exc

        batch_requests = []
        prompt_shas = {}
        for custom_id, system, user, schema in requests:
            prompt_shas[custom_id] = hashlib.sha256((system + "\n" + user).encode("utf-8")).hexdigest()
            params = MessageCreateParamsNonStreaming(
                model=self.model, max_tokens=4096,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": self.effort,
                                "format": {"type": "json_schema", "schema": schema}},
            )
            batch_requests.append(BatchRequest(custom_id=custom_id, params=params))

        try:
            batch = client.messages.batches.create(requests=batch_requests)
        except Exception as exc:
            self._classify_and_raise(exc)
        batch_id = _get(batch, "id")

        # F10 (correctness, MINOR, 2026-09-30 fix round): the batch is BILLED the
        # moment `batches.create` above succeeds — a poll or `results()` failure
        # after that point must still get logged (log_batch_safe in `finally`,
        # not after a return that a raised exception would skip) and must never
        # leak a raw SDK exception to the caller/CLI as an unhandled traceback;
        # route it through `_classify_and_raise` like every other provider error.
        try:
            waited = 0
            max_wait = 24 * 3600
            while True:
                try:
                    b = client.messages.batches.retrieve(batch_id)
                except Exception as exc:
                    self._classify_and_raise(exc)
                status = _get(b, "processing_status")
                if status == "ended":
                    break
                print(f"llm: batch {batch_id} status={status}", file=sys.stderr)
                time.sleep(30)
                waited += 30
                if waited > max_wait:
                    raise ProviderError(f"batch {batch_id} did not end within 24h")

            out: Dict[str, Tuple[Optional[dict], CallMeta]] = {}
            try:
                results_iter = client.messages.batches.results(batch_id)
            except Exception as exc:
                self._classify_and_raise(exc)
            try:
                for result in results_iter:
                    custom_id = _get(result, "custom_id")
                    result_obj = _get(result, "result")
                    rtype = _get(result_obj, "type")
                    if rtype != "succeeded":
                        out[custom_id] = (None, None)
                        continue
                    msg = _get(result_obj, "message")
                    prompt_sha = prompt_shas.get(custom_id, "")
                    meta = self._meta_from_response(msg, prompt_sha, [])
                    # F9 (correctness, MAJOR, 2026-09-30 fix round): a batch member whose
                    # own message has stop_reason=="refusal" was previously recorded as
                    # refused=False (meta always built with refused=False, never checked
                    # against this message's own stop_reason, unlike the single-call path
                    # at generate_json above). Mirror that same check here.
                    if _get(msg, "stop_reason") == "refusal":
                        stop_details = _get(msg, "stop_details")
                        meta.refused = True
                        meta.refusal_category = (
                            _get(stop_details, "category") if stop_details else None
                        )
                        out[custom_id] = ({}, meta)
                        continue
                    text = self._first_text(msg)
                    try:
                        data = json.loads(text)
                    except Exception:
                        data = {}
                    out[custom_id] = (data, meta)
            except ProviderError:
                raise
            except Exception as exc:
                self._classify_and_raise(exc)
            return out
        finally:
            log_batch_safe(client, batch_id, task=task)
