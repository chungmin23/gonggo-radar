"""공고·첨부 정규화 결과 (DATA_MODEL 3-2·3-3, FR-COL-02·03·06). A 담당.

수집이 두 출처 응답을 이 모양으로 바꾼 뒤 저장한다. DB가 채우는 값(id, 시각, duplicate_of,
content_hash)과 분석 단계 값(storage_path, parsed_text 등)은 여기 없다.
"""

from datetime import date
from typing import Any, Literal

from pydantic import Field

from schemas.common import Schema

Source = Literal["bizinfo", "kstartup"]
CategoryStd = Literal[
    "자금",
    "기술개발",
    "창업·사업화",
    "인력",
    "수출·글로벌",
    "판로·내수",
    "경영·컨설팅·교육",
    "시설·공간",
    "기타",
]


class AnnouncementFile(Schema):
    """첨부 1개 = `announcement_files` 1행 (수집 단계 컬럼만)."""

    kind: Literal["notice", "file"]
    seq: int = Field(ge=0)  # 같은 kind 안에서 원본 순서 (0부터)
    name: str
    source_url: str | None = None  # 다운로드 토큰 포함, 실행마다 갱신


class Announcement(Schema):
    """공고 1건 = `announcements` 1행 (수집 단계 컬럼만) + 첨부 목록."""

    source: Source
    source_id: str
    title: str
    organization: str | None = None
    ministry: str | None = None
    category: str | None = None
    category_std: CategoryStd = "기타"
    target: str | None = None
    region: list[str] | None = None
    apply_start: date | None = None
    apply_end: date | None = None
    apply_period_text: str | None = None
    summary: str | None = None
    apply_method: str | None = None
    contact: str | None = None
    detail_url: str
    apply_url: str | None = None
    raw: dict[str, Any]
    files: list[AnnouncementFile] = Field(default_factory=list)
