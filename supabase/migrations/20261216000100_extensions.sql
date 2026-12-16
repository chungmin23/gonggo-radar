-- 확장과 공통 트리거 함수 (DATA_MODEL 1-1, 1-2)
create extension if not exists vector with schema extensions;
create extension if not exists pg_trgm with schema extensions;

-- updated_at 자동 갱신 (updated_at 컬럼이 있는 테이블에 before update 트리거로 연결)
create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

revoke execute on function public.set_updated_at() from public, anon, authenticated;
