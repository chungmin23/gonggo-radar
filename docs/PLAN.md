# 공고 레이더 구현 계획 (PLAN)

| 항목 | 내용 |
|---|---|
| 버전 | v0.1 |
| 작성일 | 2026-12-13 |
| 기간 / 팀 | 10일 (D1 12/17 목 – D10 12/26 토, 발표 12/27) / 3명 (A 공고·사용자 · B 분석·판정 · C 계획서·기반). 우선순위 P0·P1과 헷갈리지 않게 사람은 A·B·C로 표기 |
| 근거 문서 | [PRD.md](PRD.md) · [REQUIREMENTS.md](REQUIREMENTS.md) · [TRD.md](TRD.md) · [API_SPEC.md](API_SPEC.md) · [DATA_MODEL.md](DATA_MODEL.md) · [WORKFLOW.md](WORKFLOW.md) · 화면 [prototype.html](prototype.html) |

이 문서는 **무엇을 어떤 순서로 만들고, 언제 무엇을 결정하며, 어떻게 끝났다고 판단하는지**를 정합니다. 기능 내용은 각 근거 문서가 원본이고, 여기서는 FR·TC 번호로 연결만 합니다.

---

## 1. 개발 환경

### 1-1. 로컬 구성 (Docker)
| 구성 | 방법 | 주소 |
|---|---|---|
| DB · Auth · Storage | **Supabase CLI 로컬** (`npx supabase start`, Docker 위에서 실행). pgvector·pg_trgm·익명 로그인·RLS·Storage가 운영과 같음 | API `127.0.0.1:54321` · DB `127.0.0.1:54322` · Studio `127.0.0.1:54323` |
| API 서버 | Python + FastAPI (`uvicorn`), 로컬 실행. 필요하면 API 서버만 `docker-compose`로 | `127.0.0.1:8000` |
| 웹 | Next.js (`pnpm dev`) | `127.0.0.1:3000` |

- 익명 로그인은 `supabase/config.jsonc`의 `auth.enable_anonymous_sign_ins = true`로 켭니다 (기본 꺼짐. Supabase CLI 3.x는 `config.toml` 대신 `config.jsonc`를 만듭니다).
- 스키마 변경은 `supabase/migrations/` → `npx supabase db reset`으로 전체 재적용 + 시드 (DATA_MODEL 8장).
- 공용 결정: Docker Desktop 실행 필요, Node 22, Python 3.12 이상.

### 1-2. 환경변수
**꼭 넣어야 하는 것은 9개뿐입니다 (API 서버 6, 웹 3).** `.env.example`로 공유하고 실제 값은 커밋하지 않습니다.

```env
# API 서버 (6개)
DATA_GO_KR_KEY=              # 공공데이터포털 Decoding 키. 없으면 SERVICE_KEY를 읽음 (기존 .env 호환)
OPENAI_API_KEY=
SUPABASE_URL=http://127.0.0.1:54321
SUPABASE_SERVICE_ROLE_KEY=   # npx supabase start 출력값
ADMIN_SECRET=                # 수동 수집·수집 기록 API 잠금용 임의 문자열 (openssl rand -hex 32)
WEB_ORIGIN=http://127.0.0.1:3000,http://localhost:3000  # CORS 허용 웹 주소. pnpm dev는 127.0.0.1:3000. 운영은 Vercel 주소 (쉼표로 여러 개)

# 웹 (3개, 브라우저에 공개되어도 되는 값만)
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321
NEXT_PUBLIC_SUPABASE_ANON_KEY=
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
```

**선택 설정 (코드 기본값, 바꿀 때만 `.env`에 추가)**

