# 공고 레이더 데이터 모델 (DATA_MODEL)

| 항목 | 내용 |
|---|---|
| 버전 | v0.1 |
| 작성일 | 2026-12-13 |
| 작성 범위 | 공고 수집, 사용자 구분, 공고 검색, 공고 분석, 기업 정보·자격 판정, 사업계획서 (전체) |
| 관련 문서 | [PRD.md](PRD.md) · [TRD.md](TRD.md) · [API_SPEC.md](API_SPEC.md) |

---

## 1. 개요

### 1-1. DB와 확장
| 항목 | 값 |
|---|---|
| DB | Supabase PostgreSQL |
| 확장 | `vector` (pgvector, 의미 검색) · `pg_trgm` (키워드 검색) |
| 스키마 원본 | Pydantic 모델 (API 서버). DB 마이그레이션은 이 모델과 맞춤 |

### 1-2. 명명·공통 규칙
| 규칙 | 내용 |
|---|---|
| 이름 | 테이블은 복수형 snake_case, 컬럼 snake_case |
| PK | `id bigint generated always as identity` (예외: `auth.users`는 uuid) |
| 시각 | `timestamptz`, UTC 저장 |
| 공통 컬럼 | `created_at`, `updated_at` (`updated_at`은 트리거로 갱신) |
| 열거값 | `text` + `check` 제약 |
|  |  |

---

## 2. ERD

### 2-1. 전체
```mermaid
erDiagram
    collect_runs
    auth_users ||--o{ usage_events : "user_id (SET NULL)"
    auth_users |o--o{ company_profiles : "owner_id (CASCADE, null = 샘플)"
    auth_users ||--o{ business_plans : "owner_id (CASCADE)"
    auth_users |o--o{ llm_calls : "user_id (SET NULL)"
    auth_users |o--o{ analysis_jobs : "requested_by (SET NULL)"

    announcements |o--o{ announcements : "duplicate_of"
    announcements ||--o{ announcement_embeddings : "모델별 벡터"
    announcements ||--o{ announcement_files : "첨부"
    announcement_files |o--o{ announcement_files : "ZIP 내부"
    announcements ||--o| announcement_analysis : "공고당 1행"
    announcements ||--o{ analysis_jobs : "작업"
    analysis_jobs |o--o| announcement_analysis : "job_id"
    analysis_jobs |o--o{ llm_calls : "job_id"

    company_profiles |o--o{ company_profiles : "based_on"
    company_profiles ||--o{ eligibility_opinions : ""
    announcements ||--o{ eligibility_opinions : ""

    company_profiles ||--o{ business_plans : ""
    announcements ||--o{ business_plans : ""
    business_plans ||--o{ plan_section_versions : "섹션 버전"
    business_plans |o--o{ llm_calls : "plan_id"
```

| 영역 | 테이블 | 소유 | 웹 읽기 |
|---|---|---|---|
| 수집 | `collect_runs` | 시스템 | ❌ |
| 공고 (공유) | `announcements`, `announcement_files`, `announcement_analysis` | 시스템 | ✅ 누구나 |
| 공고 (내부) | `announcement_embeddings`, `analysis_jobs` | 시스템 | ❌ (API 서버) |
| 사용자 | `auth.users`(Supabase), `usage_events` | 사용자 / 시스템 | ❌ |
| 기업 | `company_profiles` | 샘플 = 공유, 그 외 = 사용자 | ✅ 샘플 + 내 것 (쓰기도 내 것) |
| 자격 | `eligibility_opinions` | 시스템 (캐시) | ❌ (판정 API) |
| 계획서 | `business_plans`, `plan_section_versions` | 사용자 | ✅ 내 것 (쓰기는 API 서버) |
| 비용 | `llm_calls` | 시스템 | ❌ |
| 검색 | `search_interpretations` | 시스템 (캐시) | ❌ (API 서버) |

### 2-2. 공고 수집
```mermaid
erDiagram
    collect_runs {
        bigint id PK
        text trigger
        text status
        timestamptz started_at
        timestamptz finished_at
        jsonb source_counts
    }
    announcements {
        bigint id PK
        text source
        text source_id
        text title
        date apply_end
        bigint duplicate_of FK
        text content_hash
    }
    announcement_embeddings {
        bigint announcement_id PK, FK
        text model PK
        vector embedding
        text source_hash
    }
    announcement_files {
        bigint id PK
        bigint announcement_id FK
        bigint parent_file_id FK
        text kind
        text name
        text source_url
    }
    announcements ||--o{ announcement_files : "첨부"
    announcements ||--o{ announcement_embeddings : "검색 벡터 (모델별)"
    announcements |o--o{ announcements : "duplicate_of"
    announcement_files |o--o{ announcement_files : "ZIP 내부 (parent_file_id)"
```
- `collect_runs`는 다른 테이블과 FK로 연결하지 않습니다 (실행 기록 전용).

### 2-3. 사용자 구분
```mermaid
erDiagram
    auth_users {
        uuid id PK
        boolean is_anonymous
        timestamptz created_at
        timestamptz last_sign_in_at
    }
    usage_events {
        bigint id PK
        uuid user_id FK
        text ip_hash
        text action
        timestamptz created_at
    }
    company_profiles {
        bigint id PK
        uuid owner_id FK
    }
    business_plans {
        bigint id PK
        uuid owner_id FK
    }
    llm_calls {
        bigint id PK
        uuid user_id FK
    }
    auth_users |o--o{ usage_events : "SET NULL"
    auth_users |o--o{ company_profiles : "CASCADE, null = 샘플"
    auth_users ||--o{ business_plans : "CASCADE"
    auth_users |o--o{ llm_calls : "SET NULL"
```
- `auth.users`는 Supabase Auth가 관리합니다. 테이블을 만들거나 컬럼을 추가하지 않습니다 (mermaid 표기상 `auth_users`).

---

### 2-4. 공고 분석
```mermaid
erDiagram
    announcements ||--o| announcement_analysis : "공고당 1행"
    announcements ||--o{ analysis_jobs : "작업"
    announcements ||--o{ announcement_files : "첨부"
    analysis_jobs |o--o| announcement_analysis : "job_id"
    analysis_jobs |o--o{ llm_calls : "job_id"
    auth_users |o--o{ analysis_jobs : "requested_by (SET NULL)"
    announcement_analysis {
        bigint id PK
        bigint announcement_id FK
        text schema_version
        jsonb eligibility_rules
        jsonb evaluation_criteria
        jsonb template_sections
        text template_source
        text analyzed_hash
        jsonb models
        text prompt_version
    }
    analysis_jobs {
        bigint id PK
        bigint announcement_id FK
        text status
        text step
        uuid requested_by FK
        text error_code
        timestamptz heartbeat_at
    }
    llm_calls {
        bigint id PK
        text purpose
        text model
        numeric cost_usd
        bigint job_id FK
        uuid user_id FK
    }
```

### 2-5. 기업 정보·자격 판정
```mermaid
erDiagram
    auth_users |o--o{ company_profiles : "owner_id (CASCADE, null = 샘플)"
    company_profiles |o--o{ company_profiles : "based_on (샘플 → 내 사본)"
    company_profiles ||--o{ eligibility_opinions : "CASCADE"
    announcements ||--o{ eligibility_opinions : "CASCADE"
    company_profiles {
        bigint id PK
        uuid owner_id FK
        bigint based_on FK
        text name
        boolean is_pre_founder
        date founded_at
        date founder_birth
        text region
        bigint annual_revenue
        int employee_count
        text industry_ksic
        jsonb extra_fields
        jsonb planned_changes
        jsonb answers
        jsonb plan_info
    }
    eligibility_opinions {
        bigint id PK
        bigint company_id FK
        bigint announcement_id FK
        text rule_id
        timestamptz company_updated_at
        text analyzed_hash
        jsonb opinion
    }
```

### 2-6. 사업계획서
```mermaid
erDiagram
    auth_users ||--o{ business_plans : "owner_id (CASCADE)"
    company_profiles ||--o{ business_plans : "CASCADE"
    announcements ||--o{ business_plans : "CASCADE"
    business_plans ||--o{ plan_section_versions : "CASCADE"
    business_plans |o--o{ llm_calls : "plan_id (SET NULL)"
    business_plans {
        bigint id PK
        uuid owner_id FK
        bigint company_id FK
        bigint announcement_id FK
        text template_source
        text variant
        jsonb sections_def
        jsonb inputs
        text status
        text step
        int iteration
        jsonb needs_info
        timestamptz company_updated_at
        text analyzed_hash
    }
    plan_section_versions {
        bigint id PK
        bigint plan_id FK
        text section_key
        int version
        text source
        text text
        jsonb code_checks
        jsonb evaluation
        jsonb scores
        text eval_cache_key
        boolean adopted
    }
```

---

## 3. 테이블 정의

