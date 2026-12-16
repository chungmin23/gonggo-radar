# A — 공고·사용자 담당

공고를 모으고 찾게 하고, 방문자와 기업 정보를 관리합니다. 다른 사람 결과를 기다릴 일이 가장 적은 역할입니다.
전체 계획은 [PLAN.md](../PLAN.md), 함께 하는 일은 [공통](공통.md), 다른 담당은 [B](B-분석-판정.md) · [C](C-계획서-기반.md).

## 맡는 범위
| 영역 | 위치 | 요구사항 |
|---|---|---|
| 공고 수집 (기업마당·K-Startup, 정규화, 중복, 임베딩, 스케줄러, 수동 실행) | `apps/api/collect/`, `scheduler.py` | FR-COL-01~11, FR-SRC-04 |
| 공고 검색 (질문 해석, 키워드·의미 검색, RRF, 목록) | `apps/api/search/`, 검색 RPC | FR-SRC-01~08 |
| 사전 확인 (지역 비교, 참고 표시) | `eligibility/precheck.py` | FR-SRC-09 |
| 익명 로그인, 토큰 검증, 소유 확인 | `apps/api/auth/`, `apps/web/components/AuthGate` | FR-USR-01~04 |
| 기업 관리 (샘플 사본, 직접 추가·삭제, KSIC, 미리보기) | `apps/web/app/companies` | FR-CO-01~08 |
| 화면 | 검색 화면, 기업 관리 화면 | — |
| 테이블 | 공고·첨부·임베딩·수집 기록, 기업, 시드(A사·B사) | DATA_MODEL |

## 할 일
**준비**
- [ ] 수집 API 저장 응답 `bizinfo-response.json`, `kstartup-response.json` (`apps/api/tests/fixtures/`)
- [ ] 공고·사용자·기업 테이블 마이그레이션 SQL
- [ ] 공고 정답 7개, 검색 Eval 20문항(키워드형 7·문장형 7·질문형 6)
- [ ] 실제 데이터 `region` null 비율 기록, `pg_trgm` 한글 동작 확인

**사용자·기업**
- [ ] 익명 로그인(`AuthGate`), 토큰 검증(`auth/deps.py`), 소유 확인(`auth/ownership.py`)
- [ ] 시드: 샘플 기업 A사·B사
- [ ] 기업 관리 API와 화면 (기업 입력 필드는 B와 맞춤)

**수집·검색**
- [ ] 수집 (저장 응답으로 오프라인 테스트 → 실제 API `--max-pages 1`)
- [ ] 검색 API (질문 해석·임베딩 동시 실행, RRF, 목록)
- [ ] 사전 확인 (지역 비교)
- [ ] 검색 화면과 상태(0건·오류)

**마무리**
- [ ] 전체 연결(E2E) 진행
- [ ] 검색 Eval: Recall@10 + MRR, 키워드만·의미만·하이브리드 비교, 거리 기준선
- [ ] 운영 수집 동작 확인, 시연용 기업 데이터

## 완료 기준 (TC)
- 수집 TC-COL-01~13, 검색 TC-SRC-01~11 (TC-SRC-09 삭제)
- 사용자 TC-USR-01~06 (07~10은 P1·MVP 제외), 기업 TC-CO-01~04

## 내가 정할 것
- `pg_trgm` 한글 동작, 기업마당 단건 조회 지원 여부, K-Startup 분야 전체 값 (B와 함께)
- 의미 검색 거리 기준선
- 같은 질문 결과 캐시 여부, 한 출처만 실패한 수집의 상태 값

## 주고받는 것
- **받는 것:** 공통 기반(프로젝트 뼈대·`shared/db.py`·`llm/client.py`)
- **주는 것:** 토큰 검증·소유 확인 → B·C의 모든 API, 공고 데이터 → B의 분석, 기업 정보 → B의 판정·C의 계획서
