# 테스트 가짜 데이터

| 파일 | 내용 | 원본 |
|---|---|---|
| `analysis-example-128244.json` | `announcement_analysis` 1행 (DATA_MODEL 3-6·6-7) | 가짜. `schemas/analysis_v1.py`로 검증 |
| `eligibility-example.json` | `POST /v1/eligibility` 응답, A사 × 공고 128244 (API_SPEC 8-1) | 가짜. `schemas/eligibility.py`로 검증 |
| `bizinfo-response.json` | 기업마당 공고 API 응답 3건 (API_SPEC 10-1) | **가짜** |
| `kstartup-response.json` | K-Startup 공고 API 응답 2건 (API_SPEC 10-2) | **가짜** |

- `bizinfo-response.json`, `kstartup-response.json`은 API_SPEC 10장 필드 이름에 맞춰 **만들어 낸 값**입니다. 실제 응답이 아닙니다.
- `DATA_GO_KR_KEY`가 생기면 실제 API를 한 번 호출해 저장한 응답으로 바꿉니다 (필드 이름·빈 값 표현·`fileNm` 구분자 등 실제와 다를 수 있음).
- 공고 id·파일 id·URL·연락처는 모두 지어낸 값입니다.