**표기:** NULL ✅ 허용 · ❌ 불가 / 채우는 단계: 수집 · 분석 · 검색 등

### 3-1. `collect_runs` — 수집 실행 1회 = 1행
| 컬럼 | 타입 | NULL | 기본값 | 설명 |
|---|---|---|---|---|
| `id` | bigint | ❌ | identity | PK |
| `trigger` | text | ❌ | `'schedule'` | `schedule`(매일 06:00) / `catchup`(API 서버 시작 시 따라잡기) / `manual`(수동 API) |
| `status` | text | ❌ | `'running'` | `running` / `done` / `failed` |
| `started_at` | timestamptz | ❌ | `now()` | |
| `finished_at` | timestamptz | ✅ | | 끝나면 기록 |
| `source_counts` | jsonb | ✅ | | 출처별 건수·오류 (6-1) |
| `duplicates_linked` | int | ✅ | | 이번 실행에서 새로 연결한 중복 수 |
| `embedded` | int | ✅ | | 임베딩 생성 건수 |
| `anon_users_deleted` | int | ✅ | | 정리한 익명 계정 수. 익명 계정 정리(FR-USR-07)는 MVP 제외라 MVP에서는 0 |
| `error` | text | ✅ | | 실행 전체 실패 사유 |

### 3-2. `announcements` — 공고 1건 = 1행
| 컬럼 | 타입 | NULL | 채우는 단계 | 설명 |
|---|---|---|---|---|
| `id` | bigint | ❌ | 수집 | PK |
| `source` | text | ❌ | 수집 | `bizinfo` / `kstartup` |
| `source_id` | text | ❌ | 수집 | 출처의 공고 id. `(source, source_id)` UNIQUE |
| `title` | text | ❌ | 수집 | 공고명 |
| `organization` | text | ✅ | 수집 | 수행기관 |
| `ministry` | text | ✅ | 수집 | 소관부처·지자체 (K-Startup은 null) |
| `category` | text | ✅ | 수집 | 출처 원래 분야 |
| `category_std` | text | ❌ | 수집 | 공통 분야 9종 (부록 A). 매핑표에 없으면 `기타` |
| `target` | text | ✅ | 수집 | 지원 대상 |
| `region` | text[] | ✅ | 수집 | 표준 시도명 목록. 17개 시도가 모두 있으면 `{전국}` (부록 B) |
| `apply_start` | date | ✅ | 수집 | 날짜로 읽히지 않으면 null |
| `apply_end` | date | ✅ | 수집 | 날짜로 읽히지 않으면 null |
| `apply_period_text` | text | ✅ | 수집 | 신청기간 원문 |
| `summary` | text | ✅ | 수집 | 사업 개요 (HTML 제거) |
| `apply_method` | text | ✅ | 수집 | 신청 방법 |
| `contact` | text | ✅ | 수집 | 문의처 |
| `detail_url` | text | ❌ | 수집 | 원문 링크 |
| `apply_url` | text | ✅ | 수집 | 온라인 신청 주소 |
| `duplicate_of` | bigint | ✅ | 수집 | FK `announcements.id`. K-Startup 행에만 |
| `raw` | jsonb | ❌ | 수집 | API 원본 |
| `content_hash` | text | ❌ | 수집 | 변경 감지 지문 |
| `first_seen_at` | timestamptz | ❌ | 수집 | 처음 수집된 시각 |
| `last_seen_at` | timestamptz | ❌ | 수집 | 마지막으로 API 응답에 있던 시각 |
| `created_at` / `updated_at` | timestamptz | ❌ | — | 공통 |

### 3-2-1. `announcement_embeddings` — 공고·모델당 1행
| 컬럼 | 타입 | NULL | 채우는 단계 | 설명 |
|---|---|---|---|---|
| `announcement_id` | bigint | ❌ | 수집 | FK `announcements.id`, ON DELETE CASCADE |
| `model` | text | ❌ | 수집 | 임베딩 모델 이름. PK (`announcement_id`, `model`) |
| `embedding` | vector(1536) | ❌ | 수집 | `text-embedding-3-small`의 1536차원. 차원이 다른 모델로 바꾸면 8장 규칙대로 새 컬럼·테이블 |
| `source_hash` | text | ❌ | 수집 | 벡터를 만들 때의 `announcements.content_hash`. 다르면 다시 만듦 |
| `created_at` | timestamptz | ❌ | 수집 | |
- 임베딩 글은 API_SPEC 10-3대로 `[제목] [분야] [대상] [요약] [해시태그]`입니다. 해시태그(기업마당 원본 `raw.hashtags`)는 `content_hash`에 없어서, 해시태그만 바뀐 공고는 다시 만들지 않습니다.
- `announcements`와 분리한 이유: 공고 조회에 벡터(1건당 약 6KB)가 딸려 오지 않게, 모델 교체 중에도 기존 벡터로 검색을 유지하게, 벡터를 웹에 노출하지 않게.
- 모델을 바꾸는 동안(P1)에는 공고 1건에 모델별 행이 2개 있을 수 있습니다. 검색은 `EMBEDDING_MODEL`의 행만 쓰고, 교체 기간에는 P1의 `SEARCH_EMBEDDING_MODEL`로 이전 모델을 유지합니다.

### 3-3. `announcement_files` — 첨부파일 1개 = 1행
| 컬럼 | 타입 | NULL | 채우는 단계 | 설명 |
|---|---|---|---|---|
| `id` | bigint | ❌ | 수집 | PK |
| `announcement_id` | bigint | ❌ | 수집 | FK `announcements.id`, ON DELETE CASCADE |
| `parent_file_id` | bigint | ✅ | 분석 | FK `announcement_files.id`. ZIP 내부 파일일 때 |
| `kind` | text | ❌ | 수집 | `notice`(공고문) / `file`(기타 첨부) |
| `seq` | int | ❌ | 수집 | 원본 순서 (0부터) |
| `name` | text | ❌ | 수집 | 파일명 |
| `source_url` | text | ✅ | 수집 | 다운로드 주소 (토큰 포함, 실행마다 갱신). ZIP 내부 파일은 null |
| `storage_path` | text | ✅ | 분석 | Storage 원본 경로 |
| `file_hash` | text | ✅ | 분석 | 받은 파일 지문 |
| `parse_status` | text | ❌ | 분석 | `pending`(기본) / `done` / `failed` / `skipped` |
| `parsed_text` | text | ✅ | 분석 | |
| `doc_types` | jsonb | ✅ | 분석 | 구간별 문서 유형·중복 여부 |
| `created_at` / `updated_at` | timestamptz | ❌ | — | 공통 |

### 3-4. `auth.users` — Supabase 관리 (참조만)
| 컬럼 | 타입 | 사용처 |
|---|---|---|
| `id` | uuid | 모든 `owner_id`·`user_id`의 참조 대상. 토큰의 `sub` |
| `is_anonymous` | boolean | 익명 사용자 구분, 정리 대상 선별 |
| `created_at` | timestamptz | 첫 방문 시각 |
| `last_sign_in_at` | timestamptz | 정리 기준 후보 (토큰 갱신 때 바뀌는지 확인 필요) |

**참조 규칙**
| 참조하는 컬럼 | NULL | 사용자 삭제 시 | 이유 |
|---|---|---|---|
| `company_profiles.owner_id` | ✅ (null = 공용 샘플) | CASCADE | 사용자 데이터는 함께 삭제 |
| `business_plans.owner_id` | ❌ | CASCADE | 〃 |
| `llm_calls.user_id` | ✅ | SET NULL | 비용 통계 유지 |
| `usage_events.user_id` | ✅ | SET NULL | IP별 한도 계산 유지 |
- `owner_id` 기본값은 `auth.uid()`입니다. 클라이언트가 다른 값을 보내도 RLS `with check`가 본인 id만 허용합니다.

### 3-5. `usage_events` — 한도 대상 실행 1회 = 1행 (P1, 하루 한도를 만들 때 추가)
| 컬럼 | 타입 | NULL | 기본값 | 설명 |
|---|---|---|---|---|
| `id` | bigint | ❌ | identity | PK |
| `user_id` | uuid | ✅ | | FK `auth.users.id`, ON DELETE SET NULL |
| `ip_hash` | text | ❌ | | `sha256(ip + salt)`. 원래 IP는 저장하지 않음 |
| `action` | text | ❌ | | `search` / `analysis` / `plan` / `reeval` |
| `ref_id` | bigint | ✅ | | 만든 작업 id (`analysis_jobs.id`, `business_plans.id`) |
| `created_at` | timestamptz | ❌ | `now()` | 하루 경계는 KST 자정 |
- 하루 사용량 = `action`별로 `created_at >= 오늘 KST 0시`인 행 수. 사용자별, `ip_hash`별로 각각 셉니다.
- `llm_calls`로 세지 않는 이유: 분석 1회에 LLM 호출이 여러 번 일어나 "요청 횟수"와 맞지 않습니다.

