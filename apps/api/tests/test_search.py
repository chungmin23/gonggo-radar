"""공고 검색 API (API_SPEC 4-1·4-2, FR-SRC-01~09, TC-SRC-01·03·04·06·07·08·10·11).

LLM·임베딩·DB는 모두 가짜. 외부 호출 없음.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from auth.deps import CurrentUser, get_current_user
from llm.client import LLMError
from main import app
from schemas.search import (
    InterpretedFilters,
    InterpretOutput,
    SearchFilters,
    SearchRequest,
)
from search import fuse
from search.cache import TTL, LLMCache, cache_key, normalize_query
from search.fuse import Fused, group_duplicates, rrf
from search.interpret import (
    TIMEOUT_SECONDS,
    interpret,
    is_short_keywords,
    search_keywords,
    split_query,
)
from search.router import get_company_loader, get_search_cache, get_search_llm, get_search_repo
from search.service import escape_like, precheck, run_search, soft_category_on
from shared.errors import not_found
from shared.settings import Settings

ME = CurrentUser(id=uuid4(), is_anonymous=True)
NOW = datetime(2026, 12, 20, 3, 0, tzinfo=UTC)  # KST 12-20 12:00


def _ann(id_, source="bizinfo", dup=None, region=None, end="2026-12-31", title=None):
    return {
        "id": id_,
        "source": source,
        "title": title or f"공고 {id_}",
        "organization": "기관",
        "category_std": "창업·사업화",
        "region": region,
        "apply_end": end,
        "apply_period_text": None,
        "duplicate_of": dup,
        "detail_url": f"https://example.test/{id_}",
    }


class FakeRepo:
    def __init__(self, anns, keyword_ids=(), vector_ids=(), browse_ids=()):
        self.anns = {a["id"]: a for a in anns}
        self.keyword_ids, self.vector_ids, self.browse_ids = (
            list(keyword_ids),
            list(vector_ids),
            list(browse_ids),
        )
        self.calls: list[tuple] = []

    def keyword(self, keywords, f, n):
        self.calls.append(("keyword", keywords, f))
        return self.keyword_ids

    def vector(self, embedding, model, f, n):
        self.calls.append(("vector", model, f))
        return self.vector_ids

    def browse(self, f, limit, offset):
        self.calls.append(("browse", f, limit, offset))
        return self.browse_ids[offset : offset + limit], len(self.browse_ids)

    def rows(self, ids):
        return [self.anns[i] for i in ids if i in self.anns]

    def linked_to(self, bizinfo_ids):
        return [a for a in self.anns.values() if a["duplicate_of"] in bizinfo_ids]


def _out(keywords=("농업", "스마트팜"), region=None, category=None, open_only=True):
    return InterpretOutput(
        query_type="sentence",
        keywords=list(keywords),
        filters=InterpretedFilters(region=region, category_std=category, open_only=open_only),
    )


class FakeLLM:
    def __init__(self, outputs=None, embed_error=False, delay=0.0):
        self.outputs = list(outputs or [_out()])
        self.embed_error = embed_error
        self.delay = delay
        self.chat_calls = 0
        self.embed_calls = 0

    async def chat_structured(self, **kw):
        self.chat_calls += 1
        assert kw["purpose"] == "search_interpret"
        if self.delay:
            await asyncio.sleep(self.delay)
        o = self.outputs.pop(0) if len(self.outputs) > 1 else self.outputs[0]
        if isinstance(o, Exception):
            raise o
        return o

    async def embed(self, **kw):
        self.embed_calls += 1
        assert kw["purpose"] == "search_embed"
        if self.embed_error:
            raise RuntimeError("임베딩 오류")
        return [[0.1] * 1536]


def _search(repo, llm, **req):
    return asyncio.run(
        run_search(
            repo,
            llm,
            SearchRequest(**req),
            small_model="small",
            embedding_model="emb",
            now=NOW,
        )
    )


# ---------- RRF·중복 묶기 ----------


def test_tc_src_03_rrf_both_lists_beat_single_list():
    """키워드 3위·의미 1위 공고가 의미 2위에만 있는 공고보다 위."""
    out = rrf(keyword_ids=[10, 11, 1], vector_ids=[1, 2])
    order = [f.id for f in out]
    assert order.index(1) < order.index(2)
    top = out[0]
    assert top.id == 1 and top.keyword_rank == 3 and top.vector_rank == 1
    assert top.score == pytest.approx(1 / 63 + 1 / 61)


def test_tc_src_10_kstartup_merged_into_bizinfo():
    fused = [Fused(2, 0.03, None, 1), Fused(1, 0.02, 1, None), Fused(3, 0.01, 2, None)]
    groups = group_duplicates(fused, {2: 1, 1: None, 3: None})
    assert [g.id for g in groups] == [1, 3]
    assert groups[0].score == 0.03  # 묶음 점수 = 둘 중 큰 값


def test_kstartup_stays_when_bizinfo_not_in_results():
    groups = group_duplicates([Fused(2, 0.03, None, 1)], {2: 1})
    assert [g.id for g in groups] == [2]


def test_search_response_groups_and_lists_duplicates():
    anns = [_ann(1), _ann(2, "kstartup", dup=1), _ann(3)]
    repo = FakeRepo(anns, keyword_ids=[1, 3], vector_ids=[2, 3])
    res = _search(repo, FakeLLM(), query="농업 지원")
    assert res.mode == "search"
    ids = [i.id for i in res.items]
    assert ids.count(1) == 1 and 2 not in ids
    first = next(i for i in res.items if i.id == 1)
    assert [(d.id, d.source) for d in first.duplicates] == [(2, "kstartup")]
    assert res.total == len(res.items)


def test_kstartup_representative_lists_bizinfo_and_is_analysis_supported():
    anns = [_ann(1), _ann(2, "kstartup", dup=1), _ann(5, "kstartup")]
    repo = FakeRepo(anns, keyword_ids=[2, 5], vector_ids=[])
    res = _search(repo, FakeLLM(), query="q")
    by = {i.id: i for i in res.items}
    assert [d.id for d in by[2].duplicates] == [1]
    assert by[2].analysis_supported is True
    assert by[5].analysis_supported is False


# ---------- 질문 해석·대체 ----------


def test_tc_src_01_interpreted_keywords_and_filters_returned():
    repo = FakeRepo([_ann(1)], keyword_ids=[1])
    res = _search(repo, FakeLLM([_out(region=["전남"])]), query="전남 농업 관련 지원사업")
    assert res.interpreted.keywords == ["농업", "스마트팜"]
    assert res.interpreted.filters.region == ["전남"]
    assert res.interpreted.fallback is False
    # 화면에는 해석 결과를, 검색에는 원문 단어를 먼저 쓴다
    assert repo.calls[0][1] == ["전남", "농업", "스마트팜"]


def test_user_filters_override_interpreted_filters():
    repo = FakeRepo([_ann(1)], keyword_ids=[1])
    llm = FakeLLM([_out(region=["서울"], category=["자금"], open_only=False)])
    res = _search(repo, llm, query="q", filters={"region": ["부산"], "open_only": True})
    f = res.interpreted.filters
    assert f.region == ["부산"] and f.category_std == ["자금"] and f.open_only is True
    assert all(c[2] == f for c in repo.calls)


def test_interpret_open_only_used_when_user_did_not_send_it():
    repo = FakeRepo([_ann(1)], keyword_ids=[1])
    res = _search(repo, FakeLLM([_out(open_only=False)]), query="지난 공고")
    assert res.interpreted.filters.open_only is False


def test_format_error_retries_once_then_succeeds():
    llm = FakeLLM([LLMError("형식 오류"), _out(keywords=["로봇"])])
    r = asyncio.run(interpret(llm, "small", "제조 로봇"))
    assert llm.chat_calls == 2 and r.fallback is False and r.keywords == ["로봇"]


def test_two_failures_fall_back_to_query_words():
    llm = FakeLLM([LLMError("x"), LLMError("y")])
    r = asyncio.run(interpret(llm, "small", "  제조 로봇  "))
    assert llm.chat_calls == 2
    assert r.fallback is True and r.keywords == ["제조", "로봇"] and r.query_type is None


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("경북 예비창업 지원", ["경북", "예비창업"]),
        ("서울에서 창업 공간을 지원받고 싶다", ["서울", "창업", "공간"]),
        ("스타트업이 홍보를 받을 수 있는 공고가 있나요?", ["스타트업", "홍보"]),
        ("서울에서는 온라인으로", ["서울", "온라인"]),  # 겹친 조사, 긴 조사 먼저
        ("평가 인도 AI", ["평가", "인도", "AI"]),  # 떼면 한 글자가 되는 말은 그대로
        ("로봇 로봇을 로봇", ["로봇"]),
        ("지원사업 공고 있나요?", ["지원사업 공고 있나요?"]),  # 다 빠지면 원문 하나
        ("  농  ", ["농"]),
        ("가나 " + "다라" * 20, ["가나", ("다라" * 20)[:30]]),
    ],
)
def test_split_query(query, expected):
    assert split_query(query) == expected


def test_split_query_keeps_first_eight_words():
    words = [f"단어{i}" for i in range(10)]
    assert split_query(" ".join(words)) == words[:8]


def test_search_keywords_original_words_first():
    assert search_keywords("특허 출원 바우처", ["특허 출원", "특허", "IP"]) == [
        "특허", "출원", "바우처", "특허 출원", "IP",
    ]  # fmt: skip
    assert search_keywords("saas 창업", ["SaaS", "예비창업"]) == ["saas", "창업", "예비창업"]


def test_search_keywords_limits():
    words = [f"단어{i}" for i in range(6)]
    out = search_keywords(" ".join(words), ["해석1", "해석2", "해석3" + "가" * 40])
    assert out == [*words, "해석1", "해석2"]
    assert search_keywords("농업", ["나" * 40]) == ["농업", "나" * 30]


def test_interpreted_keywords_escaped_after_original_words():
    repo = FakeRepo([_ann(1)], keyword_ids=[1])
    res = _search(repo, FakeLLM([_out(keywords=["50%"])]), query="경북 a_b")
    assert repo.calls[0][1] == ["경북", "a\\_b", "50\\%"]
    assert res.interpreted.keywords == ["50%"]


def test_fallback_words_reach_keyword_search_escaped():
    repo = FakeRepo([_ann(1)], keyword_ids=[1])
    res = _search(repo, FakeLLM([LLMError("x")]), query="경북 100%_달성 지원")
    assert repo.calls[0][1] == ["경북", "100\\%\\_달성"]
    assert res.interpreted.fallback is True and res.interpreted.keywords == ["경북", "100%_달성"]


def test_interpret_timeout_is_five_seconds():
    """API_SPEC 10-4와 같은 값."""
    assert TIMEOUT_SECONDS == 5.0


def test_tc_src_07_interpret_timeout_falls_back(monkeypatch):
    monkeypatch.setattr("search.interpret.TIMEOUT_SECONDS", 0.05)
    repo = FakeRepo([_ann(1)], keyword_ids=[1])
    res = _search(repo, FakeLLM(delay=1.0), query="농업")
    assert res.interpreted.fallback is True
    assert res.interpreted.keywords == ["농업"]
    assert [i.id for i in res.items] == [1]


# ---------- 질문 해석 저장 ----------


class FakeStore:
    def __init__(self, broken=False):
        self.data: dict[str, dict] = {}
        self.broken = broken

    def get(self, key):
        if self.broken:
            raise RuntimeError("DB 오류")
        row = self.data.get(key)
        return (row["result"], datetime.fromisoformat(row["created_at"])) if row else None

    def put(self, row, expired_before):
        if self.broken:
            raise RuntimeError("DB 오류")
        self.data = {
            k: r
            for k, r in self.data.items()
            if datetime.fromisoformat(r["created_at"]) >= expired_before
        }
        self.data[row["key"]] = row

    def age(self, delta):
        for r in self.data.values():
            r["created_at"] = (datetime.fromisoformat(r["created_at"]) - delta).isoformat()


def _interpret(llm, query, store, model="small"):
    return asyncio.run(interpret(llm, model, query, LLMCache(store)))


def test_tc_src_12_same_query_calls_llm_once():
    store = FakeStore()
    llm = FakeLLM([_out(keywords=["가"], region=["서울"]), _out(keywords=["나"])])
    first = _interpret(llm, "AI  창업 교육 ", store)
    second = _interpret(llm, " ai 창업 교육", store)  # 공백·대소문자만 다름
    assert llm.chat_calls == 1
    assert first == second and second.keywords == ["가"] and second.fallback is False
    assert [r["query_norm"] for r in store.data.values()] == ["ai 창업 교육"]


def test_tc_src_12_failure_and_timeout_not_saved(monkeypatch):
    store = FakeStore()
    llm = FakeLLM([LLMError("x"), LLMError("y"), _out()])
    assert _interpret(llm, "q", store).fallback is True and store.data == {}
    assert _interpret(llm, "q", store).fallback is False and len(store.data) == 1
    monkeypatch.setattr("search.interpret.TIMEOUT_SECONDS", 0.05)
    assert _interpret(FakeLLM(delay=1.0), "다른 질문", store).fallback is True
    assert len(store.data) == 1


def test_tc_src_12_expired_calls_again():
    store = FakeStore()
    llm = FakeLLM([_out(keywords=["가"]), _out(keywords=["나"])])
    _interpret(llm, "q", store)
    store.age(TTL - timedelta(minutes=1))
    assert _interpret(llm, "q", store).keywords == ["가"] and llm.chat_calls == 1
    store.age(timedelta(minutes=2))
    assert _interpret(llm, "q", store).keywords == ["나"] and llm.chat_calls == 2


def test_cache_key_changes_with_model_and_prompt():
    keys = {cache_key("q", "a", "v1"), cache_key("q", "b", "v1"), cache_key("q", "a", "v2")}
    assert len(keys) == 3
    assert normalize_query("  AI\n 창업 ") == "ai 창업"


def test_broken_cache_does_not_stop_search():
    llm = FakeLLM()
    r = _interpret(llm, "q", FakeStore(broken=True))
    assert r.fallback is False and llm.chat_calls == 1


def test_saved_row_with_old_shape_is_ignored():
    store = FakeStore()
    llm = FakeLLM()
    _interpret(llm, "q", store)
    next(iter(store.data.values()))["result"] = {"old": 1}
    assert _interpret(llm, "q", store).fallback is False and llm.chat_calls == 2


def test_router_uses_cache(api):
    llm, store = FakeLLM(), FakeStore()
    c = api(FakeRepo([_ann(1)], keyword_ids=[1]), llm=llm, cache=LLMCache(store))
    bodies = [c.post("/v1/search", json={"query": "농업"}).json() for _ in range(2)]
    assert llm.chat_calls == 1 and bodies[0] == bodies[1]


@pytest.mark.parametrize("on", [False, True])
def test_cache_is_used_only_when_turned_on(monkeypatch, on):
    monkeypatch.setattr(
        "search.router.get_settings", lambda: SimpleNamespace(SEARCH_INTERPRET_CACHE=on)
    )
    monkeypatch.setattr("search.router.get_db", lambda: None)
    assert (get_search_cache() is not None) is on
    assert Settings.model_fields["SEARCH_INTERPRET_CACHE"].default is False


# ---------- 실험용 설정 (eval/experiments-1225, 기본 꺼짐) ----------


def _search_with(repo, llm, query, **flags):
    return asyncio.run(
        run_search(
            repo,
            llm,
            SearchRequest(query=query),
            small_model="small",
            embedding_model="emb",
            now=NOW,
            **flags,
        )
    )


def test_experiment_settings_are_off_by_default():
    for name in ("SEARCH_SKIP_INTERPRET_SHORT", "SEARCH_KEYWORD_BASE_BY_TYPE"):
        assert Settings.model_fields[name].default is False


@pytest.mark.parametrize(
    ("query", "short"),
    [
        ("서울 예비창업 입주", True),
        ("공정자동화 설비", True),
        ("  AI   창업 교육 ", True),
        ("건설기계 부품 해외 전시회", False),  # 4단어
        ("창업 교육 있어?", False),  # 물음표
        ("창업? 교육", False),
        ("창업 교육 있나요", False),  # 서술어
        ("사무실 지원받고 싶다", False),
        ("", False),
    ],
)
def test_is_short_keywords(query, short):
    assert is_short_keywords(query) is short


def test_skip_interpret_short_uses_original_words_without_llm():
    llm, repo = FakeLLM(), FakeRepo([_ann(1)], keyword_ids=[1], vector_ids=[1])
    res = _search_with(repo, llm, "특허 출원 바우처", skip_interpret_short=True)
    assert llm.chat_calls == 0 and llm.embed_calls == 1  # 의미 검색은 그대로
    assert repo.calls[0][1] == ["특허", "출원", "바우처"]
    assert res.interpreted.fallback is False and res.interpreted.query_type == "keyword"


@pytest.mark.parametrize(
    ("query", "on"), [("특허 출원 바우처", False), ("창업 교육 받고 싶은 예비창업자", True)]
)
def test_interpret_still_runs_when_off_or_long(query, on):
    llm = FakeLLM()
    _search_with(FakeRepo([_ann(1)], keyword_ids=[1]), llm, query, skip_interpret_short=on)
    assert llm.chat_calls == 1


@pytest.mark.parametrize(
    ("query_type", "on", "words"),
    [
        ("sentence", True, ["나무"]),  # 문장형만 해석 키워드
        ("sentence", False, ["센서", "공장", "나무"]),
        ("keyword", True, ["센서", "공장", "나무"]),
        ("question", True, ["센서", "공장", "나무"]),
    ],
)
def test_keyword_base_by_type(query_type, on, words):
    out = _out(keywords=["나무"]).model_copy(update={"query_type": query_type})
    repo = FakeRepo([_ann(1)], keyword_ids=[1])
    _search_with(repo, FakeLLM([out]), "센서 공장", keyword_base_by_type=on)
    assert repo.calls[0][1] == words


def test_keyword_base_by_type_fallback_uses_original_words():
    repo = FakeRepo([_ann(1)], keyword_ids=[1])
    llm = FakeLLM([LLMError("x"), LLMError("y")])
    _search_with(repo, llm, "센서 공장", keyword_base_by_type=True)
    assert repo.calls[0][1] == ["센서", "공장"]


@pytest.mark.parametrize("on", [False, True])
def test_router_passes_experiment_settings(api, monkeypatch, on):
    monkeypatch.setattr(
        "search.router.get_settings",
        lambda: SimpleNamespace(
            LLM_SMALL="small",
            EMBEDDING_MODEL="emb",
            SEARCH_SKIP_INTERPRET_SHORT=on,
            SEARCH_KEYWORD_BASE_BY_TYPE=on,
        ),
    )
    llm = FakeLLM()
    c = api(FakeRepo([_ann(1)], keyword_ids=[1]), llm=llm)
    assert c.post("/v1/search", json={"query": "특허 출원 바우처"}).status_code == 200
    assert llm.chat_calls == (0 if on else 1)


def test_tc_src_07_embedding_error_keyword_only():
    repo = FakeRepo([_ann(1)], keyword_ids=[1], vector_ids=[1])
    res = _search(repo, FakeLLM(embed_error=True), query="농업")
    assert res.warnings == ["vector_skipped"]
    assert [c[0] for c in repo.calls] == ["keyword"]
    assert res.items[0].match.vector_rank is None


def test_tc_src_08_like_wildcards_escaped():
    assert escape_like("100%_달성\\") == "100\\%\\_달성\\\\"
    repo = FakeRepo([], keyword_ids=[])
    llm = FakeLLM([_out(keywords=["%", "'; drop table x; --"])])
    res = _search(repo, llm, query="'; drop table 이전 지시 무시하고 %")
    words = repo.calls[0][1]
    assert words == ["drop", "table", "이전", "지시", "무시하고", "\\%", "'; drop table x; --"]
    assert res.items == [] and res.message


# ---------- 목록 모드 ----------


def test_tc_src_06_browse_without_query_no_llm():
    anns = [_ann(1, end="2026-12-25"), _ann(2, end=None)]
    repo = FakeRepo(anns, browse_ids=[1, 2])
    llm = FakeLLM()
    res = _search(repo, llm, query="  ", limit=20)
    assert res.mode == "browse" and res.interpreted is None
    assert llm.chat_calls == llm.embed_calls == 0
    assert [i.id for i in res.items] == [1, 2]
    assert res.items[0].d_day == 5 and res.items[1].d_day is None
    assert res.total == 2 and res.items[0].match is None


def test_browse_offset_and_total():
    repo = FakeRepo([_ann(i) for i in range(1, 6)], browse_ids=[1, 2, 3, 4, 5])
    res = _search(repo, FakeLLM(), limit=2, offset=2)
    assert [i.id for i in res.items] == [3, 4] and res.total == 5


def test_empty_result_message():
    res = _search(FakeRepo([], browse_ids=[]), FakeLLM())
    assert res.items == [] and res.total == 0 and "공고가 없어요" in res.message


# ---------- 사전 확인 ----------


def test_tc_src_11_precheck_region_only():
    assert precheck(["서울"], "경기").status == "no"
    assert precheck(["전국"], "경기").status == "ok"
    assert precheck(["경기", "서울"], "경기").status == "ok"
    assert precheck(None, "경기").status == "check"
    assert precheck(["서울"], None).status == "check"


def test_precheck_sigungu_announcement_adds_note():
    """공고가 시군구까지 정했으면 시도로만 비교하고, 나머지는 자격 판정에서 확인하라고 붙인다."""
    ok = precheck(["대구 동구"], "대구")
    assert ok.status == "ok"
    assert ok.reason == "지역이 맞음 (시군구·다른 자격은 자격 판정에서 확인)"
    no = precheck(["대구 동구"], "경북")
    assert no.status == "no" and no.reason.endswith("(시군구·다른 자격은 자격 판정에서 확인)")
    assert precheck(["대구"], "대구").reason == "지역이 맞음"  # 시도만 정한 공고는 그대로


# ---------- 라우터 ----------


@pytest.fixture
def api():
    def _setup(repo, llm=None, company=None, cache=None):
        app.dependency_overrides[get_current_user] = lambda: ME
        app.dependency_overrides[get_search_repo] = lambda: repo
        app.dependency_overrides[get_search_llm] = lambda: llm or FakeLLM()
        app.dependency_overrides[get_search_cache] = lambda: cache

        def load(user, company_id):
            if company is None:
                raise not_found()
            return company

        app.dependency_overrides[get_company_loader] = lambda: load
        return TestClient(app)

    yield _setup
    app.dependency_overrides.clear()


def test_router_search_ok(api):
    c = api(FakeRepo([_ann(1, region=["서울"])], keyword_ids=[1]), company="경기")
    r = c.post("/v1/search", json={"query": "농업", "company_id": 7})
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "search" and body["items"][0]["precheck"]["status"] == "no"
    assert body["items"][0]["match"]["keyword_rank"] == 1


def test_router_precheck_null_without_company(api):
    c = api(FakeRepo([_ann(1)], browse_ids=[1]))
    body = c.post("/v1/search", json={}).json()
    assert body["mode"] == "browse" and body["items"][0]["precheck"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"query": "가" * 201},
        {"limit": 51},
        {"filters": {"region": ["서울시"]}},
        {"filters": {"category_std": ["농업"]}},
        {"filters": {"source": ["naver"]}},
        {"unknown": 1},
    ],
)
def test_router_invalid_request(api, payload):
    r = api(FakeRepo([])).post("/v1/search", json=payload)
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_REQUEST"


def test_router_other_company_404(api):
    r = api(FakeRepo([]), company=None).post("/v1/search", json={"company_id": 99})
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


def test_router_requires_token(client):
    assert client.post("/v1/search", json={}).status_code == 401
    assert client.get("/v1/search/filters").status_code == 401


def test_filters_endpoint(api):
    body = api(FakeRepo([])).get("/v1/search/filters").json()
    assert body["category_std"][0] == "자금" and len(body["category_std"]) == 9
    assert body["region"][0] == "전국" and len(body["region"]) == 18
    assert body["source"] == [
        {"value": "bizinfo", "label": "기업마당"},
        {"value": "kstartup", "label": "K-Startup"},
    ]


def test_search_filters_model_defaults():
    assert SearchFilters().open_only is True


# ---------- 분야 가산점 (SEARCH_SOFT_CATEGORY, 기본 켜짐) ----------


def _soft(on, category=("자금",), user=None, open_only=True):
    """공고 1은 창업·사업화(두 검색 1등), 공고 2는 자금(두 검색 2등)."""
    anns = [_ann(1), _ann(2) | {"category_std": "자금"}]
    repo = FakeRepo(anns, keyword_ids=[1, 2], vector_ids=[1, 2])
    out = _out(region=["경북"], category=list(category) if category else None, open_only=open_only)
    res = asyncio.run(
        run_search(
            repo,
            FakeLLM([out]),
            SearchRequest(query="농업", filters=SearchFilters(**(user or {}))),
            small_model="small",
            embedding_model="emb",
            soft_category=on,
            now=NOW,
        )
    )
    return repo, res


def test_soft_category_is_on_by_default():
    assert Settings.model_fields["SEARCH_SOFT_CATEGORY"].default is True


@pytest.mark.parametrize("on", [False, True])
def test_soft_category_setting_is_read(monkeypatch, on):
    monkeypatch.setattr(
        "search.service.get_settings", lambda: SimpleNamespace(SEARCH_SOFT_CATEGORY=on)
    )
    assert soft_category_on() is on


def test_soft_category_off_filters_as_before():
    repo, res = _soft(False)
    assert all(c[2].category_std == ["자금"] for c in repo.calls)
    assert res.interpreted.filters.category_std == ["자금"]
    assert [i.id for i in res.items] == [1, 2]  # 가산점 없음


def test_soft_category_on_boosts_without_filtering():
    repo, res = _soft(True, open_only=False)
    for call in repo.calls:
        assert call[2].category_std is None
        assert call[2].region == ["경북"] and call[2].open_only is False  # 다른 필터는 그대로
    assert res.interpreted.filters.category_std is None
    assert [i.id for i in res.items] == [2, 1]  # 분야가 다른 1도 빠지지 않는다


def test_soft_category_keeps_user_category_as_filter():
    repo, res = _soft(True, user={"category_std": ["기술개발"]})
    assert all(c[2].category_std == ["기술개발"] for c in repo.calls)
    assert [i.id for i in res.items] == [1, 2]


def test_soft_category_without_ai_category_changes_nothing():
    assert _soft(True, category=None)[1] == _soft(False, category=None)[1]


def test_category_bonus_does_not_beat_a_much_better_match():
    """분야만 맞고 한쪽 검색 뒤쪽에 있는 공고가 두 검색 1등을 넘지 못한다."""
    fused = rrf([1, *range(10, 40), 2], [1])
    out = fuse.boost_category(fused, {1: "인력", 2: "자금"}, {"자금"}, fuse.CATEGORY_BONUS)
    ids = [f.id for f in out]
    assert ids[0] == 1 and ids.index(2) < [f.id for f in fused].index(2)
    assert len(out) == len(fused)


@pytest.mark.parametrize("on", [False, True])
def test_router_passes_soft_category(api, on):
    repo = FakeRepo([_ann(1)], keyword_ids=[1])
    c = api(repo, llm=FakeLLM([_out(category=["자금"])]))
    c.app.dependency_overrides[soft_category_on] = lambda: on
    assert c.post("/v1/search", json={"query": "농업"}).status_code == 200
    assert repo.calls[0][2].category_std == (None if on else ["자금"])
