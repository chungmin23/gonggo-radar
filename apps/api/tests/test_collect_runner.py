"""수집 실행 오프라인 테스트 (TC-COL-03·04, NFR-COL-03·05). 외부 API·DB 호출 없음."""

import copy
import json
from datetime import UTC, datetime
from itertools import count

import pytest

from collect.normalize import normalize_bizinfo
from collect.runner import FIXTURES, fixture_fetchers, run_collect
from collect.store import RunAlreadyRunning, content_hash


class MemoryRepo:
    """CollectRepo 메모리 구현. 테이블 3개를 dict로 흉내 낸다."""

    def __init__(self):
        self.ids = count(1)
        self.runs: dict[int, dict] = {}
        self.anns: dict[int, dict] = {}
        self.file_rows: dict[int, dict] = {}
        self.embeddings: dict[tuple[int, str], dict] = {}

    def start_run(self, trigger):
        if any(r["status"] == "running" for r in self.runs.values()):
            raise RunAlreadyRunning()
        rid = next(self.ids)
        self.runs[rid] = {"trigger": trigger, "status": "running"}
        return rid

    def finish_run(self, run_id, values):
        self.runs[run_id].update(values)

    def find(self, source, source_id):
        for i, a in self.anns.items():
            if (a["source"], a["source_id"]) == (source, source_id):
                return {"id": i, "content_hash": a["content_hash"]}
        return None

    def insert(self, row, now):
        aid = next(self.ids)
        self.anns[aid] = row | {"first_seen_at": now.isoformat(), "last_seen_at": now.isoformat()}
        return aid

    def update(self, ann_id, values):
        self.anns[ann_id].update(values)

    def files(self, ann_id):
        return [{"id": i, **f} for i, f in self.file_rows.items() if f["announcement_id"] == ann_id]

    def insert_file(self, ann_id, f):
        self.file_rows[next(self.ids)] = {"announcement_id": ann_id, **f.model_dump()}

    def update_file(self, file_id, values):
        self.file_rows[file_id].update(values)

    def delete_file(self, file_id):
        del self.file_rows[file_id]

    # 중복 연결·임베딩 (collect/dedup.py, collect/embed.py)
    def dedup_rows(self):
        return [{"id": i, **a} for i, a in self.anns.items()]

    def set_duplicate_of(self, kstartup_id, bizinfo_id):
        self.anns[kstartup_id]["duplicate_of"] = bizinfo_id

    def embed_rows(self):
        return [{"id": i, "hashtags": a["raw"].get("hashtags"), **a} for i, a in self.anns.items()]

    def embedding_hashes(self, model):
        return {aid: e["source_hash"] for (aid, m), e in self.embeddings.items() if m == model}

    def upsert_embeddings(self, rows):
        for r in rows:
            self.embeddings[(r["announcement_id"], r["model"])] = r


T1 = datetime(2026, 12, 19, 6, 0, tzinfo=UTC)
T2 = datetime(2026, 12, 20, 6, 0, tzinfo=UTC)


def _counts(out, source):
    return {k: out["source_counts"][source][k] for k in ("inserted", "updated", "unchanged")}


def test_tc_col_03_same_response_twice_is_idempotent():
    """TC-COL-03: 같은 응답으로 2회 → 행 수 동일, 두 번째 실행 신규·변경 0."""
    repo = MemoryRepo()
    first = run_collect(repo, fixture_fetchers(), trigger="schedule", now=T1)
    n_ann, n_files = len(repo.anns), len(repo.file_rows)
    second = run_collect(repo, fixture_fetchers(), trigger="schedule", now=T2)

    assert first["status"] == second["status"] == "done"
    assert _counts(first, "bizinfo") == {"inserted": 100, "updated": 0, "unchanged": 0}
    assert _counts(first, "kstartup") == {"inserted": 100, "updated": 0, "unchanged": 0}
    for s in ("bizinfo", "kstartup"):
        assert _counts(second, s) == {"inserted": 0, "updated": 0, "unchanged": 100}
    assert (len(repo.anns), len(repo.file_rows)) == (n_ann, n_files) == (200, n_files)
    assert n_files > 0
    a = next(iter(repo.anns.values()))
    assert a["first_seen_at"] == T1.isoformat() and a["last_seen_at"] == T2.isoformat()
    assert repo.runs[second["run_id"]]["source_counts"]["bizinfo"]["fetched"] == 100