### 3-6. `announcement_analysis` — 공고당 1행 (모든 사용자 공유)
| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| `id` | bigint | ❌ | PK |
| `announcement_id` | bigint | ❌ | FK `announcements.id`, UNIQUE, ON DELETE CASCADE |
| `schema_version` | text | ❌ | 추출 스키마 버전 (`v1`) |
| `basic` | jsonb | ✅ | 지원 규모·금액·내용, 접수 방법, 일정 |
| `eligibility_rules` | jsonb | ❌ | 자격(AND/OR), 제외 조건, 판단 기준일, `remediable`·`remediation`. 못 찾으면 `{"status":"not_found"}` |
| `preferences` | jsonb | ✅ | 우대. `type`: `bonus_points` / `priority_rank` |
| `evaluation_criteria` | jsonb | ❌ | 평가 단계·항목·배점. 못 찾으면 `{"status":"not_found"}` |
| `template_sections` | jsonb | ❌ | 섹션·지침·분량·블라인드, `variants[]`(+`applies_when`), `required_inputs` |
| `template_source` | text | ❌ | `designated` / `guideline` / `default` / `blocked` |
| `template_ref` | text | ✅ | 지정 양식이면 `announcement_files.id`, 기본 양식이면 `psst`·`rnd` 등 |
| `blocked_reason` | text | ✅ | `parse_failed` / `no_plan_required` |
| `required_documents` | jsonb | ✅ | 제출서류 이름·필수 여부 |
| `warnings` | jsonb | ✅ | 확인 필요 사항 배열 (6-3) |
| `source_file_ids` | bigint[] | ❌ | 실제 사용한 `announcement_files.id` |
| `analyzed_hash` | text | ❌ | 분석 당시 `announcements.content_hash`. 다르면 오래된 분석 |
| `models` | jsonb | ❌ | 단계별 모델 `{"classify": "...", "extract": "..."}` |
| `prompt_version` | text | ❌ | 분류·추출 프롬프트 버전 |
| `job_id` | bigint | ✅ | FK `analysis_jobs.id`, ON DELETE SET NULL |
| `analyzed_at` | timestamptz | ❌ | 분석 완료 시각 |
- 다시 분석하면 같은 행을 덮어씁니다 (이전 결과 이력은 MVP에서 보관하지 않음).

### 3-7. `analysis_jobs` — 분석 작업 1건 = 1행
| 컬럼 | 타입 | NULL | 기본값 | 설명 |
|---|---|---|---|---|
| `id` | bigint | ❌ | identity | PK |
| `announcement_id` | bigint | ❌ | | FK `announcements.id`, ON DELETE CASCADE |
| `status` | text | ❌ | `'queued'` | `queued` / `running` / `done` / `failed` |
| `step` | text | ✅ | | `download` / `parse` / `segment` / `extract` / `verify` / `template` / `store` |
| `requested_by` | uuid | ✅ | | FK `auth.users.id`, ON DELETE SET NULL |
| `force` | boolean | ❌ | `false` | "다시 분석" 요청 여부 |
| `error_code` | text | ✅ | | `download_failed` / `download_expired` / `parse_failed_all` / `cost_cap_reached` / `server_restarted` / `stalled` / `internal` |
| `error` | text | ✅ | | 사람이 읽는 실패 사유 |
| `created_at` | timestamptz | ❌ | `now()` | 요청 시각 |
| `started_at` | timestamptz | ✅ | | 실행 시작 |
| `heartbeat_at` | timestamptz | ✅ | | 단계 진행마다 갱신. 10분 넘게 없으면 멈춘 작업 |
| `finished_at` | timestamptz | ✅ | | |
- `cost_cap_reached`는 결과를 일부 저장하고 `done`으로 끝나는 경우 `warnings`에만 남기고, 아무것도 저장하지 못했을 때만 `error_code`로 씁니다.

### 3-8. `llm_calls` — LLM·임베딩 호출 1회 = 1행
| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| `id` | bigint | ❌ | PK |
| `purpose` | text | ❌ | `search_interpret` / `search_embed` / `collect_embed` / `analysis_segment` / `analysis_extract` / `analysis_reextract` / `eligibility_opinion` / `plan_generate` / `plan_improve` / `plan_evaluate` |
| `model` | text | ❌ | |
| `prompt_version` | text | ✅ | |
| `input_tokens` | int | ❌ | |
| `output_tokens` | int | ❌ | 임베딩은 0 |
| `cost_usd` | numeric(10,6) | ❌ | 요금표 기준 계산값 |
| `latency_ms` | int | ✅ | |
| `status` | text | ❌ | `ok` / `error` |
| `announcement_id` | bigint | ✅ | FK, ON DELETE SET NULL |
| `job_id` | bigint | ✅ | FK `analysis_jobs.id`, ON DELETE SET NULL. 작업별 비용 상한 계산 |
| `plan_id` | bigint | ✅ | FK `business_plans.id` (계획서 단계) |
| `user_id` | uuid | ✅ | FK `auth.users.id`, ON DELETE SET NULL |
| `created_at` | timestamptz | ❌ | |
- 한도(횟수)는 `usage_events`로 세고, `llm_calls`는 비용 집계·상한에만 씁니다.

### 3-8-1. `search_interpretations` — 질문 해석 캐시 (질문·모델·프롬프트 버전당 1행)
| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| `key` | text | ❌ | PK. `sha256(prompt_version + model + query_norm)` |
| `query_norm` | text | ❌ | 정규화한 질문 (앞뒤·연속 공백 정리, 소문자) |
| `model` / `prompt_version` | text | ❌ | 둘 중 하나가 바뀌면 새로 해석 |
| `result` | jsonb | ❌ | 질문 해석 LLM 출력 그대로 (`{query_type, keywords, filters}`, API_SPEC 10-4) |
| `created_at` | timestamptz | ❌ | 유효 기간 7일의 시작 |
- `SEARCH_INTERPRET_CACHE=true`일 때만 씁니다. **기본은 꺼짐**이라 평소에는 빈 테이블입니다.
- 성공한 해석만 저장합니다. 시간 초과·실패는 저장하지 않습니다.
- 7일이 지난 행은 쓰지 않습니다. 새 해석을 저장할 때 지난 행을 지웁니다.
- 질문 글은 있지만 사용자 id는 저장하지 않습니다. 모든 사용자가 같이 씁니다.

### 3-9. `company_profiles` — 기업 1개 = 1행 (샘플 + 사용자 기업)
| 컬럼 | 타입 | NULL | 기본값 | 설명 |
|---|---|---|---|---|
| `id` | bigint | ❌ | identity | PK |
| `owner_id` | uuid | ✅ | `auth.uid()` | FK `auth.users.id`, ON DELETE CASCADE. null = 공용 샘플 |
| `based_on` | bigint | ✅ | | FK `company_profiles.id` (샘플), ON DELETE SET NULL. 내 사본일 때 |
| `name` | text | ❌ | | 기업명 (유일한 필수값) |
| `is_pre_founder` | boolean | ✅ | | 예비창업자 여부. null = 모름 |
| `founded_at` | date | ✅ | | 개업일. 업력은 판단 기준일로 계산 (저장 안 함) |
| `founder_birth` | date | ✅ | | 대표자 생년월일. 나이는 판단 기준일로 계산 |
| `business_status` | text | ✅ | | `operating` / `suspended` / `closed` |
| `is_registered` | boolean | ✅ | | 사업자 등록 여부 |
| `region` | text | ✅ | | 소재지 표준 시도명 (부록 B) |
| `region_sigungu` | text | ✅ | | 소재지 시군구 (부록 B-1, `region`의 시군구여야 함). 세종은 없음 |
| `founder_region` | text | ✅ | | 대표자 주민등록상 주소 시도 (부록 B). 개인정보라 시군구까지만 받음 |
| `founder_sigungu` | text | ✅ | | 대표자 주소 시군구 (부록 B-1) |
| `company_size` | text | ✅ | | 기업 규모 `micro`(소상공인) / `small`(소기업) / `medium`(중기업) / `midsize`(중견기업) / `large`(대기업). 해당하는 가장 작은 범주 하나 |
| `annual_revenue` | bigint | ✅ | | 연매출 (원) |
| `employee_count` | int | ✅ | | 직원 수 (명) |
| `industry_ksic` | text | ✅ | | KSIC 대분류 코드 `A`~`U` (부록 C) |
| `industry_text` | text | ✅ | | 자유 업종 설명 (계획서용, 판정에 안 씀) |
| `extra_fields` | jsonb | ❌ | `'{}'` | 정해진 키 custom 값 (6-8). 키가 없으면 모름 |
| `planned_changes` | jsonb | ❌ | `'[]'` | 보완 계획 `[{field, value, by}]` (6-8) |
| `answers` | jsonb | ❌ | `'{}'` | 키 없는 custom 답 `{announcement_id: {rule_id: {answer, answered_at}}}` |
| `plan_info` | jsonb | ❌ | `'{}'` | 계획서용 정보. 표준 키 `item_name`·`item_summary`·`target_customer`·`problem`·`solution`·`business_model`·`founder_name`·`founder_career`·`team`·`budget_total`(원)·`budget`(`[{item, amount}]`) + 양식이 요구한 profile 키. 형식은 `schemas/plans.py` `PlanInfo` |
| `created_at` / `updated_at` | timestamptz | ❌ | `now()` | `updated_at`은 LLM 의견 캐시 무효화 기준 |
- 빈 값은 null(모름)입니다. `false`·`0`을 기본값으로 넣지 않습니다.
- 샘플(A사·B사)은 마이그레이션 시드로 넣습니다 (`owner_id = null`).
- `company_size`는 DB check 제약이 있습니다. `region_sigungu`·`founder_sigungu`는 DB 제약 없이 API가 `shared/sigungu.py` 표준값과 시도 짝을 검사합니다 (`POST /v1/companies/validate`, 판정 미리보기). 예비창업자는 `company_size`를 null로 둡니다.

