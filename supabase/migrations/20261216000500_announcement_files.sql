-- 공고 첨부파일 (DATA_MODEL 3-3)
create table public.announcement_files (
  id bigint generated always as identity primary key,
  announcement_id bigint not null references public.announcements (id) on delete cascade,
  parent_file_id bigint references public.announcement_files (id) on delete cascade,  -- ZIP 내부 파일
  kind text not null check (kind in ('notice', 'file')),
  seq int not null,
  name text not null,
  source_url text,
  storage_path text,
  file_hash text,
  parse_status text not null default 'pending'
    check (parse_status in ('pending', 'done', 'failed', 'skipped')),
  parsed_text text,
  doc_types jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 첨부 동기화 기준 (ZIP 내부 파일 제외)
create unique index announcement_files_order_uq
  on public.announcement_files (announcement_id, kind, seq) where parent_file_id is null;

create trigger announcement_files_set_updated_at
  before update on public.announcement_files
  for each row execute function public.set_updated_at();

alter table public.announcement_files enable row level security;
create policy "public read" on public.announcement_files for select using (true);
