# C — 계획서·기반 담당

프로젝트 뼈대와 배포를 맡고, 사업계획서 생성·평가·개선 전체를 만듭니다. 세 사람 중 일이 가장 많아서, 일이 밀리면 범위 축소를 C부터 적용합니다.
전체 계획은 [PLAN.md](../PLAN.md), 함께 하는 일은 [공통](공통.md), 다른 담당은 [A](A-공고-사용자.md) · [B](B-분석-판정.md).

## 맡는 범위
| 영역 | 위치 | 요구사항 |
|---|---|---|
| 모노레포·개발 환경 (`pnpm-workspace.yaml`, `pyproject.toml`, `.env.example`) | 루트 | — |
| Supabase 초기 설정 (익명 로그인 켜기, 비공개 버킷) | `supabase/` | — |
| API 서버·웹 골격, DB 연결, AI 호출 공통 모듈 | `main.py`, `shared/db.py`, `llm/client.py`, `apps/web/lib/` | — |
| CI (타입 생성 diff 검사, 테스트) | `.github/workflows/` | — |
| 계획서 준비·생성 요청 | `plans/router.py` | FR-PLN-01·02·19~21 |
| 생성 → 검사 → 평가 → 개선 흐름 (LangGraph) | `plans/graph.py` | FR-PLN-03~09·16 |
| 허용 사실·없는 숫자 검사·점수 환산 | `plans/facts.py`, `code_check.py`, `scoring.py` | FR-PLN-18·22 |
| 기본 양식 PSST, 루브릭 | `plans/templates/`, `plans/rubric/` | FR-PLN-06·13 |
| 섹션 버전·채택·편집, DOCX, 계획서 화면 | `plans/export_docx.py`, `apps/web/app/plans` | FR-PLN-10·11·17·23~26 |
| 운영 배포 (DB → API 서버 → 웹) | Vercel, API 서버 배포처, Supabase | — |

## 할 일
**기반 (A·B가 이 위에서 시작하므로 가장 먼저)**
- [ ] 모노레포·개발 환경, Supabase init(익명 로그인·비공개 버킷)
- [ ] API 서버·웹 골격, `shared/db.py`, `llm/client.py`
- [ ] CI (타입 생성 diff 검사, 테스트)
- [ ] 운영용 Supabase 클라우드 프로젝트 생성 (서울 리전)

**계획서**
- [ ] 공고 정답 6개, 루브릭 고정 예시 18개
- [ ] 루브릭·기본 양식(PSST), 계획서 테이블
- [ ] 생성 → 검사 → 평가 → 개선 흐름 (가짜 분석 데이터로 먼저)
- [ ] 허용 사실·없는 숫자 검사·점수 환산
- [ ] 섹션 버전·채택·편집, DOCX, 계획서 목록·화면

**마무리**
- [ ] 계획서 실제 연동 (E2E)
- [ ] 평가자 Eval(계획서 12개, 사람과 등급 차이), 개선 루프 Eval(근거 없는 수치 0건)
- [ ] **운영 배포** (마이그레이션 → API 서버 → 웹)
- [ ] 발표 자료·Eval 결과표

## 완료 기준 (TC)
- 계획서 TC-PLN-01~17 (TC-PLN-09 비용 상한은 P1)
- 기반: TC-USR-01(첫 방문 익명 계정, A와 함께), 로컬 `db reset` 후 테이블·RLS 확인

## 내가 정할 것
- API 서버 배포처 (잠들지 않음·1대), 모델 버전 고정 ID
- 계획서 생성 모델 교체(Luna → Sol) 여부, 평가 3회 중앙값 여부, 없는 숫자 검사 예외 목록

## 일이 밀릴 때 줄일 것
1. 계획서 개선 최대 2회 → 1회
2. 평가자 Eval 계획서 12개 → 6개

## 주고받는 것
- **받는 것:** B의 가짜 분석 데이터·Schema v1·판정 응답, A의 토큰 검증·기업 정보
- **주는 것:** 프로젝트 뼈대·`llm/client.py` → A·B, 배포 환경 → 전원