### 3-9-1. `eligibility_opinions` — 정성 조건 LLM 의견 캐시 (기업·공고·조건당 1행)
| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| `id` | bigint | ❌ | PK |
| `company_id` | bigint | ❌ | FK `company_profiles.id`, ON DELETE CASCADE |
| `announcement_id` | bigint | ❌ | FK `announcements.id`, ON DELETE CASCADE |
| `rule_id` | text | ❌ | `eligibility_rules` 안의 조건 id (예: `r7`) |
| `company_updated_at` | timestamptz | ❌ | 의견을 만들 때의 `company_profiles.updated_at` |
| `analyzed_hash` | text | ❌ | 의견을 만들 때의 `announcement_analysis.analyzed_hash` |
| `opinion` | jsonb | ❌ | `{leaning: likely_met / likely_unmet / unclear, reason, company_fields: [...], quote, rule_key}`. `rule_key`는 조건 내용(종류·문구·원문)의 지문 |
| `model` / `prompt_version` | text | ❌ | |
| `created_at` | timestamptz | ❌ | |
- `company_updated_at`이나 `analyzed_hash`가 현재 값과 다르면 다시 만듭니다. 공고가 그대로여도 다시 분석하면 같은 `rule_id`가 다른 조건이 될 수 있으므로, `opinion.rule_key`가 없거나 지금 조건과 다를 때도 다시 만듭니다.
- 샘플 기업의 의견은 모든 사용자가 같이 씁니다 (비용 절약).

### 3-10. `business_plans` — 계획서 1개 = 1행 (기업·공고 조합당 1개, 작업 상태 포함)
| 컬럼 | 타입 | NULL | 기본값 | 설명 |
|---|---|---|---|---|
| `id` | bigint | ❌ | identity | PK |
| `owner_id` | uuid | ❌ | `auth.uid()` | FK `auth.users.id`, ON DELETE CASCADE |
| `company_id` | bigint | ❌ | | FK `company_profiles.id`, ON DELETE CASCADE (샘플이면 샘플 id) |
| `announcement_id` | bigint | ❌ | | FK `announcements.id`, ON DELETE CASCADE |
| `template_source` | text | ❌ | | `designated` / `guideline` / `default` / `custom`(양식이 없거나 못 읽은 공고에서 사용자가 입력한 목차) |
| `template_ref` | text | ✅ | | 파일 id 또는 `psst`·`rnd` 등 |
| `variant` | text | ✅ | | 사용한 양식 종류 (예: `예비창업자용`) |
| `sections_def` | jsonb | ❌ | | 생성 시점 섹션 정의 스냅샷 (6-9). 사용자가 입력·편집한 목차도 여기에. 새 섹션 key는 `u1`, `u2` … |
| `sections_edited` | boolean | ❌ | `false` | 공고에서 뽑은 목차(`designated`·`guideline`)를 사용자가 고쳤는지 → "공고 양식과 다를 수 있음" (FR-PLN-27) |
| `inputs` | jsonb | ❌ | `'{}'` | 이 공고 전용 답 `{key: value}` |
| `status` | text | ❌ | `'queued'` | `queued` / `running` / `done` / `failed` |
| `step` | text | ✅ | | `load` / `generate` / `code_check` / `evaluate` / `improve` / `finalize` |
| `iteration` | int | ❌ | `0` | 개선 회차 (최대 2) |
| `needs_info` | jsonb | ❌ | `'[]'` | 추가 정보 질문 (6-10) |
| `eligibility_overall` | text | ✅ | | 생성 요청 시 자격 결과 스냅샷 |
| `company_updated_at` | timestamptz | ❌ | | 생성 당시 기업 `updated_at` |
| `analyzed_hash` | text | ❌ | | 생성 당시 분석 `analyzed_hash` |
| `models` | jsonb | ❌ | | `{"generate": "...", "evaluate": "..."}` |
| `prompt_version` | text | ❌ | | |
| `warnings` | jsonb | ❌ | `'[]'` | `cost_cap_reached`, `default_template` 등 |
| `error_code` / `error` | text | ✅ | | `cost_cap_reached` / `server_restarted` / `stalled` / `internal` |
| `heartbeat_at` | timestamptz | ✅ | | 노드 진행마다 갱신 |
| `created_at` / `started_at` / `finished_at` / `updated_at` | timestamptz | | | |
- 한 번 생성한 계획서를 "다시 생성"하면 같은 행을 재사용하고 섹션 버전은 모두 지웁니다.

### 3-10-1. `plan_section_versions` — 섹션 버전 1개 = 1행
| 컬럼 | 타입 | NULL | 설명 |
|---|---|---|---|
| `id` | bigint | ❌ | PK |
| `plan_id` | bigint | ❌ | FK `business_plans.id`, ON DELETE CASCADE |
| `section_key` | text | ❌ | `sections_def`의 섹션 키 (예: `s3`) |
| `version` | int | ❌ | 섹션 안에서 1부터 증가 |
| `source` | text | ❌ | `generated` / `improved` / `user_edit` |
| `parent_version` | int | ✅ | 무엇을 고친 버전인지 |
| `iteration` | int | ❌ | 만들어진 개선 회차 (생성 0, 개선 1·2, 편집은 직전 값) |
| `text` | text | ❌ | 섹션 본문 |
| `char_count` | int | ❌ | 분량 검사용 (공백 포함) |
| `code_checks` | jsonb | ✅ | 필수 조건 검증 결과 (6-11) |
| `evaluation` | jsonb | ✅ | 공식 기준·루브릭 평가 (6-11). 편집 직후는 null(미평가) |
| `scores` | jsonb | ✅ | 코드 환산 점수 `{rubric_total, rubric_max, official_total, official_max}` |
| `eval_cache_key` | text | ✅ | 평가 캐시 키 |
| `adopted` | boolean | ❌ | 이 섹션의 현재 채택 버전 |
| `created_at` / `evaluated_at` | timestamptz | | |

---

## 4. 인덱스·제약

