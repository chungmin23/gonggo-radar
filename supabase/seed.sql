-- 로컬 시드 (supabase db reset 때 마이그레이션 다음에 적용)
-- 샘플 기업 A사·B사 + 공고 샘플 5건 + 첨부파일
-- 다른 픽스처는 id가 아니라 (source, source_id)로 공고를 찾습니다.
--   기본 시연 공고: bizinfo / PBLN_000000000128437 (실제 공고 경주 新골든 창업특구, 마감 2026-12-31)

-- =========================================================
-- 1. 샘플 기업 (owner_id = null → 모든 사용자가 읽기 가능, 수정 불가)
--    값은 PRD 4장·SERVICE_PLAN 2-2·prototype.html 샘플 기준. 모르는 값은 null
-- =========================================================
insert into public.company_profiles (
  owner_id, name, is_pre_founder, founded_at, founder_birth, business_status, is_registered,
  region, annual_revenue, employee_count, industry_ksic, industry_text,
  extra_fields, planned_changes, answers, plan_info,
  company_size, region_sigungu, founder_region, founder_sigungu
) values
(
  -- A사: 예비창업자, AI 재고관리 SaaS, 경기 소재 → 서울 이전 예정 (소재지 = 보완 가능)
  -- 사업자 등록 전이라 개업일·영업 상태는 null, 체납 여부(tax_delinquent)는 모름 → 키 없음
  -- 예비창업자라 기업 규모는 null(해당 없음). 소재지 시군구는 모름, 대표자 거주지는 소재지와 같은 경기 성남시
  null, 'A사', true, null, '1997-03-10', null, false,
  '경기', 0, 1, 'J', '소프트웨어 개발',
  '{}'::jsonb,
  '[{"field": "region", "value": "서울", "by": "2027-02-28"}]'::jsonb,
  '{}'::jsonb,
  '{
    "item_name": "AI 기반 소상공인 재고관리 SaaS",
    "target_customer": "재고 관리를 수기로 하는 소매 소상공인",
    "solution": "판매 데이터 기반 발주량 추천, 재고 부족 알림",
    "budget_total": 50000000
  }'::jsonb,
  null, null, '경기', '성남시'
),
(
  -- B사: 센서 제조, 업력 9년(2017-06 개업), 매출 85억 → 초기창업 공고에서 극복 불가
  -- 기업 규모 소기업, 소재지 서울 금천구(G밸리). 대표자 거주지는 모름
  null, 'B사', false, '2017-06-01', '1974-05-02', 'operating', true,
  '서울', 8500000000, 40, 'C', '제조업 (산업용 센서)',
  '{"business_type": "corporation", "tax_delinquent": false}'::jsonb,
  '[]'::jsonb,
  '{}'::jsonb,
  '{
    "item_name": "산업용 센서 제조",
    "target_customer": "공장 설비 관리 기업",
    "solution": "정밀 압력·온도 센서"
  }'::jsonb,
  'small', '금천구', null, null
);

