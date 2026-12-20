-- 기업 칸 4개: 기업 규모·소재지 시군구·대표자 거주 시도/시군구 (DATA_MODEL 3-9)
-- 빈 값은 null(모름). 시군구 값이 시도의 표준 시군구인지는 API(shared/sigungu.py)에서 검사한다
alter table public.company_profiles
  add column company_size text
    check (company_size in ('micro', 'small', 'medium', 'midsize', 'large')),
  add column region_sigungu text,
  add column founder_region text,
  add column founder_sigungu text;
