# ruff: noqa: E501  (보고서 마크다운 템플릿 줄은 길이 제한 제외)
"""실제 수집 응답의 지역(region)·분야(category) 값 점검 → eval/region-check.md (FR-SRC-01, DATA_MODEL 부록 A·B).

사용법 (저장소 루트에서):
    apps/api/.venv/Scripts/python eval/region_check.py

입력은 apps/api/tests/fixtures/ 의 실제 응답(fetch_fixtures.py로 받은 것)만 쓴다. 외부 호출 없음.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "apps" / "api" / "tests" / "fixtures"
OUT = ROOT / "eval" / "region-check.md"
MANUAL_MARK = "## pg_trgm 한글 확인"

SIDO = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기",
        "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]
# 부록 B 규칙에 적힌 합친 표기
COMBINED = {"전남광주": ["전남", "광주"]}
# 부록 B에 없는 정식 명칭 표기 (실제 응답에서 발견)
FULL_NAMES = {
    "서울특별시": ["서울"], "부산광역시": ["부산"], "대구광역시": ["대구"], "인천광역시": ["인천"],
    "광주광역시": ["광주"], "대전광역시": ["대전"], "울산광역시": ["울산"],
    "세종특별자치시": ["세종"], "경기도": ["경기"], "강원특별자치도": ["강원"], "강원도": ["강원"],
    "충청북도": ["충북"], "충청남도": ["충남"], "전북특별자치도": ["전북"], "전라북도": ["전북"],
    "전라남도": ["전남"], "경상북도": ["경북"], "경상남도": ["경남"], "제주특별자치도": ["제주"],
    "전남광주통합특별시": ["전남", "광주"],
}
# 부록 A 매핑표 (초안)
MAP_BIZINFO = {"금융", "기술", "창업", "인력", "수출", "내수", "경영", "기타"}
MAP_KSTARTUP = {"융자", "기술개발(R&D)", "사업화", "인력", "글로벌", "판로ㆍ해외진출",
                "멘토링ㆍ컨설팅ㆍ교육", "시설ㆍ공간ㆍ보육", "행사ㆍ네트워크"}


def _load(name: str) -> dict:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def bizinfo_region(hashtags: str | None, *, full_names: bool) -> list[str]:
    found: list[str] = []
    for tag in (hashtags or "").split(","):
        tag = tag.strip()
        names = [tag] if tag in SIDO else COMBINED.get(tag, [])
        if full_names and not names:
            names = FULL_NAMES.get(tag, [])
        found += [n for n in names if n not in found]
    return ["전국"] if set(SIDO) <= set(found) else found


def pct(n: int, total: int) -> str:
    return f"{n}/{total} ({n / total:.0%})"


def main() -> None:
    biz = _load("bizinfo-response.json")
    bi = biz["response"]["body"]["items"]["item"]
    ks = _load("kstartup-response.json")
    ki = ks["data"]

    strict = [bizinfo_region(it.get("hashtags"), full_names=False) for it in bi]
    loose = [bizinfo_region(it.get("hashtags"), full_names=True) for it in bi]
    null_strict = sum(1 for r in strict if not r)
    null_loose = sum(1 for r in loose if not r)
    nation = sum(1 for r in strict if r == ["전국"])
    # 매핑 코드와 별개로 원본 해시태그만 센다: 시도명(짧은·합친·정식)도 '전국' 글자도 없는 공고
    region_words = set(SIDO) | set(COMBINED) | set(FULL_NAMES) | {"전국"}
    raw_tags = [{x.strip() for x in (it.get("hashtags") or "").split(",")} for it in bi]
    raw_none = sum(1 for tags in raw_tags if not tags & region_words)
    raw_nation_word = sum(1 for tags in raw_tags if "전국" in tags)
    sido_count = Counter(len(r) if r != ["전국"] else 17 for r in strict)
    partial = [(it, r) for it, r in zip(bi, strict, strict=True) if 3 <= len(r) < 17 and r != ["전국"]]
    rescued = [it for it, s, lo in zip(bi, strict, loose, strict=True) if not s and lo]
    full_seen = Counter(
        t.strip() for it in bi for t in (it.get("hashtags") or "").split(",")
        if t.strip() in FULL_NAMES
    )
    ks_region = Counter(it.get("supt_regin") or "(빈 값)" for it in ki)
    ks_odd = {k: v for k, v in ks_region.items() if k not in SIDO and k != "전국"}
    local = [(FULL_NAMES[it.get("jrsdInsttNm") or ""], r)
             for it, r in zip(bi, loose, strict=True) if (it.get("jrsdInsttNm") or "") in FULL_NAMES]
    local_total = len(local)
    local_bad = sum(1 for exp, r in local if r == ["전국"] or not set(exp) & set(r))
    biz_cat = Counter(it.get("pldirSportRealmLclasCodeNm") or "(빈 값)" for it in bi)
    ks_cat = Counter(it.get("supt_biz_clsfc") or "(빈 값)" for it in ki)

    def cat_table(counter: Counter, mapped: set[str]) -> str:
        rows = [f"| {k} | {v} | {'✅' if k in mapped else '❗ 매핑표에 없음 → 지금은 `기타`'} |"
                for k, v in counter.most_common()]
        return "| 값 | 건수 | 부록 A |\n|---|---|---|\n" + "\n".join(rows)

    md = f"""# 실제 수집 응답 지역·분야 점검 (FR-SRC-01, DATA_MODEL 부록 A·B)

