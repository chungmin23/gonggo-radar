# 공고 레이더 API 명세 (API_SPEC)

| 항목 | 내용 |
|---|---|
| 버전 | v0.1 |
| 작성일 | 2026-12-13 |
| 작성 범위 | 공고 수집, 사용자 구분(익명 로그인), 공고 검색, 공고 분석, 기업 정보·자격 판정, 사업계획서 (전체) |
| 관련 문서 | [PRD.md](PRD.md) · [TRD.md](TRD.md) · [REQUIREMENTS.md](REQUIREMENTS.md) · [DATA_MODEL.md](DATA_MODEL.md) |

---

## 0. 공통 규칙

### 0-1. 기본 주소
| 서버 | 주소 | 비고 |
|---|---|---|
| API 서버 (FastAPI) | `{API_URL}` | 배포처 확정 후 기입 |
| 웹 (Next.js) | Vercel 배포 주소 | 화면. 공고 상세·기업·계획서 읽기는 Supabase 직접 |
| Supabase | `{SUPABASE_URL}` | `supabase-js`로 직접 접근하는 테이블은 각 장에 명시 |

### 0-2. 인증
| 방식 | 대상 | 헤더 |
|---|---|---|
| 관리자 비밀값 | `/internal/*` | `X-Admin-Secret: <ADMIN_SECRET>` |
| 사용자 토큰 (Supabase 익명 로그인) | `/v1/*` | `Authorization: Bearer <access token>` |

- 사용자 id는 토큰의 `sub`에서만 얻습니다. 요청 바디·쿼리로 `user_id`, `owner_id`를 받지 않습니다.
- 다른 사용자의 기업·계획서를 요청하면 403이 아니라 **404**를 돌려줍니다 (존재 여부를 숨김).

### 0-3. 오류 응답 형식
```json
{
  "error": {
    "code": "STRING_CODE",
    "message": "사람이 읽는 설명"
  }
}
```

| HTTP | code | 의미 |
|---|---|---|
| 400 | `INVALID_REQUEST` | 요청 형식 오류 |
| 401 | `UNAUTHORIZED` | 인증 실패 |
| 404 | `NOT_FOUND` | 대상 없음 |
| 409 | `CONFLICT` | 현재 상태와 충돌 |
| 409 | `ANALYSIS_REQUIRED` | 분석 결과가 없는 공고로 자격 판정·계획서 요청 |
| 409 | `ELIGIBILITY_UNMET` | 자격 극복 불가 공고에 확인 없이 계획서 생성 요청 |
| 409 | `PLAN_EXISTS` | 같은 기업·공고 계획서가 이미 있음 (`regenerate` 필요) |
| 409 | `PLAN_BUSY` | 계획서가 생성·평가 중이라 변경 불가 |
| 422 | `TEMPLATE_BLOCKED` | 양식 생성 차단 공고 (`details.blocked_reason`) |
| 422 | `TEMPLATE_REQUIRED` | 양식이 없는 공고에 목차(`sections`)도 연습용 기본 양식 선택(`use_default_template`)도 없이 계획서 생성 요청 |
| 400 | `INPUTS_MISSING` | 필수 추가 입력이 비어 있음 (`details.keys`) |
| 422 | `ANALYSIS_NOT_SUPPORTED` | 분석할 수 없는 공고 (기업마당과 연결되지 않은 K-Startup 공고) |
| 429 | `QUOTA_EXCEEDED` | 하루 한도 초과. `error.details`에 `action`, `limit`, `resets_at` 포함 |
| 500 | `INTERNAL` | 서버 오류 |

### 0-4. 페이지네이션
| 방식 | 사용처 | 파라미터 |
|---|---|---|
| offset | 질문 없는 공고 목록 | `limit` (기본 20, 최대 50), `offset` |
| 없음 (상위 N건) | 질문 있는 검색 | `limit` (기본 20, 최대 50). 순위가 검색마다 달라질 수 있어 페이지를 나누지 않음 |

---

## 1. 엔드포인트 목록

| 메서드 | 경로 | 설명 | 인증 | 호출 주체 | 요구사항 |
|---|---|---|---|---|---|
| POST | `/internal/collect` | 수집 수동 실행 (정기 실행은 API 서버 내부 스케줄러) | 관리자 비밀값 | 운영자 | FR-COL-01~09 |
| GET | `/internal/collect/runs` | 최근 수집 실행 목록 | 관리자 비밀값 | 운영자 | FR-COL-07 |
| GET | `/internal/collect/runs/{run_id}` | 수집 실행 1건 상세 | 관리자 비밀값 | 운영자 | FR-COL-07 |
| GET | `/v1/me` | 내 사용자 정보와 오늘 남은 횟수 | 사용자 토큰 | 웹 | FR-USR-06 |
| POST | `/v1/search` | 공고 검색 (질문 있음 / 질문 없는 목록) | 사용자 토큰 | 웹 | FR-SRC-01~08 |
| POST | `/v1/search/answer` | 검색 결과에 근거를 붙인 답 (RAG) | 사용자 토큰 | 웹 `/search?mode=ask` (프롬프트 검색 탭) | FR-SRC-12 |
| POST | `/v1/announcements/{id}/analysis` | 공고 분석 요청 (재사용·합류·새 작업) | 사용자 토큰 | 웹 | FR-ANA-01, FR-ANA-19 |
| GET | `/v1/analysis-jobs/{job_id}` | 분석 작업 진행 상태 | 사용자 토큰 | 웹 (폴링) | FR-ANA-02 |
| GET | `/v1/announcements/{id}/analysis` | 분석 결과 | 사용자 토큰 | 웹 | FR-ANA-10 |
| GET | `/v1/announcements/{id}/analysis/state` | 공고 상세의 AI 분석 칸 상태 | 사용자 토큰 | 웹 | FR-ANA-01, 02, 12, 19 |
| POST | `/v1/eligibility` | 자격 판정 (저장된 기업) | 사용자 토큰 | 웹 | FR-ELG-01~13 |
| POST | `/v1/eligibility/preview` | 저장 전 값으로 예상 판정 (코드만) | 사용자 토큰 | 웹 (기업 입력 화면) | FR-ELG-14 |
| GET | `/v1/companies/options` | 기업 입력 선택지 (KSIC 대분류, 지역·시군구, 기업 규모, 정해진 키) | 사용자 토큰 | 웹 | FR-CO-02 |
| GET | `/v1/search/filters` | 필터 선택지 (분야·지역·출처) | 사용자 토큰 | 웹 | FR-SRC-04 |
| GET | `/v1/plans/prepare` | 계획서 준비 정보 (양식·빠진 입력·자격 결과) | 사용자 토큰 | 웹 | FR-PLN-01, 02, 19, 20 |
| POST | `/v1/plans` | 계획서 생성 요청 | 사용자 토큰 | 웹 | FR-PLN-03~09, 16, 21 |
| GET | `/v1/plans/{id}` | 계획서 상태·섹션·점수 (폴링) | 사용자 토큰 | 웹 | FR-PLN-10, 16 |
| GET | `/v1/plans/{id}/sections/{key}/versions` | 섹션 버전 목록 (비교용) | 사용자 토큰 | 웹 | FR-PLN-17 |
| POST | `/v1/plans/{id}/sections/{key}/adopt` | 채택 버전 변경 | 사용자 토큰 | 웹 | FR-PLN-10 |
| PATCH | `/v1/plans/{id}/sections/{key}` | 섹션 직접 편집 (새 버전) | 사용자 토큰 | 웹 | FR-PLN-11 |
| POST | `/v1/plans/{id}/reevaluate` | 다시 평가 | 사용자 토큰 | 웹 | FR-PLN-11 |
| POST | `/v1/plans/{id}/sections/{key}/rewrite` | 추가 정보 반영해 섹션 다시 쓰기 | 사용자 토큰 | 웹 | FR-PLN-09 |
| GET | `/v1/plans/{id}/export.docx` | 채택 버전으로 DOCX 내려받기 | 사용자 토큰 | 웹 | FR-PLN-24 |
|  |  |  |  |  |  |

---

## 2. 공고 수집 (내부)

