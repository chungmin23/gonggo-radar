# 공고 레이더

정부지원사업 공고를 질문으로 찾고, 공고 첨부를 분석해 자격을 판정하고, 사업계획서 초안을 만들어 평가·개선하는 서비스.

- 웹: Next.js (`apps/web`) · API 서버: FastAPI (`apps/api`) · DB: Supabase (`supabase/`)
- 문서는 [docs/](docs/), 할 일은 [docs/tasks/](docs/tasks/)

## 준비 (처음 한 번)
필요한 것: Docker Desktop, Node 22, pnpm, Python 3.12 이상

```bash
# 웹 패키지 + Supabase CLI
pnpm install

# API 서버 가상환경
cd apps/api
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"
cd ../..
```

환경변수 파일을 `.env.example`에서 복사해 채웁니다 (커밋 금지).

| 파일 | 채울 값 |
|---|---|
| `apps/api/.env` | `SUPABASE_SERVICE_ROLE_KEY`(`pnpm supabase status`), `ADMIN_SECRET`(아무 문자열), `OPENAI_API_KEY`·`DATA_GO_KR_KEY`(팀 비공개 채널) |
| `apps/web/.env.local` | `NEXT_PUBLIC_SUPABASE_ANON_KEY`(`pnpm supabase status`) |

## 실행 (터미널 3개)
```bash
# 1. DB (Docker Desktop 켜 두기)
pnpm supabase start          # 관리 화면 http://127.0.0.1:54323
pnpm supabase db reset       # 테이블·시드를 처음부터 다시 (스키마를 바꿨을 때)

# 2. API 서버
cd apps/api
.venv/Scripts/uvicorn main:app --reload   # http://127.0.0.1:8000 , API 문서 /docs

# 3. 웹
pnpm dev                     # http://localhost:3000
```

끌 때: API 서버·웹은 `Ctrl+C`, DB는 `pnpm supabase stop`

## 테스트·검사
```bash
# API 서버
cd apps/api
.venv/Scripts/pytest
.venv/Scripts/ruff check .
.venv/Scripts/ruff format .

# 웹 (저장소 루트에서)
pnpm --filter web test
pnpm --filter web typecheck
pnpm --filter web lint
pnpm --filter web build

# API 서버 응답 형식을 바꿨을 때 웹 타입 다시 만들기 (API 서버 실행 중)
pnpm gen:types
```

## 터미널별 차이
- **Git Bash·Mac·Linux:** 경로를 `/`로 씁니다. Mac·Linux는 `.venv/Scripts/` 대신 `.venv/bin/`.
- **PowerShell·cmd:** 경로를 `\`로 씁니다 (예: `.venv\Scripts\uvicorn main:app --reload`).
- 가상환경을 켜 두면 경로 없이 `uvicorn`, `pytest`를 쓸 수 있습니다: Git Bash `source .venv/Scripts/activate`, PowerShell `.venv\Scripts\activate`.