| 설정 | 기본값 | 바꾸는 경우 |
|---|---|---|
| `LLM_SMALL` | `gpt-6-luna` (가장 작고 빠른 등급) | 질문 해석 · 구간 분류 보조 · 정성 의견 |
| `LLM_MAIN` | `gpt-6-luna` (D8 Eval 점수가 낮으면 계획서 생성만 Sol로 올림) | 조건 추출 · 계획서 생성 · 개선 |
| `LLM_EVAL` | `gpt-6-sol` (`LLM_MAIN`보다 상위 등급) | 계획서 평가 |
| `EMBEDDING_MODEL` | `text-embedding-3-small` (1536차원 = `vector(1536)`) | 임베딩 모델 교체 |
- 로컬 Supabase는 ES256(JWKS)으로 토큰을 서명해 별도 값이 필요 없습니다. 옛 HS256 방식으로 서명하는 환경에서만 선택값 `SUPABASE_JWT_SECRET`을 넣습니다.
- 모두 `apps/api/shared/settings.py`(Pydantic `BaseSettings`)에 기본값으로 둡니다. 같은 이름의 환경변수가 있으면 그 값이 우선합니다.
- MVP에서 바꿀 일이 없는 값은 설정이 아니라 코드 상수입니다.
  - 동시 실행 수 분석 2, 계획서 1 (`analysis/queue.py`): API 서버 1대의 메모리와 OpenAI 속도 제한에 맞춘 값
  - 수집 시각 KST 06:00 (`scheduler.py`)
  - 프롬프트 버전 `PROMPT_VERSION` (프롬프트 파일 옆): 분석 결과·계획서·`llm_calls`에 함께 저장. 프롬프트를 고칠 때 같은 커밋에서 올림. 환경변수로 바꾸면 실제 프롬프트와 기록이 어긋남
  - Storage 버킷 이름 `announcement-files`: 마이그레이션에서 만드는 이름과 같아야 함
- P1에서 추가하는 설정: `ALERT_WEBHOOK_URL`(수집 실패 알림. MVP는 `GET /internal/collect/runs`로 확인), `SEARCH_EMBEDDING_MODEL`(임베딩 모델 교체 기간에 검색 모델만 따로 유지)
- **MVP 비용 안전장치는 OpenAI 프로젝트 월 예산 한도**(예: $20)입니다. 작업별 비용 상한(`ANALYSIS_COST_CAP_USD`·`PLAN_COST_CAP_USD`, FR-ANA-18·FR-PLN-22)과 하루 한도(`QUOTA_ANALYSIS`·`QUOTA_PLAN`·`QUOTA_REEVAL`, FR-USR-05·06)는 P1이며 만들 때 이 표에 추가합니다. 질문 검색은 1회 약 $0.0001이라 P1에서도 한도 대상이 아닙니다. 루프 횟수가 정해져 있어(개선 최대 2회, 재추출 1회) 한 작업의 비용이 끝없이 늘지 않고, Luna 기준 분석 1건 약 $0.005, 계획서 1건 약 $0.2입니다.
- 모델 ID는 날짜·버전이 붙은 고정 ID를 씁니다. 위 이름은 등급 이름이므로 D1에 OpenAI 콘솔에서 고정 ID·지원 종료일·Structured Output 지원을 확인해 바꿔 적습니다. 별칭(버전 없는 이름)은 OpenAI가 버전을 올리면 결과가 바뀌어 Eval 비교가 깨집니다.

- 웹 선택값: CAPTCHA를 쓰면 `NEXT_PUBLIC_TURNSTILE_SITE_KEY` 추가. MVP에서는 쓰지 않습니다 (OpenAI 월 예산 한도로 대신).

---

## 2. 마일스톤

발표(12/27 일) 전날인 12/26까지 시연 3회 연속 성공을 기준으로 거꾸로 맞췄습니다. 처음 계획(D1–D14)보다 4일 짧아서 데이터 조사·Eval·시연 준비를 줄였습니다. 날짜는 주말·성탄절(12/25)을 포함한 달력 기준입니다.

