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

/** 샘플 기업이면 내 사본의 id (없으면 null). 내 기업이면 null. RLS로 내 사본만 보입니다. */
export async function ownCopyId(companyId: number): Promise<number | null> {
  return (await findOwnCopy(companyId))?.id ?? null;
}

async function findOwnCopy(sampleId: number): Promise<CompanyRow | null> {
  const { data, error } = await getSupabaseBrowserClient()
    .from("company_profiles")
    .select("id, owner_id, plan_info")
    .eq("based_on", sampleId)
    .not("owner_id", "is", null)
    .maybeSingle<CompanyRow>();
  if (error) throw error;
  return data;
}

async function ensureOwnCopy(sampleId: number): Promise<CompanyRow> {
  const supabase = getSupabaseBrowserClient();
  const existing = await findOwnCopy(sampleId);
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

/** 쓸 수 있는 기업 id: 내 기업이면 그대로, 샘플이면 내 사본(없으면 만듦)의 id. 자격 판정 추가 질문 답 저장에 씁니다. */
export async function writableCompanyId(companyId: number): Promise<number> {
  const { data, error } = await getSupabaseBrowserClient()
    .from("company_profiles")
    .select("id, owner_id, plan_info")
    .eq("id", companyId)
    .single<CompanyRow>();
  if (error) throw error;
  return data.owner_id === null ? (await ensureOwnCopy(companyId)).id : data.id;
}
