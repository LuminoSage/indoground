"""Model adapters against fake transports and clients. Nothing here touches the network."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx
import httpx2
import pytest

from indoground.config import SystemConfig
from indoground.models import build_model
from indoground.models.anthropic import AnthropicModel, SpendGuard, SpendLimitReached
from indoground.models.base import ModelError
from indoground.models.mock import MockModel
from indoground.models.ollama import OllamaModel
from indoground.models.openai_compat import OpenAICompatModel

MESSAGES = [
    {"role": "system", "content": "Sistem."},
    {"role": "user", "content": "Halo?"},
]
CALL = {"temperature": 0.0, "max_tokens": 768, "seed": 0, "timeout_s": 30.0}


def _client(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


# --- Texts that end a reply -----------------------------------------------------------------


def test_ollama_keeps_the_stops_of_the_model() -> None:
    """A `stop` in the request takes the place of the model's own, so both are sent."""
    seen: list[tuple[str, dict[str, Any]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, json.loads(request.content)))
        if request.url.path == "/api/show":
            listed = 'stop                           "<start_of_turn>"\nstop    "<end_of_turn>"'
            return httpx.Response(200, json={"parameters": f"temperature 1\n{listed}"})
        return httpx.Response(200, json={"message": {"content": "Naik."}, "done": True})

    model = OllamaModel("sys", "http://ollama:11434", "m", 8192, client=_client(handler))
    for _ in range(2):
        model.chat(MESSAGES, **CALL, stop=("\nSumber:",))
    assert [path for path, _ in seen] == ["/api/show", "/api/chat", "/api/chat"]
    assert seen[1][1]["options"]["stop"] == ["<start_of_turn>", "<end_of_turn>", "\nSumber:"]
    model.chat(MESSAGES, **CALL)
    assert "stop" not in seen[-1][1]["options"]


def test_openai_compat_sends_stops_only_when_asked() -> None:
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "Naik."}}]})

    model = OpenAICompatModel("sys", "http://host", "m", client=_client(handler))
    model.chat(MESSAGES, **CALL)
    model.chat(MESSAGES, **CALL, stop=("\nSumber:",))
    assert "stop" not in seen[0] and seen[1]["stop"] == ["\nSumber:"]


# --- Ollama ---------------------------------------------------------------------------------


def test_ollama_request_and_response() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "model": "gemma2:9b-instruct-q8_0",
                "message": {"role": "assistant", "content": "Halo juga."},
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 12,
                "eval_count": 4,
                "total_duration": 123,
                "context": [1, 2, 3],
            },
        )

    model = OllamaModel(
        "sys", "http://ollama:11434/", "gemma2:9b-instruct-q8_0", 8192, client=_client(handler)
    )
    result = model.chat(MESSAGES, **CALL)

    (request,) = seen
    assert request.url == "http://ollama:11434/api/chat"
    body = json.loads(request.content)
    assert body == {
        "model": "gemma2:9b-instruct-q8_0",
        "messages": MESSAGES,
        "stream": False,
        "options": {"num_ctx": 8192, "temperature": 0.0, "num_predict": 768, "seed": 0},
    }
    assert result.text == "Halo juga."
    assert (result.tokens_in, result.tokens_out) == (12, 4)
    assert "context" not in result.raw and result.raw["done_reason"] == "stop"


@pytest.mark.parametrize(
    ("status", "body", "match"),
    [
        (500, {"error": "model crashed"}, "HTTP 500"),
        (404, {"error": "model not found"}, "HTTP 404"),
        (200, {"unexpected": True}, "unexpected body"),
    ],
)
def test_ollama_errors(status: int, body: dict, match: str) -> None:
    model = OllamaModel(
        "sys",
        "http://ollama:11434",
        "m",
        8192,
        client=_client(lambda r: httpx.Response(status, json=body)),
    )
    with pytest.raises(ModelError, match=match):
        model.chat(MESSAGES, **CALL)


