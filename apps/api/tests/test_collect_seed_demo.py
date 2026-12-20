"""시연 공고 128437: 시드로 넣은 뒤 수집을 다시 돌려도 분석 결과가 남는지 (E2E E3).

시드(supabase/seed.sql)의 128437은 실제 공고라 운영 수집에서 같은 (source, source_id)로
다시 들어온다. 분석 결과는 analyzed_hash == announcements.content_hash 일 때만 최신으로 본다
(analysis/router.py _is_fresh, eligibility/service.py stale). 수집기는 분석 테이블을 건드리지
않으므로 content_hash가 그대로이고 첨부 행 id가 유지되면 분석 캐시가 그대로 쓰인다.
"""

import copy
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from collect.normalize import normalize_bizinfo
from collect.runner import FIXTURES
from collect.store import content_hash, save
from tests.test_collect_runner import MemoryRepo

SEED = Path(__file__).resolve().parents[3] / "supabase" / "seed.sql"
DEMO_ID = "PBLN_000000000128437"
NOW = datetime(2026, 12, 26, 6, 0, tzinfo=UTC)


def _fixture_item() -> dict:
    data = json.loads((FIXTURES / "bizinfo-response.json").read_text(encoding="utf-8"))
    return next(it for it in data["response"]["body"]["items"]["item"] if it["pblancId"] == DEMO_ID)


def _seed_demo() -> tuple[str, str, list[tuple[str, int, str]]]:
    """seed.sql에서 시연 공고 행(문자열), content_hash, 첨부 (kind, seq, name)."""
    sql = SEED.read_text(encoding="utf-8")
    row = re.search(r"'bizinfo', '" + DEMO_ID + r"',(.*?)now\(\), now\(\)", sql, re.S)
    assert row, "seed.sql에 시연 공고 128437 행이 없습니다"
    hash_ = re.search(r"'([0-9a-f]{64})'", row.group(1))
    assert hash_, "시연 공고 content_hash는 실제 수집 값으로 계산한 64자리 해시여야 합니다"
    files = [
        (kind, int(seq), name.replace("''", "'"))
        for kind, seq, name in re.findall(
            r"\('" + DEMO_ID + r"', '(\w+)', (\d+), '((?:[^']|'')*)'", sql
        )
    ]
    return row.group(1), hash_.group(1), files


def _seeded_repo(hash_: str) -> tuple[MemoryRepo, int, dict]:
    """시드를 넣은 DB + 기령님 분석 캐시 1행을 흉내 낸다."""
    a = normalize_bizinfo(_fixture_item())
    repo = MemoryRepo()
    seeded = a.model_dump(mode="json", exclude={"files"}) | {"content_hash": hash_}
    ann_id = repo.insert(seeded, datetime(2026, 12, 20, tzinfo=UTC))
    for f in a.files:
        repo.insert_file(ann_id, f.model_copy(update={"source_url": "https://old-token"}))
    analysis = {
        "announcement_id": ann_id,
        "analyzed_hash": hash_,
        "source_file_ids": sorted(f["id"] for f in repo.files(ann_id)),
    }
    return repo, ann_id, analysis


def _fresh(repo: MemoryRepo, ann_id: int, analysis: dict) -> bool:
    return analysis["analyzed_hash"] == repo.anns[ann_id]["content_hash"]


def test_seed_demo_matches_collected_fields():
    """시드 값이 수집 정규화 결과와 같다 (해시에 들어가는 첨부 이름·순서 포함).

    문의처·신청 방법은 개인정보라 시드에서 가렸고, 해시는 실제 수집 값으로 계산해 넣었다.
    """
    row, _, files = _seed_demo()
    a = normalize_bizinfo(_fixture_item())
    assert files == [(f.kind, f.seq, f.name) for f in a.files]
    for value in (a.title, a.organization, a.ministry, a.category, a.target, a.summary):
        assert "'" + value.replace("'", "''") + "'" in row
    assert f"'{a.apply_start}', '{a.apply_end}', '{a.apply_period_text}'" in row


def test_recollect_same_content_keeps_analysis():
    """같은 내용으로 다시 수집 → unchanged, 해시·첨부 id 유지, 분석 캐시 최신 그대로."""
    a = normalize_bizinfo(_fixture_item())
    repo, ann_id, analysis = _seeded_repo(content_hash(a))
    file_ids = sorted(repo.file_rows)

    assert save(repo, a, NOW) == "unchanged"
    assert _fresh(repo, ann_id, analysis)
    assert sorted(repo.file_rows) == file_ids == analysis["source_file_ids"]
    # 다운로드 토큰만 새 값으로 바뀐다
    assert {f["source_url"] for f in repo.file_rows.values()} == {f.source_url for f in a.files}
    assert repo.anns[ann_id]["last_seen_at"] == NOW.isoformat()


def test_recollect_changed_content_marks_analysis_stale_but_keeps_file_ids():
    """내용이 바뀌면 updated → 분석 행은 지우지 않지만 해시가 달라 '다시 분석 필요'가 된다.

    첨부 이름이 같으면 행 id는 유지된다 (근거 file_id가 깨지지 않음).
    """
    item = copy.deepcopy(_fixture_item())
    repo, ann_id, analysis = _seeded_repo(content_hash(normalize_bizinfo(item)))
    file_ids = sorted(repo.file_rows)

    item["reqstBeginEndDe"] = "2026-12-11 ~ 2027-01-10"  # 기간 연장 공고
    assert save(repo, normalize_bizinfo(item), NOW) == "updated"
    assert not _fresh(repo, ann_id, analysis)
    assert sorted(repo.file_rows) == file_ids