### 2-1. `POST /internal/collect`
수집을 **수동으로** 시작하고 바로 응답합니다. 실제 수집은 백그라운드에서 진행됩니다.
매일 정기 수집은 API 서버 내부 스케줄러가 하므로 이 API를 부르지 않습니다. 시연 직전 갱신이나 장애 복구에 씁니다.

**요청 헤더**
| 이름 | 필수 | 값 |
|---|---|---|
| `X-Admin-Secret` | ✅ | `ADMIN_SECRET` |

**요청 바디** (생략 가능)
| 필드 | 타입 | 기본값 | 설명 |
|---|---|---|---|
| `sources` | `("bizinfo" \| "kstartup")[]` | 둘 다 | 수집할 출처 |

```json
{ "sources": ["bizinfo", "kstartup"] }
```

**응답 202**
```json
{ "run_id": 129, "trigger": "manual", "status": "running", "started_at": "2026-12-14T04:12:30Z" }
```

**오류**
| HTTP | code | 상황 |
|---|---|---|
| 401 | `UNAUTHORIZED` | 비밀값 없음·불일치 |
| 409 | `CONFLICT` | `status=running`인 실행이 이미 있음. 응답에 진행 중인 `run_id` 포함 |
| 400 | `INVALID_REQUEST` | 알 수 없는 `sources` 값 |

### 2-2. `GET /internal/collect/runs`

**쿼리**
| 이름 | 타입 | 기본값 | 설명 |
|---|---|---|---|
| `limit` | int | 20 | 최대 100 |

**응답 200**
```json
{
  "items": [
    { "run_id": 128, "trigger": "schedule", "status": "done",
      "started_at": "2026-12-13T21:00:02Z", "finished_at": "2026-12-13T21:04:11Z" }
  ]
}
```

### 2-3. `GET /internal/collect/runs/{run_id}`

**응답 200**
```json
{
  "run_id": 128,
  "trigger": "schedule",
  "status": "done",
  "started_at": "2026-12-13T21:00:02Z",
  "finished_at": "2026-12-13T21:04:11Z",
  "source_counts": {
    "bizinfo":  { "fetched": 1071, "inserted": 4, "updated": 2, "unchanged": 1065, "skipped": 0, "error": null },
    "kstartup": { "fetched": 130,  "inserted": 3, "updated": 0, "unchanged": 127,  "skipped": 0, "error": null }
  },
  "duplicates_linked": 1,
  "embedded": 9,
  "anon_users_deleted": 12,
  "error": null
}
```

**오류**
| HTTP | code | 상황 |
|---|---|---|
| 401 | `UNAUTHORIZED` | 비밀값 없음·불일치 |
| 404 | `NOT_FOUND` | 없는 `run_id` |

---

## 3. 사용자 구분 (익명 로그인)

### 3-1. 익명 로그인 (Supabase Auth, API 서버 아님)
웹이 Supabase SDK로 직접 호출합니다. 우리 서버에는 로그인 엔드포인트가 없습니다.

| 동작 | SDK 호출 | 결과 |
|---|---|---|
| 세션 확인 | `supabase.auth.getSession()` | 세션 또는 null |
| 익명 로그인 | `supabase.auth.signInAnonymously({ options: { captchaToken } })` | `user.id`, `is_anonymous: true`, access/refresh token (쿠키 저장) |
| 토큰 갱신 | SDK 자동 갱신 + middleware | 새 access token, 같은 `user.id` |
| API 서버 호출용 토큰 | `session.access_token` | `Authorization` 헤더에 사용 |

| 실패 | 원인 | 웹 처리 |
|---|---|---|
| CAPTCHA 실패 | `captchaToken` 없음·무효 | CAPTCHA 다시 표시 |
| 요청 제한 | 같은 IP의 익명 로그인 과다 | "잠시 후 다시 시도" 안내 |
| 네트워크 | — | 1회 자동 재시도 후 안내 |

### 3-2. `GET /v1/me` (P1)
내 사용자 정보와 오늘(KST) 남은 실행 횟수를 돌려줍니다. 상단 익명 사용자 칩에서 씁니다.

**요청 헤더**
| 이름 | 필수 | 값 |
|---|---|---|
| `Authorization` | ✅ | `Bearer <access token>` |

**응답 200**
```json
{
  "user_id": "8f3c2a1e-5b7d-4c9a-9e2f-1a2b3c4d5e6f",
  "is_anonymous": true,
  "quota": {
    "analysis": { "limit": 5,  "used": 2, "remaining": 3 },
    "plan":     { "limit": 3,  "used": 0, "remaining": 3 },
    "reeval":   { "limit": 10, "used": 0, "remaining": 10 }
  },
  "resets_at": "2026-12-14T15:00:00Z"
}
```
- `resets_at`: 다음 KST 자정.
- IP별 한도가 먼저 닿으면 `remaining`은 사용자별·IP별 중 작은 값입니다.

**오류**
| HTTP | code | 상황 |
|---|---|---|
| 401 | `UNAUTHORIZED` | 토큰 없음, 만료, 서명 불일치 |

### 3-3. 한도가 걸리는 API (공통 동작, P1)
MVP에서는 하루 한도를 두지 않습니다. 아래는 P1에서 만들 때의 동작입니다. 질문 검색은 1회 비용이 작아 한도 대상이 아닙니다.
| action | 대상 API (해당 단계에서 정의) | 차감 시점 | 차감 안 하는 경우 |
|---|---|---|---|
| `analysis` | 공고 분석 요청 | 작업 생성 시 | 이미 분석된 공고 재사용, 이미 진행 중인 같은 공고 작업에 합류, 시스템 오류로 실패(`failed`)한 작업은 차감분을 돌려줌 |
| `plan` | 사업계획서 생성 | 작업 생성 시 | 시스템 오류로 실패 |
| `reeval` | 다시 평가 | 요청 시 | — |

**한도 초과 응답 429**
```json
{
  "error": {
    "code": "QUOTA_EXCEEDED",
    "message": "오늘 공고 분석 요청 5회를 모두 사용했습니다.",
    "details": { "action": "analysis", "limit": 5, "resets_at": "2026-12-14T15:00:00Z" }
  }
}
```

## 4. 공고 검색

### 4-1. `POST /v1/search`
`query`가 있으면 자연어 검색(질문 해석 + 키워드 + 의미 검색 + RRF), 비어 있으면 필터만 적용한 목록(마감 임박순)입니다.

> 임시 (12/19): 이 API가 생기기 전까지 웹 `/search`는 목록 모드만 Supabase 직접 조회로 대신합니다 (`apps/web/lib/notices.ts` `browseNotices`, 같은 필터·정렬 규칙). API가 들어오면 웹을 이 API 호출로 바꾸고 이 줄을 지웁니다.

**요청 헤더**
| 이름 | 필수 | 값 |
|---|---|---|
| `Authorization` | ✅ | `Bearer <access token>` |

**요청 바디**
| 필드 | 타입 | 기본값 | 설명 |
|---|---|---|---|
| `query` | string | `""` | 자연어 질문. 최대 200자. 비면 목록 모드 |
| `filters.open_only` | boolean | `true` | 마감 지난 공고 숨김 (날짜 없는 공고는 표시) |
| `filters.region` | string[] | `null` | 시도명. 선택한 지역 + 전국 공고 + 지역 정보가 없는 공고(`items[].region = null`, 화면에 "지역 정보 없음") |
| `filters.category_std` | string[] | `null` | 공통 분야 (DATA_MODEL 부록 A) |
| `filters.source` | `("bizinfo" \| "kstartup")[]` | `null` | 출처 |
| `limit` | int | 20 | 최대 50 |
| `offset` | int | 0 | 목록 모드에서만 사용 |
| `company_id` | bigint | `null` | 선택. 주면 결과마다 사전 확인(참고) `precheck`를 계산 (내 기업 또는 샘플) |

- 사용자가 보낸 `filters`는 질문에서 뽑은 필터보다 우선합니다.

```json
{ "query": "농업 관련 지원사업 찾고 싶어요", "filters": { "region": ["전남"] }, "limit": 20 }
```