-- =========================================================
-- 2. 공고 샘플
-- =========================================================
insert into public.announcements (
  source, source_id, title, organization, ministry, category, category_std, target, region,
  apply_start, apply_end, apply_period_text, summary, apply_method, contact,
  detail_url, apply_url, raw, content_hash, first_seen_at, last_seen_at
) values
(
  -- 기본 시연 공고: 실제 기업마당 공고 경주 창업특구 (E2E E3, 12/20 교체)
  -- 값은 기업마당 API 수집 결과(collect.normalize)와 같다. 단 문의처·신청 방법의 개인정보는 가림
  -- content_hash는 실제 수집 값으로 계산한 해시 → 같은 공고를 다시 수집해도 unchanged (분석 캐시 유지)
  'bizinfo', 'PBLN_000000000128437',
  '[경북] 경주시 2026년 2차 청년 新골든 창업특구 조성사업 6차년도 청년참여자(팀) 추가모집 공고',
  '기초자치단체', '경상북도', '창업', '창업·사업화', '창업벤처',
  '{경북}',
  '2026-12-11', '2026-12-31', '2026-12-11 ~ 2026-12-31',
  '지역 내 원도심 활성화와 청년 일자리창출을 위해 한국수력원자력(주)와 함께하는「경주시 新골든 창업특구 조성사업 6차년도」를 다음과 같이 공고하오니 경쟁력 있는 아이디어와 열정으로 지역발전을 위한 프로젝트를 함께 수행하는 예비 청년 참여자(팀)들의 많은 참여 바랍니다.
☞ 주민등록상 주소지가 경주시인 (예비)창업 청년 참여자 개인 및 팀(단체)
- (개인) 19세 이상 ~ 39세 이하 청년(2007년생 ~ 1987년생)
- 팀(단체) 대표자가 청년이면서 팀원 50% 이상이 청년으로 구성된 팀
☞ 원도심 내 청년창업 지원(팀당 최대 3,000만원 이내)
- 홍보비 및 원재료 구매, 창업공간 시설 인테리어, 창업에 직접 필요한 기계ㆍ장비 구입 등 지원
※ 자세한 지원내용 공고문 참조',
  '이메일 접수 ([이메일])
※ 메일 및 첨부파일 제목 [2026_新골든 창업특구 조성사업 6차년도 2차 사업지원_성명]', '[가림: 문의처]',
  'https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId=PBLN_000000000128437',
  null,
  '{}'::jsonb, 'e98fe4a4436825806b2070ee714e93dd221327faf7a860ce190597bf0d2c5a9e', now(), now()
),
(
  -- 기업마당, 전국 (17개 시도 → {전국})
  'bizinfo', 'PBLN_000000000128301',
  '2027년 제조기반기업 공정자동화 구축 지원사업 공고',
  '○○테크노파크', '중소벤처기업부', '기술', '기술개발', '중소기업',
  '{전국}',
  '2026-12-10', '2026-12-31', '2026-12-10 ~ 2026-12-31',
  '제조기반 중소기업의 공정자동화 설비 구축과 기술개발을 지원합니다. 기업당 최대 1억 원, 자부담 30% 이상.',
  '이메일 접수', '○○테크노파크 기업지원팀 031-000-0000',
  'https://www.bizinfo.go.kr/web/lay1/bbs/S1T122C128/AS/74/view.do?pblancId=PBLN_000000000128301',
  null,
  '{}'::jsonb, 'seed-hash-128301', now(), now()
),
(
  -- 기업마당, 지역 한정 (전남광주 → 전남, 광주). 가짜 공고라 실제 id와 겹치지 않는 PBLN_SEED_0001
  'bizinfo', 'PBLN_SEED_0001',
  '[전남] 2027년 소상공인 온라인 판로 개척 지원사업 모집',
  '전남○○센터', '전라남도', '내수', '판로·내수', '소상공인',
  '{전남,광주}',
  '2026-12-15', '2027-01-08', '2026-12-15 ~ 2027-01-08',
  '전남·광주 소재 소상공인의 온라인 쇼핑몰 입점, 상세페이지 제작, 라이브커머스를 지원합니다.',
  '방문 또는 우편 접수', '전남○○센터 061-000-0000',
  'https://example.com/notices/PBLN_SEED_0001',
  null,
  '{}'::jsonb, 'seed-hash-seed-0001', now(), now()
),
(
  -- K-Startup, 지역 정보 없음 (region = null)
  'kstartup', '175230',
  '2027년 청년 창업 아카데미 입교생 모집',
  '창업진흥원', null, '멘토링ㆍ컨설팅ㆍ교육', '경영·컨설팅·교육', '만 39세 이하 예비창업자',
  null,
  '2026-12-14', '2027-01-20', '20261214 ~ 20270120',
  '청년 예비창업자를 대상으로 창업 교육, 멘토링, 시제품 제작을 지원하는 창업 아카데미 입교생을 모집합니다.',
  'K-Startup 온라인 접수', '창업진흥원 1357',
  'https://www.k-startup.go.kr/web/contents/bizpbanc-ongoing.do?schM=view&pbancSn=175230',
  'https://www.k-startup.go.kr',
  '{}'::jsonb, 'seed-hash-175230', now(), now()
);

