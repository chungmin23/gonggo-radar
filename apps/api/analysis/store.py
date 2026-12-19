"""⑦ 저장 (FR-ANA-10·15, NFR-ANA-03, TC-ANA-01).

공고당 1행을 덮어쓴다. 재현에 필요한 analyzed_hash·models·prompt_version·job_id를 함께 남긴다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from schemas.analysis_v1 import AnalysisWarning, AnnouncementAnalysisRow


def build_row(
    *,
    announcement: dict[str, Any],
    job_id: int,
    content: dict[str, Any],
    source_file_ids: list[int],
    models: dict[str, str],
    prompt_version: str,
    warnings: list[AnalysisWarning],
) -> dict[str, Any]:
    row = AnnouncementAnalysisRow.model_validate(
        {
            "schema_version": "v1",
            **content,
            "warnings": [w.model_dump() for w in warnings],
            "announcement_id": announcement["id"],
            "source_file_ids": sorted(set(source_file_ids)),
            "analyzed_hash": announcement["content_hash"],
            "models": models,
            "prompt_version": prompt_version,
            "job_id": job_id,
            "analyzed_at": datetime.now(UTC),
        }
    )
    return row.model_dump(mode="json", exclude={"id"})
