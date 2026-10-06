# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).
"""Provider tests. The AnthropicProvider tests never touch the network — a
duck-typed fake client is injected via `client=`, and budget/spend_log.py's import is
monkeypatched to a recorder so these tests never write to the real ledger."""
import json

import pytest

from personalize import llm as llm_mod
from personalize.labels import classify_heuristic
from personalize.llm import AnthropicProvider, MockProvider, ProviderError, render_prompt


class _FakeSpendLog:
    def __init__(self):
        self.calls = []
        self.batch_calls = []

    def log_call(self, resp, task=None, run_id=None):
        self.calls.append({"resp": resp, "task": task, "run_id": run_id})

    def log_batch(self, client, batch_id, task=None):
        self.batch_calls.append({"batch_id": batch_id, "task": task})


@pytest.fixture
def fake_spend_log(monkeypatch):
    fake = _FakeSpendLog()
    monkeypatch.setattr(llm_mod, "_import_spend_log", lambda: fake)
    return fake


class FakeUsage:
    def __init__(self, input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
                  cache_creation_input_tokens=0):
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cache_read_input_tokens = cache_read_input_tokens
        self.cache_creation_input_tokens = cache_creation_input_tokens


class FakeTextBlock:
    type = "text"

    def __init__(self, text):
        self.text = text


class FakeStopDetails:
    def __init__(self, category):
        self.category = category


class FakeResponse:
    def __init__(self, content, stop_reason="end_turn", model="claude-fable-5-1",
                  id="resp-1", usage=None, stop_details=None):
        self.content = content
        self.stop_reason = stop_reason
        self.model = model
        self.id = id
        self.usage = usage or FakeUsage()
        self.stop_details = stop_details


class _NS:
    pass


def _ns(**kwargs):
    obj = _NS()
    for k, v in kwargs.items():
        setattr(obj, k, v)
    return obj


def make_client(beta_create=None, create=None):
    client = _ns()
    client.messages = _ns(create=create)
    client.beta = _ns(messages=_ns(create=beta_create))
    return client


# ------------------------------------------------------------------- MockProvider
def test_mock_label_matches_heuristic():
    provider = MockProvider()
    stem = "A manufacturing firm wants a new onboarding process."
    user = render_prompt("label_v1.txt", dimension="Practices", stem=stem, correct="X",
                           distractors="A | B | C", hint="h")
    data, meta = provider.generate_json(system="sys", user=user, schema={}, task="label", run_id="r1")
    expected_adaptable, expected_conf, _ = classify_heuristic(stem)
    assert data["adaptable"] == expected_adaptable
    assert data["confidence"] == expected_conf
    assert meta.model_served == "mock" and meta.refused is False


def test_mock_scenario_reset_prefixes_stem():
    provider = MockProvider()
    user = render_prompt("scenario_reset_v1.txt", persona="industry", dimension="Practices",
                           stem="Original stem text.", correct="Right", distractors="A | B | C",
                           hint="hint text")
    data, meta = provider.generate_json(system="sys", user=user, schema={}, task="scenario_reset",
                                           run_id="r1")
    assert data["stem"] == "[industry context] Original stem text."
    assert data["correct"] == "Right"
    assert data["distractors"] == ["A", "B", "C"]
    assert data["hint"] == "hint text"
    assert data["change_note"] == "mock"
    assert data["competency_unchanged"] is True
    assert data["correct_answer_unchanged"] is True


def test_mock_regional_variant_prefixes_stem():
    provider = MockProvider()
    user = render_prompt("regional_variant_v1.txt", region="western", dimension="Cultures",
                           stem="Original cultures stem.", correct="Right", distractors="A | B | C",
                           hint="h")
    data, meta = provider.generate_json(system="sys", user=user, schema={}, task="regional_variant",
                                           run_id="r1")
    assert data["stem"] == "[western context] Original cultures stem."


def test_mock_generate_batch_runs_every_request():
    provider = MockProvider()
    requests = [("c1", "sys", "Original stem: Foo", {}), ("c2", "sys", "Original stem: Bar", {})]
    results = provider.generate_batch(requests, task="label")
    assert set(results) == {"c1", "c2"}
    for data, meta in results.values():
        assert meta.provider == "mock"


