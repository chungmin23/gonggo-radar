-- 사업계획서 (DATA_MODEL 3-10)
create table public.business_plans (
  id bigint generated always as identity primary key,
  owner_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  company_id bigint not null references public.company_profiles (id) on delete cascade,
  announcement_id bigint not null references public.announcements (id) on delete cascade,
  template_source text not null check (template_source in ('designated', 'guideline', 'default')),
  template_ref text,
  variant text,
  sections_def jsonb not null,
  inputs jsonb not null default '{}',
  status text not null default 'queued'
    check (status in ('queued', 'running', 'done', 'failed')),
  step text check (step in ('load', 'generate', 'code_check', 'evaluate', 'improve', 'finalize')),
  iteration int not null default 0 check (iteration between 0 and 2),
  needs_info jsonb not null default '[]',
  eligibility_overall text,
  company_updated_at timestamptz not null,
  analyzed_hash text not null,
  models jsonb not null,
  prompt_version text not null,
  warnings jsonb not null default '[]',
  error_code text check (error_code in ('cost_cap_reached', 'server_restarted', 'stalled', 'internal')),
  error text,
  heartbeat_at timestamptz,
  created_at timestamptz not null default now(),
  started_at timestamptz,
  finished_at timestamptz,
  updated_at timestamptz not null default now(),
  constraint business_plans_combo_uq unique (owner_id, company_id, announcement_id)
);

create trigger business_plans_set_updated_at
  before update on public.business_plans
  for each row execute function public.set_updated_at();

alter table public.business_plans enable row level security;
create policy "read mine" on public.business_plans for select using (owner_id = auth.uid());
create policy "delete mine" on public.business_plans for delete using (owner_id = auth.uid());

-- llm_calls(분석 그룹)가 먼저 만들어져 plan_id FK는 여기서 추가
alter table public.llm_calls
  add constraint llm_calls_plan_id_fkey
  foreign key (plan_id) references public.business_plans (id) on delete set null;
