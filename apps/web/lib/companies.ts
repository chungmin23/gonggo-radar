// 기업 정보 쓰기 (API_SPEC 7-1: Supabase 직접, RLS로 내 기업만).
// TODO(A): 기업 관리(FR-CO)가 생기면 샘플 사본 만들기는 그쪽 함수로 바꿉니다. 지금은 계획서 준비 화면에 필요한 만큼만.
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

const COPY_COLUMNS =
  "name, is_pre_founder, founded_at, founder_birth, business_status, is_registered, region, annual_revenue, employee_count, industry_ksic, industry_text, extra_fields, planned_changes, answers, plan_info";

type CompanyRow = { id: number; owner_id: string | null; plan_info: Record<string, unknown> | null };

/**
 * 계획서용 표준 키 답을 company_profiles.plan_info에 합쳐 저장합니다 (FR-PLN-19).
 * 샘플 기업(owner_id null)은 고칠 수 없으므로 내 사본을 만들어(없으면) 거기에 저장하고 그 id를 돌려줍니다.
 */
export async function savePlanInfo(companyId: number, answers: Record<string, unknown>): Promise<number> {
  const supabase = getSupabaseBrowserClient();
  const { data: company, error } = await supabase
    .from("company_profiles")
    .select("id, owner_id, plan_info")
    .eq("id", companyId)
    .single<CompanyRow>();
  if (error) throw error;

  let target = company;
  if (company.owner_id === null) target = await ensureOwnCopy(companyId);
  const { error: updateError } = await supabase
    .from("company_profiles")
    .update({ plan_info: { ...(target.plan_info ?? {}), ...answers } })
    .eq("id", target.id);
  if (updateError) throw updateError;
  return target.id;
}

async function ensureOwnCopy(sampleId: number): Promise<CompanyRow> {
  const supabase = getSupabaseBrowserClient();
  const { data: existing } = await supabase
    .from("company_profiles")
    .select("id, owner_id, plan_info")
    .eq("based_on", sampleId)
    .not("owner_id", "is", null)
    .maybeSingle<CompanyRow>();
  if (existing) return existing;

  const { data: sample, error } = await supabase.from("company_profiles").select(COPY_COLUMNS).eq("id", sampleId).single();
  if (error) throw error;
  const { data: copy, error: insertError } = await supabase
    .from("company_profiles")
    .insert({ ...sample, based_on: sampleId })
    .select("id, owner_id, plan_info")
    .single<CompanyRow>();
  if (insertError) throw insertError;
  return copy;
}

/** 내 기업이면 plan_info에 합쳐 저장하고 true. 샘플이면 저장하지 않고 false (사본을 만들지 않음). */
export async function savePlanInfoIfOwned(companyId: number, answers: Record<string, unknown>): Promise<boolean> {
  const supabase = getSupabaseBrowserClient();
  const { data, error } = await supabase
    .from("company_profiles")
    .select("id, owner_id, plan_info")
    .eq("id", companyId)
    .single<CompanyRow>();
  if (error) throw error;
  if (data.owner_id === null) return false;
  const { error: updateError } = await supabase
    .from("company_profiles")
    .update({ plan_info: { ...(data.plan_info ?? {}), ...answers } })
    .eq("id", companyId);
  if (updateError) throw updateError;
  return true;
}
