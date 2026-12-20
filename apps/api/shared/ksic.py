"""판정·추출·기업 입력이 함께 쓰는 표준값 (DATA_MODEL 부록 B·C, 6-8).

- KSIC 대분류 A~U, 17개 시도 표준명·시군구(shared/sigungu.py), 기업 규모
- 정해진 키 custom 8종과 값 형식
- 웹 선택지는 GET /v1/companies/options로 이 값을 받는다 (API_SPEC 7-2)
"""

from __future__ import annotations

from shared.sigungu import SIGUNGU

KSIC_SECTIONS: dict[str, str] = {
    "A": "농업, 임업 및 어업",
    "B": "광업",
    "C": "제조업",
    "D": "전기, 가스, 증기 및 공기 조절 공급업",
    "E": "수도, 하수 및 폐기물 처리, 원료 재생업",
    "F": "건설업",
    "G": "도매 및 소매업",
    "H": "운수 및 창고업",
    "I": "숙박 및 음식점업",
    "J": "정보통신업",
    "K": "금융 및 보험업",
    "L": "부동산업",
    "M": "전문, 과학 및 기술 서비스업",
    "N": "사업시설 관리, 사업 지원 및 임대 서비스업",
    "O": "공공 행정, 국방 및 사회보장 행정",
    "P": "교육 서비스업",
    "Q": "보건업 및 사회복지 서비스업",
    "R": "예술, 스포츠 및 여가관련 서비스업",
    "S": "협회 및 단체, 수리 및 기타 개인 서비스업",
    "T": "가구 내 고용활동 및 달리 분류되지 않은 자가소비 생산활동",
    "U": "국제 및 외국기관",
}

REGIONS: tuple[str, ...] = (
    "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종",
    "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주",
)  # fmt: skip
NATIONWIDE = "전국"

# 공고 원문 표기 → 표준명
_REGION_ALIASES: dict[str, str] = {
    "서울특별시": "서울", "서울시": "서울",
    "부산광역시": "부산", "부산시": "부산",
    "대구광역시": "대구", "대구시": "대구",
    "인천광역시": "인천", "인천시": "인천",
    "광주광역시": "광주", "광주시": "광주",
    "대전광역시": "대전", "대전시": "대전",
    "울산광역시": "울산", "울산시": "울산",
    "세종특별자치시": "세종", "세종시": "세종",
    "경기도": "경기",
    "강원도": "강원", "강원특별자치도": "강원",
    "충청북도": "충북",
    "충청남도": "충남",
    "전라북도": "전북", "전북특별자치도": "전북",
    "전라남도": "전남",
    "경상북도": "경북",
    "경상남도": "경남",
    "제주도": "제주", "제주특별자치도": "제주",
}  # fmt: skip


def normalize_region(name: str) -> str | None:
    """표준 시도명. 모르면 None. '전국'은 그대로 둔다."""
    n = name.strip().replace(" ", "")
    if n in REGIONS or n == NATIONWIDE:
        return n
    return _REGION_ALIASES.get(n)


# ---- 시군구까지 쓰는 지역 값: "시도" 또는 "시도 시군구" (DATA_MODEL 6-7, 부록 B) ----


def split_area(value: str) -> tuple[str, str | None]:
    """'경북 경주시' → ('경북', '경주시'), '서울' → ('서울', None). 정규화된 값에만 쓴다."""
    sido, _, sgg = value.strip().partition(" ")
    return sido, (sgg.strip() or None)


def _find_sigungu(sido: str, name: str) -> str | None:
    names = SIGUNGU.get(sido, ())
    if name in names:
        return name
    hits = [n for n in names if n[:-1] == name]  # '경주' → '경주시'
    return hits[0] if len(hits) == 1 else None


def normalize_area(text: str) -> str | None:
    """원문·입력 표기 → '시도' 또는 '시도 시군구' 표준값. 모르면 None. '전국'은 그대로.

    '경상북도 경주시' → '경북 경주시', '경주시' → '경북 경주시'(전국에서 하나일 때만),
    '경기도 수원시 장안구' → '경기 수원시'(일반구는 상위 시), '세종특별자치시' → '세종'.
    """
    parts = text.split()
    if not parts:
        return None
    sido = normalize_region(parts[0])
    if sido is None:
        if len(parts) != 1:
            return None
        hits = [(s, n) for s in SIGUNGU if (n := _find_sigungu(s, parts[0]))]
        return f"{hits[0][0]} {hits[0][1]}" if len(hits) == 1 else None
    if len(parts) == 1 or sido in (NATIONWIDE, "세종"):
        return sido
    sgg = _find_sigungu(sido, parts[1])
    return f"{sido} {sgg}" if sgg else None


def valid_sigungu(sido: str | None, sgg: str | None) -> bool:
    return sgg is None or (sido is not None and sgg in SIGUNGU.get(sido, ()))


SIGUNGU_COLUMNS = {"region_sigungu": "region", "founder_sigungu": "founder_region"}


def drop_invalid_sigungu(company: dict) -> dict:
    """DB에는 시군구 check가 없으므로, 시도와 맞지 않는 시군구는 판정에서 모름(None)으로 본다."""
    get = company.get
    bad = [c for c, s in SIGUNGU_COLUMNS.items() if not valid_sigungu(get(s), get(c))]
    return {**company, **dict.fromkeys(bad)} if bad else company


# 기업 규모 (DATA_MODEL 3-9 company_size). 해당하는 가장 작은 범주 하나를 저장한다.
# 조건은 범주 목록: 중소기업 = micro·small·medium, 소상공인 = micro, 중소·중견 = + midsize
COMPANY_SIZES: dict[str, str] = {
    "micro": "소상공인",
    "small": "소기업",
    "medium": "중기업",
    "midsize": "중견기업",
    "large": "대기업",
}


BUSINESS_STATUS = {"operating": "영업 중", "suspended": "휴업", "closed": "폐업"}

# 정해진 키 custom 8종 (DATA_MODEL 6-8). type: boolean / select / multi / number / tags
EXTRA_FIELDS: dict[str, dict] = {
    "business_type": {
        "label": "사업자 유형",
        "type": "select",
        "options": ["corporation", "individual"],
        "question": "법인사업자인가요, 개인사업자인가요?",
    },
    "tax_delinquent": {
        "label": "국세·지방세 체납 여부",
        "type": "boolean",
        "question": "국세·지방세 체납이 있나요?",
    },
    "participation_restricted": {
        "label": "정부지원사업 참여 제한 여부",
        "type": "boolean",
        "question": "정부지원사업 참여 제한(제재) 중인가요?",
    },
    "prior_support": {
        "label": "이전에 받은 정부지원사업",
        "type": "tags",
        "question": "이전에 받은 정부지원사업이 있나요? (사업명)",
    },
    "certifications": {
        "label": "보유 인증",
        "type": "multi",
        "options": ["venture", "innobiz", "mainbiz", "women", "social"],
        "question": "보유한 기업 인증을 골라 주세요.",
    },
    "founder_gender": {
        "label": "대표자 성별",
        "type": "select",
        "options": ["female", "male"],
        "question": "대표자 성별은 무엇인가요?",
    },
    "is_restart": {
        "label": "재창업 여부",
        "type": "boolean",
        "question": "재창업 기업인가요?",
    },
    "ip_count": {
        "label": "보유 지식재산권 수",
        "type": "number",
        "question": "보유한 지식재산권(특허·실용신안 등)은 몇 건인가요?",
    },
}