| 기간 | 날짜 | 마일스톤 | 산출물 | 완료 기준 |
|---|---|---|---|---|
| **D1** | 12/17 (목) | 킥오프 · 뼈대 | 모노레포, Supabase 로컬, 첫 마이그레이션, Pydantic Schema v0, 공고 20개 후보 | 3명 모두 로컬에서 `supabase start` + API 서버 `/health` + 웹 첫 화면 |
| **D2** | 12/18 (금) | 데이터 조사  | 공고 20개 정답 표시, 파싱 테스트 결과, 루브릭 예시 18개, 검색 Eval 20문항 | 공고 정답 A 7개 · B 7개 · C 6개 완료, HWP 파싱 성공·실패 사례 기록 |
| **D3** | 12/19 (토) | Schema v1 확정 | `schemas/analysis_v1.py`, 고정 필드 8개·정해진 키 8종, HWP 파싱 방식 | 이후 Schema 변경은 팀 합의 + 같은 PR에서 문서 수정 |
| **D4–D7** | 12/20 – 12/23 | 기능 구현 | 단계별 P0 기능 (가짜 데이터 → 실제 연동) | 각 단계 P0 TC 통과 (3장) |
| **D6** | 12/22 (화) | 첫 연결 (E2E) | 검색 → 분석 → 판정 → 계획서 → DOCX | 시연 시나리오 1회 통과 (PRD 4-1) |
| **D8** | 12/24 (목) | Eval · 개선 | Eval 결과표 4종, 정확도 개선 | Eval 지표 측정 완료, 미달 항목 개선안 반영 |
| **D9–D10** | 12/25 – 12/26 | 시연 준비 | 시연 데이터 캐시, 발표 자료, 배포 | 12/26까지 시나리오 **3회 연속 성공**, 운영 환경 배포 |

- 압축하면서 P1 기능은 Eval 기간에서 뺐습니다. P0이 모두 통과한 뒤 남는 시간에만 합니다.

---

## 3. 단계별 구현

각 단계는 **목표 → 작업 → 완료 기준(TC)** 순서입니다. 경로는 TRD 2-2 모노레포 구조 기준입니다.

### 단계 0. 기반 (D1, C 주도 · 전원)
C가 D1 오전에 모노레포·개발 환경을 먼저 올려야 A·B가 그 위에서 시작할 수 있습니다. C는 D1에 계획서 작업을 하지 않습니다.
| 작업 | 위치 | 담당 |
|---|---|---|
| 모노레포 폴더·`pnpm-workspace.yaml`·`pyproject.toml`·`.env.example`·`.gitignore` | 루트 | C |
| `npx supabase init`, 익명 로그인 켜기, Storage 비공개 버킷 `announcement-files` | `supabase/` | C |
| 마이그레이션 순서대로 작성: 확장 → 공고 → 사용자·한도 → 분석 → 기업·판정 → 계획서 → RPC → Storage (테이블 파일마다 RLS 포함) | `supabase/migrations/` | 각 담당 테이블 |
| 시드: 샘플 기업 A사·B사 | `supabase/seed.sql` | A |
| Pydantic Schema v0: 공고, 분석 결과(가짜 데이터 = `analysis-example-128244.json`), 판정 응답, 계획서 섹션 | `apps/api/schemas/` | B 주도, 전원 합의 |
| API 서버 골격: `main.py`, `/health`, `llm/client.py`(호출·비용 기록), `shared/db.py` | `apps/api/` | C |
| 토큰 검증 `auth/deps.py`(JWKS), 소유 확인 `auth/ownership.py` | `apps/api/auth/` | A |
| 웹 골격: `lib/supabase/client.ts·server.ts`, `lib/api.ts` | `apps/web/` | C |
| 익명 로그인 `AuthGate` | `apps/web/components/` | A |
| 타입 생성 스크립트 + CI(타입 diff 검사, API 서버 테스트) | `.github/workflows/` | C |

**완료 기준:** TC-USR-01(첫 방문 익명 계정 생성), 로컬 `db reset` 후 테이블·RLS 확인.

**D1 전 준비 파일 (아직 저장소에 없음):** 아래 파일이 있어야 다른 담당이 기다리지 않고 시작할 수 있습니다. 위치는 `apps/api/tests/fixtures/`.

| 파일 | 용도 | 담당 |
|---|---|---|
| `analysis-example-128244.json` | 분석 결과 가짜 데이터. B의 판정과 C의 계획서가 분석 완성 전에 개발 | B |
| `bizinfo-response.json`, `kstartup-response.json` | 수집 API 저장 응답. 오프라인 테스트·적재 | A |
| `eligibility-example.json` | 판정 응답 가짜 데이터 (API_SPEC 8-1 형식). C가 판정 완성 전에 계획서 개발 | B |
| 첨부 샘플 HWP·HWPX·PDF | 다운로드 없이 파서 테스트 | B |

