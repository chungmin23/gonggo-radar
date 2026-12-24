-- 질문 해석 저장 (DATA_MODEL 3-8-1, FR-SRC-10): 같은 질문이면 같은 해석을 쓴다
-- 질문 글만 저장하고 사용자 id는 두지 않는다. 7일이 지난 행은 쓰지 않고, 새로 저장할 때 지운다
create table public.search_interpretations (
  key text primary key,            -- sha256(정규화한 질문 + 모델 + 프롬프트 버전)
  query_norm text not null,        -- 공백 정리 + 소문자
  model text not null,
  prompt_version text not null,
  result jsonb not null,           -- LLM 출력 그대로 (API_SPEC 10-4)
  created_at timestamptz not null default now()
);

create index search_interpretations_created_idx on public.search_interpretations (created_at);

alter table public.search_interpretations enable row level security;  -- 정책 없음 → service role만
