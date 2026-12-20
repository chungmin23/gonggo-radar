"""시연 공고 분석 캐시 내보내기·넣기 (PLAN D9 시연 데이터 캐시, E2E E3).

로컬(seed.sql)과 운영(수집)은 공고·첨부의 숫자 id가 다르다. source_id·(kind, seq)로 찾고
분석 안의 첨부 id를 그 환경 값으로 바꿔 넣는지 확인한다.
"""

import json

import pytest

from analysis.snapshot import SnapshotError, build_snapshot, plan_load

HASH = "e98fe4a4436825806b2070ee714e93dd221327faf7a860ce190597bf0d2c5a9e"
LOCAL_ANN = {
    "id": 1,
    "source": "bizinfo",
    "source_id": "PBLN_000000000128437",
    "title": "경주 창업특구",
    "content_hash": HASH,
}


def _file(fid, kind, seq, name, status="done", text="본문"):
    return {
        "id": fid,
        "parent_file_id": None,
        "kind": kind,
        "seq": seq,
        "name": name,
        "file_hash": f"h{fid}",
        "parse_status": status,
        "parsed_text": text if status == "done" else None,
        "doc_types": [{"type": "notice", "lines": [1, 2]}] if status == "done" else None,
    }


LOCAL_FILES = [
    _file(2, "notice", 0, "공고문.pdf"),
    _file(3, "file", 0, "신청서.hwpx"),
    _file(4, "file", 1, "포스터.pdf", status="failed"),
]


def _ev(file_id, line):
    return {"file_id": file_id, "page": None, "line": line, "quote": "인용"}


LOCAL_ANALYSIS = {
    "id": 7,
    "announcement_id": 1,
    "schema_version": "v1",
    "basic": {"status": "found", "value": {}, "evidence": [_ev(2, 3)]},
    "eligibility_rules": {
        "status": "found",
        "reference_date": {"type": "not_found", "value": None, "evidence": [_ev(2, 44)]},
        "root": {
            "op": "AND",
            "items": [
                {
                    "id": "r1",
                    "kind": "eligibility",
                    "field": "founder_age",
                    "evidence": [_ev(2, 9)],
                },
                {"id": "g1", "op": "OR", "rules": [{"id": "r2", "evidence": [_ev(3, 1)]}]},
            ],
        },
    },
    "preferences": None,
    "evaluation_criteria": {"status": "found", "value": [], "evidence": []},
    "template_sections": {"status": "found", "value": {}, "evidence": [_ev(3, 22)]},
    "template_source": "designated",
    "template_ref": "3",
    "blocked_reason": None,
    "required_documents": {"status": "found", "value": [], "evidence": []},
    "warnings": [{"code": "file_failed", "message": "포스터 스캔본", "file_ids": [4]}],
    "source_file_ids": [2, 3],
    "analyzed_hash": HASH,
    "models": {"extract": "gpt-6-luna"},
    "prompt_version": "analysis-v1.4",
    "job_id": 1,
    "analyzed_at": "2026-12-20T14:36:00+00:00",
}


def _ids_in(value):
    """분석 JSON 안의 모든 file_id·file_ids 값."""
    found = []
    if isinstance(value, list):
        for v in value:
            found += _ids_in(v)
    elif isinstance(value, dict):
        for k, v in value.items():
            if k == "file_id":
                found.append(v)
            elif k == "file_ids":
                found += v
            else:
                found += _ids_in(v)
    return found


def test_export_uses_keys_not_ids_and_survives_json():
    snap = json.loads(json.dumps(build_snapshot(LOCAL_ANN, LOCAL_FILES, LOCAL_ANALYSIS)))
    a = snap["analysis"]
    assert set(_ids_in(a)) == {"notice/0", "file/0", "file/1"}
    assert a["source_file_ids"] == ["notice/0", "file/0"]
    assert a["template_ref"] == "file/0"
    assert not {"id", "announcement_id", "job_id", "analyzed_hash"} & set(a)
    assert [f["key"] for f in snap["files"]] == ["file/0", "file/1", "notice/0"]
    assert snap["content_hash"] == HASH