### 단계 1. 공고 수집 (D4–D5, A)
| 작업 | 위치 | FR |
|---|---|---|
| 기업마당·K-Startup 호출 (페이지 순회, 재시도 3회, matchCount) | `collect/sources/` | FR-COL-01 |
| 정규화 (날짜·HTML·첨부 `@` 분리·소관부처·신청 방법·문의처) + 분야·지역 매핑 | `collect/normalize.py`, `collect/mapping.py` | FR-COL-02·03·06, FR-SRC-04 |
| `content_hash`, upsert, 사라진 공고 유지, 첨부 URL 갱신 | `collect/store.py` | FR-COL-05·09 |
| 중복 연결 (제목 유사도 ≥ 0.75 + 마감일) | `collect/dedup.py` | FR-COL-04 |
| 임베딩 (바뀐 공고만, `announcement_embeddings`) | `collect/embed.py` | FR-COL-08 |
| `run_collect()` + 스케줄러(06:00) + 따라잡기 + 멈춘 실행 정리 + 수동 실행 API | `collect/runner.py`, `scheduler.py`, `collect/router.py` | FR-COL-07·10·11 |

**완료 기준:** TC-COL-01~13. 오프라인 테스트는 저장된 응답(`bizinfo-response.json`, `kstartup-response.json`)으로, 실제 API는 `--max-pages 1`로 확인.

### 단계 2. 공고 검색 (D5–D6, A)
| 작업 | 위치 | FR |
|---|---|---|
| `search_keyword`·`search_vector` RPC, trigram·HNSW 인덱스 | `supabase/migrations/` | FR-SRC-05·06 |
| 질문 해석(작은 LLM, 5초 타임아웃·대체), 질문 임베딩 | `search/interpret.py`, `search/embed_query.py` | FR-SRC-03·08 |
| 병렬 조회 + RRF + 중복 묶기, 질문 없는 목록 | `search/retrieve.py`, `search/fuse.py`, `search/browse.py` | FR-SRC-01·02·07 |
| `POST /v1/search`, `GET /v1/search/filters` | `search/router.py` | — |
| 검색 화면 (결과 카드, "어떻게 찾았어요", 0건·오류·소진 상태) | `apps/web/app/search` | — |

**완료 기준:** TC-SRC-01~10. `select show_trgm('스마트팜')` 확인 결과 기록.

### 단계 3. 공고 분석 (D4–D7, B)
| 작업 | 위치 | FR |
|---|---|---|
| 작업 큐(동시 2), 요청 API(재사용·합류·새 작업), 상태 API | `analysis/queue.py`, `analysis/router.py` | FR-ANA-01·02·17 |
| 다운로드(토큰 만료 재조회), ZIP 안전 해제, Storage 저장 | `analysis/download.py`, `analysis/unzip.py` | FR-ANA-03·16 |
| 파서 HWPX·HWP·PDF (별도 프로세스, 60초) | `analysis/parsers/` | FR-ANA-04·05 |
| 구간 분류(규칙 → LLM), 중복 구간 | `analysis/segment.py` | FR-ANA-06 |
| 그룹별 추출, 자격 조건 정규화, 근거 검증·재추출, 병합·충돌 | `analysis/extract.py`, `analysis/verify.py` | FR-ANA-07·08·09·13·14, FR-ELG-09 |
| 양식 결정, 저장(`analyzed_hash`, `models`, `prompt_version`) | `analysis/template.py`, `analysis/store.py` | FR-ANA-10·11·15 |
| 공고 상세·분석 결과 화면 (판정 요약 → 조건·근거 → 접힌 분석 상세, 실패 상태) | `apps/web/app/notices/[id]` | FR-ANA-12·19 |

**완료 기준:** TC-ANA-01~14. D4–D5는 B가 분석을, C가 가짜 분석 데이터로 계획서를 병렬 진행. B의 판정 엔진도 가짜 데이터로 먼저 만들고 D6에 실제 결과로 교체.