def _one_item():
    data = json.loads((FIXTURES / "bizinfo-response.json").read_text(encoding="utf-8"))
    return next(it for it in data["response"]["body"]["items"]["item"] if it.get("fileNm"))


def test_tc_col_04_token_change_only_updates_urls():
    """TC-COL-04 ①: 첨부 URL 토큰만 변경 → 변경 아님, URL만 갱신."""
    item = _one_item()
    changed = copy.deepcopy(item)
    changed["flpthNm"] = changed["flpthNm"].replace("downloadToken=REDACTED", "downloadToken=NEW")
    changed["printFlpthNm"] = changed["printFlpthNm"].replace("REDACTED", "NEW")
    assert content_hash(normalize_bizinfo(item)) == content_hash(normalize_bizinfo(changed))

    repo = MemoryRepo()
    run_collect(repo, {"bizinfo": lambda: [item]}, now=T1)
    hash_before = next(iter(repo.anns.values()))["content_hash"]
    out = run_collect(repo, {"bizinfo": lambda: [changed]}, now=T2)

    assert _counts(out, "bizinfo") == {"inserted": 0, "updated": 0, "unchanged": 1}
    assert next(iter(repo.anns.values()))["content_hash"] == hash_before
    urls = [f["source_url"] for f in repo.file_rows.values()]
    assert urls and all("NEW" in u for u in urls)


def test_tc_col_04_summary_change_updates_hash():
    """TC-COL-04 ②: 요약 변경 → content_hash 변경 (임베딩 대상 = source_hash ≠ content_hash)."""
    item = _one_item()
    changed = copy.deepcopy(item) | {"bsnsSumryCn": "<p>요약이 바뀌었습니다</p>"}

    repo = MemoryRepo()
    run_collect(repo, {"bizinfo": lambda: [item]}, now=T1)
    (ann,) = repo.anns.values()
    hash_before, files_before = ann["content_hash"], dict(repo.file_rows)
    out = run_collect(repo, {"bizinfo": lambda: [changed]}, now=T2)

    assert _counts(out, "bizinfo") == {"inserted": 0, "updated": 1, "unchanged": 0}
    assert ann["content_hash"] != hash_before
    assert ann["summary"] == "요약이 바뀌었습니다"
    assert repo.file_rows.keys() == files_before.keys()  # 첨부 이름이 같으면 행 유지


def test_attachment_renamed_or_removed_resyncs_files():
    item = _one_item() | {"fileNm": "a.hwp@b.pdf", "flpthNm": "u1@u2"}
    repo = MemoryRepo()
    run_collect(repo, {"bizinfo": lambda: [item]}, now=T1)
    run_collect(repo, {"bizinfo": lambda: [item | {"fileNm": "a2.hwp", "flpthNm": "v1"}]}, now=T2)
    files = sorted((f["kind"], f["seq"], f["name"]) for f in repo.file_rows.values())
    assert [f for f in files if f[0] == "file"] == [("file", 0, "a2.hwp")]


def test_one_source_failure_keeps_other_source():
    """NFR-COL-03: 한 출처 실패해도 다른 출처는 저장."""

    def broken():
        raise TimeoutError("HTTP timeout after 3 retries")

    repo = MemoryRepo()
    out = run_collect(repo, {"bizinfo": broken, "kstartup": fixture_fetchers()["kstartup"]})
    assert out["status"] == "done"
    assert out["source_counts"]["bizinfo"]["error"].startswith("TimeoutError")
    assert out["source_counts"]["kstartup"]["inserted"] == 100


def test_bad_item_is_skipped():
    good = _one_item()
    out = run_collect(MemoryRepo(), {"bizinfo": lambda: [{"pblancId": "X"}, good]})
    assert out["source_counts"]["bizinfo"] == {
        "fetched": 2, "inserted": 1, "updated": 0, "unchanged": 0, "skipped": 1, "error": None,
    }  # fmt: skip


def test_second_run_while_running_is_blocked():
    """NFR-COL-05: 실행 중이면 새 실행을 막는다."""
    repo = MemoryRepo()
    repo.start_run("schedule")
    with pytest.raises(RunAlreadyRunning):
        run_collect(repo, fixture_fetchers())
