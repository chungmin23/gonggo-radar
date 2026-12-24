"""실험 공통: 어느 버전의 apps/api 코드든 같은 ★ 채점기로 잰다.

- 키는 앱 설정(shared.settings)이 읽는다. worktree에는 .env가 없으므로 읽을 위치만 알려 준다.
- 채점 코드는 이 브랜치의 apps/api/scripts/search_eval.py 하나만 쓴다.
"""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import inspect
import json
import sys
import time
import types
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
OUT = REPO / "eval" / "experiments-1225"
DATA = OUT / "data"


def setup(code: Path = REPO) -> None:
    """code = 재려는 버전의 저장소 폴더. 이 함수 다음에 import한 앱 모듈은 그 버전이다."""
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    sys.path.insert(0, str(code / "apps" / "api"))
    from shared.settings import Settings

    Settings.model_config["env_file"] = REPO / "apps" / "api" / ".env"


def load_scorer() -> Any:
    """V1·V2에는 search.cache가 없어 빈 모듈로 채운다 (채점에는 쓰지 않는다)."""
    import search

    if importlib.util.find_spec("search.cache") is None:
        stub = types.ModuleType("search.cache")
        stub.LLMCache = stub.SupabaseCacheStore = None  # type: ignore[attr-defined]
        sys.modules["search.cache"] = stub
        search.cache = stub  # type: ignore[attr-defined]
    path = REPO / "apps" / "api" / "scripts" / "search_eval.py"
    spec = importlib.util.spec_from_file_location("exp_search_eval", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["exp_search_eval"] = mod
    spec.loader.exec_module(mod)
    return mod


class Recorder:
    """llm_calls에 그대로 기록하면서, 같은 내용을 메모리에도 모은다."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def __call__(self, rec: Any) -> None:
        from llm.client import supabase_recorder

        self.rows.append(
            {
                k: getattr(rec, k)
                for k in (
                    "purpose",
                    "model",
                    "prompt_version",
                    "input_tokens",
                    "output_tokens",
                    "latency_ms",
                    "status",
                )
            }
        )
        supabase_recorder(rec)


class TaggedLLM:
    """llm_calls.prompt_version에 실험 이름을 붙여, 이 실험의 비용만 따로 셀 수 있게 한다.

    tape가 있으면 응답(또는 시간 초과)과 걸린 시간을 저장하거나 되살린다. 되살릴 때는 원래 걸린
    시간만큼 기다리므로 시간 초과도 똑같이 재현된다.
    """

    def __init__(self, llm: Any, tag: str, tape: Tape | None = None):
        self.llm, self.tag, self.tape = llm, tag, tape

    def _ctx(self, kw: dict[str, Any]) -> dict[str, Any]:
        from llm.client import CallContext

        old = getattr(kw.get("ctx"), "prompt_version", None)
        return kw | {"ctx": CallContext(prompt_version=f"{self.tag}|{old}" if old else self.tag)}

    async def chat_structured(self, **kw: Any) -> Any:
        async def live() -> Any:
            return (await self.llm.chat_structured(**self._ctx(kw))).model_dump(mode="json")

        key = "chat|" + kw["purpose"] + "|" + kw["messages"][-1]["content"]
        out = await (self.tape.call(key, live) if self.tape else live())
        return kw["response_model"].model_validate(out)

    async def embed(self, **kw: Any) -> Any:
        async def live() -> Any:
            return await self.llm.embed(**self._ctx(kw))

        key = "embed|" + kw["purpose"] + "|" + "\n".join(kw["inputs"])
        return await (self.tape.call(key, live) if self.tape else live())


class Tape:
    """회차별 LLM 응답 녹음. 같은 해석을 여러 방식에 똑같이 넣어 공정하게 비교하려고 쓴다."""

    def __init__(self, path: Path, replay: bool, fast: bool = False):
        self.path, self.replay, self.run = path, replay, 1
        self.fast = fast  # 순위만 볼 때는 기다리지 않는다 (시간 초과는 그대로 실패로 처리)
        self.data = json.loads(path.read_text(encoding="utf-8")) if replay else {}

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")

    async def call(self, key: str, live: Any) -> Any:
        k = f"{self.run}|{hashlib.sha256(key.encode()).hexdigest()[:20]}"
        if self.replay:
            t = self.data[k]
            if not self.fast:
                await asyncio.sleep(t["seconds"])
            if t["status"] != "ok":
                raise RuntimeError(t["status"])
            return t["out"]
        started = time.perf_counter()
        try:
            out = await live()
        except asyncio.CancelledError:  # 시간 초과로 끊김 → 되살릴 때도 끊기게 길게 잡는다
            self.data[k] = {"seconds": 60, "status": "timeout"}
            raise
        except Exception as e:
            self.data[k] = {
                "seconds": time.perf_counter() - started,
                "status": type(e).__name__,
            }
            raise
        self.data[k] = {"seconds": time.perf_counter() - started, "status": "ok", "out": out}
        return out


def percentile(vals: list[float], p: float) -> float:
    """가까운 순위 방식 (p95: 60개면 57번째)."""
    s = sorted(vals)
    return s[max(0, -(-len(s) * int(p * 100) // 100) - 1)]


def resolve_gold(ev: Any, db: Any, questions: list[dict[str, Any]]) -> dict[str, int]:
    out = {}
    for g in sorted({k for q in questions for x in q["gold"] for k in x.keys}):
        src, sid = g.split(":", 1)
        rows = db.table("announcements").select("id").eq("source", src).eq("source_id", sid)
        data = rows.execute().data
        if data:
            out[g] = data[0]["id"]
    return out


def accepts(fn: Any, name: str) -> bool:
    return name in inspect.signature(fn).parameters
