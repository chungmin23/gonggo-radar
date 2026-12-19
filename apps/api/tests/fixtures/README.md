# 테스트 가짜 데이터

| 파일 | 내용 | 원본 |
|---|---|---|
| `analysis-example-128244.json` | `announcement_analysis` 1행 (DATA_MODEL 3-6·6-7) | 가짜. `schemas/analysis_v1.py`로 검증 |
| `eligibility-example.json` | `POST /v1/eligibility` 응답, A사 × 공고 128244 (API_SPEC 8-1) | 가짜. `schemas/eligibility.py`로 검증 |
| `bizinfo-response.json` | 기업마당 공고 API 실제 응답 1페이지 100건 (API_SPEC 10-1, `totalCount` 1,050) | 실제 (2026-12-19 수집, 일부 가림) |
| `kstartup-response.json` | K-Startup 공고 API 실제 응답 1페이지 100건, 모집 중만 (API_SPEC 10-2, `matchCount` 116) | 실제 (2026-12-19 수집, 일부 가림) |
| `attachments/` | 공고 첨부 원본 HWP·HWPX·PDF 각 2개 | **실제** (기업마당 공고문) |

## 수집 API 응답 (`bizinfo-response.json`, `kstartup-response.json`)

- `scripts/fetch_fixtures.py`로 받은 **실제 응답**입니다 (FR-COL-01). 다시 받을 때도 같은 스크립트를 씁니다.
  ```bash
  cd apps/api && .venv/Scripts/python scripts/fetch_fixtures.py   # apps/api/.env 의 DATA_GO_KR_KEY
  ```
- 저장소에 올라가는 파일이라 스크립트가 저장 전에 아래 값만 가립니다. 나머지 필드·빈 값 표현·`@` 구분자는 실제 그대로입니다. `test_fixtures.py`가 가림 여부를 확인합니다.
  - 문의처 필드 `refrncNm`(기업마당), `prch_cnpl_no`(K-Startup): 담당자 이름·전화가 들어 있어 값 전체를 `[가림: 문의처]`로 바꿈
  - 모든 문자열 속 전화번호·이메일: `[전화]`, `[이메일]`
  - 첨부 주소의 `downloadToken` 값: `REDACTED`
- 기업마당 API는 마감되지 않은 공고만 돌려주므로, 다시 받으면 공고 목록이 바뀝니다. 테스트는 특정 공고 id에 기대지 말고 형식만 확인합니다.

### 가짜로 만들었을 때와 다른 점 (수집 구현 시 주의)

| 항목 | 실제 응답 | 영향 |
|---|---|---|
| 기업마당 `reqstBeginEndDe` | `2026-12-28 ~ 2027-01-11` (하이픈), 날짜가 아닌 글도 옴 (`차수별 상이`) | 날짜 파싱 실패 시 `apply_start`·`apply_end`는 null, 원문은 `apply_period_text`에 |
| 기업마당 `hashtags` | 17개 시도가 모두 나열되는 공고가 있음 (전국 대상) | 지역 표준화(DATA_MODEL 부록 B)에서 "전국" 처리 필요 |
| 기업마당 첨부 URL | `...getImageFile.do?atchFileId=…&fileSn=…&downloadToken=<JWT>` | **토큰을 빼면 403**. 아래 참고 |
| 기업마당 `fileNm`·`flpthNm` | `@`로 구분, 이름과 URL 개수가 같음 | 명세와 같음 |
| 기업마당 header `resultMsg` | `NORMAL_SERVICE` | 성공 판정은 `resultCode == "00"`으로 |
| 기업마당 추가 필드 | `updtPnttm` | 명세에 없음, 무시 가능 |
| K-Startup 날짜 | `pbanc_rcpt_bgng_dt` = `20261217` (YYYYMMDD) | |
| K-Startup 건수 | `totalCount` 30,766 · `matchCount` 114 | 명세대로 종료 조건은 `matchCount` |
| K-Startup 추가 필드 | `aply_excl_trgt_ctnt`, `biz_gdnc_url`, `biz_prch_dprt_nm`, `eval_method`, `intg_pbanc_biz_nm`, `prfn_matr`, `sprv_inst`, `support_ctnt` | 명세에 없음. 자격·우대 근거로 쓸 만한 필드 있음 (`aply_excl_trgt_ctnt`, `prfn_matr`) |

### 첨부 다운로드 토큰

- 첨부 URL의 `downloadToken`은 JWT이고 내용은 `{"purpose":"file_download","iat":…,"atchFileId":…,"fileSn":…}`입니다 (`exp` 없음).
- 토큰을 붙이면 200, 빼면 403입니다 (2026-12-18 확인). 저장된 픽스처에서는 `REDACTED`로 가렸으므로 픽스처 URL로는 다운로드할 수 없습니다.
- 만료 여부는 아직 모릅니다. 수집 때 저장한 URL로 며칠 뒤 다운로드가 실패하면, 분석 직전에 공고 API를 다시 불러 새 URL을 받아야 합니다.

## 첨부 샘플 (`attachments/`)

파서 테스트용입니다. 모두 기업마당 공고의 공고문(`printFileNm`)이며, 파일 앞부분 시그니처는 `test_fixtures.py`가 확인합니다.

| 파일 | 형식 | 원래 파일명 |
|---|---|---|
| `PBLN_000000000128463_hwpx.hwpx` | HWPX | 2027년 벤처나라제품 지정 신청 공고.hwpx |
| `PBLN_000000000128461_hwpx.hwpx` | HWPX | 2027년 서울국제식품산업대전 참가 업체 모집 공고.hwpx |
| `PBLN_000000000128082_hwp.hwp` | HWP | 2026년 인제군 개별기업 해외 특판행사 지원사업 참가기업 모집 공고.hwp |
| `PBLN_000000000127466_hwp.hwp` | HWP | 서천군 예비창업자 지원사업 프로그램 공고문(상시).hwp |
| `PBLN_000000000128462_pdf.pdf` | PDF | 항만 자율하역이송장비 AX 실증사업 선정계획 공고.pdf |
| `PBLN_000000000128455_pdf.pdf` | PDF | 2027년 방산분야 직무 체험형 인턴십 프로그램 참여기업 모집 공고.pdf |

- `bizinfo-response.json`(2026-12-19)에는 128463·128461·128462·128455 공고가 들어 있습니다. 다시 받으면 빠질 수 있습니다.
- 형식 비율 참고: 최근 공고 100건의 첨부는 HWPX 137 · PDF 61 · HWP 0, 그 이전 600건은 PDF 459 · HWPX 387 · HWP 345. **새 공고는 HWPX가 대부분**입니다.
- 표 손실 사례(B 담당, PLAN D2)는 이 샘플로 기록합니다.
