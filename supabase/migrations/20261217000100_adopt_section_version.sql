-- 섹션 채택 버전 바꾸기 (DATA_MODEL 7-3). API 서버가 service role로만 호출
-- 기존 채택 내리기와 새 버전 올리기를 한 트랜잭션으로 묶는다. 중간에 실패해도 채택 버전이 사라지지 않음
-- (섹션당 채택 1개 부분 unique 인덱스 때문에 내리기를 먼저 한다)

create function public.adopt_section_version(
  p_plan_id bigint,
  p_section_key text,
  p_version int
) returns void
language plpgsql
set search_path = public
as $$
begin
  update plan_section_versions
     set adopted = false
   where plan_id = p_plan_id and section_key = p_section_key and adopted and version <> p_version;

  update plan_section_versions
     set adopted = true
   where plan_id = p_plan_id and section_key = p_section_key and version = p_version;

  if not found then  -- 없는 버전이면 위의 내리기까지 되돌린다
    raise exception 'section version not found: plan %, section %, version %',
      p_plan_id, p_section_key, p_version using errcode = 'P0002';
  end if;
end;
$$;

-- 웹(anon·authenticated)에는 실행 권한을 주지 않음
revoke execute on function public.adopt_section_version(bigint, text, int) from public, anon, authenticated;
grant execute on function public.adopt_section_version(bigint, text, int) to service_role;