def test_ollama_connection_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    model = OllamaModel("sys", "http://ollama:11434", "m", 8192, client=_client(handler))
    with pytest.raises(ModelError, match="request failed"):
        model.chat(MESSAGES, **CALL)


# Ollama 0.40.22's reply when a model is stuck on one word.
STUCK = {"error": "prediction aborted, token repeat limit reached"}


def _stuck_ollama(*lines: dict, status: int = 200) -> tuple[OllamaModel, list[dict]]:
    """HTTP 500 without streaming; the given lines with it."""
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        if not bodies[-1]["stream"]:
            return httpx.Response(500, json=STUCK)
        return httpx.Response(status, text="".join(json.dumps(line) + "\n" for line in lines))

    return OllamaModel("sys", "http://ollama:11434", "m", 8192, client=_client(handler)), bodies


def _part(text: str, **fields: Any) -> dict:
    return {"model": "m", "message": {"role": "assistant", "content": text}, "done": False} | fields


def test_ollama_keeps_the_text_of_a_stuck_answer() -> None:
    model, bodies = _stuck_ollama(_part("Menurut BPS"), _part(" ya"), _part(" ya"), STUCK)
    result = model.chat(MESSAGES, **CALL)
    assert result.text == "Menurut BPS ya ya"
    assert result.raw["done_reason"] == "repeat_limit"
    assert (result.tokens_in, result.tokens_out) == (None, None)  # Ollama does not say
    assert [b["stream"] for b in bodies] == [False, True]
    assert bodies[0] | {"stream": True} == bodies[1]  # otherwise the same request


def test_ollama_stuck_before_any_text_gives_an_empty_answer() -> None:
    model, _ = _stuck_ollama(STUCK, status=500)
    assert model.chat(MESSAGES, **CALL).text == ""


def test_ollama_second_try_that_finishes_is_a_normal_answer() -> None:
    end = _part("", done=True, done_reason="stop", prompt_eval_count=9, eval_count=2)
    model, _ = _stuck_ollama(_part("Halo."), end)
    result = model.chat(MESSAGES, **CALL)
    assert (result.text, result.raw["done_reason"], result.tokens_out) == ("Halo.", "stop", 2)


@pytest.mark.parametrize(
    ("lines", "match"),
    [
        ([_part("Halo"), {"error": "model crashed"}], "ollama stream: model crashed"),
        ([_part("Halo")], "ended before the answer was finished"),
        ([{"unexpected": True}], "unexpected body"),
    ],
)
def test_ollama_other_stream_failures_stay_errors(lines: list[dict], match: str) -> None:
    model, _ = _stuck_ollama(*lines)
    with pytest.raises(ModelError, match=match):
        model.chat(MESSAGES, **CALL)


SHA = "ab" * 32


def _ollama_info(modelfile: str, show_status: int = 200, **shown: str) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.40.22"})
        assert request.url.path == "/api/show"
        assert json.loads(request.content) == {"model": "m"}
        return httpx.Response(show_status, json={"modelfile": modelfile} | shown)

    return handler


@pytest.mark.parametrize(
    "blob",
    [f"/root/.ollama/models/blobs/sha256-{SHA}", f"C:\\Users\\x\\.ollama\\blobs\\sha256-{SHA}"],
)
def test_ollama_serving_info(blob: str) -> None:
    modelfile = f"# Modelfile\n# FROM m\n\nFROM {blob}\nTEMPLATE x\n"
    model = OllamaModel(
        "s", "http://ollama:11434", "m", 8192, client=_client(_ollama_info(modelfile))
    )
    info = model.serving_info()
    assert (info.server_version, info.model_file_sha256) == ("ollama 0.40.22", SHA)


def test_ollama_serving_info_without_a_model_file_hash() -> None:
    handler = _ollama_info("FROM some-model:latest\n")
    model = OllamaModel("s", "http://ollama:11434", "m", 8192, client=_client(handler))
    assert model.serving_info().model_file_sha256 is None


def _served(modelfile_template: str, template: str) -> OllamaModel:
    handler = _ollama_info(
        f"FROM /blobs/sha256-{SHA}\nTEMPLATE {modelfile_template}\n", template=template
    )
    return OllamaModel("s", "http://ollama:11434", "m", 8192, client=_client(handler))