| 테이블 | 이름 | 정의 | 용도 |
|---|---|---|---|
| `announcements` | `announcements_source_uq` | UNIQUE (`source`, `source_id`) | upsert 기준 |
| `announcements` | `announcements_apply_end_idx` | btree (`apply_end`) | 마감 필터·정렬 |
| `announcements` | `announcements_duplicate_of_idx` | btree (`duplicate_of`) | 중복 묶기 |
| `announcements` | `announcements_region_idx` | GIN (`region`) | 지역 필터 |
| `announcements` | `announcements_category_std_idx` | btree (`category_std`) | 분야 필터 |
| `announcements` | `announcements_title_trgm_idx` | GIN (`title gin_trgm_ops`) | 키워드 검색 (제목) |
| `announcements` | `announcements_summary_trgm_idx` | GIN (`summary gin_trgm_ops`) | 키워드 검색 (요약) |
| `announcements` | — | `check (category_std in ('자금','기술개발','창업·사업화','인력','수출·글로벌','판로·내수','경영·컨설팅·교육','시설·공간','기타'))` | |
| `announcement_embeddings` | `announcement_embeddings_pkey` | PK (`announcement_id`, `model`) | upsert 기준 |
| `announcement_embeddings` | `announcement_embeddings_hnsw_idx` | HNSW (`embedding vector_cosine_ops`) | 의미 검색 |
| `announcements` | — | `check (source in ('bizinfo','kstartup'))` | |
| `announcement_files` | `announcement_files_order_uq` | UNIQUE (`announcement_id`, `kind`, `seq`) WHERE `parent_file_id is null` | 첨부 동기화 기준 |
| `collect_runs` | `collect_runs_one_running_uq` | UNIQUE (`status`) WHERE `status = 'running'` | 동시 실행 차단 |
| `analysis_jobs` | `analysis_jobs_active_uq` | UNIQUE (`announcement_id`) WHERE `status in ('queued','running')` | 공고당 대기·실행 중 1건 (요청 합치기) |
| `analysis_jobs` | — | `check (status in ('queued','running','done','failed'))` | |
| `announcement_analysis` | `announcement_analysis_announcement_uq` | UNIQUE (`announcement_id`) | 공고당 1행 |
| `llm_calls` | `llm_calls_job_idx` | btree (`job_id`) | 작업별 비용 합계 |
| `llm_calls` | `llm_calls_created_idx` | btree (`created_at`) | 일별 비용 집계 |
| `search_interpretations` | `search_interpretations_created_idx` | btree (`created_at`) | 7일 지난 행 삭제 |
| `company_profiles` | `company_profiles_copy_uq` | UNIQUE (`owner_id`, `based_on`) WHERE `based_on is not null` | 같은 샘플의 내 사본 1개 |
| `company_profiles` | `company_profiles_owner_idx` | btree (`owner_id`) | 내 기업 목록 |
| `company_profiles` | — | `check (industry_ksic ~ '^[A-U]$')`, `check (business_status in ('operating','suspended','closed'))`, `check (annual_revenue >= 0 and employee_count >= 0)` | |
| `business_plans` | `business_plans_combo_uq` | UNIQUE (`owner_id`, `company_id`, `announcement_id`) | 조합당 1개 |
| `business_plans` | — | `check (status in ('queued','running','done','failed'))`, `check (iteration between 0 and 2)` | |
| `plan_section_versions` | `plan_section_versions_uq` | UNIQUE (`plan_id`, `section_key`, `version`) | |
| `plan_section_versions` | `plan_section_versions_adopted_uq` | UNIQUE (`plan_id`, `section_key`) WHERE `adopted` | 섹션당 채택 1개 |
| `plan_section_versions` | `plan_section_versions_cache_idx` | btree (`plan_id`, `eval_cache_key`) | 평가 캐시 조회 |
| `eligibility_opinions` | `eligibility_opinions_uq` | UNIQUE (`company_id`, `announcement_id`, `rule_id`) | upsert 기준 |
| `usage_events` | `usage_events_user_idx` | btree (`user_id`, `action`, `created_at`) | 사용자별 하루 사용량 |
| `usage_events` | `usage_events_ip_idx` | btree (`ip_hash`, `action`, `created_at`) | IP별 하루 사용량 |
| `usage_events` | — | `check (action in ('analysis','plan','reeval'))` | |
|  |  |  |  |

---

## 5. RLS 정책

| 테이블 | SELECT | INSERT / UPDATE / DELETE |
|---|---|---|
| `announcements` | 모두 (`using (true)`) | 정책 없음 → service role(API 서버)만 |
| `announcement_files` | 모두 (`using (true)`) | 정책 없음 → service role만 |
| `announcement_embeddings` | 정책 없음 → 웹에서 읽기 불가 (검색은 API 서버가 RPC로) | 정책 없음 → service role만 |
| `collect_runs` | 정책 없음 → 웹에서 읽기 불가 | 정책 없음 → service role만 |
| `usage_events` | 정책 없음 → 웹에서 읽기 불가 (남은 횟수는 `GET /v1/me`) | 정책 없음 → service role만 |
| `announcement_analysis` | 모두 (`using (true)`) | 정책 없음 → service role만 |
| `eligibility_opinions` | 정책 없음 → 판정 응답으로만 | 정책 없음 → service role만 |
| `analysis_jobs` | 정책 없음 → 상태는 `GET /v1/analysis-jobs/{id}` | 정책 없음 → service role만 |
| `llm_calls` | 정책 없음 | 정책 없음 → service role만 |
| `search_interpretations` | 정책 없음 | 정책 없음 → service role만 |
| `company_profiles` | `owner_id is null or owner_id = auth.uid()` | `owner_id = auth.uid()` (using + with check) |
| `business_plans` | `owner_id = auth.uid()` | DELETE만 `owner_id = auth.uid()`, 나머지 쓰기는 service role만 |
| `plan_section_versions` | 계획서가 내 것일 때 (`exists` 조인) | 정책 없음 → service role만 |
|  |  |  |

```sql
alter table announcements enable row level security;
create policy "public read" on announcements for select using (true);

alter table announcement_files enable row level security;
create policy "public read" on announcement_files for select using (true);

alter table announcement_embeddings enable row level security;  -- 정책 없음
alter table announcement_analysis enable row level security;
create policy "public read" on announcement_analysis for select using (true);
alter table analysis_jobs enable row level security;  -- 정책 없음
alter table eligibility_opinions enable row level security;  -- 정책 없음
alter table llm_calls enable row level security;  -- 정책 없음
alter table search_interpretations enable row level security;  -- 정책 없음
alter table collect_runs enable row level security;  -- 정책 없음
alter table usage_events enable row level security;  -- 정책 없음

alter table company_profiles enable row level security;
create policy "read samples and mine" on company_profiles
  for select using (owner_id is null or owner_id = auth.uid());
create policy "write mine" on company_profiles
  for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());

alter table business_plans enable row level security;
create policy "read mine" on business_plans for select using (owner_id = auth.uid());
create policy "delete mine" on business_plans for delete using (owner_id = auth.uid());

alter table plan_section_versions enable row level security;
create policy "read mine" on plan_section_versions for select using (
  exists (select 1 from business_plans p where p.id = plan_id and p.owner_id = auth.uid()));
```
- 샘플 기업(`owner_id is null`)은 쓰기 정책에 걸리지 않아 사용자가 수정·삭제할 수 없습니다. 수정하면 내 사본을 새로 만듭니다.

---

## 6. JSONB 구조

### 6-1. `collect_runs.source_counts`
```json
{
  "bizinfo":  { "fetched": 1071, "inserted": 4, "updated": 2, "unchanged": 1065, "skipped": 0, "error": null },
  "kstartup": { "fetched": 130,  "inserted": 3, "updated": 0, "unchanged": 127,  "skipped": 0, "error": "HTTP 500 after 3 retries" }
}
```