**응답 200**
```json
{
  "mode": "search",
  "interpreted": {
    "query_type": "sentence",
    "keywords": ["농업", "농식품", "스마트팜", "귀농", "축산"],
    "filters": { "open_only": true, "region": ["전남"], "category_std": null, "source": null },
    "fallback": false
  },
  "items": [
    {
      "id": 311,
      "source": "bizinfo",
      "title": "2027 스마트팜 청년 창업 지원",
      "organization": "전라남도농업기술원",
      "category_std": "창업·사업화",
      "region": ["전남"],
      "apply_end": "2027-01-31",
      "apply_period_text": "2027-01-02 ~ 2027-01-31",
      "d_day": 49,
      "analysis_supported": true,
      "duplicates": [ { "id": 912, "source": "kstartup", "detail_url": "https://www.k-startup.go.kr/..." } ],
      "match": { "keyword_rank": 3, "vector_rank": 1, "score": 0.0323 },
      "precheck": { "status": "no", "reason": "지역이 맞지 않음 (공고: 전남, 기업: 서울)" }
    }
  ],
  "total": 18,
  "warnings": []
}
```

| 응답 필드 | 설명 |
|---|---|
| `mode` | `search`(질문 있음) / `browse`(목록) |
| `interpreted` | 질문 해석 결과. 화면에 "이렇게 찾았어요" 칩으로 표시. 목록 모드에서는 `null` |
| `interpreted.filters` | 실제로 거른 조건 (사용자 필터 + 질문에서 뽑은 지역·마감). 질문 해석이 고른 분야는 거르지 않고 순위 가산점으로만 써서 `category_std`에 나오지 않음. 사용자가 고른 분야는 거르고 여기에 나옴 (TRD 4-2 6단계) |
| `interpreted.keywords` | 질문 해석이 뽑은 키워드 (화면 칩용). 실제 키워드 검색에는 **질문 원문을 나눈 단어를 먼저**, 그다음 이 값 중 겹치지 않는 것을 최대 8개까지 씀 |
| `interpreted.fallback` | 질문 해석 실패로 원문을 단어로 나눠 키워드로 쓴 경우 `true` (흔한 말·조사는 빼고, 남는 단어가 없으면 원문 하나) |
| `interpreted.query_type` | 질문 유형 `keyword`(단어 나열) / `sentence`(문장) / `question`(물음). MVP는 검색 방식에 쓰지 않고 Eval 유형별 분석용으로만 돌려줌. 해석 실패 시 `null` |
| `items[].d_day` | 오늘(KST) 기준 남은 일수. 날짜 없는 공고는 `null` (`apply_period_text` 표시) |
| `items[].analysis_supported` | 기업마당이거나 기업마당 공고와 연결된 경우 `true` |
| `items[].duplicates` | 같은 공고로 묶인 다른 출처 행 |
| `items[].match` | 검색 모드에서만. 두 검색의 순위와 RRF 점수(분야 가산점 포함) (디버그·Eval용) |
| `items[].precheck` | `company_id`를 준 경우만 (아니면 `null`). 사전 확인(참고) `{ status: ok \| check \| no, reason }` — 화면 표기 맞음 / 확인 필요 / 맞지 않음. MVP는 지역만 비교: 공고 지역에 기업 소재지나 `전국`이 있으면 `ok`, 없으면 `no`, 공고나 기업의 지역 정보가 없으면 `check`. 판정 4단계와 섞지 않음 |
| `total` | 목록 모드: 전체 건수 / 검색 모드: 반환한 건수 |
| `warnings` | `vector_skipped`(의미 검색 생략) 등 |
| `message` | 결과가 0건일 때 안내 문구 ("조건에 맞는 공고가 없어요. …"), 있으면 `null` |

**오류**
| HTTP | code | 상황 |
|---|---|---|
| 400 | `INVALID_REQUEST` | `query` 200자 초과, 허용 목록에 없는 필터 값, `limit` > 50 |
| 401 | `UNAUTHORIZED` | 토큰 없음·만료·위조 |
| 404 | `NOT_FOUND` | 남의 기업 `company_id` |

### 4-2. `GET /v1/search/filters`
필터 선택지를 돌려줍니다. 웹은 분야·지역 목록을 따로 정의하지 않고 이 값을 씁니다.

**응답 200**
```json
{
  "category_std": ["자금", "기술개발", "창업·사업화", "인력", "수출·글로벌", "판로·내수", "경영·컨설팅·교육", "시설·공간", "기타"],
  "region": ["전국", "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"],
  "source": [ { "value": "bizinfo", "label": "기업마당" }, { "value": "kstartup", "label": "K-Startup" } ]
}
```

### 4-3. `POST /v1/search/answer`
4-1의 검색을 그대로 실행한 뒤, 찾은 공고의 본문만 근거로 짧은 답과 추천을 만듭니다. `POST /v1/search`의 동작은 바뀌지 않습니다.

**요청 바디**
| 필드 | 타입 | 기본값 | 설명 |
|---|---|---|---|
| `query` | string | (필수) | 1~200자. 공백만 있으면 400 |
| `filters` | object | 4-1과 같음 | 4-1과 같음 |
| `top_k` | int | 5 | 근거로 쓸 공고 수. 1~8 |
| `company_id` | bigint | `null` | 4-1과 같음 (`items[].precheck`만 계산. LLM에는 기업 정보를 주지 않음) |

**응답 200**
```json
{
  "answer": "경주에서 창업하려는 청년이라면 경주시 청년 新골든 창업특구 공고를 먼저 보세요. …",
  "recommendations": [
    {
      "announcement_id": 1,
      "rank": 1,
      "title": "[경북] 경주시 청년 新골든 창업특구 6차년도 추가모집",
      "apply_end": "2026-12-31",
      "apply_period_text": "2026-12-11 ~ 2026-12-31",
      "d_day": 7,
      "detail_url": "https://www.bizinfo.go.kr/...",
      "reason": "경주시의 청년 예비 창업자를 대상으로 해요.",
      "citations": [ { "ref": "1:7", "quote": "주민등록상 주소지가 경주시인 (예비)창업 청년" } ],
      "grounded": true
    }
  ],
  "not_found": { "value": false, "reason": null },
  "warnings": [],
  "interpreted": { "…": "4-1과 같음" },
  "items": [ { "…": "4-1의 items와 같음" } ],
  "elapsed_ms": { "search": 2100, "answer": 4200, "total": 6300 }
}
```

| 응답 필드 | 설명 |
|---|---|
| `answer` | 짧은 답. 답 쓰기 실패·시간 초과·검색 0건·근거 밖 공고를 추천한 경우 `null` |
| `recommendations[].citations` | 그 공고의 근거 묶음에 있는 것이 확인된 인용만. `ref` = `공고번호:줄번호` |
| `recommendations[].grounded` | `false`면 확인된 인용이 없음. 화면에 "근거 부족"으로 표시 |
| `not_found` | 맞는 공고가 없으면 `value: true`와 이유 |
| `warnings` | 4-1의 값 + `answer_timeout`, `answer_failed`, `citation_removed:{공고}`, `recommendation_removed:{공고}`, `answer_removed`, `recommendations_dropped:not_found` |
| `items` | 근거로 쓴 검색 결과 (순서는 검색 순위) |

- 코드가 확인하는 것은 인용과 공고 번호입니다. `answer`·`reason` 문장은 AI가 쓴 것이므로 화면에서 인용과 함께 보여 줍니다.
- 자격 판정은 하지 않습니다 (6장).

**오류**: 4-1과 같음

## 5. 공고 상세

공고 원문 정보는 웹이 Supabase에서 직접 읽고(공유 데이터, RLS 공개 읽기), AI 분석 칸 상태만 API 서버에 묻습니다.

