-- 계획서 섹션 버전 (DATA_MODEL 3-10-1)
create table public.plan_section_versions (
  id bigint generated always as identity primary key,
  plan_id bigint not null references public.business_plans (id) on delete cascade,
  section_key text not null,
  version int not null,
  source text not null check (source in ('generated', 'improved', 'user_edit')),
  parent_version int,
  iteration int not null,
  text text not null,
  char_count int not null,
  code_checks jsonb,
  evaluation jsonb,
  scores jsonb,
  eval_cache_key text,
  adopted boolean not null,
  created_at timestamptz not null default now(),
  evaluated_at timestamptz,
  constraint plan_section_versions_uq unique (plan_id, section_key, version)
);

-- 섹션당 채택 1개
create unique index plan_section_versions_adopted_uq
  on public.plan_section_versions (plan_id, section_key) where adopted;
create index plan_section_versions_cache_idx
  on public.plan_section_versions (plan_id, eval_cache_key);

alter table public.plan_section_versions enable row level security;
create policy "read mine" on public.plan_section_versions for select using (
  exists (select 1 from public.business_plans p where p.id = plan_id and p.owner_id = auth.uid()));