### 6-2. `announcements.raw`
- 출처 API 응답 1건을 그대로 저장합니다. 형식은 [API_SPEC 10장](API_SPEC.md#10-외부-api-수집이-호출하는-api)을 참고하세요.

### 6-3. `announcement_analysis` 공통 값 형식
JSONB 안의 값 하나마다 상태와 근거를 붙입니다. 구조 원본은 `schemas/analysis_v1.py` (Pydantic).
```json
{
  "status": "found",
  "value": "공고일 기준 서울 소재 예비창업자 또는 업력 3년 이내 기업",
  "evidence": [
    { "file_id": 5121, "line": 42, "quote": "공고일 기준 서울특별시에 소재한 예비창업자 또는 창업 3년 이내 기업" }
  ]
}
```
| `status` | 의미 |
|---|---|
| `found` | 찾음. `evidence` 1개 이상 필수, `quote`는 `parsed_text`에 실제로 있어야 함 (저장 기준. LLM 응답을 받을 때는 근거가 빈 `found`도 받아 두고 근거 검증이 `not_found`로 내림) |
| `not_found` | 문서를 다 읽었지만 없음 |
| `not_applicable` | 이 공고에는 해당 없음 (예: 사업계획서를 받지 않음) |
| `unavailable` | 확인 불가 — 그 정보가 있을 파일을 읽지 못했거나 비용 상한으로 추출을 생략 |
- PDF는 `line` 대신 `page`를 씁니다.
- API의 제외 대상이 null이어도 `not_found`이지 "제외 조건 없음"이 아닙니다.

### 6-4. `announcement_files.doc_types`
```json
[
  { "lines": [1, 180],   "type": "notice" },
  { "lines": [181, 240], "type": "application_form" },
  { "lines": [241, 420], "type": "plan_template", "variant": "예비창업자용", "duplicate_of": null },
  { "lines": [421, 520], "type": "plan_template", "variant": "예비창업자용", "duplicate_of": { "file_id": 5122, "lines": [1, 99] } }
]
```
`type`: `notice` / `application_form` / `plan_template` / `evaluation_table` / `guideline` / `faq` / `pledge` / `consent` / `other`

### 6-5. `announcement_analysis.warnings`
```json
[
  { "code": "file_conflict", "message": "지원 금액이 공고문(5천만 원)과 지침(4천만 원)에서 다름. 공고문 값 사용", "file_ids": [5121, 5123] },
  { "code": "file_failed", "message": "평가표.hwp 파싱 실패", "file_ids": [5124] },
  { "code": "guideline_referenced", "message": "공고문에 '시행지침 참조' 문구. 지침 파일 포함" },
  { "code": "input_truncated", "message": "분량 초과로 FAQ 일부 제외" },
  { "code": "cost_cap_reached", "message": "비용 상한 도달로 제출서류 추출 생략" },
  { "code": "evidence_invalid", "message": "근거를 확인하지 못해 뺀 값: 조건 '…': 근거 확인 실패" },
  { "code": "rule_normalized", "message": "조건 '매출 10억 이하': 금액이 원 단위가 아님 → 직접 확인 조건으로" },
  { "code": "extract_failed", "message": "template 추출 실패 (형식 오류)" },
  { "code": "exclusions_missing", "message": "원문에 신청 제외·제한 대상 표현이 있지만 제외 조건을 찾지 못했습니다. 원문을 확인하세요." }
]
```
- `evidence_invalid`: 재추출 후에도 근거 인용이 원문에 없어 버린 값, 또는 근거 없이 `found`로 온 값 (FR-ANA-08)
- `rule_normalized`: 허용 필드·단위·표준값에 맞지 않아 `custom`으로 내린 조건, OR 묶음에서 꺼낸 제외 조건, 뒤집힌 비교를 바로잡은 조건(예: 휴·폐업이나 업종 제외를 `not_in`으로 뽑은 것), 겹쳐서 뺀 "국내 기업" 조건, 사람 확인으로 바꾼 팀·컨소시엄 조건, 대표자 칸에 들어간 다른 사람(근로자 등) 조건, 서로 다른 필수 조건이나 신청 유형별(개인·팀) 조건이 섞인 OR 묶음을 풀거나 확인 경고를 단 경우, 또는 협약일 기준 조건을 보완 가능으로 바꾼 경우 (FR-ELG-09)
- `extract_failed`: 재추출까지 형식 오류로 실패한 그룹 (그 칸은 `not_found`/`unavailable`)
- `exclusions_missing`: 원문에 "지원 제외·신청 불가·참여 제한" 같은 표현이 있는데 제외 조건이 0개라 1회 다시 뽑았지만 여전히 0개 (처음 결과를 둠)

### 6-6. Storage
| 버킷 | 공개 | 경로 | 설명 |
|---|---|---|---|
| `announcement-files` | 비공개 | `{announcement_id}/{file_id}/file.{확장자}` | 첨부 원본. API 서버만 접근. ZIP 내부 파일도 각자 경로. Storage가 한글 등 ASCII가 아닌 키를 거부하므로(InvalidKey) 원본 파일명은 `announcement_files.name`에만 둡니다 |

---

### 6-7. `announcement_analysis.eligibility_rules` (자격 판정 입력)
```json
{
  "status": "found",
  "reference_date": { "type": "notice_date", "value": null, "evidence": [ { "file_id": 5121, "line": 40, "quote": "공고일 기준" } ] },
  "root": {
    "op": "AND",
    "items": [
      { "id": "g1", "op": "OR", "rules": [
        { "id": "r1", "kind": "eligibility", "field": "is_pre_founder", "op": "eq", "value": true, "text": "예비창업자", "evidence": [ … ] },
        { "id": "r2", "kind": "eligibility", "field": "business_age_years", "op": "lte", "value": 3, "unit": "year", "text": "창업 3년 이내 기업", "evidence": [ … ] }
      ] },
      { "id": "r3", "kind": "eligibility", "field": "region", "op": "in", "value": ["서울"], "text": "서울 소재",
        "remediable": true,
        "remediation": { "text": "협약 체결 전까지 서울로 이전 시 인정", "deadline_type": "before_agreement", "deadline": null },
        "evidence": [ … ] },
      { "id": "r4", "kind": "exclusion", "field": "custom", "custom_key": "tax_delinquent", "op": "eq", "value": true, "text": "국세·지방세 체납 기업", "evidence": [ … ] },
      { "id": "r5", "kind": "eligibility", "field": "custom", "custom_key": null, "qualitative": true, "text": "AI 기술 기반 혁신 아이템 보유", "evidence": [ … ] }
    ]
  }
}
```
| 항목 | 값 |
|---|---|
| `field` | `business_age_years` / `region` / `annual_revenue` / `employee_count` / `founder_age` / `industry` / `business_status` / `is_pre_founder` / `company_size` / `founder_region` / `custom` |
| `op` | `eq` / `neq` / `lte` / `gte` / `between` / `in` / `not_in` |
| `unit` | `won` / `person` / `year` (값은 이 단위로 정규화된 숫자) |
| `kind` | `eligibility`(만족해야 함) / `exclusion`(해당하면 불충족) |
| `custom_key` | 6-8의 정해진 키 또는 null |
| `qualitative` | true면 코드 비교 불가 → LLM 의견 |
| `remediation.deadline_type` | `date` / `before_deadline` / `before_agreement` / `text` |
| `reference_date.type` | `date` / `notice_date` / `deadline` / `agreement_date` / `not_found` |
- `industry` 조건의 `value`는 KSIC 대분류 코드 배열. 대분류로 바꾸지 못하면 `field = custom`, `qualitative = true`.
- `region`·`founder_region` 조건의 `value`는 `"시도"` 또는 `"시도 시군구"` 배열 (예: `["경북 경주시"]`, 부록 B-1). 시군구까지 정한 조건은 기업 시군구를 모르면 판단 불가, 시도가 다르면 불충족. `founder_region`은 사업장이 아닌 대표자 주민등록상 주소.
- `company_size` 조건의 `value`는 해당 범주 배열 (`in`/`not_in`): 중소기업 = `["micro","small","medium"]`, 소상공인 = `["micro"]`, 중소·중견 = `+ "midsize"`.
- 중첩은 `root` 아래 1단계까지 (`items` 안의 `{id, op, rules}`). 그룹 `id`(예: `g1`)는 판정 응답(API_SPEC 8-1)의 `groups[].id`·`conditions[].group`과 연결됩니다.
- OR 그룹은 "하나만 맞으면 되는 대안"만: 같은 필드끼리, 창업 단계(`is_pre_founder`·`business_age_years`·`business_status`)끼리, 또는 키 없는 `custom`이 섞인 경우. 서로 다른 필수 조건(예: `founder_age` OR `founder_region`)이 섞이면 정규화에서 각각 최상위로 꺼냅니다(`rule_normalized`). 창업 단계와 다른 필드가 섞이면 그대로 두고 경고만 남깁니다. 묶음의 조건이 모두 신청 유형으로 시작하고("개인 신청자는 …" / "팀 신청자는 …") 유형이 2개 이상이면, 키 없는 `custom`이 섞여도 대안이 아니라 유형별 조건이므로 각각 최상위로 꺼냅니다(`rule_normalized`, E2E 12/20 N15). "(개인: A 그리고 B) 또는 (팀: C 그리고 D)" 같은 2단계는 지금 형식으로 표현할 수 없어 Schema v1 합의 때 정합니다 (E2E 12/20 N6).
- 기업 갈래를 펼친 OR: 예비창업자 조건이 있는 OR 묶음에 `region`과 다른 종류의 기업 조건(업력·규모 등)이 함께 있으면, 기업은 모두 갖춰야 하는 조건으로 보고 "예비창업자 또는 각 조건" 묶음 여러 개로 나눕니다(`g1`, `g1_2` …, 예비창업자 조건은 새 id로 복사). 묶음 안의 "…하여야 함" 조건은 `qualitative = true`로 최상위에 꺼냅니다(`rule_normalized`).
- 업종 제외 조건이 `not_in`·`neq`인데 문구·근거에 "아닌·이외·외·…만 가능" 같은 표현이 없으면 `in`으로 바로잡습니다. 예: "도·소매업 지원 불가" → `in ["G"]`.
- 팀·단체·컨소시엄으로 시작하는 키 없는 `custom` 자격 조건은 `qualitative = true`(사람 확인)로 둡니다. "국내 기업"은 같은 원문 줄을 근거로 한 다른 자격 조건이 있으면 뺍니다.
- 협약일 기준 조건: 바꿀 수 있는 필드(`region`·`founder_region`·`business_status`)인데 근거·문구에 협약일 기준 표현("협약일 기준", "협약 체결 전까지" 등)이 있거나 공고의 `reference_date.type`이 `agreement_date`이면, LLM이 `remediable=false`로 내도 정규화에서 `remediable=true`, `remediation.deadline_type=before_agreement`로 바꿉니다(`rule_normalized`). 나이·업력처럼 바꿀 수 없는 조건은 그대로 둡니다 (E2E 12/20 N9).
- 대표자 칸에 다른 사람 조건: `founder_age`·`founder_region`인데 `text`에 근로자·직원·종업원·재직자·채용·인턴·팀원 등이 있거나, 근거 `quote`에만 있고 `text`에 "대표"가 없으면 정규화에서 `custom`으로 내립니다(`rule_normalized`). 예: "기숙사 이용근로자 만 19~39세"가 `founder_age`로 추출된 경우 (E2E 12/20 N14).
- 기창업자 대상 조건: `text`가 "기창업자는 …", "기창업자가 …", "기존 사업자는 …", "기창업자의 경우 …"처럼 기창업자로 대상을 한정하면(LLM이 문구에서 대상을 빼도 근거 `quote`가 그렇게 시작하면 같음. 단 인용에 "예비창업자"도 있으면 아님), 판정에서 예비창업자(`is_pre_founder = true`)에게는 충족(해당 없음, `company_value` "예비창업자 (기창업자 대상 조건 아님)")으로 둡니다. 질문·정성 의견을 만들지 않습니다. "기창업자만"·"기창업자에 한해"는 예비창업자를 막는 조건이라 해당하지 않습니다 (E2E 12/20 N11·N11-b).

### 6-8. `company_profiles.extra_fields`·`planned_changes`
```json
// extra_fields — 정해진 키. 키가 없으면 모름
{
  "business_type": "individual",          // corporation / individual
  "tax_delinquent": false,
  "participation_restricted": false,
  "prior_support": ["2025 예비창업패키지"],
  "certifications": ["venture"],          // venture / innobiz / mainbiz / women / social …
  "founder_gender": null,
  "is_restart": false,
  "ip_count": 1
}
// planned_changes — 보완 계획
[ { "field": "region", "value": "서울", "by": "2027-02-28" } ]
```
- `prior_support`는 사업명 배열이 원칙이며, 판정 화면의 답처럼 글자로 저장돼 있으면 쉼표·줄바꿈으로 나눠 읽습니다. "없음"은 빈 배열, 빈 글자는 모름입니다.
- 지역 계획(`region`·`founder_region`)의 `value`는 `"서울"` 또는 `"경북 경주시"`처럼 시도·시군구를 함께 적습니다.

---

### 6-9. `business_plans.sections_def`
```json
[
  { "key": "s3", "title": "실현 가능성 (사업비 집행 계획 포함)", "guidance": "…", "max_chars": 2000,
    "blind": true, "budget": { "total_key": "budget_total", "items_required": true },
    "required_inputs": [ { "key": "budget", "label": "사업비 항목별 금액", "scope": "profile" } ],
    "official_criteria": [ { "id": "c2", "name": "실현 가능성", "points": 30 } ] }
]
```

- `budget`이 있는 섹션은 `required_inputs`에 `total_key`가 없어도 그 키(총 사업비, `scope: profile`)를 필수 입력으로 봅니다 (`budget_sum` 검사에 필요).

### 6-10. `business_plans.needs_info`
```json
[ { "section_key": "s4", "key": "target_market_size", "label": "목표 시장 규모와 출처", "reason": "성장 전략에 시장 규모 수치가 필요하지만 입력된 정보에 없음", "scope": "profile" } ]
```
- `scope`는 `key`가 `plan_info` 표준 키면 `profile`, 아니면 `plan`입니다.
- 개선을 거친 버전에 `unknown_number`가 남으면 `key: "number_evidence"`(`scope: plan`)로 근거를 묻습니다 (TC-PLN-04).

### 6-11. `plan_section_versions.code_checks`·`evaluation`
```json
// code_checks
[
  { "check": "length", "ok": true, "value": 1840, "limit": 2000 },
  { "check": "budget_sum", "ok": false, "value": 48000000, "expected": 50000000 },
  { "check": "missing", "ok": true },
  { "check": "blind", "ok": false, "found": ["에이랩"] },
  { "check": "unknown_number", "ok": false, "numbers": [ { "text": "연 30% 성장", "normalized": "30%" } ] },
  { "check": "style_structure", "ok": true, "value": 0, "limit": 300 },
  { "check": "kpi", "ok": false, "value": 0 }
]
// evaluation
{
  "official": [ { "criterion_id": "c2", "grade": 3, "points": 18, "max": 30, "quote": "…", "reason": "…" } ],
  "rubric": [
    { "item": "specificity", "grade": 2, "quote": "…", "reason": "고객 불편이 일반론에 그침", "suggestion": "대상 고객의 현재 재고 관리 방식과 손실 사례를 구체적으로" }
  ],
  "preferences": [ { "text": "여성 대표 기업 가점 2점", "applies": false } ],
  "needs_info": [ … ],
  "invalid": []   // 인용이 본문에 없거나 등급이 0~5 밖이라 재평가 후에도 무효인 item·criterion_id. 하나라도 있으면 scores = null (평가 실패)
}
```
| 루브릭 `item` | 배점 |
|---|---|
| `completeness` 완전성 | 20 |
| `specificity` 구체성 | 20 |
| `evidence` 근거성 | 20 |
| `consistency` 일관성 | 15 |
| `feasibility` 실현 가능성 | 15 |
| `differentiation` 차별성 | 10 |
- `code_checks`의 `check`: `missing`(본문 비어 있음) · `length`(공백 포함, `max_chars` 있을 때) · `budget_sum`(표 행의 금액 합 = `budget_total`, 합계 행 제외. 표가 없을 때만 목록(`-`) 행을 더함. 행마다 '원'이 붙은 첫 금액, 없으면 1,000 이상의 단위 없는 첫 숫자) · `blind`(`blind` 섹션, `found` = 노출된 기업명·대표자명) · `unknown_number`(허용 사실에 없는 값. %는 허용 사실 속 %와만 비교) · 참고 검사 `style_structure`(개조식이 아닌 줄 중 `limit`(300)자 넘는 줄글 줄 수 = `value`, 0이면 통과) · `kpi`(단위가 붙은 금액·비율·수량 개수 = `value`, 1 이상이면 통과. 연도·기간 제외). 참고 검사는 본문이 비면 넣지 않고, 실패해도 미달 섹션이 아닙니다 (TRD 4-6 decide)
- 배점 = 등급(0~5) / 5 × 항목 배점 (코드). `rnd` 양식은 측정 방법 없는 정량 목표면 구체성 등급 상한 2.

---

## 7. DB 함수 (RPC)

API 서버가 service role로 호출합니다. 웹에는 실행 권한을 주지 않습니다 (`revoke execute ... from anon, authenticated`).

### 7-1. `search_keyword` — 키워드 검색
```sql
create function search_keyword(
  keywords text[],                 -- 이스케이프된 키워드, 최대 8개
  open_only boolean default true,
  regions text[] default null,     -- null이면 지역 조건 없음
  categories text[] default null,
  sources text[] default null,
  match_count int default 50
) returns table (id bigint, score int)
language sql stable
set search_path = public, extensions  -- vector·pg_trgm 연산자가 extensions 스키마에 있음
as $$
  select a.id,
         sum( (case when a.title   ilike '%' || k || '%' then 2 else 0 end)
            + (case when a.summary ilike '%' || k || '%' then 1 else 0 end) )::int as score
  from announcements a
  cross join unnest(keywords) as k
  where (not open_only or a.apply_end is null or a.apply_end >= (now() at time zone 'Asia/Seoul')::date)
    and (regions is null or a.region is null or cardinality(a.region) = 0 or a.region && (regions || '전국'::text))
    and (categories is null or a.category_std = any(categories))
    and (sources is null or a.source = any(sources))
  group by a.id, a.apply_end
  having sum( (case when a.title ilike '%' || k || '%' then 2 else 0 end)
            + (case when a.summary ilike '%' || k || '%' then 1 else 0 end) ) > 0
  order by score desc, a.apply_end asc nulls last
  limit match_count;
$$;
```
- `ilike '%키워드%'`는 trigram GIN 인덱스를 씁니다. 단, 2글자 키워드("농업")는 trigram이 적어 인덱스 효과가 작습니다. 약 1,200건이라 전체를 훑어도 수 ms입니다.

### 7-2. `search_vector` — 의미 검색
```sql
create function search_vector(
  query_embedding vector(1536),
  model_name text,                 -- EMBEDDING_MODEL
  open_only boolean default true,
  regions text[] default null,
  categories text[] default null,
  sources text[] default null,
  match_count int default 50
) returns table (id bigint, distance float)
language sql stable
set search_path = public, extensions  -- vector·pg_trgm 연산자가 extensions 스키마에 있음
as $$
  select a.id, e.embedding <=> query_embedding as distance
  from announcement_embeddings e
  join announcements a on a.id = e.announcement_id
  where e.model = model_name
    and (not open_only or a.apply_end is null or a.apply_end >= (now() at time zone 'Asia/Seoul')::date)
    and (regions is null or a.region is null or cardinality(a.region) = 0 or a.region && (regions || '전국'::text))
    and (categories is null or a.category_std = any(categories))
    and (sources is null or a.source = any(sources))
  order by e.embedding <=> query_embedding
  limit match_count;
$$;
```
- 필터가 강하면 HNSW가 먼저 고른 후보 중 상당수가 걸러져 50건보다 적게 나올 수 있습니다. 결과가 모자라면 `set local hnsw.ef_search = 200`으로 후보를 늘립니다.

### 7-3. `adopt_section_version` — 섹션 채택 버전 바꾸기
```sql
adopt_section_version(p_plan_id bigint, p_section_key text, p_version int) returns void
```
- 기존 채택 내리기 → 새 버전 올리기를 한 트랜잭션으로 실행합니다. 없는 버전이면 예외를 내고 내리기까지 되돌립니다 (섹션이 채택 버전 없이 남지 않음).
- `POST /v1/plans/{id}/sections/{key}/adopt`와 직접 편집(`PATCH`)이 씁니다. 실행 권한은 `service_role`만.

---

### 7-4. `search_browse` — 질문 없는 목록
```sql
search_browse(open_only boolean, regions text[], categories text[], sources text[],
              match_count int default 20, match_offset int default 0)
  returns table (id bigint, total bigint)
```
- 필터 규칙은 7-1·7-2와 같습니다. 정렬은 `apply_end asc nulls last, id` (마감 임박순, 날짜 없는 공고는 뒤로).
- 중복 묶기: `duplicate_of`로 연결된 기업마당 공고도 같은 필터를 통과하면 K-Startup 행은 빼고 기업마당 행만 남깁니다. `total`은 묶은 뒤 건수.
- service role만 실행 (`supabase/migrations/20261221000100_search_browse.sql`).

## 8. 마이그레이션 규칙

| 규칙 | 내용 |
|---|---|
| 도구 | Supabase CLI. 파일은 `supabase/migrations/<YYYYMMDDHHMMSS>_<설명>.sql` (`supabase migration new <설명>`) |
| 한 방향 | 적용된 마이그레이션 파일은 고치지 않습니다. 변경은 새 파일로 |
| 한 파일 한 주제 | 테이블 하나 또는 기능 하나 단위. 테이블을 만드는 파일에서 **RLS 활성화와 정책까지** 함께 작성 (RLS 없는 테이블이 잠깐이라도 생기지 않게) |
| 순서 | 확장(`vector`, `pg_trgm`) → 공고 → 사용자·한도 → 분석 → 기업·자격 → 계획서 → RPC 함수 → Storage 버킷 |
| 시드 | 샘플 기업 A사·B사는 `supabase/seed.sql` (로컬 `db reset` 때 적용). 운영에는 별도 마이그레이션 `..._seed_sample_companies.sql`로 1회 |
| 스키마 원본 일치 | JSONB 구조는 API 서버 Pydantic 모델이 원본. 컬럼·enum(check)을 바꾸면 같은 PR에서 Pydantic 모델과 이 문서를 함께 수정. API 서버 테스트에서 DB check 값과 Pydantic enum이 같은지 검사 |
| 파괴적 변경 | 컬럼 삭제·이름 변경은 2단계: ① 새 컬럼 추가·코드 전환 배포 ② 다음 마이그레이션에서 옛 컬럼 삭제 |
| 임베딩 모델 교체 | 차원이 같으면 스키마 변경 없이 `EMBEDDING_MODEL`만 바꿔 모델별 행을 추가하고 전환 (3-2-1). 차원이 다르면 `vector(n)` 컬럼에 들어가지 않으므로 새 마이그레이션으로 차원별 테이블(예: `announcement_embeddings_3072`)과 HNSW 인덱스를 추가한 뒤 전환하고, 옛 테이블은 다음 마이그레이션에서 삭제 |
| 로컬 확인 | `supabase db reset`(전체 재적용 + seed) 후 API 서버 테스트 통과 |
| 운영 적용 | main 병합 → CI에서 `supabase db push` (수동 승인 단계 후). API 서버 배포보다 **먼저** 적용 (새 코드가 새 컬럼을 기대하므로) |
| 리뷰 체크 | RLS 활성화 여부, 정책이 `auth.uid()` 기준인지, service role 전용 테이블에 정책이 없는지, 인덱스, `on delete` 규칙이 3-4 참조 규칙과 같은지 |

---

## 부록 A. 분야 매핑표 (`category_std`) — 초안

| `category_std` | 기업마당 `pldirSportRealmLclasCodeNm` | K-Startup `supt_biz_clsfc` |
|---|---|---|
| 자금 | 금융 | 융자, 융자ㆍ보증 |
| 기술개발 | 기술 | 기술개발(R&D) |
| 창업·사업화 | 창업 | 사업화 |
| 인력 | 인력 | 인력 |
| 수출·글로벌 | 수출 | 글로벌 |
| 판로·내수 | 내수 | 판로ㆍ해외진출 |
| 경영·컨설팅·교육 | 경영 | 멘토링ㆍ컨설팅ㆍ교육, 창업교육 |
| 시설·공간 | — | 시설ㆍ공간ㆍ보육 |
| 기타 | 기타 | 행사ㆍ네트워크, 매핑표에 없는 값 |

- 실제 응답(2026-12-19, 출처별 100건)에서 확인한 값: 기업마당은 표의 8개 값 모두. K-Startup은 표에 없던 `창업교육`·`융자ㆍ보증`이 나와(`eval/region-check.md`) 2026-12-19 A 제안대로 `창업교육` → 경영·컨설팅·교육, `융자ㆍ보증` → 자금으로 추가했습니다. `융자`는 명세 표기라 함께 둡니다.
- 매핑표는 API 서버 `collect/mapping.py`에 둡니다. 바꾸면 전체 공고의 `category_std`를 다시 계산합니다 (`content_hash`에는 넣지 않으므로 임베딩·분석은 영향 없음).

## 부록 B. 지역 표준화 (`region`)

| 원본 | 규칙 |
|---|---|
| 기업마당 `hashtags` | 쉼표로 나눈 값 중 시도명만 남김. `전남광주`·`전남광주통합특별시` → `전남`, `광주`. 정식 명칭(`경상남도`, `강원특별자치도`, `대구광역시` 등)도 짧은 이름으로 바꿔 인정 (2026-12-19 실제 응답에서 확인, `eval/region-check.md`) |
| K-Startup `supt_regin` | 그대로 사용 (`전국` 포함) |
| 공통 | 17개 시도(서울·부산·대구·인천·광주·대전·울산·세종·경기·강원·충북·충남·전북·전남·경북·경남·제주)가 모두 있으면 `{전국}` 하나로 저장 |

### 부록 B-1. 시군구 (`region_sigungu`·`founder_sigungu`, 조건 값의 시군구)
- 표: `apps/api/shared/sigungu.py` (17개 시도별 시·군·자치구 229개). 손으로 고치지 않고 `apps/api/scripts/gen_sigungu.py`로 다시 만듭니다.
- 출처: 행정표준코드관리시스템 법정동코드 전체자료 (2026-11-25 기준, 폐지 행 제외).
- 일반구(예: 수원시 장안구)는 상위 시(수원시)로 봅니다. 세종은 시군구가 없습니다.
- 원자료에는 광주·전남이 `전남광주통합특별시` 하나로 되어 있습니다. 17개 시도 표준을 유지하려고 하위 시군구를 옛 광주광역시(5개 구)·전라남도(22개 시군) 소속으로 나눴습니다.
- 원문 표기 정규화: `경상북도 경주시` → `경북 경주시`, `경주시`·`경주` → `경북 경주시`(전국에서 하나일 때만), `중구`처럼 여러 시도에 있으면 모름 (`shared/ksic.py` `normalize_area`).

## 부록 C. KSIC 대분류 (`industry_ksic`)

| 코드 | 대분류 | 코드 | 대분류 |
|---|---|---|---|
| A | 농업, 임업 및 어업 | L | 부동산업 |
| B | 광업 | M | 전문, 과학 및 기술 서비스업 |
| C | 제조업 | N | 사업시설 관리, 사업 지원 및 임대 서비스업 |
| D | 전기, 가스, 증기 및 공기 조절 공급업 | O | 공공 행정, 국방 및 사회보장 행정 |
| E | 수도, 하수 및 폐기물 처리, 원료 재생업 | P | 교육 서비스업 |
| F | 건설업 | Q | 보건업 및 사회복지 서비스업 |
| G | 도매 및 소매업 | R | 예술, 스포츠 및 여가관련 서비스업 |
| H | 운수 및 창고업 | S | 협회 및 단체, 수리 및 기타 개인 서비스업 |
| I | 숙박 및 음식점업 | T | 가구 내 고용활동 및 달리 분류되지 않은 자가소비 생산활동 |
| J | 정보통신업 | U | 국제 및 외국기관 |
| K | 금융 및 보험업 | | |

- 샘플: A사(AI 재고관리 SaaS) → `J`, B사(센서 제조) → `C`.
- 값은 API 서버 `shared/ksic.py`에 두고 웹 선택지는 API로 받습니다.

