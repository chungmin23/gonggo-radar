-- 공고 분석 결과, 공고당 1행 (DATA_MODEL 3-6)
create table public.announcement_analysis (
  id bigint generated always as identity primary key,
  announcement_id bigint not null references public.announcements (id) on delete cascade,
  schema_version text not null,
  basic jsonb,
  eligibility_rules jsonb not null,
  preferences jsonb,
  evaluation_criteria jsonb not null,
  template_sections jsonb not null,
  template_source text not null
    check (template_source in ('designated', 'guideline', 'default', 'blocked')),
  template_ref text,
  blocked_reason text check (blocked_reason in ('parse_failed', 'no_plan_required')),
  required_documents jsonb,
  warnings jsonb,
  source_file_ids bigint[] not null,
  analyzed_hash text not null,
  models jsonb not null,
  prompt_version text not null,
  job_id bigint references public.analysis_jobs (id) on delete set null,
  analyzed_at timestamptz not null,
  constraint announcement_analysis_announcement_uq unique (announcement_id)
);

alter table public.announcement_analysis enable row level security;
create policy "public read" on public.announcement_analysis for select using (true);
