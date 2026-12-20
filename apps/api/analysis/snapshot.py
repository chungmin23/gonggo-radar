"""시연 공고 분석 캐시: 한 환경의 분석 결과를 파일로 내보내고 다른 환경에 넣는다 (PLAN D9, E2E E3).

시연 중 분석 대기(1~3분)와 회차마다 달라지는 추출 결과를 피하려고, 확인을 마친 분석 1건을
그대로 옮긴다. 숫자 id는 환경마다 다르므로 (seed.sql은 로컬만, 운영은 수집으로 들어옴)
공고는 (source, source_id), 첨부는 (kind, seq)로 찾는다. 분석 결과 안의 첨부 id
(근거 file_id, source_file_ids, template_ref, 경고 file_ids)는 내보낼 때 "kind/seq" 키로 바꾸고,
넣을 때 그 환경의 id로 되돌린다.

넣기 조건: 대상 공고의 content_hash가 내보낸 때와 같아야 한다. 다르면 기업마당이 공고를 고친
것이라 캐시가 맞지 않으므로 거부한다 (다시 분석한 뒤 다시 내보낸다). analyzed_hash를 그
content_hash로 넣으므로 화면에서는 '최신'으로 보인다.

사용법 (apps/api 에서, .env 의 SUPABASE_URL·SUPABASE_SERVICE_ROLE_KEY 환경으로):
    .venv/Scripts/python -m analysis.snapshot export bizinfo PBLN_000000000128437
    .venv/Scripts/python -m analysis.snapshot load \
        ../../supabase/demo/bizinfo_PBLN_000000000128437.json
Mac·Linux는 .venv/Scripts/ 대신 .venv/bin/. load가 중간에 실패하면 같은 명령을 다시 실행하면 된다.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

FORMAT = 1
DEMO_DIR = Path(__file__).resolve().parents[3] / "supabase" / "demo"
FILE_FIELDS = ("name", "file_hash", "parse_status", "parsed_text", "doc_types")
# 환경마다 다르거나 넣을 때 다시 정하는 값
_DROP = ("id", "announcement_id", "job_id", "analyzed_hash")


# 커밋되는 파일이라 fixtures와 같이 전화·이메일을 가린다 (scripts/fetch_fixtures.py 규칙).
# 줄바꿈은 건드리지 않아([ \t]만) 근거의 줄 번호는 그대로 맞는다.
_PHONE_RE = re.compile(
    r"(?<![\w/=])(?:0\d{1,2}[-.) \t][ \t]?\d{3,4}[-. \t]\d{4}|1\d{3}-\d{4})(?!\d)"
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def redact(value: Any) -> Any:
    if isinstance(value, str):
        return _PHONE_RE.sub("[전화]", _EMAIL_RE.sub("[이메일]", value))
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    return value


class SnapshotError(Exception):
    pass


def file_key(f: dict[str, Any]) -> str:
    return f"{f['kind']}/{f['seq']}"


def _remap(value: Any, ids: Callable[[Any], Any]) -> Any:
    """분석 JSON 안의 첨부 id(file_id·file_ids)를 바꾼다."""
    if isinstance(value, list):
        return [_remap(v, ids) for v in value]
    if not isinstance(value, dict):
        return value
    out: dict[str, Any] = {}
    for k, v in value.items():
        if k == "file_id" and v is not None:
            out[k] = ids(v)
        elif k == "file_ids" and isinstance(v, list):
            out[k] = [ids(x) for x in v]
        else:
            out[k] = _remap(v, ids)
    return out


def _convert(row: dict[str, Any], ids: Callable[[Any], Any]) -> dict[str, Any]:
    out = _remap(row, ids)
    out["source_file_ids"] = [ids(x) for x in row.get("source_file_ids") or []]
    if row.get("template_ref") is not None:
        out["template_ref"] = str(ids(row["template_ref"]))
    return out


def build_snapshot(
    announcement: dict[str, Any], files: list[dict[str, Any]], analysis: dict[str, Any]
) -> dict[str, Any]:
    """DB 행 → 환경과 무관한 캐시. 분석이 공고의 지금 내용 기준이 아니면 거부."""
    if analysis["analyzed_hash"] != announcement["content_hash"]:
        raise SnapshotError(
            "분석이 공고의 지금 내용 기준이 아닙니다 (stale). 다시 분석한 뒤 내보내세요."
        )
    if any(f.get("parent_file_id") is not None for f in files):
        raise SnapshotError("압축 파일에서 나온 첨부는 아직 옮길 수 없습니다.")
    keys = {f["id"]: file_key(f) for f in files}

    def to_key(file_id: Any) -> str:
        try:
            return keys[int(file_id)]
        except (KeyError, ValueError) as e:
            raise SnapshotError(f"분석이 이 공고에 없는 첨부 id {file_id}를 가리킵니다.") from e

    row = {k: v for k, v in analysis.items() if k not in _DROP}
    files = [
        {"key": file_key(f), **{k: f.get(k) for k in FILE_FIELDS}}
        for f in sorted(files, key=file_key)
    ]
    for f in files:  # 파일 이름·해시는 그대로 (넣을 때 이름으로 첨부를 맞춘다)
        f["parsed_text"] = redact(f["parsed_text"])
    return {
        "format": FORMAT,
        "source": announcement["source"],
        "source_id": announcement["source_id"],
        "title": announcement["title"],
        "content_hash": announcement["content_hash"],
        "files": files,
        "analysis": redact(_convert(row, to_key)),
    }


def plan_load(
    snapshot: dict[str, Any], announcement: dict[str, Any] | None, files: list[dict[str, Any]]
) -> tuple[list[tuple[int, dict[str, Any]]], dict[str, Any]]:
    """캐시 + 대상 환경의 공고·첨부 → (첨부별 고칠 값, 넣을 분석 행). DB는 건드리지 않는다."""
    if snapshot.get("format") != FORMAT:
        raise SnapshotError(f"모르는 캐시 형식: {snapshot.get('format')}")
    name = f"{snapshot['source']}/{snapshot['source_id']}"
    if announcement is None:
        raise SnapshotError(f"{name} 공고가 없습니다. 먼저 수집하세요.")
    if announcement["content_hash"] != snapshot["content_hash"]:
        raise SnapshotError(
            f"{name} 공고 내용이 캐시를 만든 뒤 바뀌었습니다 "
            f"(캐시 {snapshot['content_hash'][:8]}…, 지금 {announcement['content_hash'][:8]}…). "
            "다시 분석해 주세요."
        )
    by_key = {file_key(f): f for f in files if f.get("parent_file_id") is None}
    updates: list[tuple[int, dict[str, Any]]] = []
    for sf in snapshot["files"]:
        target = by_key.get(sf["key"])
        if target is None or target["name"] != sf["name"]:
            raise SnapshotError(f"{name} 첨부 {sf['key']} '{sf['name']}'를 찾지 못했습니다.")
        updates.append((target["id"], {k: sf[k] for k in FILE_FIELDS if k != "name"}))

    ids = {sf["key"]: fid for sf, (fid, _) in zip(snapshot["files"], updates, strict=True)}

    def to_id(key: Any) -> int:
        return ids[key]

    row = _convert(snapshot["analysis"], to_id)
    row["announcement_id"] = announcement["id"]
    row["analyzed_hash"] = announcement["content_hash"]
    row["job_id"] = None
    return updates, row


# ---- DB (service role) ----

_ANN = "id,source,source_id,title,content_hash"
_FILES = "id,parent_file_id,kind,seq,name,file_hash,parse_status,parsed_text,doc_types"


def _announcement(db: Any, source: str, source_id: str) -> dict[str, Any] | None:
    q = db.table("announcements").select(_ANN).eq("source", source).eq("source_id", source_id)
    rows = q.limit(1).execute().data
    return rows[0] if rows else None


def _files(db: Any, announcement_id: int) -> list[dict[str, Any]]:
    q = db.table("announcement_files").select(_FILES).eq("announcement_id", announcement_id)
    return q.execute().data or []


def export(db: Any, source: str, source_id: str, out: Path) -> dict[str, Any]:
    ann = _announcement(db, source, source_id)
    if ann is None:
        raise SnapshotError(f"{source}/{source_id} 공고가 없습니다.")
    q = db.table("announcement_analysis").select("*").eq("announcement_id", ann["id"])
    rows = q.limit(1).execute().data
    if not rows:
        raise SnapshotError(f"{source}/{source_id} 분석 결과가 없습니다.")
    snap = build_snapshot(ann, _files(db, ann["id"]), rows[0])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snap, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return snap


def load(db: Any, path: Path) -> dict[str, Any]:
    snap = json.loads(path.read_text(encoding="utf-8"))
    ann = _announcement(db, snap["source"], snap["source_id"])
    updates, row = plan_load(snap, ann, _files(db, ann["id"]) if ann else [])
    for file_id, fields in updates:
        db.table("announcement_files").update(fields).eq("id", file_id).execute()
    db.table("announcement_analysis").upsert(row, on_conflict="announcement_id").execute()
    return row


def _main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export", help="분석 결과를 supabase/demo/ 에 파일로")
    e.add_argument("source", choices=["bizinfo", "kstartup"])
    e.add_argument("source_id")
    e.add_argument("--out", type=Path)
    ld = sub.add_parser("load", help="캐시 파일을 이 환경 DB에 넣기")
    ld.add_argument("file", type=Path)
    args = p.parse_args()

    from shared.db import get_db  # CLI에서만 (테스트는 DB 없이 위 함수만 쓴다)

    try:
        if args.cmd == "export":
            out = args.out or DEMO_DIR / f"{args.source}_{args.source_id}.json"
            snap = export(get_db(), args.source, args.source_id, out)
            print(
                f"내보냄: {out} (첨부 {len(snap['files'])}개, {snap['analysis']['prompt_version']})"
            )
        else:
            row = load(get_db(), args.file)
            print(
                f"넣음: 공고 id {row['announcement_id']}, analyzed_hash {row['analyzed_hash'][:8]}…"
            )
    except SnapshotError as err:
        raise SystemExit(f"실패: {err}") from err


if __name__ == "__main__":
    _main()
