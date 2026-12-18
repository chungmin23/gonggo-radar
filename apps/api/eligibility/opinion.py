"""④ 정성 조건 LLM 의견 (FR-ELG-07·13). 다음 커밋에서 채운다: 지금은 의견 없이 그대로 돌려준다."""

from __future__ import annotations

from typing import Any

from schemas.analysis_v1 import AnnouncementAnalysisRow
from schemas.eligibility import EligibilityResponse


async def attach_opinions(
    result: EligibilityResponse,
    analysis: AnnouncementAnalysisRow,
    company: dict[str, Any],
    repo: Any,
    user: Any,
) -> EligibilityResponse:
    return result