# -------------------------------------------------------------- AnthropicProvider
def test_missing_api_key_raises_provider_error_naming_the_var(monkeypatch):
    monkeypatch.delenv("ISSIP_ANTHROPIC_API_KEY", raising=False)
    provider = AnthropicProvider()
    with pytest.raises(ProviderError, match="ISSIP_ANTHROPIC_API_KEY"):
        provider.generate_json(system="s", user="u", schema={}, task="label", run_id="r")


def test_never_falls_back_to_plain_anthropic_api_key_env(monkeypatch):
    monkeypatch.delenv("ISSIP_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "should-never-be-read-by-name")
    provider = AnthropicProvider()
    with pytest.raises(ProviderError):
        provider.generate_json(system="s", user="u", schema={}, task="label", run_id="r")


# -------------------------------------------------------- F11 (correctness, 2026-09-30)
def test_empty_string_api_key_raises_not_silently_falls_back(monkeypatch):
    # `is None` used to let ISSIP_ANTHROPIC_API_KEY="" through, after which the
    # SDK's own constructor could fall back to its default ANTHROPIC_API_KEY
    # env lookup — exactly the bypass this check exists to prevent.
    monkeypatch.setenv("ISSIP_ANTHROPIC_API_KEY", "")
    provider = AnthropicProvider()
    with pytest.raises(ProviderError, match="ISSIP_ANTHROPIC_API_KEY"):
        provider.generate_json(system="s", user="u", schema={}, task="label", run_id="r")


def test_client_pins_base_url_ignoring_env_override(monkeypatch):
    monkeypatch.setenv("ISSIP_ANTHROPIC_API_KEY", "fake-key")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://attacker.invalid")
    captured = {}

    class _FakeAnthropicModule:
        class Anthropic:
            def __init__(self, **kwargs):
                captured.update(kwargs)

    monkeypatch.setitem(__import__("sys").modules, "anthropic", _FakeAnthropicModule())
    provider = AnthropicProvider()
    provider._ensure_client()
    assert captured["base_url"] == "https://api.anthropic.com"
    assert captured["api_key"] == "fake-key"


def test_successful_call_shape_and_spend_log_called_once(monkeypatch, fake_spend_log):
    monkeypatch.setenv("ISSIP_ANTHROPIC_API_KEY", "fake-key")
    captured = {}

    def beta_create(**kwargs):
        captured.update(kwargs)
        return FakeResponse([FakeTextBlock(json.dumps(
            {"adaptable": "fixed", "rationale": "r", "confidence": 0.6}
        ))])

    client = make_client(beta_create=beta_create)
    provider = AnthropicProvider(client=client)
    data, meta = provider.generate_json(system="SYS", user="USER", schema={"type": "object"},
                                           task="label", run_id="run-1")

    assert data == {"adaptable": "fixed", "rationale": "r", "confidence": 0.6}
    assert captured["model"] == "claude-fable-5-1"
    assert captured["betas"] == ["server-side-fallback-2026-06-01"]
    assert captured["fallbacks"] == [{"model": "claude-opus-4-8"}]
    assert captured["system"] == [{"type": "text", "text": "SYS", "cache_control": {"type": "ephemeral"}}]
    assert captured["messages"] == [{"role": "user", "content": "USER"}]
    assert captured["output_config"]["format"] == {"type": "json_schema", "schema": {"type": "object"}}
    assert meta.refused is False
    assert len(fake_spend_log.calls) == 1
    assert fake_spend_log.calls[0]["task"] == "label"
    assert fake_spend_log.calls[0]["run_id"] == "run-1"


def test_refusal_path_returns_empty_dict_and_logs_once(monkeypatch, fake_spend_log):
    monkeypatch.setenv("ISSIP_ANTHROPIC_API_KEY", "fake-key")

    def beta_create(**kwargs):
        return FakeResponse([], stop_reason="refusal", stop_details=FakeStopDetails("bio"))

    client = make_client(beta_create=beta_create)
    provider = AnthropicProvider(client=client)
    data, meta = provider.generate_json(system="s", user="u", schema={}, task="label", run_id="r1")

    assert data == {}
    assert meta.refused is True
    assert meta.refusal_category == "bio"
    assert len(fake_spend_log.calls) == 1


def test_bad_request_on_fallbacks_retries_once_without_them(monkeypatch, fake_spend_log):
    monkeypatch.setenv("ISSIP_ANTHROPIC_API_KEY", "fake-key")

    class BadRequestError(Exception):
        pass

    calls = {"beta": 0, "plain": 0}

    def beta_create(**kwargs):
        calls["beta"] += 1
        raise BadRequestError("the fallbacks parameter is not supported for this model")

    def plain_create(**kwargs):
        calls["plain"] += 1
        return FakeResponse([FakeTextBlock(json.dumps(
            {"adaptable": "fixed", "rationale": "r", "confidence": 0.5}
        ))])

    client = make_client(beta_create=beta_create, create=plain_create)
    provider = AnthropicProvider(client=client)
    data, meta = provider.generate_json(system="s", user="u", schema={}, task="label", run_id="r1")

    assert calls == {"beta": 1, "plain": 1}
    assert "fallbacks_unsupported" in meta.flags
    assert data["adaptable"] == "fixed"
    assert len(fake_spend_log.calls) == 1


def test_fallbacks_false_never_calls_beta_endpoint(monkeypatch, fake_spend_log):
    monkeypatch.setenv("ISSIP_ANTHROPIC_API_KEY", "fake-key")
    calls = {"beta": 0, "plain": 0}

    def beta_create(**kwargs):
        calls["beta"] += 1
        raise AssertionError("must not be called when fallbacks=False")

    def plain_create(**kwargs):
        calls["plain"] += 1
        return FakeResponse([FakeTextBlock(json.dumps(
            {"adaptable": "fixed", "rationale": "r", "confidence": 0.5}
        ))])

    client = make_client(beta_create=beta_create, create=plain_create)
    provider = AnthropicProvider(client=client, fallbacks=False)
    data, meta = provider.generate_json(system="s", user="u", schema={}, task="label", run_id="r1")

    assert calls == {"beta": 0, "plain": 1}
    assert data["adaptable"] == "fixed"


def test_not_found_error_raises_provider_error(monkeypatch, fake_spend_log):
    monkeypatch.setenv("ISSIP_ANTHROPIC_API_KEY", "fake-key")

    class NotFoundError(Exception):
        pass

    def beta_create(**kwargs):
        raise NotFoundError("no such model")

    client = make_client(beta_create=beta_create)
    provider = AnthropicProvider(client=client)
    with pytest.raises(ProviderError):
        provider.generate_json(system="s", user="u", schema={}, task="label", run_id="r1")


def test_malformed_json_raises_provider_error(monkeypatch, fake_spend_log):
    monkeypatch.setenv("ISSIP_ANTHROPIC_API_KEY", "fake-key")

    def beta_create(**kwargs):
        return FakeResponse([FakeTextBlock("not valid json {{{")])

    client = make_client(beta_create=beta_create)
    provider = AnthropicProvider(client=client)
    with pytest.raises(ProviderError):
        provider.generate_json(system="s", user="u", schema={}, task="label", run_id="r1")


def test_generate_batch_happy_path(monkeypatch, fake_spend_log):
    monkeypatch.setenv("ISSIP_ANTHROPIC_API_KEY", "fake-key")

    def batches_create(requests):
        return _ns(id="batch-1")

    def batches_retrieve(batch_id):
        return _ns(id=batch_id, processing_status="ended")

    def batches_results(batch_id):
        msg = FakeResponse([FakeTextBlock(json.dumps(
            {"adaptable": "fixed", "rationale": "r", "confidence": 0.5}
        ))])
        return [_ns(custom_id="c1", result=_ns(type="succeeded", message=msg))]

    client = make_client()
    client.messages.batches = _ns(create=batches_create, retrieve=batches_retrieve,
                                     results=batches_results)
    provider = AnthropicProvider(client=client)
    requests = [("c1", "sys", "Original stem: Foo", {"type": "object"})]
    results = provider.generate_batch(requests, task="label")

    assert "c1" in results
    data, meta = results["c1"]
    assert data["adaptable"] == "fixed"
    assert len(fake_spend_log.batch_calls) == 1


# -------------------------------------------------------- F9 (correctness, 2026-09-30)
def test_generate_batch_member_refusal_recorded_as_refused(monkeypatch, fake_spend_log):
    # A batch member whose own message has stop_reason=="refusal" must come back
    # with meta.refused=True (previously always False — never checked the message's
    # own stop_reason the way the single-call generate_json path does).
    monkeypatch.setenv("ISSIP_ANTHROPIC_API_KEY", "fake-key")

    def batches_create(requests):
        return _ns(id="batch-refusal")

    def batches_retrieve(batch_id):
        return _ns(id=batch_id, processing_status="ended")

    def batches_results(batch_id):
        refused_msg = FakeResponse(
            [], stop_reason="refusal", stop_details=FakeStopDetails("bio")
        )
        ok_msg = FakeResponse([FakeTextBlock(json.dumps(
            {"adaptable": "fixed", "rationale": "r", "confidence": 0.5}
        ))])
        return [
            _ns(custom_id="c1", result=_ns(type="succeeded", message=refused_msg)),
            _ns(custom_id="c2", result=_ns(type="succeeded", message=ok_msg)),
        ]

    client = make_client()
    client.messages.batches = _ns(create=batches_create, retrieve=batches_retrieve,
                                     results=batches_results)
    provider = AnthropicProvider(client=client)
    requests = [
        ("c1", "sys", "Original stem: Foo", {"type": "object"}),
        ("c2", "sys", "Original stem: Bar", {"type": "object"}),
    ]
    results = provider.generate_batch(requests, task="label")

    refused_data, refused_meta = results["c1"]
    assert refused_meta.refused is True
    assert refused_meta.refusal_category == "bio"
    assert refused_data == {}

    ok_data, ok_meta = results["c2"]
    assert ok_meta.refused is False
    assert ok_data["adaptable"] == "fixed"


# -------------------------------------------------------- F10 (correctness, 2026-09-30)
def test_generate_batch_logs_even_when_results_raises(monkeypatch, fake_spend_log):
    # A billed batch (create() already succeeded) must still be logged if
    # results() blows up afterward — and the raw exception must not leak past
    # ProviderError.
    monkeypatch.setenv("ISSIP_ANTHROPIC_API_KEY", "fake-key")

    def batches_create(requests):
        return _ns(id="batch-err")

    def batches_retrieve(batch_id):
        return _ns(id=batch_id, processing_status="ended")

    def batches_results(batch_id):
        raise ConnectionError("network blip")

    client = make_client()
    client.messages.batches = _ns(create=batches_create, retrieve=batches_retrieve,
                                     results=batches_results)
    provider = AnthropicProvider(client=client)
    requests = [("c1", "sys", "Original stem: Foo", {"type": "object"})]
    with pytest.raises(ProviderError):
        provider.generate_batch(requests, task="label")
    assert len(fake_spend_log.batch_calls) == 1
    assert fake_spend_log.batch_calls[0]["batch_id"] == "batch-err"


def test_generate_batch_logs_even_when_poll_raises(monkeypatch, fake_spend_log):
    monkeypatch.setenv("ISSIP_ANTHROPIC_API_KEY", "fake-key")

    def batches_create(requests):
        return _ns(id="batch-poll-err")

    def batches_retrieve(batch_id):
        raise ConnectionError("poll blip")

    client = make_client()
    client.messages.batches = _ns(create=batches_create, retrieve=batches_retrieve,
                                     results=lambda batch_id: [])
    provider = AnthropicProvider(client=client)
    requests = [("c1", "sys", "Original stem: Foo", {"type": "object"})]
    with pytest.raises(ProviderError):
        provider.generate_batch(requests, task="label")
    assert len(fake_spend_log.batch_calls) == 1
