-- 검색 RPC (DATA_MODEL 7). API 서버가 service role로만 호출
-- 문서 SQL과의 차이: search_path 고정(vector 연산자 <=> 탐색), '전국'::text 캐스팅(array || 문자열을 배열 리터럴로 읽지 않게)

-- 7-1. 키워드 검색
create function public.search_keyword(
  keywords text[],                 -- 이스케이프된 키워드, 최대 8개
  open_only boolean default true,
  regions text[] default null,     -- null이면 지역 조건 없음
  categories text[] default null,
  sources text[] default null,
  match_count int default 50
) returns table (id bigint, score int)
language sql stable
set search_path = public, extensions
as $$
  select a.id,
         sum( (case when a.title   ilike '%' || k || '%' then 2 else 0 end)
            + (case when a.summary ilike '%' || k || '%' then 1 else 0 end) )::int as score
  from announcements a
  cross join unnest(keywords) as k
  where (not open_only or a.apply_end is null or a.apply_end >= (now() at time zone 'Asia/Seoul')::date)
    and (regions is null or a.region is null or cardinality(a.region) = 0 or a.region && (regions || '전국'::text))
    and (categories is null or a.category_std = any(categories))
    and (sources is null or a.source = any(sources))
  group by a.id, a.apply_end
  having sum( (case when a.title ilike '%' || k || '%' then 2 else 0 end)
            + (case when a.summary ilike '%' || k || '%' then 1 else 0 end) ) > 0
  order by score desc, a.apply_end asc nulls last
  limit match_count;
$$;

-- 7-2. 의미 검색
create function public.search_vector(
  query_embedding extensions.vector(1536),
  model_name text,                 -- EMBEDDING_MODEL
  open_only boolean default true,
  regions text[] default null,
  categories text[] default null,
  sources text[] default null,
  match_count int default 50
) returns table (id bigint, distance float)
language sql stable
set search_path = public, extensions
as $$
  select a.id, e.embedding <=> query_embedding as distance
  from announcement_embeddings e
  join announcements a on a.id = e.announcement_id
  where e.model = model_name
    and (not open_only or a.apply_end is null or a.apply_end >= (now() at time zone 'Asia/Seoul')::date)
    and (regions is null or a.region is null or cardinality(a.region) = 0 or a.region && (regions || '전국'::text))
    and (categories is null or a.category_std = any(categories))
    and (sources is null or a.source = any(sources))
  order by e.embedding <=> query_embedding
  limit match_count;
$$;

-- 웹(anon·authenticated)에는 실행 권한을 주지 않음
revoke execute on function public.search_keyword(text[], boolean, text[], text[], text[], int)
  from public, anon, authenticated;
revoke execute on function public.search_vector(extensions.vector, text, boolean, text[], text[], text[], int)
  from public, anon, authenticated;
grant execute on function public.search_keyword(text[], boolean, text[], text[], text[], int) to service_role;
grant execute on function public.search_vector(extensions.vector, text, boolean, text[], text[], text[], int) to service_role;
