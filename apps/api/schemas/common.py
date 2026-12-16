"""Schema v0 — B owns; v1 is agreed by the team.

분석·판정·계획서가 함께 쓰는 공통 값 형식 (DATA_MODEL 6-3).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

FieldStatus = Literal["found", "not_found", "not_applicable", "unavailable"]


class Schema(BaseModel):
    """모든 스키마 공통: 모르는 키는 거부해 형식 어긋남을 바로 잡는다."""

    model_config = ConfigDict(extra="forbid")


class Evidence(Schema):
    """근거. quote는 parsed_text에 실제로 있는 원문. PDF는 line 대신 page."""

    file_id: int
    line: int | None = None
    page: int | None = None
    quote: str


class FieldValue[T](Schema):
    """값 하나 + 상태 + 근거. found면 evidence 1개 이상 필수."""

    status: FieldStatus
    value: T | None = None
    evidence: list[Evidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def _found_needs_evidence(self) -> "FieldValue[T]":
        if self.status == "found" and not self.evidence:
            raise ValueError("status=found 이면 evidence가 1개 이상 필요합니다")
        return self
