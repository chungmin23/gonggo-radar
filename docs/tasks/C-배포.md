# C — 운영 배포 준비

[C 담당](C-계획서-기반.md)의 운영 배포 작업을 따로 모았습니다. 기준 문서는 [TRD 6장](../TRD.md#6-배포-전략), [DATA_MODEL 마이그레이션 운영 적용](../DATA_MODEL.md), [PLAN.md](../PLAN.md)입니다.
D9(12/25)에 배포를 처음 하지 않도록, 초반(D1–D2)에 빈 골격으로 한 번 배포해 두고 D9에는 마이그레이션 적용과 재배포만 남기는 것을 목표로 합니다.

## 할 일
**결정 (D1)**
- [ ] API 서버 배포처 확정 (Railway / Fly 최소 1대 유지 / Render 유료 중, 잠들지 않음·인스턴스 1대)
- [ ] 확정 후 문서 갱신: [API_SPEC.md](../API_SPEC.md) `{API_URL}`, [TRD.md](../TRD.md) 6장·확정 필요 목록, [PRD.md](../PRD.md) 기술 스택 표

**DB**
- [ ] 운영용 Supabase 클라우드 프로젝트 생성 (서울 리전)
- [ ] CI에 `supabase db push` 추가 (main 병합 후, 수동 승인 단계 뒤). API 서버 배포보다 먼저 적용

**API 서버**
- [ ] `apps/api/Dockerfile` 작성 (`uvicorn --workers 1`, 프로세스 1개)
- [ ] 배포처에 환경변수 등록: `DATA_GO_KR_KEY`, `OPENAI_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `ADMIN_SECRET`, `WEB_ORIGIN`(Vercel 주소) · 선택 설정은 TRD 6-1
- [ ] main 병합 시 자동 배포 연결

**웹**
- [ ] Vercel 프로젝트 연결 (`apps/web`)
- [ ] 환경변수 등록: `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `NEXT_PUBLIC_API_URL` · 선택 `NEXT_PUBLIC_TURNSTILE_SITE_KEY`
- [ ] main 병합 시 자동 배포 확인

**골격 배포 확인 (D2까지)**
- [ ] 웹 → API 서버 호출(CORS) · 웹 → Supabase 익명 로그인 동작 확인

**운영 배포 (D9)**
- [ ] 마이그레이션 → API 서버 → 웹 순서로 배포
- [ ] D10(12/26)까지 시연 시나리오 3회 연속 성공

## 주의
- service role 키는 API 서버에만. Vercel에는 절대 넣지 않음
- 비밀값은 배포처 설정에만 입력. `.env`·`.env.example`에 실제 값 커밋 금지