# As Ollama 0.40.22 reports a file with no template at all, and one with a template inside. It uses
# the marks of another model family for both.
@pytest.mark.parametrize("template", ["{{ .Prompt }}", "{{ bos_token }}{%- if messages %}"])
def test_ollama_model_without_a_chat_template_is_refused(template: str) -> None:
    with pytest.raises(ModelError, match=r"without a chat template.*pull_models\.sh"):
        _served("{{ .Prompt }}", template).serving_info()


def test_ollama_model_with_a_chat_template_is_accepted() -> None:
    chat = "<start_of_turn>user\n{{ .Prompt }}<end_of_turn>\n<start_of_turn>model\n"
    assert _served(f'"""{chat}"""', chat).serving_info().model_file_sha256 == SHA


def test_ollama_serving_info_errors_say_what_to_do() -> None:
    missing = OllamaModel(
        "s", "http://ollama:11434", "m", 8192, client=_client(_ollama_info("", show_status=404))
    )
    with pytest.raises(ModelError, match="ollama pull m"):
        missing.serving_info()

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    offline = OllamaModel("s", "http://ollama:11434", "m", 8192, client=_client(refuse))
    with pytest.raises(ModelError, match="cannot reach Ollama"):
        offline.serving_info()


# --- OpenAI-compatible ----------------------------------------------------------------------


def _openai_ok(seen: list[httpx.Request]) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "id": "cmpl-1",
                "model": "m",
                "choices": [
                    {"message": {"role": "assistant", "content": "Oke."}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 9, "completion_tokens": 2},
            },
        )

    return handler


def test_openai_compat_request_and_response() -> None:
    seen: list[httpx.Request] = []
    model = OpenAICompatModel("sys", "http://vllm:8000", "m", client=_client(_openai_ok(seen)))
    result = model.chat(MESSAGES, **CALL)
    (request,) = seen
    assert request.url == "http://vllm:8000/v1/chat/completions"
    assert "authorization" not in request.headers
    body = json.loads(request.content)
    assert body["temperature"] == 0.0 and body["max_tokens"] == 768 and body["seed"] == 0
    assert result.text == "Oke." and (result.tokens_in, result.tokens_out) == (9, 2)


def test_openai_compat_reads_key_from_named_env(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx.Request] = []
    monkeypatch.setenv("TEST_HOST_KEY", "secret-value")
    model = OpenAICompatModel(
        "sys", "http://nim", "m", api_key_env="TEST_HOST_KEY", client=_client(_openai_ok(seen))
    )
    result = model.chat(MESSAGES, **CALL)
    assert seen[0].headers["authorization"] == "Bearer secret-value"
    assert "secret-value" not in json.dumps(result.raw)


def test_openai_compat_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_HOST_KEY", raising=False)
    model = OpenAICompatModel(
        "sys", "http://nim", "m", api_key_env="TEST_HOST_KEY", client=_client(_openai_ok([]))
    )
    with pytest.raises(ModelError, match="TEST_HOST_KEY"):
        model.chat(MESSAGES, **CALL)


# --- Anthropic ------------------------------------------------------------------------------


def _message(text: str = "Jawaban.", stop_reason: str = "end_turn", **extra: Any) -> Any:
    return SimpleNamespace(
        id="msg_test",
        model="test-model",
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=40, output_tokens=7),
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=text),
        ],
        **extra,
    )


class FakeAnthropic:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = outcomes
        self.requests: list[dict[str, Any]] = []
        self.options: list[dict[str, Any]] = []
        self.messages = SimpleNamespace(create=self._create)

    def with_options(self, **options: Any) -> FakeAnthropic:
        self.options.append(options)
        return self

    def _create(self, **request: Any) -> Any:
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_anthropic_request_shape() -> None:
    fake = FakeAnthropic([_message("Teks akhir.")])
    model = AnthropicModel("judge", "test-model", client=fake, effort="low")
    result = model.chat(MESSAGES, **CALL)
    (request,) = fake.requests
    assert request == {
        "model": "test-model",
        "max_tokens": 768,
        "messages": [{"role": "user", "content": "Halo?"}],
        "system": "Sistem.",
        "output_config": {"effort": "low"},
    }
    assert "temperature" not in request and "seed" not in request
    assert fake.options == [{"timeout": 30.0}]
    assert result.text == "Teks akhir."
    assert (result.tokens_in, result.tokens_out) == (40, 7)


