-- 분석 작업 (DATA_MODEL 3-7)
create table public.analysis_jobs (
  id bigint generated always as identity primary key,
  announcement_id bigint not null references public.announcements (id) on delete cascade,
  status text not null default 'queued'
    check (status in ('queued', 'running', 'done', 'failed')),
  step text check (step in ('download', 'parse', 'segment', 'extract', 'verify', 'template', 'store')),
  requested_by uuid references auth.users (id) on delete set null,
  force boolean not null default false,
  error_code text check (error_code in (
    'download_failed', 'download_expired', 'parse_failed_all', 'cost_cap_reached',
    'server_restarted', 'stalled', 'internal')),
  error text,
  created_at timestamptz not null default now(),
  started_at timestamptz,
  heartbeat_at timestamptz,
  finished_at timestamptz
);

-- 공고당 대기·실행 중 1건 (요청 합치기)
create unique index analysis_jobs_active_uq
  on public.analysis_jobs (announcement_id) where status in ('queued', 'running');

alter table public.analysis_jobs enable row level security;  -- 정책 없음 → service role만
