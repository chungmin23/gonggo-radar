# 테스트 가짜 데이터

| 파일 | 내용 | 원본 |
|---|---|---|
| `analysis-example-128244.json` | `announcement_analysis` 1행 (DATA_MODEL 3-6·6-7) | 가짜. `schemas/analysis_v1.py`로 검증 |
| `eligibility-example.json` | `POST /v1/eligibility` 응답, A사 × 공고 128244 (API_SPEC 8-1) | 가짜. `schemas/eligibility.py`로 검증 |
| `bizinfo-response.json` | 기업마당 공고 API 실제 응답 1페이지 100건 (API_SPEC 10-1, `totalCount` 1,050) | 실제 (2026-12-19 수집, 일부 가림) |
| `kstartup-response.json` | K-Startup 공고 API 실제 응답 1페이지 100건, 모집 중만 (API_SPEC 10-2, `matchCount` 116) | 실제 (2026-12-19 수집, 일부 가림) |

- `bizinfo-response.json`, `kstartup-response.json`은 `scripts/fetch_fixtures.py`로 받은 **실제 응답**입니다 (FR-COL-01). 다시 받을 때도 같은 스크립트를 씁니다.
  ```bash
  cd apps/api && .venv/Scripts/python scripts/fetch_fixtures.py   # apps/api/.env 의 DATA_GO_KR_KEY
  ```
- 저장소에 올라가는 파일이라 스크립트가 저장 전에 아래 값만 가립니다. 나머지 필드·빈 값 표현·`@` 구분자는 실제 그대로입니다.
  - 문의처 필드 `refrncNm`(기업마당), `prch_cnpl_no`(K-Startup): 담당자 이름·전화가 들어 있어 값 전체를 `[가림: 문의처]`로 바꿈
  - 모든 문자열 속 전화번호·이메일: `[전화]`, `[이메일]`
  - 첨부 주소의 `downloadToken` 값: `REDACTED` (실행마다 바뀌는 일회성 값이라 테스트에도 쓸 수 없음)
- 기업마당 API는 마감되지 않은 공고만 돌려주므로, 다시 받으면 공고 목록이 바뀝니다. 테스트는 특정 공고 id에 기대지 말고 형식만 확인합니다.