def test_load_maps_to_target_environment_ids():
    """운영처럼 공고 id·첨부 id가 전혀 다른 환경에 넣는다."""
    snap = build_snapshot(LOCAL_ANN, LOCAL_FILES, LOCAL_ANALYSIS)
    prod_ann = {**LOCAL_ANN, "id": 913}
    prod_files = [
        {**_file(5003, "file", 0, "신청서.hwpx", status="pending"), "parsed_text": None},
        {**_file(5001, "notice", 0, "공고문.pdf", status="pending"), "parsed_text": None},
        _file(5004, "file", 1, "포스터.pdf", status="pending"),
    ]
    updates, row = plan_load(snap, prod_ann, prod_files)

    fixed = dict(updates)
    assert fixed[5001]["parse_status"] == "done" and fixed[5001]["parsed_text"] == "본문"
    assert fixed[5004]["parse_status"] == "failed"
    assert row["announcement_id"] == 913 and row["job_id"] is None
    assert row["analyzed_hash"] == HASH  # 화면에서 '최신'
    assert row["source_file_ids"] == [5001, 5003]
    assert row["template_ref"] == "5003"
    assert row["warnings"][0]["file_ids"] == [5004]
    assert set(_ids_in(row)) == {5001, 5003, 5004}
    # 첨부 id 말고는 그대로
    assert row["eligibility_rules"]["root"]["items"][1]["rules"][0]["id"] == "r2"
    assert row["prompt_version"] == "analysis-v1.4"


def test_load_refuses_when_announcement_changed():
    """기업마당이 공고를 고치면 content_hash가 바뀌어 캐시가 맞지 않는다 → 다시 분석."""
    snap = build_snapshot(LOCAL_ANN, LOCAL_FILES, LOCAL_ANALYSIS)
    with pytest.raises(SnapshotError, match="바뀌었습니다"):
        plan_load(snap, {**LOCAL_ANN, "content_hash": "0" * 64}, LOCAL_FILES)


def test_load_refuses_missing_announcement_or_file():
    snap = build_snapshot(LOCAL_ANN, LOCAL_FILES, LOCAL_ANALYSIS)
    with pytest.raises(SnapshotError, match="먼저 수집"):
        plan_load(snap, None, [])
    renamed = [LOCAL_FILES[0], LOCAL_FILES[1], {**LOCAL_FILES[2], "name": "다른 포스터.pdf"}]
    with pytest.raises(SnapshotError, match="file/1"):
        plan_load(snap, LOCAL_ANN, renamed)


def test_export_refuses_stale_analysis_or_unknown_file():
    with pytest.raises(SnapshotError, match="stale"):
        build_snapshot(LOCAL_ANN, LOCAL_FILES, {**LOCAL_ANALYSIS, "analyzed_hash": "x"})
    with pytest.raises(SnapshotError, match="99"):
        build_snapshot(LOCAL_ANN, LOCAL_FILES, {**LOCAL_ANALYSIS, "source_file_ids": [2, 99]})


def test_export_masks_contacts_without_shifting_lines():
    """커밋되는 파일: 전화·이메일은 fixtures와 같이 가리고, 근거 줄 번호가 맞게 줄 수는 그대로."""
    text = "접수: godo1539@naver.com\n문의 070-8806-9213\n전화번호 054\n123-4567 (줄 나뉨)"
    files = [{**LOCAL_FILES[0], "parsed_text": text}, *LOCAL_FILES[1:]]
    basic = {"status": "found", "value": {"apply_method": "godo1539@naver.com 이메일 접수"}}
    snap = build_snapshot(LOCAL_ANN, files, {**LOCAL_ANALYSIS, "basic": basic})
    masked = next(f for f in snap["files"] if f["key"] == "notice/0")["parsed_text"]
    assert masked == "접수: [이메일]\n문의 [전화]\n전화번호 054\n123-4567 (줄 나뉨)"
    assert snap["analysis"]["basic"]["value"]["apply_method"] == "[이메일] 이메일 접수"
