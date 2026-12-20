"""공고 임베딩 (FR-COL-08, NFR-COL-08, TC-COL-04·13). OpenAI는 가짜로 바꿔 키 없이 돈다."""

import asyncio
import copy

from collect.embed import MAX_CHARS, embed_pending, embed_text
from collect.runner import fixture_fetchers, run_collect
from tests.test_collect_runner import T1, T2, MemoryRepo

MODEL = "text-embedding-3-small"


class FakeEmbedder:
    def __init__(self, fail_times=0, bad_text=None):
        self.calls: list[int] = []
        self.fail_times = fail_times
        self.bad_text = bad_text

    async def __call__(self, texts):
        self.calls.append(len(texts))
        if self.fail_times > 0:
            self.fail_times -= 1
            raise RuntimeError("일시 오류")
        if self.bad_text and any(self.bad_text in t for t in texts):
            raise RuntimeError("입력 거부")
        return [[float(len(t))] + [0.0] * 1535 for t in texts]


def _run(repo, embedder, fetchers=None, now=T1):
    return run_collect(
        repo, fetchers or fixture_fetchers(), now=now, embedder=embedder, embedding_model=MODEL
    )


def test_embed_text_uses_hashed_fields_and_is_capped():
    a = {
        "title": "제목",
        "organization": "기관",
        "ministry": "부처",
        "category": "창업",
        "region": ["경북"],
        "target": "청년",
        "summary": "요약 " * 5000,
        "category_std": "창업·사업화",  # 해시에 없는 칸은 넣지 않음
    }
    text = embed_text(a)
    assert text.startswith("제목\n기관: 기관 / 부처\n분야: 창업\n지역: 경북\n대상: 청년\n요약")
    assert "창업·사업화" not in text
    assert len(text) == MAX_CHARS


def test_first_run_embeds_all_second_run_calls_nothing():
    repo, fake = MemoryRepo(), FakeEmbedder()
    out1 = _run(repo, fake)
    n = len(repo.anns)
    assert out1["embedded"] == n == len(repo.embeddings)
    assert fake.calls == [100] * (n // 100) + ([n % 100] if n % 100 else [])
    fake.calls.clear()
    out2 = _run(repo, fake, now=T2)
    assert out2["embedded"] == 0 and fake.calls == []  # NFR-COL-08: 바뀐 공고만


def test_tc_col_04_content_change_reembeds_only_that_one():
    repo, fake = MemoryRepo(), FakeEmbedder()
    _run(repo, fake)
    fixtures = fixture_fetchers()
    items = list(fixtures["bizinfo"]())
    changed = copy.deepcopy(items)
    changed[0]["bsnsSumryCn"] = "요약이 바뀌었습니다"
    fake.calls.clear()
    out = _run(repo, fake, {"bizinfo": lambda: changed, "kstartup": fixtures["kstartup"]}, T2)
    assert out["embedded"] == 1 and fake.calls == [1]
    aid = next(i for i, a in repo.anns.items() if a["source_id"] == items[0]["pblancId"])
    assert repo.embeddings[(aid, MODEL)]["source_hash"] == repo.anns[aid]["content_hash"]


def test_batch_failure_retries_once():
    repo, fake = MemoryRepo(), FakeEmbedder(fail_times=1)
    out = _run(repo, fake)
    assert out["embedded"] == len(repo.anns) and out["error"] is None
    assert fake.calls[0] == fake.calls[1] == 100  # 첫 배치 실패 → 같은 배치 다시


def test_tc_col_13_one_bad_item_does_not_stop_others_and_is_retried_next_run():
    repo = MemoryRepo()
    bad_title = list(fixture_fetchers()["bizinfo"]())[3]["pblancNm"]
    out = _run(repo, FakeEmbedder(bad_text=bad_title))
    assert out["embedded"] == len(repo.anns) - 1
    assert "embed: 1건 실패" in out["error"]
    assert out["embed"].failed_ids and len(out["embed"].failed_ids) == 1
    retry = FakeEmbedder()
    out2 = _run(repo, retry, now=T2)
    assert out2["embedded"] == 1 and retry.calls == [1]


def test_no_embedder_skips_embedding():
    repo = MemoryRepo()
    out = run_collect(repo, fixture_fetchers(), now=T1)
    assert out["embedded"] == 0 and repo.embeddings == {}


def test_embed_pending_with_small_batch():
    repo, fake = MemoryRepo(), FakeEmbedder()
    run_collect(repo, fixture_fetchers(), now=T1)
    r = asyncio.run(embed_pending(repo, fake, MODEL, batch_size=50))
    assert r.targets == r.embedded == len(repo.anns)
    assert max(fake.calls) == 50
