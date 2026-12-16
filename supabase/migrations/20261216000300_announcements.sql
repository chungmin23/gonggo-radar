-- 공고 (DATA_MODEL 3-2)
create table public.announcements (
  id bigint generated always as identity primary key,
  source text not null check (source in ('bizinfo', 'kstartup')),
  source_id text not null,
  title text not null,
  organization text,
  ministry text,
  category text,
  category_std text not null check (category_std in (
    '자금', '기술개발', '창업·사업화', '인력', '수출·글로벌',
    '판로·내수', '경영·컨설팅·교육', '시설·공간', '기타')),
  target text,
  region text[],
  apply_start date,
  apply_end date,
  apply_period_text text,
  summary text,
  apply_method text,
  contact text,
  detail_url text not null,
  apply_url text,
  duplicate_of bigint references public.announcements (id) on delete set null,  -- K-Startup 행에만
  raw jsonb not null,
  content_hash text not null,
  first_seen_at timestamptz not null,
  last_seen_at timestamptz not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint announcements_source_uq unique (source, source_id)
);

create index announcements_apply_end_idx on public.announcements (apply_end);
create index announcements_duplicate_of_idx on public.announcements (duplicate_of);
create index announcements_region_idx on public.announcements using gin (region);
create index announcements_category_std_idx on public.announcements (category_std);
create index announcements_title_trgm_idx
  on public.announcements using gin (title extensions.gin_trgm_ops);
create index announcements_summary_trgm_idx
  on public.announcements using gin (summary extensions.gin_trgm_ops);

create trigger announcements_set_updated_at
  before update on public.announcements
  for each row execute function public.set_updated_at();

alter table public.announcements enable row level security;
create policy "public read" on public.announcements for select using (true);