### 5-1. 원문 정보 (Supabase 직접, API 서버 아님)
```ts
supabase.from('announcements')
  .select(`id, source, title, category, category_std, organization, ministry, target, region,
           apply_start, apply_end, apply_period_text, summary, apply_method, contact,
           detail_url, apply_url, first_seen_at, duplicate_of,
           announcement_files ( id, kind, seq, name ) `)
  .eq('id', id)
  .is('announcement_files.parent_file_id', null)
  .single()
```
| 화면 항목 (기업마당 상세와 같은 순서) | 컬럼 |
|---|---|
| 분야 / 공고명 / 등록일 | `category`, `title`, `first_seen_at` |
| 소관부처·지자체 / 사업수행기관 | `ministry`, `organization` |
| 신청기간 (D-day) | `apply_start`, `apply_end`, 날짜 없으면 `apply_period_text` |
| 사업개요 / 사업신청 방법 / 문의처 | `summary`, `apply_method`, `contact` |
| 온라인신청 바로가기 / 원문 보기 | `apply_url`, `detail_url` |
| 첨부파일 목록 | `announcement_files`의 `kind`, `name` (원본 다운로드는 제공하지 않고 "원문에서 보기" = `detail_url`) |
- `raw`는 조회하지 않습니다. 벡터는 별도 테이블이라 딸려 오지 않습니다.
- `duplicate_of`가 있으면 연결된 공고의 출처·링크를 "다른 출처에도 게시됨"으로 함께 보여 줍니다.
- 화면 하단에 출처 표기("기업마당 · 공공누리 제3유형")와 원문 링크를 항상 표시합니다.

| 오류 | 처리 |
|---|---|
| 0행 (`PGRST116`) | 404 화면 |

### 5-1a. 분석된 공고 목록 (Supabase 직접, API 서버 아님)
"분석된 공고" 메뉴 첫 화면. `announcement_analysis`는 공개 읽기입니다.
```ts
supabase.from('announcement_analysis')
  .select(`announcement_id, template_source, analyzed_at, source_file_ids,
           announcement:announcements!inner ( id, source, title, category_std, region, apply_end, apply_period_text )`)
  .order('analyzed_at', { ascending: false })
```
- 화면은 마감 임박순(날짜 없는 공고는 뒤)으로 다시 정렬합니다.
- 헤더에서 고른 기업의 판정 배지는 공고마다 5-2를 `company_id`와 함께 불러 `eligibility_overall`로 표시합니다 (코드 판정, LLM 없음). `null`이면 "판정 없음"이고 "판단 불가" 묶음에 셉니다.

### 5-2. `GET /v1/announcements/{id}/analysis/state`
공고 상세 아래 AI 분석 칸에 무엇을 보여 줄지 정합니다.

**응답 200**
```json
{
  "announcement_id": 311,
  "analysis_target_id": 311,
  "state": "running",
  "job_id": 89,
  "step": "extract",
  "analyzed_at": null,
  "eligibility_overall": null,
  "error_code": null,
  "error": null,
  "quota": null
}
```
- `error_code`·`error`는 `state = failed`일 때 마지막 작업의 실패 사유입니다.
- `quota`는 하루 한도(P1)를 만들 때 채웁니다. MVP는 `null`.
| `state` | 화면 |
|---|---|
| `none` | "AI 분석 요청" 버튼 + 오늘 남은 횟수 |
| `queued` / `running` | 진행 단계 표시 (`GET /v1/analysis-jobs/{job_id}` 폴링으로 전환) |
| `done` | "AI 분석 결과 보기", 선택한 기업 판정 배지(`company_id` 쿼리를 주면 `eligibility_overall` 포함), 자격 판정·계획서 생성 버튼 |
| `stale` | 결과 보기 + "공고가 수정됨 · 다시 분석" |
| `failed` | 실패 사유 + 원문 링크 + 다시 요청 버튼 |
| `unsupported` | "AI 분석 미지원" (기업마당과 연결되지 않은 K-Startup 공고) |

**쿼리:** `company_id` (선택) — 주면 분석 완료 시 그 기업의 공고 결과(`met`/`remediable`/`unmet`/`unknown`)를 함께 계산합니다 (코드 판정만, LLM 의견 생성 안 함).
- K-Startup 공고에 `duplicate_of`가 있으면 `analysis_target_id`는 연결된 기업마당 공고 id입니다.

**오류:** 401, 404

## 6. 공고 분석

### 6-1. `POST /v1/announcements/{id}/analysis`
분석을 요청합니다. 최신 결과가 있으면 바로 돌려주고, 같은 공고를 분석 중이면 그 작업에 합류하고, 둘 다 아니면 새 작업을 만듭니다.

**요청 바디** (생략 가능)
| 필드 | 타입 | 기본값 | 설명 |
|---|---|---|---|
| `force` | boolean | `false` | "다시 분석". 결과가 오래됐거나(`stale`) 이전 작업이 실패한 경우에만 허용 |

**응답**
| HTTP | 상황 | 바디 | 한도 차감 |
|---|---|---|---|
| 200 | 최신 결과 있음 | `{ "status": "done", "announcement_id": 311 }` | ❌ |
| 202 | 같은 공고 작업에 합류 | `{ "job_id": 88, "status": "running", "step": "extract", "joined": true }` | ❌ |
| 202 | 새 작업 생성 | `{ "job_id": 89, "status": "queued", "joined": false, "queue_position": 1 }` | ✅ |

- K-Startup 공고에 `duplicate_of`가 있으면 연결된 기업마당 공고를 분석하고, 응답의 `announcement_id`는 기업마당 공고 id입니다.
- `queue_position`: `0` = 바로 실행, `n` = n번째로 대기. 동시 실행은 분석 2건(TRD 6-1).
- `force=true`는 최신 결과가 있어도 마지막 작업이 실패였으면 허용합니다.

**오류**
| HTTP | code | 상황 |
|---|---|---|
| 401 | `UNAUTHORIZED` | 토큰 문제 |
| 404 | `NOT_FOUND` | 없는 공고 |
| 409 | `CONFLICT` | `force=true`인데 결과가 최신임 |
| 422 | `ANALYSIS_NOT_SUPPORTED` | 기업마당과 연결되지 않은 K-Startup 공고. `details.detail_url`에 원문 링크 |
| 429 | `QUOTA_EXCEEDED` | 오늘 분석 한도 초과 (`details.action = "analysis"`) |

### 6-2. `GET /v1/analysis-jobs/{job_id}`
진행 상태를 돌려줍니다. 웹은 `done` 또는 `failed`가 될 때까지 2~3초마다 호출합니다.

**응답 200**
```json
{
  "job_id": 89,
  "announcement_id": 311,
  "status": "running",
  "step": "extract",
  "steps": ["download", "parse", "segment", "extract", "verify", "template", "store"],
  "queue_position": null,
  "files": [
    { "file_id": 5121, "name": "공고문.hwpx", "parse_status": "done" },
    { "file_id": 5124, "name": "평가표.hwp",  "parse_status": "failed" }
  ],
  "error_code": null,
  "error": null,
  "started_at": "2026-12-14T02:10:05Z"
}
```
- `failed`이면 `error_code`, `error`와 함께 원문 링크(`detail_url`)를 포함합니다.

**오류:** 401, 404 (없는 job_id)

### 6-3. `GET /v1/announcements/{id}/analysis`
분석 결과를 돌려줍니다. 형식은 DATA_MODEL 3-6·6-3과 같습니다.

**응답 200**
```json
{
  "announcement_id": 311,
  "stale": false,
  "schema_version": "v1",
  "analyzed_at": "2026-12-14T02:12:40Z",
  "basic": { "status": "found", "value": { "amount": "최대 5,000만 원" }, "evidence": [ { "file_id": 5121, "line": 30, "quote": "…" } ] },
  "eligibility_rules": { "status": "found", "value": { "op": "AND", "rules": [ … ] }, "evidence": [ … ] },
  "preferences": { "status": "found", "type": "bonus_points", "value": [ … ] },
  "evaluation_criteria": { "status": "found", "value": { "stages": [ … ] } },
  "template_sections": { "status": "found", "variants": [ { "name": "예비창업자용", "applies_when": "pre_founder", "sections": [ … ] } ] },
  "template_source": "designated",
  "template_ref": "5122",
  "blocked_reason": null,
  "required_documents": { "status": "found", "value": [ { "name": "사업계획서", "required": true } ] },
  "warnings": [ { "code": "file_failed", "message": "평가표.hwp 파싱 실패", "file_ids": [5124] } ],
  "files": [ { "file_id": 5121, "name": "공고문.hwpx", "segments": [ { "lines": [1, 180], "type": "notice" } ] } ]
}
```
- `stale: true`이면 화면에 "공고가 수정됨 · 다시 분석" 안내를 함께 표시합니다.
- 근거 `quote`는 원문 그대로이고, 화면에서는 "원문 요약·구조화" 출처 표기와 기업마당 원문 링크를 함께 보여 줍니다 (공공누리 제3유형).

