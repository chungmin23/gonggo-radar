-- 수집 실행 기록 (DATA_MODEL 3-1). 다른 테이블과 FK 없음
create table public.collect_runs (
  id bigint generated always as identity primary key,
  trigger text not null default 'schedule'
    check (trigger in ('schedule', 'catchup', 'manual')),
  status text not null default 'running'
    check (status in ('running', 'done', 'failed')),
  started_at timestamptz not null default now(),
  finished_at timestamptz,
  source_counts jsonb,
  duplicates_linked int,
  embedded int,
  anon_users_deleted int,
  error text
);

-- 동시 실행 차단
create unique index collect_runs_one_running_uq
  on public.collect_runs (status) where status = 'running';

alter table public.collect_runs enable row level security;  -- 정책 없음 → service role만
