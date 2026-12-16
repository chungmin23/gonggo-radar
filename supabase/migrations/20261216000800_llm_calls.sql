-- LLM·임베딩 호출 기록 (DATA_MODEL 3-8)
-- plan_id FK는 business_plans를 만드는 마이그레이션에서 추가
create table public.llm_calls (
  id bigint generated always as identity primary key,
  purpose text not null check (purpose in (
    'search_interpret', 'search_embed', 'collect_embed',
    'analysis_segment', 'analysis_extract', 'analysis_reextract',
    'eligibility_opinion', 'plan_generate', 'plan_improve', 'plan_evaluate')),
  model text not null,
  prompt_version text,
  input_tokens int not null,
  output_tokens int not null,  -- 임베딩은 0
  cost_usd numeric(10, 6) not null,
  latency_ms int,
  status text not null check (status in ('ok', 'error')),
  announcement_id bigint references public.announcements (id) on delete set null,
  job_id bigint references public.analysis_jobs (id) on delete set null,
  plan_id bigint,
  user_id uuid references auth.users (id) on delete set null,
  created_at timestamptz not null default now()
);

create index llm_calls_job_idx on public.llm_calls (job_id);
create index llm_calls_created_idx on public.llm_calls (created_at);

alter table public.llm_calls enable row level security;  -- 정책 없음 → service role만
