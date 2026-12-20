# A — 공고·사용자 담당

공고를 모으고 찾게 하고, 방문자와 기업 정보를 관리합니다. 다른 사람 결과를 기다릴 일이 가장 적은 역할입니다.
전체 계획은 [PLAN.md](../PLAN.md), 함께 하는 일은 [공통](공통.md), 다른 담당은 [B](B-분석-판정.md) · [C](C-계획서-기반.md).

## 맡는 범위
| 영역 | 위치 | 요구사항 |
|---|---|---|
| 공고 수집 (기업마당·K-Startup, 정규화, 중복, 임베딩, 스케줄러, 수동 실행) | `apps/api/collect/`, `scheduler.py` | FR-COL-01~11, FR-SRC-04 |
| 공고 검색 (질문 해석, 키워드·의미 검색, RRF, 목록) | `apps/api/search/`, 검색 RPC | FR-SRC-01~08 |
| 사전 확인 (지역 비교, 참고 표시) | `search/service.py` `precheck()` (eligibility는 B 영역이라 검색 쪽에 둠) | FR-SRC-09 |
| 익명 로그인, 토큰 검증, 소유 확인 (공통 기반에서 만든 뒤 A가 관리) | `apps/api/auth/`, `apps/web/components/AuthGate` | FR-USR-01~04 |
| 기업 관리 (샘플 사본, 직접 추가·삭제, KSIC, 미리보기) | `apps/web/app/companies` | FR-CO-01~08 |
| 화면 | 검색 화면, 기업 관리 화면 | — |
| 테이블 (첫 마이그레이션은 공통 기반, 이후 변경은 A) | 공고·첨부·임베딩·수집 기록, 기업 | DATA_MODEL |

## 할 일
**준비**
- [ ] 공고 정답 7개 — 초안 7건 eval/gold/, 값 확인·형식 합의 남음
- [x] 검색 Eval 20문항 초안(키워드형 7·문장형 7·질문형 6) — `eval/search-questions.md`, 정답 후보 최종 확인 남음
- [x] 실제 데이터 `region` null 비율 기록 — `eval/region-check.md`
- [x] `pg_trgm` 한글 동작 확인 — eval/region-check.md
- [x] 수집 fixtures를 실제 응답으로 교체 (`scripts/fetch_fixtures.py`)

**기업**
- [x] 기업 관리 API와 화면 (기업 입력 필드는 B와 맞춤) — 12/19 C 진행: 목록·추가·수정·샘플 사본·되돌리기 (Supabase 직접, API_SPEC 7-1)

**수집·검색**
- [x] 수집 정규화·매핑 오프라인 테스트 (TC-COL-01·02) — `collect/normalize.py`, `collect/mapping.py`
- [x] 수집 저장·실행 오프라인 (TC-COL-03·04) — `collect/store.py`, `collect/runner.py` (fixtures로 실행)
- [x] 실제 API 페이지 순회(`collect/sources/`), 실제 API `--max-pages 1`·전체 실행 (12/19, C 진행: 1,166건 167초)
- [x] 중복 연결·임베딩 (12/20) — `collect/dedup.py`, `collect/embed.py`, 수집 실행 마지막 단계. 실제 전체 수집: 연결 4쌍, 임베딩 1,163건 약 35초 약 53만 토큰 약 $0.011 (API_SPEC 10-3 글 형식 기준), 재실행 임베딩 0건
- [x] 검색 API (질문 해석·임베딩 동시 실행, RRF, 목록) (12/21) — `search/`, `POST /v1/search`, `GET /v1/search/filters`. 검색 Eval 기준선 Recall@10 0.725 · MRR 0.710 (`eval/search-baseline.md`)
- [x] 사전 확인 (지역 비교) — API 쪽만 (`search/service.py` `precheck`). 화면 표시는 남음
- [ ] 검색 화면과 상태(0건·오류)

**마무리**
- [ ] 전체 연결(E2E) 진행
- [ ] 검색 Eval: Recall@10 + MRR, 키워드만·의미만·하이브리드 비교, 거리 기준선
- [ ] 운영 수집 동작 확인, 시연용 기업 데이터
- [x] 시드 시연 공고를 실제 공고 경주 창업특구 `PBLN_000000000128437`로 교체 (12/20, E2E E3). 분석 캐시는 B
  - 시드 `content_hash`는 실제 수집 값으로 계산한 해시. 같은 공고를 다시 수집하면 `unchanged` → 분석 캐시(`analyzed_hash`)가 최신으로 남음 (`tests/test_collect_seed_demo.py`, 로컬 실제 수집 1회 확인)
  - 문의처·신청 방법은 개인정보라 시드에서 가림(해시에는 실제 값 반영). 기업마당이 공고를 고치면 해시가 바뀌어 `updated` → 분석은 지워지지 않지만 "다시 분석 필요"가 됨
  - 첨부 다운로드 주소의 `downloadToken`은 수집마다 새 값으로 바뀜. 첨부 이름이 같으면 행 id는 유지

## 완료 기준 (TC)
- 수집 TC-COL-01~13, 검색 TC-SRC-01~11 (TC-SRC-09 삭제)
- 사용자 TC-USR-01~06 (07~10은 P1·MVP 제외), 기업 TC-CO-01~04

## 내가 정할 것
- `pg_trgm` 한글 동작, 기업마당 단건 조회 지원 여부, K-Startup 분야 전체 값 (B와 함께)
- 의미 검색 거리 기준선
- 같은 질문 결과 캐시 여부, 한 출처만 실패한 수집의 상태 값

## 주고받는 것
- **받는 것:** 공통 기반(뼈대·테이블·인증·가짜 데이터), B의 Schema v1(기업 입력 필드)
- **주는 것:** 실제 공고 데이터 → B의 분석 (그 전에는 시드의 공고 샘플), 기업 정보 → B의 판정·C의 계획서
