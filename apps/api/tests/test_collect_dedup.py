"""두 출처 중복 연결 (FR-COL-04, TC-COL-05·06). 외부 API·DB 호출 없음."""

from collect.dedup import find_links, link_duplicates, normalize_title, title_similarity
from collect.runner import fixture_fetchers, run_collect
from tests.test_collect_runner import T1, T2, MemoryRepo


def _row(id_, source, title, end, dup=None, region=None):
    return {
        "id": id_,
        "source": source,
        "title": title,
        "apply_end": end,
        "duplicate_of": dup,
        "region": region,
    }


def test_normalize_title_drops_tags_years_and_boilerplate():
    t = "[경북] 2027년 「모두의 창업 프로젝트」 멘토기관 모집 공고"
    assert normalize_title(t) == "모두의 창업 프로젝트 멘토기관"


def test_tc_col_05_similar_title_same_deadline_links():
    rows = [
        _row(1, "bizinfo", "[서울] 2027년 모두의 창업 프로젝트 멘토기관 모집 공고", "2027-01-05"),
        _row(2, "kstartup", "2027년 「모두의 창업 프로젝트」 멘토기관 모집", "2027-01-05"),
    ]
    r = find_links(rows)
    assert [(c.kstartup_id, c.bizinfo_id) for c in r.linked] == [(2, 1)]
    assert r.linked[0].score >= 0.75


def test_tc_col_06_same_title_different_deadline_not_linked():
    rows = [
        _row(1, "bizinfo", "2027년 모두의 창업 프로젝트 멘토기관 모집 공고", "2027-01-05"),
        _row(2, "kstartup", "2027년 모두의 창업 프로젝트 멘토기관 모집 공고", "2027-01-06"),
    ]
    assert find_links(rows).linked == []


def test_different_announcement_same_deadline_not_linked():
    rows = [
        _row(1, "bizinfo", "2027년 경기도 수출바우처 지원사업 참여기업 모집", "2027-01-05"),
        _row(2, "kstartup", "2027년 청년창업사관학교 입교생 모집 공고", "2027-01-05"),
    ]
    r = find_links(rows)
    assert r.linked == [] and r.near_misses == []


def test_different_round_not_linked():
    """차수가 다르면(1차 vs 2차) 제목이 거의 같아도 다른 공고."""
    a = "2027년 창업도약패키지 1차 모집 공고"
    b = "2027년 창업도약패키지 2차 모집 공고"
    assert title_similarity(a, b) >= 0.75  # 정규화하면 같아 보이지만
    rows = [_row(1, "bizinfo", a, "2027-01-05"), _row(2, "kstartup", b, "2027-01-05")]
    assert find_links(rows).linked == []


def test_same_program_different_region_not_linked():
    """실제 수집 사례: 전국 사업을 지역 운영기관이 따로 올림. 마감일·제목이 비슷해도 지역이 다름."""
    k = "[종로여성인력개발센터] 2026년 청년일자리도약장려금 참여기업 모집 공고"
    b = "[충북] 2026년 청년일자리도약장려금 사업 참여기업 모집 공고"
    assert title_similarity(k, b) >= 0.75
    rows = [
        _row(1, "bizinfo", b, "2026-12-31", region=["충북"]),
        _row(2, "kstartup", k, "2026-12-31", region=["서울"]),
    ]
    assert find_links(rows).linked == []
    rows[0]["region"] = ["전국"]  # 한쪽이 전국이면 지역으로 막지 않음
    assert len(find_links(rows).linked) == 1


def test_ambiguous_two_bizinfo_candidates_not_linked():
    """기준을 넘는 기업마당 공고가 둘이고 점수가 비슷하면 묶지 않는다."""
    rows = [
        _row(1, "bizinfo", "[서울] 2027년 스마트공장 구축 지원사업 공고", "2027-01-05"),
        _row(2, "bizinfo", "[부산] 2027년 스마트공장 구축 지원사업 공고", "2027-01-05"),
        _row(3, "kstartup", "2027년 스마트공장 구축 지원사업", "2027-01-05"),
    ]
    r = find_links(rows)
    assert r.linked == []
    assert len(r.ambiguous) == 1


def test_missing_deadline_not_linked():
    rows = [
        _row(1, "bizinfo", "2027년 모두의 창업 프로젝트 멘토기관 모집", None),
        _row(2, "kstartup", "2027년 모두의 창업 프로젝트 멘토기관 모집", None),
    ]
    assert find_links(rows).linked == []


def test_existing_link_kept_and_rerun_is_idempotent():
    class Repo:
        def __init__(self):
            self.rows = [
                _row(1, "bizinfo", "2027년 모두의 창업 프로젝트 멘토기관 모집", "2027-01-05"),
                _row(2, "kstartup", "2027년 모두의 창업 프로젝트 멘토기관 모집", "2027-01-05"),
                _row(3, "kstartup", "전혀 다른 공고", "2027-01-05", dup=1),  # 사람이 고친 연결
            ]
            self.writes = []

        def dedup_rows(self):
            return [dict(r) for r in self.rows]

        def set_duplicate_of(self, k, b):
            self.writes.append((k, b))
            next(r for r in self.rows if r["id"] == k)["duplicate_of"] = b

    repo = Repo()
    first = link_duplicates(repo)
    second = link_duplicates(repo)
    assert repo.writes == [(2, 1)]
    assert len(first.linked) == 1 and second.linked == []
    assert second.already_linked == 2
    assert repo.rows[2]["duplicate_of"] == 1  # 기존 연결은 지우지 않음


def test_runner_links_fixture_pair_once():
    """저장된 실제 응답: 「모두의 창업 프로젝트」 멘토기관 공고가 두 출처에 같이 있다."""
    repo = MemoryRepo()
    out1 = run_collect(repo, fixture_fetchers(), now=T1)
    out2 = run_collect(repo, fixture_fetchers(), now=T2)
    assert out1["error"] is None and out2["error"] is None
    assert out1["duplicates_linked"] == 1
    assert out2["duplicates_linked"] == 0
    linked = [a for a in repo.anns.values() if a.get("duplicate_of")]
    assert len(linked) == 1 and linked[0]["source"] == "kstartup"
    target = repo.anns[linked[0]["duplicate_of"]]
    assert target["source"] == "bizinfo" and "모두의 창업 프로젝트" in target["title"]
