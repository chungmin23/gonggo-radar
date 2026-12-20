-- 계획서 목차 직접 입력·편집 (FR-PLN-27, DATA_MODEL 3-10)
-- custom: 양식이 없거나 못 읽은 공고에서 사용자가 입력한 목차
-- sections_edited: 공고에서 뽑은 목차(designated·guideline)를 사용자가 고침 → '공고 양식과 다를 수 있음'
alter table public.business_plans
  drop constraint business_plans_template_source_check,
  add constraint business_plans_template_source_check
    check (template_source in ('designated', 'guideline', 'default', 'custom')),
  add column sections_edited boolean not null default false;
