"""분석이 쓰는 DB·Storage 읽기·쓰기 (service role). 테스트는 같은 메서드를 가진 가짜로 바꾼다."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol

from postgrest.exceptions import APIError
from supabase import Client

BUCKET = "announcement-files"  # 마이그레이션 20261216001400과 같은 이름 (TRD 6-1)
ACTIVE = ("queued", "running")

ANNOUNCEMENT_COLUMNS = "id,source,source_id,title,content_hash,duplicate_of,detail_url"
JOB_COLUMNS = (
    "id,announcement_id,status,step,requested_by,force,error_code,error,"
    "created_at,started_at,heartbeat_at,finished_at"
)
FILE_COLUMNS = (
    "id,announcement_id,parent_file_id,kind,seq,name,source_url,storage_path,file_hash,"
    "parse_status,doc_types"
)


class AnalysisRepo(Protocol):
    def announcement(self, announcement_id: int) -> dict[str, Any] | None: ...
    def analysis(self, announcement_id: int) -> dict[str, Any] | None: ...
    def active_job(self, announcement_id: int) -> dict[str, Any] | None: ...
    def latest_job(self, announcement_id: int) -> dict[str, Any] | None: ...
    def create_job(
        self, announcement_id: int, requested_by: str | None, force: bool
    ) -> dict[str, Any] | None: ...
    def job(self, job_id: int) -> dict[str, Any] | None: ...
    def update_job(self, job_id: int, fields: dict[str, Any]) -> None: ...
    def queue_position(self, job: dict[str, Any]) -> int | None: ...
    def unfinished_jobs(self) -> list[dict[str, Any]]: ...
    def fail_stalled(self, heartbeat_before: datetime) -> int: ...
    def files(self, announcement_id: int, *, with_text: bool = False) -> list[dict[str, Any]]: ...
    def update_file(self, file_id: int, fields: dict[str, Any]) -> None: ...
    def replace_children(
        self, parent: dict[str, Any], children: list[dict[str, Any]]
    ) -> list[dict[str, Any]]: ...
    def upload(self, path: str, data: bytes) -> None: ...
    def download(self, path: str) -> bytes: ...
    def save_analysis(self, row: dict[str, Any]) -> None: ...


class SupabaseAnalysisRepo:
    def __init__(self, db: Client):
        self.db = db

    def _one(self, rows: list[dict[str, Any]] | None) -> dict[str, Any] | None:
        return rows[0] if rows else None

    def announcement(self, announcement_id: int) -> dict[str, Any] | None:
        q = self.db.table("announcements").select(ANNOUNCEMENT_COLUMNS).eq("id", announcement_id)
        return self._one(q.limit(1).execute().data)

    def analysis(self, announcement_id: int) -> dict[str, Any] | None:
        q = self.db.table("announcement_analysis").select("*")
        return self._one(q.eq("announcement_id", announcement_id).limit(1).execute().data)

    def active_job(self, announcement_id: int) -> dict[str, Any] | None:
        q = (
            self.db.table("analysis_jobs")
            .select(JOB_COLUMNS)
            .eq("announcement_id", announcement_id)
        )
        return self._one(q.in_("status", list(ACTIVE)).limit(1).execute().data)

    def latest_job(self, announcement_id: int) -> dict[str, Any] | None:
        q = (
            self.db.table("analysis_jobs")
            .select(JOB_COLUMNS)
            .eq("announcement_id", announcement_id)
        )
        return self._one(q.order("id", desc=True).limit(1).execute().data)

    def create_job(
        self, announcement_id: int, requested_by: str | None, force: bool
    ) -> dict[str, Any] | None:
        """공고당 대기·실행 중 1건 unique. 동시 요청으로 위반되면 None (호출자가 합류)."""
        row = {"announcement_id": announcement_id, "requested_by": requested_by, "force": force}
        try:
            return self.db.table("analysis_jobs").insert(row).execute().data[0]
        except APIError as e:
            if e.code == "23505":
                return None
            raise

    def job(self, job_id: int) -> dict[str, Any] | None:
        q = self.db.table("analysis_jobs").select(JOB_COLUMNS).eq("id", job_id)
        return self._one(q.limit(1).execute().data)

    def update_job(self, job_id: int, fields: dict[str, Any]) -> None:
        self.db.table("analysis_jobs").update(fields).eq("id", job_id).execute()

    def queue_position(self, job: dict[str, Any]) -> int | None:
        if job["status"] != "queued":
            return None
        res = (
            self.db.table("analysis_jobs")
            .select("id", count="exact")
            .eq("status", "queued")
            .lt("id", job["id"])
            .execute()
        )
        return (res.count or 0) + 1

    def unfinished_jobs(self) -> list[dict[str, Any]]:
        q = self.db.table("analysis_jobs").select(JOB_COLUMNS).in_("status", list(ACTIVE))
        return q.order("id").execute().data or []

    def fail_stalled(self, heartbeat_before: datetime) -> int:
        res = (
            self.db.table("analysis_jobs")
            .update(
                {
                    "status": "failed",
                    "error_code": "stalled",
                    "error": "작업이 10분 넘게 진행되지 않아 멈춘 것으로 처리했습니다.",
                    "finished_at": datetime.now(UTC).isoformat(),
                }
            )
            .eq("status", "running")
            .lt("heartbeat_at", heartbeat_before.isoformat())
            .execute()
        )
        return len(res.data or [])

    def files(self, announcement_id: int, *, with_text: bool = False) -> list[dict[str, Any]]:
        cols = FILE_COLUMNS + (",parsed_text" if with_text else "")
        q = self.db.table("announcement_files").select(cols).eq("announcement_id", announcement_id)
        return q.order("id").execute().data or []

    def update_file(self, file_id: int, fields: dict[str, Any]) -> None:
        self.db.table("announcement_files").update(fields).eq("id", file_id).execute()

    def replace_children(
        self, parent: dict[str, Any], children: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """ZIP 안쪽 파일 행을 새로 만든다 (이전 행은 지움. 원본 ZIP이 바뀌었을 때만 부른다)."""
        table = self.db.table("announcement_files")
        table.delete().eq("parent_file_id", parent["id"]).execute()
        if not children:
            return []
        rows = [
            {
                "announcement_id": parent["announcement_id"],
                "parent_file_id": parent["id"],
                "kind": "file",
                **child,
            }
            for child in children
        ]
        return table.insert(rows).execute().data or []

    def upload(self, path: str, data: bytes) -> None:
        self.db.storage.from_(BUCKET).upload(
            path,
            data,
            {"content-type": "application/octet-stream", "upsert": "true"},
        )

    def download(self, path: str) -> bytes:
        return self.db.storage.from_(BUCKET).download(path)

    def save_analysis(self, row: dict[str, Any]) -> None:
        self.db.table("announcement_analysis").upsert(row, on_conflict="announcement_id").execute()
