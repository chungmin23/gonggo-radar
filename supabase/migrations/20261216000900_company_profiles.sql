-- 기업 정보 (샘플 + 사용자 기업) (DATA_MODEL 3-9)
-- 빈 값은 null(모름). false·0을 기본값으로 넣지 않음
create table public.company_profiles (
  id bigint generated always as identity primary key,
  owner_id uuid default auth.uid() references auth.users (id) on delete cascade,  -- null = 공용 샘플
  based_on bigint references public.company_profiles (id) on delete set null,
  name text not null,
  is_pre_founder boolean,
  founded_at date,
  founder_birth date,
  business_status text check (business_status in ('operating', 'suspended', 'closed')),
  is_registered boolean,
  region text,
  annual_revenue bigint,
  employee_count int,
  industry_ksic text check (industry_ksic ~ '^[A-U]$'),
  industry_text text,
  extra_fields jsonb not null default '{}',
  planned_changes jsonb not null default '[]',
  answers jsonb not null default '{}',
  plan_info jsonb not null default '{}',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  check (annual_revenue >= 0 and employee_count >= 0)
);

-- 같은 샘플의 내 사본 1개
create unique index company_profiles_copy_uq
  on public.company_profiles (owner_id, based_on) where based_on is not null;
create index company_profiles_owner_idx on public.company_profiles (owner_id);

create trigger company_profiles_set_updated_at
  before update on public.company_profiles
  for each row execute function public.set_updated_at();

alter table public.company_profiles enable row level security;
create policy "read samples and mine" on public.company_profiles
  for select using (owner_id is null or owner_id = auth.uid());
create policy "write mine" on public.company_profiles
  for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());
