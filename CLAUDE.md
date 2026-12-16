# 공고 레이더 (gonggo-radar)

정부지원사업 공고를 모아 질문으로 찾고, 공고 첨부를 분석해 자격을 판정하고, 사업계획서 초안을 만들어 평가·개선하는 서비스. 3인 팀(A 공고·사용자 · B 분석·판정 · C 계획서·기반), MVP 10일(12/17–12/26).

## 기술 스택
- 웹: Next.js (App Router) + TypeScript, Vercel — `apps/web`
- API 서버: Python 3.12 + FastAPI, LangGraph — `apps/api`
- DB: Supabase (Postgres, pgvector, pg_trgm, 익명 로그인, RLS, Storage) — `supabase/`
- LLM: OpenAI만 사용. 모든 호출은 `apps/api/llm/client.py` 경유

## 문서 (구현 전에 먼저 확인)
- 읽는 순서: `docs/PRD.md` → `REQUIREMENTS.md` → `TRD.md` → `PLAN.md`. 구현 중에는 `API_SPEC.md`, `DATA_MODEL.md`를 찾아봅니다.
- 문서끼리 다르면 **DATA_MODEL > API_SPEC > TRD** 순서로 따르고, 다른 쪽 문서를 같은 PR에서 고칩니다.
- 요구사항 ID(FR·NFR·US·TC)를 커밋·PR·테스트 이름에 적어 추적합니다.

## 명령어
```bash
pnpm install                                  # 처음 한 번 (웹 + Supabase CLI)
pnpm supabase start                           # 로컬 DB·Auth·Storage (Docker 필요). 키는 `pnpm supabase status`
pnpm supabase db reset                        # 마이그레이션 전체 재적용 + 시드
cd apps/api && python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"   # 처음 한 번
cd apps/api && .venv/Scripts/uvicorn main:app --reload   # 백엔드 서버 실행 127.0.0.1:8000
cd apps/api && .venv/Scripts/pytest           # 백엔드 테스트 (ruff check . 도 함께)
pnpm dev                                      # 웹 실행 127.0.0.1:3000
pnpm --filter web test                        # 웹 테스트 (typecheck·lint·build도 있음)
pnpm gen:types                                # 백엔드 OpenAPI → apps/web/lib/types/api.ts (백엔드 실행 중일 때)
```
- 환경변수: `apps/api/.env`, `apps/web/.env.local` (각 `.env.example` 참고, 커밋 금지)
- Mac·Linux는 `.venv/Scripts/` 대신 `.venv/bin/`

## 폴더 구조
- `apps/web/lib/api.ts`: API 서버 호출은 여기만. `lib/supabase/*`: Supabase 클라이언트는 여기만
- `apps/api/{collect,search,analysis,eligibility,plans,auth}/`: 기능별 모듈
- `apps/api/schemas/`: Pydantic 모델 = Structured Output = JSONB = OpenAPI의 단일 원본
- `supabase/migrations/`: 스키마·RLS·RPC SQL. `eval/`: Eval 데이터와 스크립트

## 코딩 규칙
- 계층 경계는 TRD 5장 표를 따릅니다. 자주 틀리는 것:
  - OpenAI SDK 직접 호출 금지 → `llm/client.py`
  - 사용자 id는 검증한 토큰에서만. 요청 바디의 `user_id`·`owner_id`는 무시
  - service role 키는 API 서버에서만. 웹에는 절대 넣지 않음
  - 자격 판정·계획서 점수는 코드가 결정. LLM 출력은 근거·등급만
  - 수집은 `collect/runner.py`의 `run_collect()` 한 곳으로만 시작
- 자동 생성 파일(`apps/web/lib/types/api.ts`)은 직접 고치지 않습니다.
- 포맷: Python은 ruff, TS·JS는 Prettier (파일 수정 후 훅이 자동 실행)

## 브랜치·커밋
- 브랜치: `feat/…`, `fix/…`, `docs/…`, `chore/…`. `main`에는 PR로만 병합
- 커밋 메시지: `<type>: <한국어 요약>` (예: `feat: 질문 해석 3초 타임아웃 추가 (FR-SRC-03)`). 결정 하나당 커밋 하나

## 하지 말 것
- `main`에 직접 push, force push
- `.env` 읽기·커밋. 비밀값은 `.env.example`에 빈 값으로만
- 새 라이브러리 추가 전에 팀에 묻지 않고 설치하기
- 문서와 다른 동작을 구현하고 문서를 그대로 두기
- 마이그레이션을 이미 적용한 파일을 수정하기 (새 마이그레이션 파일 추가)

개인 메모·로컬 경로는 `CLAUDE.local.md`에 적습니다 (커밋 안 됨).