### 단계 4. 사용자 · 기업 · 자격 판정 (D4–D7, 사용자·기업 A · 판정 B)
분석 결과 형식을 만든 B가 판정까지 맡아, 형식이 바뀌어도 다른 사람을 기다리지 않습니다.
| 작업 | 위치 | FR |
|---|---|---|
| 하루 한도(`usage_events`), `GET /v1/me` (P1, MVP 이후) | `auth/quota.py` | FR-USR-05·06 |
| 익명 계정 정리 (P2, MVP 이후. 수집 실행이 호출만) | `auth/cleanup.py` | FR-USR-07 |
| 기업 관리 화면 (샘플 사본·직접 추가·삭제, KSIC 선택, 금액 만 원 입력, 저장 전 미리보기) | `apps/web/app/companies` (A) | FR-CO-01~08 |
| 판정 엔진: 기준일 → 비교(고정 필드·정해진 키) → 보완 → 집계 | `eligibility/` (B) | FR-ELG-01~06·10~12·14·15 |
| 정성 의견 + 캐시 | `eligibility/opinion.py` (B) | FR-ELG-07·13 |
| 자격 판정 화면 (추가 질문 폼, 기한 확인 필요, AI 의견 참고 표시) | `apps/web/app/eligibility` (B) | FR-ELG-05·06·08 |

**완료 기준:** A는 TC-USR-01~06, TC-CO-01~04 (TC-USR-07~10은 P1·MVP 제외 항목). B는 TC-ELG-01~11.

### 단계 5. 사업계획서 (D4–D7, C)
| 작업 | 위치 | FR |
|---|---|---|
| 기본 양식 PSST(P0) 섹션 정의, 루브릭 기준 문장 + 고정 예시 18개 | `plans/templates/`, `plans/rubric/` | FR-PLN-13, FR-PLN-06 |
| 준비 API (양식·빈 입력·자격 결과), 생성 요청 (자격 경고·조합당 1개) | `plans/router.py` | FR-PLN-01·02·19·20·21 |
| LangGraph: load → generate → code_check → evaluate → decide ⇄ improve → finalize | `plans/graph.py` | FR-PLN-03~09·16 |
| 허용 사실·없는 숫자 검사, 점수 환산, 평가 캐시 | `plans/facts.py`, `plans/scoring.py`, `plans/code_check.py` | FR-PLN-18·22 |
| 섹션 버전·채택·편집·다시 평가·섹션 다시 쓰기 | `plans/router.py` | FR-PLN-10·11·17 |
| DOCX 내보내기, 계획서 목록·평가 화면·문서 보기 | `plans/export_docx.py`, `apps/web/app/plans` | FR-PLN-23~26 |

**완료 기준:** TC-PLN-01~17.

### 단계 6. 연결 · 표기 규칙 (D6–D7, 전원)
- 화면은 [prototype.html](prototype.html)과 PRD 부록 "화면 표기 규칙"(상태 용어, 날짜·금액, D-day 색, 빈·오류 상태)을 기준으로 맞춥니다.
- 접근성 기본값: 토스트 `role="status"`, 탭·패널 연결, 카드 링크 중첩 금지, 화면 전환 시 제목 포커스, `lang="ko"`.
- D6 E2E: PRD 4-1 시나리오 12단계 + 4-2 B사 대조.

### 단계 7. Eval · 시연 (D8–D10, 각자 맡은 Eval · 배포 C)
| Eval | 데이터 | 지표 | 담당 |
|---|---|---|---|
| 검색 | 20문항 (키워드형 7 · 문장형 7 · 질문형 6, A사·B사 상황 기준) × 정답 공고. 수집 공고 전체 스냅샷 고정, `open_only=false` | ★(베스트 초이스) 기준 Hit@1·Hit@3·MRR★, 보조 nDCG@10, 참고 Recall@10·MRR. 키워드만 vs 의미 검색만 vs 하이브리드(RRF) 비교, 거리 기준선 결정. 유형별 점수는 문항이 적어 참고용 | A |
| 분석 추출 | 공고 20개 정답 | 자격 조건·배점·양식 섹션 일치율, 구간 분류 정확도, 근거 인용 유효율 | B |
| 계획서 평가자 | 계획서 12개 (6유형 × 2) | 사람과 등급 차이 1 이내 비율, 유형별 탐지율 | C |
| 개선 루프 | 개선 전/후 | 점수 변화, 근거 없는 수치 신규 발생 0건 | C |

- 시연 공고 20개는 Eval 과정에서 분석되어 결과가 캐시됩니다 (시연 중 분석 대기 없음).
- D9: 운영 배포 (C 담당. DB 마이그레이션 먼저 → API 서버 → 웹). D10(12/26)까지 시나리오 3회 연속 성공 확인.

---

## 4. 의존 관계와 병렬 진행

