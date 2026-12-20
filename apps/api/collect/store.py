"""공고 저장: upsert, content_hash 비교, 첨부 동기화 (TRD 4-1 3-3·3-4, FR-COL-03·05).

- content_hash = 주요 필드 + 첨부 (kind, seq, name)의 SHA-256. **URL은 넣지 않는다**
  (첨부 다운로드 토큰이 실행마다 바뀌어도 "변경 아님"이어야 하므로. category_std도 제외 — 부록 A).
- 신규 → INSERT, hash 같음 → last_seen_at·첨부 source_url만 UPDATE,
  hash 다름 → 필드·content_hash UPDATE + 첨부 재동기화.
- DB 접근은 `CollectRepo` 하나로 모아, 오프라인 테스트는 메모리 구현으로 바꿔 끼운다.
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

from schemas.announcement import Announcement, AnnouncementFile

HASH_FIELDS = (
    "title",
    "organization",
    "ministry",
    "category",
    "target",
    "region",
    "apply_start",
    "apply_end",
    "apply_period_text",
    "summary",
    "apply_method",
    "contact",
)
Outcome = Literal["inserted", "updated", "unchanged"]


def content_hash(a: Announcement) -> str:
    data = a.model_dump(mode="json", include=set(HASH_FIELDS))
    data["files"] = [[f.kind, f.seq, f.name] for f in a.files]
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def announcement_row(a: Announcement, hash_: str) -> dict[str, Any]:
    """announcements 컬럼 값 (id·시각·duplicate_of 제외)."""
    row = a.model_dump(mode="json", exclude={"files"})
    row["content_hash"] = hash_
    return row


class RunAlreadyRunning(Exception):
    """collect_runs에 status=running 행이 이미 있음 (NFR-COL-05)."""


class CollectRepo(Protocol):
    def start_run(self, trigger: str) -> int: ...
    def finish_run(self, run_id: int, values: dict[str, Any]) -> None: ...
    def find(self, source: str, source_id: str) -> dict[str, Any] | None: ...
    def insert(self, row: dict[str, Any], now: datetime) -> int: ...
    def update(self, ann_id: int, values: dict[str, Any]) -> None: ...
    def files(self, ann_id: int) -> list[dict[str, Any]]: ...
    def insert_file(self, ann_id: int, f: AnnouncementFile) -> None: ...
    def update_file(self, file_id: int, values: dict[str, Any]) -> None: ...
    def delete_file(self, file_id: int) -> None: ...


def _sync_files(repo: CollectRepo, ann_id: int, files: list[AnnouncementFile], urls_only: bool):
    """(kind, seq)로 짝지어 맞춘다. 이름이 바뀐 칸은 파싱 결과를 비워 다시 받게 한다."""
    existing = {(f["kind"], f["seq"]): f for f in repo.files(ann_id)}
    for f in files:
        old = existing.pop((f.kind, f.seq), None)
        if old is None:
            if not urls_only:
                repo.insert_file(ann_id, f)
            continue
        if urls_only or old["name"] == f.name:
            if old.get("source_url") != f.source_url:
                repo.update_file(old["id"], {"source_url": f.source_url})
            continue
        repo.update_file(
            old["id"],
            {
                "name": f.name,
                "source_url": f.source_url,
                "storage_path": None,
                "file_hash": None,
                "parse_status": "pending",
                "parsed_text": None,
            },
        )
    if not urls_only:
        for old in existing.values():
            repo.delete_file(old["id"])


def save(repo: CollectRepo, a: Announcement, now: datetime | None = None) -> Outcome:
    now = now or datetime.now(UTC)
    hash_ = content_hash(a)
    found = repo.find(a.source, a.source_id)
    if found is None:
        ann_id = repo.insert(announcement_row(a, hash_), now)
        for f in a.files:
            repo.insert_file(ann_id, f)
        return "inserted"
    if found["content_hash"] == hash_:
        repo.update(found["id"], {"last_seen_at": now.isoformat()})
        _sync_files(repo, found["id"], a.files, urls_only=True)
        return "unchanged"
    repo.update(found["id"], announcement_row(a, hash_) | {"last_seen_at": now.isoformat()})
    _sync_files(repo, found["id"], a.files, urls_only=False)
    return "updated"


@dataclass
class SourceCount:
    fetched: int = 0
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: int = 0
    error: str | None = None
    skipped_ids: list[str] = field(default_factory=list)

    def as_json(self) -> dict[str, Any]:
        """DATA_MODEL 6-1 형식 (skipped_ids는 로그용이라 넣지 않음)."""
        return {
            "fetched": self.fetched,
            "inserted": self.inserted,
            "updated": self.updated,
            "unchanged": self.unchanged,
            "skipped": self.skipped,
            "error": self.error,
        }


PAGE = 1000  # PostgREST 기본 최대 행 수


class SupabaseRepo:
    """service role 클라이언트로 실제 테이블에 쓴다 (shared/db.py get_db())."""

    def __init__(self, db):
        self.db = db

    def _select_all(self, table: str, columns: str, **eq: Any) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        while True:
            q = self.db.table(table).select(columns)
            for k, v in eq.items():
                q = q.eq(k, v)
            page = q.order("announcement_id" if table == "announcement_embeddings" else "id")
            data = page.range(len(rows), len(rows) + PAGE - 1).execute().data
            rows += data
            if len(data) < PAGE:
                return rows

    def start_run(self, trigger: str) -> int:
        try:
            res = self.db.table("collect_runs").insert({"trigger": trigger}).execute()
        except Exception as e:  # unique 위반(23505) = 이미 실행 중
            if "23505" in str(e) or "collect_runs_one_running_uq" in str(e):
                raise RunAlreadyRunning() from e
            raise
        return res.data[0]["id"]

    def finish_run(self, run_id: int, values: dict[str, Any]) -> None:
        self.db.table("collect_runs").update(values).eq("id", run_id).execute()

    def find(self, source: str, source_id: str) -> dict[str, Any] | None:
        res = (
            self.db.table("announcements")
            .select("id,content_hash")
            .eq("source", source)
            .eq("source_id", source_id)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def insert(self, row: dict[str, Any], now: datetime) -> int:
        ts = now.isoformat()
        res = (
            self.db.table("announcements")
            .insert(row | {"first_seen_at": ts, "last_seen_at": ts})
            .execute()
        )
        return res.data[0]["id"]

    def update(self, ann_id: int, values: dict[str, Any]) -> None:
        self.db.table("announcements").update(values).eq("id", ann_id).execute()

    def files(self, ann_id: int) -> list[dict[str, Any]]:
        res = (
            self.db.table("announcement_files")
            .select("id,kind,seq,name,source_url")
            .eq("announcement_id", ann_id)
            .is_("parent_file_id", "null")
            .execute()
        )
        return res.data

    def insert_file(self, ann_id: int, f: AnnouncementFile) -> None:
        self.db.table("announcement_files").insert(
            {"announcement_id": ann_id, **f.model_dump()}
        ).execute()

    def update_file(self, file_id: int, values: dict[str, Any]) -> None:
        self.db.table("announcement_files").update(values).eq("id", file_id).execute()

    def delete_file(self, file_id: int) -> None:
        self.db.table("announcement_files").delete().eq("id", file_id).execute()

    # 4단계 중복 연결 (collect/dedup.py)
    def dedup_rows(self) -> list[dict[str, Any]]:
        return self._select_all("announcements", "id,source,title,region,apply_end,duplicate_of")

    def set_duplicate_of(self, kstartup_id: int, bizinfo_id: int) -> None:
        (
            self.db.table("announcements")
            .update({"duplicate_of": bizinfo_id})
            .eq("id", kstartup_id)
            .eq("source", "kstartup")
            .is_("duplicate_of", "null")
            .execute()
        )

    # 5단계 임베딩 (collect/embed.py)
    def embed_rows(self) -> list[dict[str, Any]]:
        return self._select_all(
            "announcements",
            "id,content_hash,title,organization,ministry,category,region,target,summary",
        )

    def embedding_hashes(self, model: str) -> dict[int, str]:
        rows = self._select_all(
            "announcement_embeddings", "announcement_id,source_hash", model=model
        )
        return {r["announcement_id"]: r["source_hash"] for r in rows}

    def upsert_embeddings(self, rows: list[dict[str, Any]]) -> None:
        self.db.table("announcement_embeddings").upsert(
            rows, on_conflict="announcement_id,model"
        ).execute()
