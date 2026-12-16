-- 공고 검색 벡터, 공고·모델당 1행 (DATA_MODEL 3-2-1)
create table public.announcement_embeddings (
  announcement_id bigint not null references public.announcements (id) on delete cascade,
  model text not null,
  embedding extensions.vector(1536) not null,
  source_hash text not null,
  created_at timestamptz not null default now(),
  constraint announcement_embeddings_pkey primary key (announcement_id, model)
);

create index announcement_embeddings_hnsw_idx
  on public.announcement_embeddings using hnsw (embedding extensions.vector_cosine_ops);

alter table public.announcement_embeddings enable row level security;  -- 정책 없음 → 웹 읽기 불가
