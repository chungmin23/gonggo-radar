# 운영 배포 가이드

웹은 Vercel, API 서버는 Railway, DB는 Supabase에 배포합니다. 배포처와 환경변수의 기준은 [TRD 6장](TRD.md#6-배포-전략)이고, 이 문서는 그 설정을 실제로 하는 순서를 정리합니다.

배포 순서: **Supabase → Railway → Vercel → 주소 서로 연결** (PLAN 단계 7: DB 마이그레이션 → API 서버 → 웹)

---

## 1. Supabase (DB · Auth · Storage)

### 1-1. 프로젝트 만들기
- 대시보드 → New project
- Region: **Northeast Asia (Seoul)**
- DB 비밀번호는 따로 보관합니다 (`db push`, CI에 필요)

### 1-2. 마이그레이션 적용
```bash
pnpm supabase login
pnpm supabase link --project-ref <프로젝트ref>   # 대시보드 URL의 ref
pnpm supabase db push --remote                  # supabase/migrations 전체 적용
pnpm supabase migration list --remote           # Local·Remote 열이 모두 같으면 완료
```
- CLI v3은 기본 대상이 **로컬 DB**입니다. `--remote`를 빼면 출력 첫 줄이 `Target: local stack`이고 운영 DB에는 적용되지 않습니다.
- 첫 push 때 Postgres 로그의 `relation "supabase_migrations.schema_migrations" does not exist`는 CLI가 기록 테이블을 만들기 전 조회라 정상입니다.
- Storage 버킷 `announcement-files`는 마이그레이션(`20261216001400_storage_announcement_files.sql`)이 만듭니다. push 후 Storage 화면에서 **비공개(public 꺼짐)** 인지만 확인합니다.
- `seed.sql`은 `db push`로 들어가지 않습니다. 시연 데이터(`supabase/demo/`)는 따로 넣습니다.

### 1-3. Auth 설정 (대시보드, 최초 1회)
- Authentication → Sign In / Providers → **Allow anonymous sign-ins 켜기**
- Rate limits → 익명 로그인 IP당 제한 (로컬 설정값: 시간당 30)
- URL Configuration → **Site URL = Vercel 운영 주소** (Vercel 배포 후 4장에서 설정)

### 1-4. 키 확인 (Project Settings → API Keys)

| 값 | 넣는 곳 |
|---|---|
| Project URL | Railway `SUPABASE_URL`, Vercel `NEXT_PUBLIC_SUPABASE_URL` |
| anon(publishable) 키 | Vercel `NEXT_PUBLIC_SUPABASE_ANON_KEY` |
| service_role(secret) 키 | Railway `SUPABASE_SERVICE_ROLE_KEY` **만**. 웹에는 절대 넣지 않음 |

### 1-5. JWT 서명 방식 확인 (Project Settings → JWT Keys)
- 비대칭 키(ES256 등)면 API 서버가 JWKS(`{SUPABASE_URL}/auth/v1/.well-known/jwks.json`)로 검증합니다. `SUPABASE_JWT_SECRET`은 **비워 둡니다**.
- 레거시 HS256만 쓰는 프로젝트일 때만 그 secret을 `SUPABASE_JWT_SECRET`에 넣습니다.

---

## 2. Railway (API 서버 `apps/api`)

### 2-1. 서비스 만들기
- New Project → Deploy from GitHub repo → 이 저장소 선택
- Settings

| 항목 | 값 | 이유 |
|---|---|---|
| Root Directory | `apps/api` | 모노레포. 이 폴더의 `Dockerfile`로 빌드 |
| Custom Build Command · Start Command | **비움** | `Dockerfile`이 설치와 실행(`uvicorn --workers 1`)을 정함. 저장소를 처음 연결하면 웹용 값(`pnpm --filter web build`)이 들어 있을 수 있으니 지움 |
| Region | Southeast Asia (Singapore) | Supabase 서울과 가장 가까움 |
| Replicas | `1` | 인스턴스 1대 (TRD 6장) |
| Serverless (App Sleeping) | **끔** | KST 06:00 수집이 서버 안에서 돌아서 잠들면 안 됨 |
| Healthcheck Path | `/health` | |
| Watch Paths | `apps/api/**` | 웹만 바뀐 커밋에 재배포하지 않음 |

- Networking → Generate Domain → `https://xxx.up.railway.app` 확보

### 2-2. 빌드 (`apps/api/Dockerfile`)
- `python:3.12-slim`에 `pip install .`로 `pyproject.toml` 의존성을 설치하고, `PORT`(배포처가 넣어 줌)로 `uvicorn`을 워커 1개로 실행합니다.
- Railpack(기본 빌더)은 쓰지 않습니다. `pyproject.toml`만 있고 lock 파일이 없으면 의존성을 실행 이미지에 넣지 못해 `uvicorn: command not found`·`No module named uvicorn`으로 헬스체크가 실패했습니다.
- `.dockerignore`가 `.env`·`.venv`·`tests`를 이미지에서 뺍니다.
- 로컬 확인: `cd apps/api && docker build -t gonggo-api .` → `docker run -p 8080:8080 -e PORT=8080 --env-file .env gonggo-api` → `curl localhost:8080/health`. 로컬 Supabase에 붙일 때는 `SUPABASE_URL=http://host.docker.internal:54321`로 덮어씁니다.

### 2-3. 환경변수 (Variables)
```
DATA_GO_KR_KEY=
OPENAI_API_KEY=
SUPABASE_URL=https://<ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=
ADMIN_SECRET=                     # openssl rand -hex 32
WEB_ORIGIN=https://<vercel주소>    # 끝에 / 없이, 여러 개면 쉼표
```
- 모델 이름 등 선택 설정은 TRD 6-1 기본값을 쓰고, 바꿀 때만 추가합니다.
- `PLAN_DEMO_LLM`은 넣지 않습니다 (운영 금지).
- OpenAI 콘솔에서 **프로젝트 월 예산 한도**(예: $20)를 겁니다. MVP 비용 안전장치입니다 (TRD 6-1).

---

## 3. Vercel (웹 `apps/web`)

- Add New Project → 같은 저장소 import
  - Root Directory: `apps/web` (Next.js 자동 감지, 루트 lockfile로 pnpm workspace 인식)
  - Production Branch: `main`
- 환경변수
```
NEXT_PUBLIC_SUPABASE_URL=https://<ref>.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=
NEXT_PUBLIC_API_URL=https://xxx.up.railway.app   # 끝에 / 없이
```
- `NEXT_PUBLIC_*`는 **빌드할 때 코드에 박힙니다**. 값을 바꾸면 Redeploy해야 반영됩니다.

---

## 4. 서로 연결하기

1. Supabase 프로젝트 생성 + `db push`
2. Railway 배포 (`WEB_ORIGIN`은 일단 임시값)
3. `https://xxx.up.railway.app/health` 200 확인
4. Vercel 배포 → 운영 주소 확보
5. Railway `WEB_ORIGIN`을 Vercel 운영 주소로 교체 (저장하면 재배포)
6. Supabase Site URL을 Vercel 운영 주소로 설정

> Vercel Preview 배포는 주소가 매번 달라 `WEB_ORIGIN`에 없으면 CORS 오류가 납니다. 시연은 Production 주소로 합니다.

---

## 5. 자동 배포

| 대상 | `main` 병합 시 | 조건 |
|---|---|---|
| 웹 (Vercel) | 자동 배포 | Production Branch `main` |
| API 서버 (Railway) | 자동 배포 | `apps/api/**`가 바뀐 커밋만 (Watch Paths) |
| DB 마이그레이션 | GitHub Actions `DB 마이그레이션`(`.github/workflows/migrate.yml`)이 승인 후 적용 | `supabase/migrations/**`가 바뀐 커밋만. Actions 탭에서 수동 실행도 가능 |

### 5-1. 마이그레이션 자동 적용 설정 (최초 1회, GitHub 저장소 Settings)
1. **Environments → New environment → `production`** → Required reviewers에 승인할 팀원 추가
2. 같은 `production` 환경에 값 넣기

| 종류 | 이름 | 값 |
|---|---|---|
| Secret | `SUPABASE_ACCESS_TOKEN` | Supabase 대시보드 → Account → Access Tokens에서 발급 |
| Secret | `SUPABASE_DB_PASSWORD` | 1-1에서 정한 DB 비밀번호 |
| Variable | `SUPABASE_PROJECT_REF` | 프로젝트 ref (대시보드 URL의 `project/` 뒤) |

- 승인하기 전에 로그의 "적용할 마이그레이션 확인" 단계(`--dry-run`)에서 적용될 파일을 봅니다.
- 웹·API 서버 배포는 승인을 기다리지 않습니다. 새 테이블·컬럼을 쓰는 코드가 먼저 올라가면 그 기능이 잠시 오류가 나니, 마이그레이션이 든 PR은 병합 직후 바로 승인합니다. Railway **Wait for CI**를 켜면 그 커밋의 GitHub Actions가 모두 끝난 뒤에 API 서버를 배포하므로, 승인 전에 서버가 먼저 바뀌는 일을 막을 수 있습니다.

---

## 6. 배포 후 확인

- [ ] 웹 접속 시 익명 로그인 (개발자도구 → Application에 Supabase 세션 생성)
- [ ] 검색 요청이 CORS 오류 없이 응답 (Network 탭)
- [ ] Railway 로그에 `Application startup complete` (시작 시 분석·계획서 작업 복구 포함). 수집 스케줄러·따라잡기 수집은 아직 `main.py`에 등록되지 않았으니, 등록되면 `trigger = catchup` 로그도 확인
- [ ] 계획서 1건 끝까지 생성 (OpenAI 키·service role 키·Storage를 한 번에 확인)
- [ ] 시연 시나리오 3회 연속 성공 (PLAN D10)