-- K-Startup 가짜 공고 (예전엔 가짜 기업마당 공고 128244에 duplicate_of로 연결. 12/20 시연 공고 교체로 연결 없음)
insert into public.announcements (
  source, source_id, title, organization, ministry, category, category_std, target, region,
  apply_start, apply_end, apply_period_text, summary, apply_method, contact,
  detail_url, apply_url, duplicate_of, raw, content_hash, first_seen_at, last_seen_at
)
select
  'kstartup', '175001',
  '2027년 서울 AI 초기창업 사업화 지원 참여기업 모집',
  '○○창업진흥원', null, '사업화', '창업·사업화', '예비창업자, 창업 7년 이내 기업',
  '{서울}',
  '2026-12-20', '2027-01-15', '20261220 ~ 20270115',
  '서울 소재 AI 기술 기반 예비창업자 및 초기창업기업의 사업화를 지원합니다.',
  'K-Startup 온라인 접수', '○○창업진흥원 02-0000-0000',
  'https://www.k-startup.go.kr/web/contents/bizpbanc-ongoing.do?schM=view&pbancSn=175001',
  'https://www.k-startup.go.kr',
  null,
  '{}'::jsonb, 'seed-hash-175001', now(), now();

-- =========================================================
-- 3. 첨부파일 (기업마당만. 시연 공고 128437은 실제 이름·주소, 나머지는 자리표시 주소)
--    공개 저장소라 downloadToken은 REDACTED (fixtures와 같음). 실제 토큰은 수집 때 새 값으로 채워지고,
--    분석은 다운로드가 막히면 공고를 다시 조회해 새 주소를 받는다. 첨부 이름이 같으면 행 id는 유지
-- =========================================================
insert into public.announcement_files (announcement_id, kind, seq, name, source_url)
select a.id, f.kind, f.seq, f.name, f.source_url
from public.announcements a
join (values
  ('PBLN_000000000128437', 'notice', 0, '신골든 6차년도_2차모집 공고문.pdf',
   'https://www.bizinfo.go.kr/cmm/fms/getImageFile.do?atchFileId=FILE_000000000782638&fileSn=1&downloadToken=REDACTED'),
  ('PBLN_000000000128437', 'file', 0, '[붙임] 2026년 경주시 청년 『新골든 창업특구 조성사업 6차년도』 참여자(팀) 신청서 등.hwpx',
   'https://www.bizinfo.go.kr/cmm/fms/getImageFile.do?atchFileId=FILE_000000000782639&fileSn=0&downloadToken=REDACTED'),
  ('PBLN_000000000128437', 'file', 1, '2차모집 포스터.pdf',
   'https://www.bizinfo.go.kr/cmm/fms/getImageFile.do?atchFileId=FILE_000000000782639&fileSn=1&downloadToken=REDACTED'),
  ('PBLN_000000000128301', 'notice', 0, '2027년_공정자동화_구축_지원사업_공고문.pdf',
   'https://example.com/files/PBLN_000000000128301/notice-0.pdf'),
  ('PBLN_SEED_0001', 'notice', 0, '2027년_소상공인_온라인_판로개척_지원_공고문.hwpx',
   'https://example.com/files/PBLN_SEED_0001/notice-0.hwpx'),
  ('PBLN_SEED_0001', 'file', 0, '붙임_신청서류_일체.zip',
   'https://example.com/files/PBLN_SEED_0001/file-0.zip')
) as f (source_id, kind, seq, name, source_url)
  on a.source = 'bizinfo' and a.source_id = f.source_id;