```mermaid
flowchart LR
    S0["단계 0 기반<br/>D1"] --> SV["Schema v1<br/>D3"]
    S0 --> C1["1 수집 A"] --> C2["2 검색 A"]
    SV --> C3["3 분석 B"]
    S0 --> C4U["4 사용자·기업 A"]
    SV --> C4["4 판정 B"]
    SV --> C5["5 계획서 C"]
    C3 -.가짜 분석 데이터로 먼저.-> C4
    C3 -.가짜 분석 데이터로 먼저.-> C5
    C4 -.template_variant.-> C5
    C2 --> E2E["6 연결 D6"]
    C3 --> E2E
    C4 --> E2E
    C4U --> E2E
    C5 --> E2E
    E2E --> EV["7 Eval·시연<br/>D8–D10"]
```

| 의존 | 먼저 필요한 것 | 기다리지 않는 방법 |
|---|---|---|
| 판정·계획서 ← 분석 결과 | `announcement_analysis` 형식 | D1 Schema v0 + `analysis-example-128244.json` 가짜 데이터 |
| 계획서 ← 판정 | `template_variant`, 우대 해당 여부 | 판정 응답 형식(API_SPEC 8-1)을 고정해 두고 목 응답 사용 |
| 검색 ← 수집 | `announcements`, `announcement_embeddings` | 저장된 응답 파일로 오프라인 적재 스크립트 |
| 모든 API 서버 ← 인증 | `auth/deps.py` | D1에 A가 먼저 완성 |
| A·B ← 프로젝트 뼈대 | 모노레포, `shared/db.py`, `llm/client.py` | D1 오전에 C가 먼저 올림. 그동안 A·B는 테이블 마이그레이션 SQL 작성 |

---

## 5. 담당별 일정

사람별 체크리스트: [공통](tasks/공통.md) · [A 공고·사용자](tasks/A-공고-사용자.md) · [B 분석·판정](tasks/B-분석-판정.md) · [C 계획서·기반](tasks/C-계획서-기반.md)

| 일차 | A 공고·사용자 | B 분석·판정 | C 계획서·기반 |
|---|---|---|---|
| D1 (12/17) | 오전: 공고·사용자 테이블 SQL / 오후: 익명 로그인·토큰 검증·시드 | 오전: Schema v0·분석 테이블 SQL / 오후: 분석 가짜 데이터 | **오전: 모노레포·Supabase init·API 서버·웹 골격** / 오후: CI·`llm/client.py`·계획서 테이블 |
| D2 (12/18) | 공고 정답 7개, 검색 Eval 20문항, `region` null 비율 | 공고 정답 7개, 파싱 테스트 | 공고 정답 6개, 루브릭 예시 18개 |
| D3 (12/19) | Schema v1 합의, 기업 입력 필드 확인 | Schema v1 확정, HWP 방식, 고정 필드·정해진 키 확정 | 루브릭·기본 양식 확정 |
| D4 (12/20) | 수집 | 다운로드·파싱·구간 분류 | LangGraph 루프 (가짜 분석) |
| D5 (12/21) | 검색 API, 기업 관리 API | 추출·검증, 판정 엔진 (가짜 분석) | LangGraph 루프, 허용 사실·점수 |
| D6 (12/22) | 검색 화면, **E2E 연결** | 분석·판정 실제 연동 | 계획서 실제 연동 |
| D7 (12/23) | 기업 관리 화면, 검색 화면 상태들 | 분석·판정 화면, 실패 처리 | 버전·편집·DOCX·목록 |
| D8 (12/24) | 검색 Eval·기준선 | 추출 Eval·개선 | 평가자·개선 루프 Eval |
| D9 (12/25) | 수집 운영 확인, 시연 기업 데이터 | 시연 공고 분석 캐시 (`supabase/demo/`, 경주 128437은 12/20 준비) | **운영 배포**, 시연 계획서 예비 완성본 |
| D10 (12/26) | 시연 리허설 | 시연 리허설 | 발표 자료·Eval 결과표, 시연 리허설 |

- C는 D1(뼈대)과 D9(배포)에 기반 작업이 몰려 있고, 그 사이는 계획서에 집중합니다. 세 사람 중 일이 가장 많아서, D6 E2E가 늦으면 7장의 범위 축소를 C부터 적용합니다.

---

## 6. 결정 일정 (열린 항목)