**오류:** 401, 404 (공고 없음 또는 분석 결과 없음)

## 7. 기업 정보

### 7-1. 기업 CRUD (Supabase 직접, API 서버 아님)
웹이 `supabase-js`로 `company_profiles`를 직접 읽고 씁니다. RLS가 "샘플 + 내 것 읽기, 내 것만 쓰기"를 보장합니다.

| 동작 | 호출 | 비고 |
|---|---|---|
| 목록 | `from('company_profiles').select('id, name, owner_id, based_on, is_pre_founder, region, industry_ksic, updated_at')` | 샘플(`owner_id` null) + 내 것 |
| 상세 | `.select('*').eq('id', id).single()` | |
| 새 기업 | `.insert({ name, ... })` | `owner_id`는 DB 기본값 `auth.uid()`. 클라이언트가 보내지 않음 |
| 샘플 수정 저장 | `.insert({ based_on: 샘플 id, ...샘플 값, ...수정 값 })` | unique 위반(23505)이면 내 사본을 `.update()` |
| 내 기업 수정 | `.update({...}).eq('id', id)` | |
| 샘플로 되돌리기 / 삭제 | `.delete().eq('id', id)` | 내 것만 |
| 추가 질문 답 저장 | `.update({ annual_revenue })` / `extra_fields` / `planned_changes` / `answers` | 저장 후 `POST /v1/eligibility` 다시 호출 |

| 오류 | 원인 | 웹 처리 |
|---|---|---|
| RLS 위반 (0행 영향) | 샘플·남의 기업 수정 시도 | 샘플이면 사본 생성 경로로 |
| check 제약 위반 (23514) | KSIC 코드·지역·음수 등 | 필드 오류 표시 |
| unique 위반 (23505) | 같은 샘플 사본이 이미 있음 | 기존 사본 update |

### 7-2. `GET /v1/companies/options`
**응답 200**
```json
{
  "industry_ksic": [ { "code": "A", "label": "농업, 임업 및 어업" }, { "code": "C", "label": "제조업" }, { "code": "J", "label": "정보통신업" } ],
  "region": ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"],
  "sigungu": { "서울": ["종로구", "중구", "…"], "경북": ["포항시", "경주시", "…"], "세종": [] },
  "company_size": [ { "value": "micro", "label": "소상공인" }, { "value": "small", "label": "소기업" }, { "value": "medium", "label": "중기업" }, { "value": "midsize", "label": "중견기업" }, { "value": "large", "label": "대기업" } ],
  "business_status": [ { "value": "operating", "label": "영업 중" }, { "value": "suspended", "label": "휴업" }, { "value": "closed", "label": "폐업" } ],
  "extra_fields": [
    { "key": "tax_delinquent", "label": "국세·지방세 체납 여부", "type": "boolean" },
    { "key": "certifications", "label": "보유 인증", "type": "multi", "options": ["venture", "innobiz", "mainbiz", "women", "social"] }
  ]
}
```
(예시는 일부만 표시. 전체 목록은 DATA_MODEL 부록 B-1·C, 3-9, 6-8)
- `sigungu`는 `region_sigungu`(소재지)·`founder_sigungu`(대표자 주소) 선택지입니다. 시도를 먼저 고른 뒤 그 시도의 목록을 보여 줍니다.

### 7-3. `POST /v1/companies/validate`
웹이 `company_profiles`에 저장하기(7-1) 전에 부르는 값 검사입니다. 저장은 하지 않습니다.
- 바디: `company_profiles`와 같은 형식 (8-2 `profile`과 같음). 모르는 키(`id`·`owner_id` 등)는 무시
- 검사: DB check 제약과 같은 값 검사 + `region_sigungu`·`founder_sigungu`가 같은 행의 시도(`region`·`founder_region`) 표준 시군구인지 (`shared/sigungu.py`). DB에는 시군구 check가 없습니다
- **응답 200** `{ "ok": true }` · **오류:** 400 `INVALID_REQUEST` (`details.errors`에 필드별 메시지), 401
- 판정(8-1)은 저장된 시군구가 시도와 맞지 않으면 그 시군구를 모름(null)으로 봅니다

## 8. 자격 판정

### 8-1. `POST /v1/eligibility`
**요청 바디**
| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `announcement_id` | bigint | ✅ | K-Startup 공고면 `duplicate_of`의 기업마당 공고로 판정 |
| `company_id` | bigint | ✅ | 내 기업 또는 샘플 |

**응답 200**
```json
{
  "announcement_id": 311,
  "company_id": 42,
  "reference_date": { "value": "2026-12-20", "source": "notice_date", "label": "공고일 기준" },
  "overall": "unknown",
  "conditions": [
    { "rule_id": "r1", "group": "g1", "kind": "eligibility", "text": "예비창업자", "field": "is_pre_founder",
      "company_value": true, "status": "met", "evidence": [ { "file_id": 5121, "line": 41, "quote": "…" } ] },
    { "rule_id": "r3", "kind": "eligibility", "text": "서울 소재", "field": "region",
      "company_value": "경기", "status": "remediable",
      "remediation": { "text": "협약 체결 전까지 서울로 이전 시 인정", "plan": { "value": "서울", "by": "2027-02-28" }, "deadline_unclear": true } },
    { "rule_id": "r4", "kind": "exclusion", "text": "국세·지방세 체납 기업", "field": "custom", "custom_key": "tax_delinquent",
      "company_value": null, "status": "unknown", "reason": "missing_info",
      "question": { "target": "extra_fields", "key": "tax_delinquent", "label": "국세·지방세 체납이 있나요?", "input": "boolean" } },
    { "rule_id": "r5", "kind": "eligibility", "text": "AI 기술 기반 혁신 아이템 보유", "field": "custom",
      "status": "unknown", "reason": "qualitative",
      "opinion": { "leaning": "likely_met", "reason": "판매 데이터 기반 발주량 추천 기능이 AI 기술 활용에 해당할 가능성이 높음" } }
  ],
  "groups": [ { "id": "g1", "op": "OR", "rule_ids": ["r1", "r2"], "status": "met" } ],
  "questions": [ { "rule_id": "r4", "target": "extra_fields", "key": "tax_delinquent", "label": "국세·지방세 체납이 있나요?", "input": "boolean" } ],
  "preferences": [ { "text": "여성 대표 기업 가점 2점", "applies": null } ],
  "template_variant": { "name": "예비창업자용", "applies_when": "pre_founder" },
  "stale_analysis": false,
  "warnings": []
}
```
| 필드 | 값 |
|---|---|
| `overall`, `status` | `met`(충족) / `remediable`(보완 가능) / `unmet`(극복 불가) / `unknown`(판단 불가) |
| `reason` (unknown일 때) | `missing_info`(정보 없음 → `question`) / `ambiguous`(조건 모호·사람 확인: 업종 정규화 실패, 규모를 비운 예비창업자의 기업 규모 자격 조건, 이전 지원 이력이 있는 기업의 `prior_support` 조건 등) / `qualitative`(정성 조건 → `opinion`) |
| `reference_date.source` | `date` / `notice_date` / `deadline` / `today` |
| `question.target` | `column`(고정 필드) / `extra_fields` / `planned_changes` / `answers` — 답을 저장할 위치 |
| `preferences[].applies` | `true` / `false` / `null`(모름). 자격에는 영향 없음 |
| `template_variant` | 기업에 맞는 양식 (계획서 단계에서 사용). 맞는 variant가 없으면 null |
| `warnings` | `opinion_failed`(정성 의견 생성 실패, 상태는 그대로) / `opinion_partial`(응답 안에서는 새 의견 5개까지, 나머지는 응답 뒤 서버가 백그라운드로 만들어 캐시에 저장. 웹은 5초 뒤 다시 불러 표시, 최대 3번) / `opinion_after_save`(미리보기) |

