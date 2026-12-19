"""분석 테스트용 메모리 저장소 (AnalysisRepo와 같은 메서드)."""

from __future__ import annotations

import copy
from datetime import UTC, datetime
from typing import Any

ACTIVE = ("queued", "running")


class FakeAnalysisRepo:
    def __init__(self) -> None:
        self.announcements: dict[int, dict[str, Any]] = {}
        self.analyses: dict[int, dict[str, Any]] = {}
        self.jobs: dict[int, dict[str, Any]] = {}
        self.file_rows: dict[int, dict[str, Any]] = {}
        self.storage: dict[str, bytes] = {}
        self._next_job = 1
        self._next_file = 100
        self.create_conflicts = 0  # >0이면 그 횟수만큼 create_job이 unique 위반처럼 None

    # ---- 준비 ----
    def add_announcement(self, **kw: Any) -> dict[str, Any]:
        row = {
            "source": "bizinfo",
            "source_id": f"PBLN_{kw['id']}",
            "title": "공고",
            "content_hash": "h1",
            "duplicate_of": None,
            "detail_url": f"https://www.bizinfo.go.kr/{kw['id']}",
            **kw,
        }
        self.announcements[row["id"]] = row
        return row

    def add_file(self, announcement_id: int, name: str, url: str | None, **kw: Any) -> dict:
        fid = self._next_file
        self._next_file += 1
        row = {
            "id": fid,
            "announcement_id": announcement_id,
            "parent_file_id": None,
            "kind": "notice",
            "seq": 0,
            "name": name,
            "source_url": url,
            "storage_path": None,
            "file_hash": None,
            "parse_status": "pending",
            "parsed_text": None,
            "doc_types": None,
            **kw,
        }
        self.file_rows[fid] = row
        return row

    def add_job(self, announcement_id: int, **kw: Any) -> dict[str, Any]:
        jid = self._next_job
        self._next_job += 1
        row = {
            "id": jid,
            "announcement_id": announcement_id,
            "status": "queued",
            "step": None,
            "requested_by": None,
            "force": False,
            "error_code": None,
            "error": None,
            "created_at": datetime.now(UTC).isoformat(),
            "started_at": None,
            "heartbeat_at": None,
            "finished_at": None,
            **kw,
        }
        self.jobs[jid] = row
        return row

    # ---- AnalysisRepo ----
    def announcement(self, announcement_id: int) -> dict[str, Any] | None:
        row = self.announcements.get(announcement_id)
        return copy.deepcopy(row) if row else None

    def analysis(self, announcement_id: int) -> dict[str, Any] | None:
        row = self.analyses.get(announcement_id)
        return copy.deepcopy(row) if row else None

    def active_job(self, announcement_id: int) -> dict[str, Any] | None:
        for j in self.jobs.values():
            if j["announcement_id"] == announcement_id and j["status"] in ACTIVE:
                return dict(j)
        return None

    def latest_job(self, announcement_id: int) -> dict[str, Any] | None:
        rows = [j for j in self.jobs.values() if j["announcement_id"] == announcement_id]
        return dict(max(rows, key=lambda j: j["id"])) if rows else None

    def create_job(self, announcement_id: int, requested_by: str | None, force: bool):
        if self.create_conflicts:
            self.create_conflicts -= 1
            return None
        if self.active_job(announcement_id):
            return None
        return dict(self.add_job(announcement_id, requested_by=requested_by, force=force))

    def job(self, job_id: int) -> dict[str, Any] | None:
        row = self.jobs.get(job_id)
        return dict(row) if row else None

    def update_job(self, job_id: int, fields: dict[str, Any]) -> None:
        self.jobs[job_id].update(fields)

    def queue_position(self, job: dict[str, Any]) -> int | None:
        if job["status"] != "queued":
            return None
        return 1 + sum(
            1 for j in self.jobs.values() if j["status"] == "queued" and j["id"] < job["id"]
        )

    def unfinished_jobs(self) -> list[dict[str, Any]]:
        return [
            dict(j)
            for j in sorted(self.jobs.values(), key=lambda j: j["id"])
            if j["status"] in ACTIVE
        ]

    def fail_stalled(self, heartbeat_before: datetime) -> int:
        n = 0
        for j in self.jobs.values():
            hb = j["heartbeat_at"]
            if j["status"] == "running" and hb and datetime.fromisoformat(hb) < heartbeat_before:
                j.update(status="failed", error_code="stalled", error="멈춤")
                n += 1
        return n

    def files(self, announcement_id: int, *, with_text: bool = False) -> list[dict[str, Any]]:
        rows = [f for f in self.file_rows.values() if f["announcement_id"] == announcement_id]
        out = []
        for f in sorted(rows, key=lambda f: f["id"]):
            row = dict(f)
            if not with_text:
                row.pop("parsed_text", None)
            out.append(row)
        return out

    def update_file(self, file_id: int, fields: dict[str, Any]) -> None:
        self.file_rows[file_id].update(fields)

    def replace_children(self, parent: dict[str, Any], children: list[dict[str, Any]]):
        for fid in [
            f["id"] for f in self.file_rows.values() if f["parent_file_id"] == parent["id"]
        ]:
            del self.file_rows[fid]
        out = []
        for child in children:
            row = self.add_file(
                parent["announcement_id"],
                child["name"],
                None,
                parent_file_id=parent["id"],
                kind="file",
                seq=child["seq"],
                parse_status=child.get("parse_status", "pending"),
            )
            out.append(dict(row))
        return out

    def upload(self, path: str, data: bytes) -> None:
        # 실제 Supabase Storage처럼 ASCII가 아닌 키는 거부한다
        if not path.isascii():
            raise ValueError(f"Invalid key: {path}")
        self.storage[path] = data

    def download(self, path: str) -> bytes:
        return self.storage[path]

    def save_analysis(self, row: dict[str, Any]) -> None:
        self.analyses[row["announcement_id"]] = copy.deepcopy(row)
