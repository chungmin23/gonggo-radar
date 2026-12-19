"""시군구 표(shared/sigungu.py) 생성 — 행정표준코드관리시스템 법정동코드 전체자료에서.

사용:
  1. https://www.code.go.kr 에서 법정동코드 전체자료(zip, CP949 탭 구분 txt)를 받는다
     (POST https://www.code.go.kr/etc/codeFullDown.do, codeseId=00002)
  2. python scripts/gen_sigungu.py <받은 zip 또는 txt> <기준일 YYYY-MM-DD>

규칙
- '존재' 행 중 시군구 단계(코드 뒤 5자리 00000, 시군구 3자리 ≠ 000)만 쓴다.
- 일반구(예: 수원시 장안구)는 상위 시(수원시)로 본다 → 시·군·자치구만 남긴다.
- 시도는 판정 표준 17개(shared/ksic.py REGIONS)로 맞춘다. 전남광주통합특별시는 폐지된
  옛 광주광역시(29)·전라남도(46) 행의 시군구 이름으로 광주/전남을 나눈다.
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shared.ksic import REGIONS, normalize_region  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "shared" / "sigungu.py"
MERGED = "전남광주통합특별시"


def read_rows(path: Path) -> list[tuple[str, str, str]]:
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            data = z.read(z.infolist()[0])
    else:
        data = path.read_bytes()
    lines = data.decode("cp949").splitlines()[1:]
    return [tuple(x.strip() for x in line.split("\t")) for line in lines if line.strip()]  # type: ignore[misc]


def build(rows: list[tuple[str, str, str]]) -> dict[str, list[str]]:
    def sgg_level(code: str) -> bool:
        return code[5:] == "00000" and code[2:5] != "000"

    # 옛 광주(29)·전남(46) 시군구 이름 → 시도
    old = {
        n.split()[1]: ("광주" if c[:2] == "29" else "전남")
        for c, n, s in rows
        if s != "존재" and sgg_level(c) and c[:2] in ("29", "46") and len(n.split()) == 2
    }
    table: dict[str, list[str]] = {r: [] for r in REGIONS}
    for code, name, status in rows:
        if status != "존재" or not sgg_level(code):
            continue
        parts = name.split()
        if len(parts) != 2:  # 세종(1단계)·일반구(3단계)는 건너뜀
            continue
        sido_full, sgg = parts
        if sido_full == MERGED:
            sido = old.get(sgg)
            if sido is None:
                raise SystemExit(f"통합시 소속을 알 수 없음: {name}")
        else:
            sido = normalize_region(sido_full)
            if sido is None:
                raise SystemExit(f"모르는 시도: {sido_full}")
        if sgg not in table[sido]:
            table[sido].append(sgg)
    return table


def render(table: dict[str, list[str]], as_of: str) -> str:
    lines = [
        "# ruff: noqa: E501",
        '"""시도별 시군구 (판정 표준값, DATA_MODEL 부록 B).',
        "",
        "직접 고치지 말고 scripts/gen_sigungu.py로 다시 만든다.",
        f"출처: 행정표준코드관리시스템 법정동코드 전체자료 ({as_of} 기준).",
        "시·군·자치구만 (일반구는 상위 시). 광주·전남은 전남광주통합특별시 하위를",
        "옛 광주광역시·전라남도 소속으로 나눴다 (17개 시도 표준 유지).",
        '"""',
        "",
        "SIGUNGU: dict[str, tuple[str, ...]] = {",
    ]
    for sido, names in table.items():
        inner = ", ".join(f'"{n}"' for n in names)
        lines.append(f'    "{sido}": ({inner}{"," if len(names) == 1 else ""}),')
    lines.append("}  # fmt: skip")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    src, as_of = Path(sys.argv[1]), sys.argv[2]
    table = build(read_rows(src))
    OUT.write_text(render(table, as_of), encoding="utf-8")
    print({k: len(v) for k, v in table.items()}, sum(len(v) for v in table.values()))