def test_anthropic_json_schema_output() -> None:
    schema = {"type": "object", "properties": {}, "additionalProperties": False}
    fake = FakeAnthropic([_message('{"ok": true}')])
    model = AnthropicModel("x", "m", client=fake, effort="low", output_schema=schema)
    result = model.chat(MESSAGES, **CALL)
    (request,) = fake.requests
    assert request["output_config"] == {
        "effort": "low",
        "format": {"type": "json_schema", "schema": schema},
    }
    assert result.text == '{"ok": true}'


def test_anthropic_cut_off_json_is_an_error() -> None:
    schema = {"type": "object", "properties": {}, "additionalProperties": False}
    fake = FakeAnthropic([_message('{"ok": tr', stop_reason="max_tokens")])
    model = AnthropicModel("x", "m", client=fake, output_schema=schema)
    with pytest.raises(ModelError, match="max_tokens"):
        model.chat(MESSAGES, **CALL)


def test_spend_guard_stops_before_the_call() -> None:
    fake = FakeAnthropic([_message(), _message(), _message()])
    guard = SpendGuard(max_calls=2)
    model = AnthropicModel("judge", "test-model", client=fake, guard=guard)
    model.chat(MESSAGES, **CALL)
    model.chat(MESSAGES, **CALL)
    with pytest.raises(SpendLimitReached, match="call limit"):
        model.chat(MESSAGES, **CALL)
    assert len(fake.requests) == 2


def test_spend_guard_input_tokens() -> None:
    fake = FakeAnthropic([_message(), _message()])
    model = AnthropicModel("judge", "m", client=fake, guard=SpendGuard(max_input_tokens=50))
    model.chat(MESSAGES, **CALL)  # 40 tokens used
    model.chat(MESSAGES, **CALL)  # still under 50 before the call -> allowed, now 80
    with pytest.raises(SpendLimitReached, match="input token"):
        model.chat(MESSAGES, **CALL)


def test_anthropic_refusal_is_an_error() -> None:
    details = SimpleNamespace(category="cyber", explanation="x")
    fake = FakeAnthropic([_message("", stop_reason="refusal", stop_details=details)])
    model = AnthropicModel("judge", "m", client=fake)
    with pytest.raises(ModelError, match="declined.*cyber"):
        model.chat(MESSAGES, **CALL)


def test_anthropic_sdk_errors_become_model_errors() -> None:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    overloaded = anthropic.APIStatusError(
        "overloaded", response=httpx2.Response(529, request=request), body=None
    )
    offline = anthropic.APIConnectionError(request=request)
    fake = FakeAnthropic([overloaded, offline])
    model = AnthropicModel("judge", "m", client=fake)
    with pytest.raises(ModelError, match="API error 529"):
        model.chat(MESSAGES, **CALL)
    with pytest.raises(ModelError, match="connection error"):
        model.chat(MESSAGES, **CALL)


# --- Factory --------------------------------------------------------------------------------


def test_build_model_picks_the_adapter() -> None:
    def config(**fields: Any) -> SystemConfig:
        return SystemConfig.model_validate({"system_id": "s", "model": "m"} | fields)

    assert isinstance(build_model(config(adapter="mock"), []), MockModel)
    assert isinstance(
        build_model(config(adapter="ollama", base_url="http://localhost:11434")), OllamaModel
    )
    assert isinstance(
        build_model(config(adapter="openai_compat", base_url="http://x")), OpenAICompatModel
    )
    assert isinstance(build_model(config(adapter="anthropic")), AnthropicModel)
