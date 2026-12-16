-- 정성 조건 LLM 의견 캐시 (DATA_MODEL 3-9-1)
create table public.eligibility_opinions (
  id bigint generated always as identity primary key,
  company_id bigint not null references public.company_profiles (id) on delete cascade,
  announcement_id bigint not null references public.announcements (id) on delete cascade,
  rule_id text not null,
  company_updated_at timestamptz not null,
  analyzed_hash text not null,
  opinion jsonb not null,
  model text not null,
  prompt_version text not null,
  created_at timestamptz not null default now(),
  constraint eligibility_opinions_uq unique (company_id, announcement_id, rule_id)
);

alter table public.eligibility_opinions enable row level security;  -- 정책 없음 → 판정 API로만
