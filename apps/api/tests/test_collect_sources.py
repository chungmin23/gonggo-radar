"""실제 API 페이지 순회 오프라인 테스트 (FR-COL-01, NFR-COL-02·03, TC-COL-07). 외부 호출 없음."""

import httpx
import pytest

from collect import sources
from collect.runner import run_collect
from collect.sources import SourceError, bizinfo_pages, kstartup_pages, live_fetchers
from tests.test_collect_runner import MemoryRepo

KEY = "abc+/="


def _biz_page(ids, total):
    item = [{"pblancId": i} for i in ids]
    return {
        "response": {
            "header": {"resultCode": "00", "resultMsg": "NORMAL_SERVICE"},
            "body": {"items": {"item": item}, "totalCount": total},
        }
    }


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def _no_sleep(_):
    pass


def test_bizinfo_pages_until_total_count():
    calls = []

    def handler(req):
        calls.append(req.url.params)
        page = int(req.url.params["pageNo"])
        return httpx.Response(
            200, json=_biz_page([f"P{page}-{n}" for n in range(100 if page < 3 else 50)], 250)
        )

    items = list(bizinfo_pages(_client(handler), KEY, sleep=_no_sleep))
    assert len(items) == 250
    assert [c["pageNo"] for c in calls] == ["1", "2", "3"]
    assert calls[0]["serviceKey"] == KEY and calls[0]["numOfRows"] == "100"


def test_bizinfo_single_item_object_and_max_pages():
    def handler(req):
        body = _biz_page([], 500)
        body["response"]["body"]["items"]["item"] = {"pblancId": "ONLY"}
        return httpx.Response(200, json=body)

    assert (
        list(bizinfo_pages(_client(handler), KEY, max_pages=2, sleep=_no_sleep))
        == [{"pblancId": "ONLY"}] * 2
    )


def test_bizinfo_result_code_error():
    def handler(req):
        return httpx.Response(
            200,
            json={
                "response": {
                    "header": {"resultCode": "30", "resultMsg": "SERVICE_KEY_IS_NOT_REGISTERED"}
                }
            },
        )

    with pytest.raises(SourceError, match="resultCode=30"):
        list(bizinfo_pages(_client(handler), KEY, sleep=_no_sleep))


def test_kstartup_stops_at_match_count_not_total_count():
    pages = []

    def handler(req):
        page = int(req.url.params["page"])
        pages.append(page)
        assert req.url.params["cond[rcrt_prgs_yn::EQ]"] == "Y"
        n = 100 if page == 1 else 16
        return httpx.Response(
            200,
            json={
                "data": [{"pbanc_sn": page * 1000 + i} for i in range(n)],
                "matchCount": 116,
                "totalCount": 30766,
            },
        )

    assert len(list(kstartup_pages(_client(handler), KEY, sleep=_no_sleep))) == 116
    assert pages == [1, 2]


def test_retries_5xx_then_succeeds():
    attempts = []

    def handler(req):
        attempts.append(1)
        return (
            httpx.Response(503)
            if len(attempts) < 3
            else httpx.Response(200, json={"data": [], "matchCount": 0})
        )

    waits = []
    assert list(kstartup_pages(_client(handler), KEY, sleep=waits.append)) == []
    assert waits == [1.0, 2.0]


def test_auth_error_xml_masks_key():
    def handler(req):
        return httpx.Response(
            401,
            text=f"<OpenAPI_ServiceResponse>KEY {KEY} not registered</OpenAPI_ServiceResponse>",
        )

    with pytest.raises(SourceError) as e:
        list(kstartup_pages(_client(handler), KEY, sleep=_no_sleep))
    assert KEY not in str(e.value) and "<KEY>" in str(e.value)


def test_tc_col_07_one_source_fails_other_saved(monkeypatch):
    """TC-COL-07: K-Startup이 3회 연속 500 → 기업마당은 저장, kstartup.error 기록."""
    monkeypatch.setattr(sources.time, "sleep", _no_sleep)
    biz = {
        "pblancId": "PBLN_1",
        "pblancNm": "테스트 공고",
        "pblancUrl": "https://www.bizinfo.go.kr/x",
        "reqstBeginEndDe": "2026-12-01 ~ 2026-12-31",
        "pldirSportRealmLclasCodeNm": "기술",
    }

    def handler(req):
        if "bizinfo" in str(req.url):
            body = _biz_page([], 1)
            body["response"]["body"]["items"]["item"] = [biz]
            return httpx.Response(200, json=body)
        return httpx.Response(500)

    repo = MemoryRepo()
    out = run_collect(repo, live_fetchers(_client(handler), KEY))
    assert out["status"] == "done"
    assert out["source_counts"]["bizinfo"]["inserted"] == 1
    assert "3회 시도 실패" in out["source_counts"]["kstartup"]["error"]
