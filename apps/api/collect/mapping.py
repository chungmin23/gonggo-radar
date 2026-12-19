"""분야·지역 매핑 (DATA_MODEL 부록 A·B, FR-COL-06·FR-SRC-01).

이 표를 바꾸면 전체 공고의 category_std·region을 다시 계산한다 (content_hash에는 넣지 않음).
"""

from schemas.announcement import CategoryStd

# 부록 A. 매핑표에 없는 값은 "기타"
CATEGORY_BIZINFO: dict[str, CategoryStd] = {
    "금융": "자금",
    "기술": "기술개발",
    "창업": "창업·사업화",
    "인력": "인력",
    "수출": "수출·글로벌",
    "내수": "판로·내수",
    "경영": "경영·컨설팅·교육",
    "기타": "기타",
}
CATEGORY_KSTARTUP: dict[str, CategoryStd] = {
    "융자": "자금",
    "융자ㆍ보증": "자금",  # 실제 응답 표기 (2026-12-19)
    "기술개발(R&D)": "기술개발",
    "사업화": "창업·사업화",
    "인력": "인력",
    "글로벌": "수출·글로벌",
    "판로ㆍ해외진출": "판로·내수",
    "멘토링ㆍ컨설팅ㆍ교육": "경영·컨설팅·교육",
    "창업교육": "경영·컨설팅·교육",
    "시설ㆍ공간ㆍ보육": "시설·공간",
    "행사ㆍ네트워크": "기타",
}

# 부록 B. 17개 시도 표준 이름 (순서 = 저장 순서)
SIDO: tuple[str, ...] = (
    "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기",
    "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주",
)  # fmt: skip
# 합친 표기·정식 명칭 → 표준 이름. 정식 명칭은 2026-12-19 실제 응답에서 확인 (eval/region-check.md)
SIDO_ALIASES: dict[str, tuple[str, ...]] = {
    "전남광주": ("전남", "광주"),
    "전남광주통합특별시": ("전남", "광주"),
    "서울특별시": ("서울",),
    "부산광역시": ("부산",),
    "대구광역시": ("대구",),
    "인천광역시": ("인천",),
    "광주광역시": ("광주",),
    "대전광역시": ("대전",),
    "울산광역시": ("울산",),
    "세종특별자치시": ("세종",),
    "경기도": ("경기",),
    "강원특별자치도": ("강원",),
    "강원도": ("강원",),
    "충청북도": ("충북",),
    "충청남도": ("충남",),
    "전북특별자치도": ("전북",),
    "전라북도": ("전북",),
    "전라남도": ("전남",),
    "경상북도": ("경북",),
    "경상남도": ("경남",),
    "제주특별자치도": ("제주",),
}
NATIONWIDE = "전국"


def category_std(source: str, value: str | None) -> CategoryStd:
    table = CATEGORY_BIZINFO if source == "bizinfo" else CATEGORY_KSTARTUP
    return table.get((value or "").strip(), "기타")


def _standardize(names: list[str]) -> list[str] | None:
    found: set[str] = set()
    nationwide = False
    for name in names:
        name = name.strip()
        if name == NATIONWIDE:
            nationwide = True
        elif name in SIDO:
            found.add(name)
        else:
            found.update(SIDO_ALIASES.get(name, ()))
    if nationwide or found >= set(SIDO):
        return [NATIONWIDE]
    return [s for s in SIDO if s in found] or None


def region_from_hashtags(hashtags: str | None) -> list[str] | None:
    """기업마당 hashtags: 쉼표로 나눈 값 중 시도명만. 17개 모두면 {전국}, 없으면 None."""
    return _standardize((hashtags or "").split(","))


def region_from_kstartup(supt_regin: str | None) -> list[str] | None:
    """K-Startup supt_regin: 그대로 사용(`전국` 포함). 쉼표로 여러 개가 와도 처리."""
    return _standardize((supt_regin or "").split(","))
