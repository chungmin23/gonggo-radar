-- 7-4. 질문 없는 목록 (DATA_MODEL 7-4, TRD 4-2 "질문 없는 목록", FR-SRC-01·02, TC-SRC-04·06)
-- 필터 규칙은 search_keyword·search_vector와 같음. 마감 임박순, 날짜 없는 공고는 뒤로.
-- 중복 묶기: 연결된 기업마당 공고도 같은 필터를 통과하면 K-Startup 행은 빼고 기업마당 행만 남긴다.
create function public.search_browse(
  open_only boolean default true,
  regions text[] default null,
  categories text[] default null,
  sources text[] default null,
  match_count int default 20,
  match_offset int default 0
) returns table (id bigint, total bigint)
language sql stable
set search_path = public, extensions
as $$
  with f as (
    select a.id, a.duplicate_of, a.apply_end
    from announcements a
    where (not open_only or a.apply_end is null or a.apply_end >= (now() at time zone 'Asia/Seoul')::date)
      and (regions is null or a.region is null or cardinality(a.region) = 0 or a.region && (regions || '전국'::text))
      and (categories is null or a.category_std = any(categories))
      and (sources is null or a.source = any(sources))
  ), g as (
    select f.* from f
    where not (f.duplicate_of is not null and exists (select 1 from f b where b.id = f.duplicate_of))
  )
  select g.id, count(*) over () as total
  from g
  order by g.apply_end asc nulls last, g.id
  limit match_count offset match_offset;
$$;

revoke execute on function public.search_browse(boolean, text[], text[], text[], int, int)
  from public, anon, authenticated;
grant execute on function public.search_browse(boolean, text[], text[], text[], int, int) to service_role;
