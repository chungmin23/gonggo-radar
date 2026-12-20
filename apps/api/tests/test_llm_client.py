"""llm/client.py가 호출마다 llm_calls 기록을 남기는지 (네트워크·DB 없음)."""

from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import httpx
import openai
import pytest
from pydantic import BaseModel

from llm.client import CallContext, LLMCallRecord, LLMClient, estimate_cost


class Keywords(BaseModel):
    keywords: list[str]


class FakeCompletions:
    def __init__(self, fail: bool = False):
        self.fail = fail

    async def parse(self, **kwargs):
        if self.fail:
            raise RuntimeError("boom")
        parsed = kwargs["response_format"](keywords=["창업", "서울"])
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed, refusal=None))],
            usage=SimpleNamespace(prompt_tokens=1200, completion_tokens=80),
        )


class FakeEmbeddings:
    async def create(self, **kwargs):
        data = [SimpleNamespace(index=i, embedding=[0.1, 0.2]) for i in range(len(kwargs["input"]))]
        return SimpleNamespace(data=data, usage=SimpleNamespace(prompt_tokens=30, total_tokens=30))


def _fake_openai(fail: bool = False):
    return SimpleNamespace(
        chat=SimpleNamespace(completions=FakeCompletions(fail)), embeddings=FakeEmbeddings()
    )


async def test_chat_structured_records_call():
    records: list[LLMCallRecord] = []
    client = LLMClient(openai_client=_fake_openai(), recorder=records.append)
    user_id = uuid4()

    out = await client.chat_structured(
        purpose="search_interpret",
        model="gpt-6-luna",
        messages=[{"role": "user", "content": "서울 창업 지원"}],
        response_model=Keywords,
        ctx=CallContext(prompt_version="search-v0", user_id=user_id),
    )

    assert out.keywords == ["창업", "서울"]
    assert len(records) == 1
    rec = records[0]
    assert rec.purpose == "search_interpret" and rec.model == "gpt-6-luna"
    assert rec.status == "ok" and rec.prompt_version == "search-v0"
    assert (rec.input_tokens, rec.output_tokens) == (1200, 80)
    assert rec.cost_usd == estimate_cost("gpt-6-luna", 1200, 80) > 0
    assert rec.latency_ms >= 0 and rec.user_id == user_id
    assert rec.to_row()["user_id"] == str(user_id)


async def test_chat_error_is_recorded_and_raised():
    records: list[LLMCallRecord] = []
    client = LLMClient(openai_client=_fake_openai(fail=True), recorder=records.append)
    with pytest.raises(RuntimeError):
        await client.chat_structured(
            purpose="analysis_extract",
            model="gpt-6-luna",
            messages=[],
            response_model=Keywords,
            ctx=CallContext(announcement_id=128244, job_id=77),
        )
    assert [r.status for r in records] == ["error"]
    assert records[0].announcement_id == 128244 and records[0].job_id == 77


async def test_embed_records_call():
    records: list[LLMCallRecord] = []
    client = LLMClient(openai_client=_fake_openai(), recorder=records.append)
    vecs = await client.embed(
        purpose="collect_embed", model="text-embedding-3-small", inputs=["a", "b"]
    )
    assert vecs == [[0.1, 0.2], [0.1, 0.2]]
    assert (records[0].input_tokens, records[0].output_tokens) == (30, 0)


async def test_recorder_failure_does_not_break_call():
    def broken(_: LLMCallRecord) -> None:
        raise RuntimeError("db down")

    client = LLMClient(openai_client=_fake_openai(), recorder=broken)
    out = await client.chat_structured(
        purpose="search_interpret", model="gpt-6-luna", messages=[], response_model=Keywords
    )
    assert out.keywords


def test_unknown_model_cost_is_zero():
    assert estimate_cost("unknown-model", 1000, 1000) == Decimal("0")


# ---- temperature를 지원하지 않는 모델 (NFR-PLN-04) ----

TEMP_MSG = (
    "Unsupported value: 'temperature' does not support 0 with this model. "
    "Only the default (1) value is supported."
)


def _bad_request(message: str, param: str | None) -> openai.BadRequestError:
    response = httpx.Response(400, request=httpx.Request("POST", "https://api.openai.com/v1/chat"))
    body = {
        "message": message,
        "type": "invalid_request_error",
        "param": param,
        "code": "unsupported_value",
    }
    return openai.BadRequestError(f"Error code: 400 - {body}", response=response, body=body)


class NoTemperature:
    """temperature를 주면 400을 내는 추론형 모델 흉내."""

    def __init__(self, error: openai.BadRequestError | None = None):
        self.calls: list[dict] = []
        self.error = error or _bad_request(TEMP_MSG, "temperature")

    async def parse(self, **kwargs):
        self.calls.append(kwargs)
        if "temperature" in kwargs:
            raise self.error
        return await FakeCompletions().parse(**kwargs)


async def _ask(client: LLMClient, model: str = "gpt-6-sol"):
    return await client.chat_structured(
        purpose="plan_evaluate",
        model=model,
        messages=[{"role": "user", "content": "평가"}],
        response_model=Keywords,
        temperature=0,
    )


async def test_retries_without_temperature_when_model_rejects_it():
    completions = NoTemperature()
    records: list[LLMCallRecord] = []
    client = LLMClient(
        openai_client=SimpleNamespace(chat=SimpleNamespace(completions=completions)),
        recorder=records.append,
    )
    out = await _ask(client)
    assert out.keywords == ["창업", "서울"]
    assert [("temperature" in c) for c in completions.calls] == [True, False]
    assert [r.status for r in records] == ["ok"]  # 다시 요청해 성공한 호출 1건으로 기록

    await _ask(client)  # 두 번째부터는 처음부터 temperature를 빼고 요청
    assert [("temperature" in c) for c in completions.calls] == [True, False, False]


async def test_other_bad_request_is_not_retried():
    error = _bad_request("Invalid schema for response_format", "response_format")
    completions = NoTemperature(error)
    records: list[LLMCallRecord] = []
    client = LLMClient(
        openai_client=SimpleNamespace(chat=SimpleNamespace(completions=completions)),
        recorder=records.append,
    )
    with pytest.raises(openai.BadRequestError):
        await _ask(client)
    assert len(completions.calls) == 1 and [r.status for r in records] == ["error"]


async def test_models_supporting_temperature_keep_it():
    seen: list[dict] = []

    class Spy(FakeCompletions):
        async def parse(self, **kwargs):
            seen.append(kwargs)
            return await super().parse(**kwargs)

    client = LLMClient(
        openai_client=SimpleNamespace(chat=SimpleNamespace(completions=Spy())),
        recorder=lambda _r: None,
    )
    await _ask(client, model="gpt-6-luna")
    assert seen[0]["temperature"] == 0