**오류**
| HTTP | code | 상황 |
|---|---|---|
| 401 | `UNAUTHORIZED` | 토큰 문제 |
| 404 | `NOT_FOUND` | 없는 공고, 또는 남의 기업 `company_id` |
| 409 | `ANALYSIS_REQUIRED` | 분석 결과 없음 → 분석 요청으로 안내 |
| 422 | `ANALYSIS_NOT_SUPPORTED` | 기업마당과 연결되지 않은 K-Startup 공고 |

### 8-2. `POST /v1/eligibility/preview`
기업 입력 화면에서 저장 전 값으로 예상 판정을 봅니다. LLM을 부르지 않고, 값을 저장하지 않습니다.

**요청 바디**
| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `announcement_id` | bigint | ✅ | 현재 보고 있는 공고 |
| `profile` | object | ✅ | `company_profiles`와 같은 형식 (저장 전 값). `id`·`owner_id` 무시. 시군구는 같은 행의 시도에 속해야 함 (아니면 400) |

**응답 200:** 8-1과 같은 형식. 정성 조건은 `opinion: null`, `warnings: ["opinion_after_save"]`.

**오류:** 400 (형식 오류, check 제약에 걸리는 값), 401, 404, 409, 422

## 9. 사업계획서

### 9-0. 계획서 목록 (Supabase 직접, API 서버 아님)
사업계획서 메뉴 첫 화면. RLS로 내 계획서만 보입니다.
```ts
supabase.from('business_plans')
  .select(`id, status, step, template_source, template_ref, variant, warnings, updated_at,
           company_updated_at, analyzed_hash,
           company:company_profiles ( id, name, updated_at ),
           announcement:announcements ( id, title, category_std ),
           analysis:announcements ( announcement_analysis ( analyzed_hash ) )`)
  .order('updated_at', { ascending: false })
```
| 화면 항목 | 값 |
|---|---|
| 상태 배지 | `status`: `done` → 작성 완료 / `queued`·`running` → 생성 중 / 계획서 없음 → (목록에 없음, 공고에서 시작) |
| 다시 생성 권장 | `company_updated_at` ≠ 기업 `updated_at` 또는 `analyzed_hash` ≠ 현재 분석 `analyzed_hash` |
| 점수 | 목록에서는 생략하거나 `GET /v1/plans/{id}`의 `totals`를 항목을 펼칠 때 조회 |
| 열기 | `done` → 문서 보기(`plans/[id]/document`), 생성 중 → 평가·개선 화면(`plans/[id]`) |

### 9-1. `GET /v1/plans/prepare?announcement_id={id}&company_id={id}`
**응답 200**
```json
{
  "template": { "source": "designated", "ref": "5122", "label": "서식모음.hwpx", "variant": "예비창업자용", "blocked_reason": null, "default_notice": false, "detail_url": null },
  "decision_steps": [
    { "step": "designated", "result": "used" }, { "step": "guideline", "result": "skipped" },
    { "step": "default", "result": "skipped" }, { "step": "blocked", "result": "not_applicable" }
  ],
  "sections": [
    { "key": "s1", "title": "일반 현황", "guidance": "…", "max_chars": 800, "budget": false, "blind": false, "required_keys": ["item_name"] },
    { "key": "s3", "title": "실현 가능성 (사업비 집행 계획 포함)", "guidance": "…", "max_chars": 2000, "budget": true, "blind": false, "required_keys": ["budget", "budget_total"] }
  ],
  "prefilled": { "item_name": "AI 기반 소상공인 재고관리 SaaS", "budget_total": 50000000 },
  "missing_inputs": [
    { "key": "founder_career", "label": "대표자 주요 경력", "section": "s5", "scope": "profile" },
    { "key": "hiring_plan_in_term", "label": "협약 기간 내 채용 계획", "section": "s5", "scope": "plan" }
  ],
  "eligibility": { "overall": "remediable" },
  "existing_plan": null,
  "custom": { "allowed": true, "practice_allowed": false, "choice_required": false },
  "input_catalog": [ { "key": "founder_career", "label": "대표자 주요 경력", "section": "s5", "scope": "profile" }, { "key": "problem", "label": "고객이 겪는 문제", "section": "", "scope": "profile" } ],
  "saved_sections": null
}
```
- 목차 직접 입력·편집 (FR-PLN-27): `custom.allowed`면 웹이 `sections`를 편집 화면에 띄울 수 있습니다 (계획서를 받지 않는 공고만 false). `custom.choice_required: true`(양식을 못 찾았거나 못 읽은 공고)면 기본 양식을 자동으로 쓰지 않으므로 사용자가 목차를 입력하거나, `custom.practice_allowed`일 때 "연습용 기본 양식"을 골라야 합니다. 이때 `sections`·`missing_inputs`는 연습용 기본 양식 기준입니다.
- `input_catalog`: 목차를 고치거나 새로 만들 때 물을 수 있는 입력 중 비어 있는 것 (양식 섹션의 입력 + 새 섹션의 기본 질문 세트 + 사업비). 웹은 남긴 섹션의 `required_keys`, 새 섹션이면 기본 질문 세트, 사업비 섹션이면 `budget_total`·`budget`에 해당하는 것만 묻습니다. 기본 세트 키: `item_name`, `item_summary`, `target_customer`, `problem`, `solution`, `founder_career`.
- `saved_sections`: 기존 계획서가 입력·편집한 목차(`template_source = custom` 또는 `sections_edited`)로 만들어졌으면 그 목차. 다시 생성할 때 편집 화면에 불러옵니다.
- `scope: profile`은 웹이 `company_profiles.plan_info`에 저장합니다 (샘플이면 사본 생성 후 그 `company_id` 사용). `scope: plan`은 `POST /v1/plans`의 `inputs`로 보냅니다.
- `template.default_notice: true`면 "기본 양식 · 공고 요구와 다를 수 있음"을 표시합니다.
- 차단 공고는 `template.blocked_reason`과 `template.detail_url`(공고 원문 링크, 차단일 때만 값)만 의미가 있습니다.
- `eligibility.overall`은 판정할 수 없으면 null입니다.

**오류:** 401, 404, 409 `ANALYSIS_REQUIRED`

### 9-2. `POST /v1/plans`
**요청 바디**
| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `announcement_id` | bigint | ✅ | |
| `company_id` | bigint | ✅ | |
| `inputs` | object | | `scope: plan` 답 `{key: value}` |
| `confirm_unmet` | boolean | | 자격 극복 불가여도 생성 |
| `regenerate` | boolean | | 기존 계획서를 지우고 다시 생성 |
| `sections` | array | | 입력·편집한 목차 (1~20개). `[{key?, title(1~60자), guidance?(≤500자), max_chars?(100~10,000), budget?}]`. `key`가 공고 양식 섹션과 같으면 그 섹션을 고친 것(원래 입력·평가 항목 유지), 없으면 새 섹션(기본 질문 세트를 물음). 공고 양식이 있으면 `template_source`는 그대로 두고 `sections_edited`를 기록, 없거나 못 읽은 공고면 `custom` |
| `blind` | boolean | | `sections`를 보낼 때만: 계획서 전체 블라인드 |
| `use_default_template` | boolean | | 양식이 없는 공고에서 연습용 기본 양식으로 생성 |

**응답 202**
```json
{ "plan_id": 57, "status": "queued", "queue_position": 0 }
```

**오류**
| HTTP | code | 상황 |
|---|---|---|
| 400 | `INPUTS_MISSING` | 필수 입력 비어 있음 |
| 404 | `NOT_FOUND` | 없는 공고·남의 기업 |
| 409 | `ANALYSIS_REQUIRED` / `ELIGIBILITY_UNMET` / `PLAN_EXISTS` / `PLAN_BUSY` | 위 공통 규칙 |
| 422 | `TEMPLATE_BLOCKED` | 생성 차단 (계획서를 받지 않는 공고. 양식을 못 읽은 공고는 `sections` 없이 요청할 때만) |
| 422 | `TEMPLATE_REQUIRED` | 양식이 없는 공고에 `sections`도 `use_default_template`도 없음 |
| 429 | `QUOTA_EXCEEDED` | `details.action = "plan"` |