TRD 10장의 열린 항목을 **언제까지, 누가** 정할지 배정합니다.

| 기한 | 결정할 것 | 담당 |
|---|---|---|
| D1 | API 서버 배포처(잠들지 않음·1대), 시작 모델의 버전 고정 ID 확인(1-2 선택 설정) | C |
| D2 | `pg_trgm` 한글 동작 확인, 기업마당 단건 조회 지원 여부, K-Startup 분야 전체 값, 실제 수집 데이터의 `region` null 비율 기록 | A · B |
| D3 | HWP 파싱 방식, 고정 필드 8개·정해진 키 8종, KSIC 매핑 방식(LLM / 사전) | B (기업 입력 필드는 A와 합의) |
| D5 | "다시 분석" 차감 여부 | B |
| D8 | 생성·평가 모델 교체 여부(Eval 결과 기준), 평가 3회 중앙값 여부, 의미 검색 거리 기준선, 없는 숫자 검사 예외 목록 | 검색 기준선 A · 나머지 C |
| D9 | 같은 질문 결과 캐시 여부, 한 출처만 실패한 수집의 상태 값 (익명 계정 정리는 MVP 제외) | A |

결정하면 해당 문서(TRD·DATA_MODEL·API_SPEC)의 값을 바꾸고 TRD 10장에서 체크합니다.

---

## 7. 리스크와 대응

| 리스크 | 신호 | 대응 |
|---|---|---|
| HWP 표 손실로 조건·배점 누락 | D2 파싱 테스트에서 표 내용 누락 | HWP→PDF 변환으로 전환 (D3 결정) |
| 12월이라 대표 창업 공고 부족 | 20개 후보 부족 | 작년 대표 공고문 수동 수집 |
| Schema 변경이 늦게 발생 | D4 이후 필드 추가 요청 | Pydantic 단일 원본, D3 이후 변경은 팀 합의 + 문서 동시 수정 |
| 일정 압축 (10일) | D6 E2E 실패, D8까지 P0 TC 미통과 | P1 기능 중단, Eval은 검색·추출 2종 우선, 시연 경로에 없는 화면 상태는 뒤로. 그래도 늦으면 C부터 범위 축소: 계획서 개선 최대 2회 → 1회, 평가자 Eval 계획서 12개 → 6개 |
| 분석 1~3분 소요로 시연 지연 | E2E에서 대기 | 시연 공고는 Eval 때 미리 분석해 캐시 |
| 개선 루프의 허위 수치 | Eval에서 신규 수치 발생 | 허용 사실 검사 강화, 예외 목록 축소 |
| LLM 비용 초과 | `llm_calls` 일별 합계 상승 | OpenAI 프로젝트 월 예산 한도, 루프 횟수 제한, 평가 캐시 (작업별 상한·하루 한도는 P1) |
| 3명으로 인원 감소 | 담당별 일정(5장)이 D7까지 밀림 | 위 범위 축소 적용, 막힌 사람의 화면 작업을 여유 있는 사람이 가져감 |
| Docker 로컬 환경 차이 | 팀원별 `supabase start` 실패 | D1 전에 3명 모두 Docker Desktop 실행 확인, D1에 같은 절차로 확인, Docker Desktop 메모리 4GB 이상 |

---

## 8. 완료 정의 (Definition of Done)

기능 하나가 "끝났다"고 하려면 아래를 모두 만족해야 합니다.

- [ ] 관련 FR의 P0 항목 구현, 연결된 TC 통과 (REQUIREMENTS 4장 매트릭스 상태를 "테스트 통과"로 변경)
- [ ] API 응답이 API_SPEC 형식과 같음 (OpenAPI → TS 타입 생성 diff 없음)
- [ ] 테이블·RLS가 DATA_MODEL과 같고, 마이그레이션이 `db reset`으로 처음부터 적용됨
- [ ] 화면이 프로토타입과 PRD 부록 표기 규칙을 따름 (상태 용어, 날짜·금액, 빈·오류 상태)
- [ ] LLM 호출은 `llm/client.py`를 거쳐 `llm_calls`에 기록됨
- [ ] 비밀 키가 웹 번들·로그·저장소에 없음
- [ ] 바뀐 결정이 있으면 해당 문서도 같은 PR에서 수정
