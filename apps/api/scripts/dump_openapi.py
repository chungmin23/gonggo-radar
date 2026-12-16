"""OpenAPI 명세를 표준 출력으로 내보낸다. CI 타입 diff 검사용 (서버를 띄우지 않음).

실행: python apps/api/scripts/dump_openapi.py > openapi.json
"""

import json
import os
import sys
from pathlib import Path

# 명세만 만들므로 비밀값은 가짜로 채운다 (이미 있으면 그대로)
for key in (
    "DATA_GO_KR_KEY",
    "OPENAI_API_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "ADMIN_SECRET",
):
    os.environ.setdefault(key, "dump")
os.environ.setdefault("SUPABASE_URL", "http://127.0.0.1:54321")
os.environ.setdefault("WEB_ORIGIN", "http://localhost:3000")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from main import app  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")  # Windows 기본 cp949에서 한글이 깨지지 않게
json.dump(app.openapi(), sys.stdout, ensure_ascii=False, indent=2)