### 9-3. `GET /v1/plans/{id}`
**응답 200**
```json
{
  "plan_id": 57,
  "announcement_id": 128244,
  "company_id": 7,
  "status": "running",
  "step": "evaluate",
  "iteration": 1,
  "template": { "source": "designated", "variant": "예비창업자용", "default_notice": false, "edited": false },
  "stale": false,
  "sections": [
    {
      "key": "s3", "title": "실현 가능성 (사업비 집행 계획 포함)",
      "adopted": { "version": 1, "source": "generated", "text": "…", "scores": { "rubric_total": 64, "rubric_max": 100 },
                   "code_checks": [ { "check": "budget_sum", "ok": false, "value": 48000000, "expected": 50000000 } ] },
      "candidate": { "version": 2, "source": "improved", "text": "…", "scores": { "rubric_total": 81, "rubric_max": 100 }, "code_checks": [ … ] }
    }
  ],
  "totals": { "rubric": { "before": 68, "after": 79 }, "official": { "total": 71, "max": 100, "available": true } },
  "preferences": [ { "text": "여성 대표 기업 가점 2점", "applies": false } ],
  "needs_info": [ { "section_key": "s4", "key": "target_market_size", "label": "목표 시장 규모와 출처", "scope": "profile" } ],
  "warnings": [],
  "error_code": null
}
```
- `candidate`는 채택되지 않은 최신 개선 버전입니다 (채택 버전보다 나중 것). 없으면 null.
- `totals.rubric.before`는 채택 버전 루브릭 점수의 섹션 평균(100점 기준), `after`는 후보가 있는 섹션을 후보 점수로 바꿔 낸 평균입니다. 평가된 섹션이 없으면 null.
- `totals.official`은 채택 버전의 공식 점수 합입니다. `available: false`면 "공식 배점 없음"을 표시하고 루브릭 점수와 합치지 않습니다.

### 9-4. `GET /v1/plans/{id}/sections/{key}/versions`
```json
{ "items": [ { "version": 1, "source": "generated", "adopted": true, "text": "…", "scores": { … }, "evaluation": { … }, "created_at": "…" },
             { "version": 2, "source": "improved", "adopted": false, "parent_version": 1, "text": "…", "scores": { … } } ] }
```

### 9-5. `POST /v1/plans/{id}/sections/{key}/adopt`
바디 `{ "version": 2 }` → 200 `{ "adopted_version": 2 }`. 오류: 404(없는 버전), 409 `PLAN_BUSY`.

### 9-6. `PATCH /v1/plans/{id}/sections/{key}`
바디 `{ "text": "…" }` (분량 제한의 2배까지) → 200 `{ "version": 3, "source": "user_edit", "adopted": true, "evaluated": false, "code_checks": [ … ] }`
- 코드 검증은 즉시 실행, LLM 평가는 "다시 평가"를 눌러야 실행합니다.

### 9-7. `POST /v1/plans/{id}/reevaluate`
바디 `{ "section_keys": ["s3"] }` (생략 시 미평가·편집된 채택 버전 전부) → 202 `{ "plan_id": 57, "status": "running", "step": "evaluate" }`
- 캐시 키가 같은 섹션은 LLM을 부르지 않습니다. 한도 `reeval` 1회.
- 다시 평가할 섹션이 없으면 작업을 만들지 않고 현재 `status`·`step`을 그대로 돌려줍니다.
- 오류: 409 `PLAN_BUSY`, 409 `CONFLICT`(채택 버전이 없는 섹션, `details.section_keys`), 429 (`details.action = "reeval"`)

### 9-8. `POST /v1/plans/{id}/sections/{key}/rewrite`
`needs_info` 답을 저장한 뒤 그 섹션만 개선 → 검증 → 평가 1회를 실행합니다.
바디 `{ "inputs": { "hiring_plan_in_term": "…" }, "profile": { "founder_career": "…" } }` → 202. 결과는 새 `candidate` 버전. 한도 `reeval` 1회.
- 개선의 바탕은 그 섹션의 채택 버전입니다 (직접 수정한 글 포함). 답이 없으면 `inputs`·`profile`을 비워 보내 지금 버전을 다시 개선합니다 (평가·개선 화면의 "AI로 다시 개선").
- `inputs`(`scope: plan` 답)는 이 계획서의 `inputs`에, `profile`(`scope: profile` 답)은 API 서버가 기업 `plan_info`에 저장합니다. 웹이 직접 저장하지 않는 이유: 저장하면 기업 `updated_at`이 바뀌어 계획서가 "다시 생성 권장"이 되므로, 서버가 원래 최신이던 계획서의 `company_updated_at`을 함께 맞춥니다.
- 샘플 기업이면 `plan_info`를 고치지 않고 `profile` 답을 이 계획서의 `inputs`에 넣습니다.
- `profile` 답은 `plan_info` 형식(DATA_MODEL 6-9)으로 바꿔 저장합니다. 예: `budget_total: "50,000,000"` → `50000000`.
- 오류: 409 `PLAN_BUSY`, 409 `CONFLICT`(채택 버전이 없는 섹션 → 다시 생성 필요), 422 `INVALID_REQUEST`(`profile` 답이 형식에 맞지 않음, `details.keys`)

### 9-9. `GET /v1/plans/{id}/export.docx`
채택 버전으로 DOCX 파일을 만들어 바로 돌려줍니다. 파일은 서버에 저장하지 않습니다. 한도 차감 없음.

**요청 헤더:** `Authorization: Bearer <access token>` (웹은 `fetch`로 받아 Blob 다운로드)

**응답 200**
| 헤더 | 값 |
|---|---|
| `Content-Type` | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` |
| `Content-Disposition` | `attachment; filename*=UTF-8''사업계획서_A사_311_20261214.docx` |

**파일 구성**
| 순서 | 내용 |
|---|---|
| 1 | 안내 문구: "AI 초안 · 제출 전 공고 지정 양식과 원문을 확인하세요" (기본 양식이면 "기본 양식 · 공고 요구와 다를 수 있음" 추가) |
| 2 | 표지 정보: 공고명, 기업명, 양식(지정 양식 파일명 · variant 또는 기본 양식 이름), 생성일 |
| 3 | 섹션마다 제목(`sections_def[].title`, 제목 1 스타일) + 채택 버전 본문. 블라인드 섹션은 본문 그대로(이미 검증됨). 본문의 마크다운 표(`| … |`)는 Word 표로 바꿈 |
| 4 | 사업비 섹션: 본문 + 항목·금액 표 (`plan_info.budget` 기준, 합계 행 포함). 같은 표가 두 번 나오지 않게 본문의 마크다운 표는 뺌 |
- 평가 점수, 미채택 버전, `needs_info`는 넣지 않습니다.
- 채택 버전이 없는 섹션(생성 실패 등)은 제목 아래 "(작성되지 않음)"으로 표시합니다.

**오류**
| HTTP | code | 상황 |
|---|---|---|
| 401 | `UNAUTHORIZED` | 토큰 문제 |
| 404 | `NOT_FOUND` | 없는 계획서 또는 남의 계획서 |
| 409 | `PLAN_BUSY` | 생성·평가 중 (`status = queued / running`) |

### 9-10. 섹션 복사 (웹, API 없음)
- 섹션 카드의 "복사" 버튼 → 채택 버전 본문을 `navigator.clipboard.writeText`로 복사 → "복사했습니다" 안내.
- 클립보드 권한이 없으면 본문을 선택 상태로 만들고 "Ctrl+C로 복사하세요"로 안내합니다.
- "전체 복사"는 섹션 제목과 본문을 순서대로 이어 붙여 복사합니다.

---

## 10. 외부 API (수집이 호출하는 API)

### 10-1. 기업마당 지원사업 공고
| 항목 | 값 |
|---|---|
| 주소 | `GET https://apis.data.go.kr/1421000/bizinfo/pblancBsnsService` |
| 인증 | `serviceKey` = `DATA_GO_KR_KEY` (Decoding 키) |
| 주요 파라미터 | `dataType=json`, `pageNo`, `numOfRows=100` |
| 응답 위치 | `response.body.items.item[]` |
| 종료 조건 | 받은 건수가 `totalCount`에 도달 |