- 기준: 2026-12-19 수집한 1페이지씩 — 기업마당 {len(bi)}건(전체 `totalCount` {biz['response']['body'].get('totalCount')}), K-Startup 모집 중 {len(ki)}건(`matchCount` {ks.get('matchCount')})
- 원본: `apps/api/tests/fixtures/*-response.json` · 다시 만들기: `apps/api/.venv/Scripts/python eval/region_check.py`

## 1. 지역 (`region`)

| 항목 | 값 |
|---|---|
| 기업마당 `region` 빈칸 (부록 B 규칙 그대로) | **{pct(null_strict, len(bi))}** |
| 기업마당 `region` 빈칸 (정식 명칭 `경상남도` 등도 인정 시) | **{pct(null_loose, len(bi))}** |
| 기업마당 17개 시도 전부 → `{{전국}}` | {pct(nation, len(bi))} |
| (검산) 원본 해시태그에 시도명도 `전국`도 없는 공고 | **{pct(raw_none, len(bi))}** |
| (검산) 원본 해시태그에 `전국` 글자가 있는 공고 | {pct(raw_nation_word, len(bi))} |
| (검산) 공고별 시도 개수 | {", ".join(f"{k}개 {v}건" for k, v in sorted(sido_count.items()))} |
| K-Startup `supt_regin` 빈칸 | {pct(ks_region.get('(빈 값)', 0), len(ki))} |
| K-Startup 표준 시도명이 아닌 값 | {', '.join(f'{k} {v}' for k, v in ks_odd.items()) or '없음'} |

- **기업마당 해시태그에 정식 명칭이 섞여 나옵니다**: {', '.join(f'`{k}` {v}' for k, v in full_seen.most_common())}.
  이번 표본에서는 같은 공고에 짧은 이름도 함께 있어 규칙 그대로여도 빈칸이 {len(rescued)}건입니다.
  짧은 이름 없이 정식 명칭만 오는 공고에 대비해 **정식 명칭→짧은 이름 변환을 부록 B에 추가 제안** (`collect/mapping.py`에 반영).
- 빈칸 0%는 채운 값이 아닙니다. 기업마당은 `전국`을 해시태그로 주지 않고 17개 시도를 모두 나열하므로,
  `{{전국}}`은 17개가 모두 있을 때만 붙고, 시도가 하나도 없으면 null로 둡니다 (`collect/mapping.py`도 같은 규칙).
""" + "".join(
        f"- 시도 {len(r)}개 공고(전국 아님, 목록 그대로 저장): `{it['pblancId']}` {it['pblancNm'][:30]}\n"
        for it, r in partial
    ) + f"""- 소관이 지자체인 공고 {local_total}건 중 지역에 그 시도가 빠지거나 `전국`으로 잡힌 공고: {local_bad}건.
- `전남광주통합특별시`(새 행정구역 표기)도 보임 → `전남`·`광주` 둘로 저장 제안 (`전남광주`와 같은 규칙).
- 지역 빈칸 공고는 사전 확인(FR-SRC-09)에서 '확인 필요'로 보여야 함.
- K-Startup 지역 분포: {', '.join(f'{k} {v}' for k, v in ks_region.most_common())}

## 2. 분야 (`category_std`)

**기업마당 `pldirSportRealmLclasCodeNm`**

{cat_table(biz_cat, MAP_BIZINFO)}

**K-Startup `supt_biz_clsfc`**

{cat_table(ks_cat, MAP_KSTARTUP)}

- 제안: `융자ㆍ보증` → `자금`(부록 A의 `융자`가 실제로는 이 표기로 보임), `창업교육` → `경영·컨설팅·교육`.
- 1페이지 표본이라 K-Startup 분야 전체 값은 전체 수집(`--max-pages`) 후 다시 확인 (A 할 일 "내가 정할 것").
"""
    # 손으로 쓴 절(pg_trgm 확인 등)은 다시 만들 때도 남긴다
    old = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
    keep = old[old.find(MANUAL_MARK) :] if MANUAL_MARK in old else ""
    OUT.write_text(md.rstrip("\n") + ("\n\n" + keep if keep else "\n"), encoding="utf-8")
    print(f"저장 → {OUT.relative_to(ROOT)}")
    print(f"기업마당 region 빈칸 엄격 {null_strict} / 완화 {null_loose}, 전국 {nation}")


if __name__ == "__main__":
    main()