| 원본 필드 | 저장 컬럼 |
|---|---|
| `pblancId` | `source_id` |
| `pblancNm` | `title` |
| `jrsdInsttNm` | `ministry` |
| `excInsttNm` | `organization` |
| `pldirSportRealmLclasCodeNm` | `category`, `category_std` (매핑, DATA_MODEL 부록 A) |
| `trgetNm` | `target` |
| `reqstBeginEndDe` | `apply_period_text`, `apply_start`, `apply_end` |
| `bsnsSumryCn` | `summary` (HTML 제거) |
| `reqstMthPapersCn` | `apply_method` |
| `refrncNm` | `contact` |
| `hashtags` 중 지역명 | `region` (표준화, DATA_MODEL 부록 B) |
| `pblancUrl` | `detail_url` |
| `rceptEngnHmpgUrl` | `apply_url` |
| `printFileNm` / `printFlpthNm` | `announcement_files` (kind=`notice`) |
| `fileNm` / `flpthNm` | `announcement_files` (kind=`file`) |

### 10-2. K-Startup 사업공고
| 항목 | 값 |
|---|---|
| 주소 | `GET https://apis.data.go.kr/B552735/kisedKstartupService02/getAnnouncementInformation02` |
| 인증 | `serviceKey` = `DATA_GO_KR_KEY` |
| 주요 파라미터 | `returnType=json`, `page`, `perPage=100`, `cond[rcrt_prgs_yn::EQ]=Y` |
| 응답 위치 | `data[]` |
| 종료 조건 | 받은 건수가 `matchCount`에 도달 (`totalCount` 아님) |

| 원본 필드 | 저장 컬럼 |
|---|---|
| `pbanc_sn` | `source_id` |
| `biz_pbanc_nm` | `title` |
| `pbanc_ntrp_nm` | `organization` |
| — | `ministry` (null) |
| `supt_biz_clsfc` | `category`, `category_std` (매핑, DATA_MODEL 부록 A) |
| `aply_trgt` | `target` |
| `pbanc_rcpt_bgng_dt` ~ `pbanc_rcpt_end_dt` | `apply_start`, `apply_end`, `apply_period_text` |
| `pbanc_ctnt` | `summary` (엔티티 복원) |
| `aply_mthd_*_istc` (값 있는 항목) | `apply_method` |
| `prch_cnpl_no` | `contact` |
| `supt_regin` | `region` (표준화, DATA_MODEL 부록 B) |
| `detl_pg_url` | `detail_url` |
| `aply_mthd_onli_rcpt_istc` 또는 `biz_aply_url` | `apply_url` |
| — | 첨부 없음 |

### 10-3. OpenAI Embeddings
| 항목 | 값 |
|---|---|
| 주소 | `POST https://api.openai.com/v1/embeddings` |
| 모델 | `EMBEDDING_MODEL` (`text-embedding-3-small`, 1536차원) |
| 입력 | 공고당 `[제목] [분야] [대상] [요약] [해시태그]`, 요청당 최대 100건 |

### 10-4. OpenAI 질문 해석 (검색)
| 항목 | 값 |
|---|---|
| 주소 | `POST https://api.openai.com/v1/chat/completions` (Structured Output) |
| 모델 | `LLM_SMALL` (`gpt-6-luna`) |
| 타임아웃 | 5초 (12/21 팀 회의에서 3초 → 5초) |
| 캐시 | 기본 꺼짐. `SEARCH_INTERPRET_CACHE=true`면 성공한 해석을 7일 저장해 같은 질문(공백·대소문자 차이는 같은 질문)이면 다시 부르지 않음 (DATA_MODEL 3-8-1) |
| 출력 스키마 | `{ query_type: "keyword" \| "sentence" \| "question", keywords: string[] (1~8개), filters: { region: string[] \| null, category_std: string[] \| null, open_only: boolean } }` — `region`·`category_std`는 허용 목록 enum |

### 10-5. OpenAI 공고 분석
| 항목 | 값 |
|---|---|
| 주소 | `POST https://api.openai.com/v1/chat/completions` (Structured Output) |
| 모델 | 구간 분류 보조 `LLM_SMALL`, 그룹별 추출 `LLM_MAIN` (둘 다 `gpt-6-luna`) |
| 출력 스키마 | `schemas/analysis_v1.py`의 그룹별 Pydantic 모델 |
| 입력 | 그룹 관련 구간만, 줄마다 `[file_id:line]` 표시, 문서 텍스트는 구분자로 감쌈 |
| 기록 | 호출마다 `llm_calls` (purpose `analysis_segment` / `analysis_extract` / `analysis_reextract`, `job_id`) |

### 10-6. 기업마당 첨부 다운로드
| 항목 | 값 |
|---|---|
| 주소 | `announcement_files.source_url` (수집 때 받은 `getImageFile.do?...&downloadToken=...`) |
| 제한 | 타임아웃 60초, 50MB 초과 시 중단 |
| 만료 대응 | 403·만료 응답 → 기업마당 API로 그 공고만 재조회(`pblancId={source_id}` 단건 조회, 2026-12-18 확인)해 새 URL로 1회 재시도 |
| 일시 오류 | 연결 끊김(전송 오류)·5xx → 1초 뒤 같은 URL로 1회 재시도. 시간 초과·4xx는 재시도 안 함 |
| 토큰 | URL의 `downloadToken`(JWT)이 없으면 403. URL은 토큰째 저장합니다 |

### 10-7. OpenAI 정성 조건 의견
| 항목 | 값 |
|---|---|
| 주소 | `POST https://api.openai.com/v1/chat/completions` (Structured Output) |
| 모델 | `LLM_SMALL` (`gpt-6-luna`) |
| 입력 | 조건 원문·근거 인용 + 기업 정보 (판정 필드, `plan_info` 요약) |
| 출력 스키마 | `{ leaning: "likely_met" \| "likely_unmet" \| "unclear", reason: string, company_fields: string[] }` |
| 기록 | `llm_calls` (purpose `eligibility_opinion`), 결과는 `eligibility_opinions` |

### 10-8. OpenAI 사업계획서 생성·평가
| 항목 | 생성·개선 | 평가 |
|---|---|---|
| 모델 | `LLM_MAIN` (`gpt-6-luna`) | `LLM_EVAL` (`gpt-6-sol`, 생성보다 상위 등급) |
| 설정 | | temperature 0 (모델이 거절하면 빼고 1회 다시 요청), Structured Output |
| 입력 | 계획서 목차 + 공고 평가표 전체(이 섹션 연결 항목 표시) + 섹션 정의 + 허용 사실 + (개선 시) 기존 텍스트·suggestion·검증 실패 내용 | 섹션 텍스트 + 공식 기준 + 루브릭 기준 문장 + 고정 예시 18개 (생성 맥락 없음) |
| 출력 | `{ text, needs_info[] }` | `{ official[], rubric[ {item, grade, quote, reason, suggestion} ], needs_info[] }` |
| 기록 | `llm_calls` purpose `plan_generate` / `plan_improve`, `plan_id` | `llm_calls` purpose `plan_evaluate`, `plan_id` |

### 10-9. OpenAI 근거 답변 (검색)
| 항목 | 값 |
|---|---|
| 주소 | `POST https://api.openai.com/v1/chat/completions` (Structured Output) |
| 모델 | `LLM_MAIN` (`gpt-6-luna`) |
| 타임아웃 | 20초 (`SEARCH_ANSWER_TIMEOUT_SECONDS`) |
| 출력 스키마 | `{ answer: string, recommendations: [{ announcement_id, rank, reason, citations: [{ ref, quote }] }], not_found: boolean, not_found_reason: string \| null }` |
