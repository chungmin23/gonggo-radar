// 기업 정보 쓰기 (API_SPEC 7-1: Supabase 직접, RLS로 내 기업만).
import { ApiError, apiFetch } from "@/lib/api";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import type { components } from "@/lib/types/api";

const COPY_COLUMNS =
  "name, is_pre_founder, founded_at, founder_birth, business_status, is_registered, region, region_sigungu, founder_region, founder_sigungu, company_size, annual_revenue, employee_count, industry_ksic, industry_text, extra_fields, planned_changes, answers, plan_info";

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

// ---- 기업 관리 화면 (FR-CO-01~04·07, API_SPEC 7-1·7-2) ----

export type CompanyOptions = components["schemas"]["CompanyOptions"];
export const companyOptions = () => apiFetch<CompanyOptions>("/v1/companies/options");

/** 화면에서 고치는 기본 정보. 빈 값은 null(모름)로 저장합니다 (FR-CO-04). */
export type CompanyProfile = {
  name: string;
  is_pre_founder: boolean | null;
  founded_at: string | null;
  founder_birth: string | null;
  business_status: string | null;
  is_registered: boolean | null;
  region: string | null;
  /** 소재지 시군구 (region의 시군구, /v1/companies/options sigungu) */
  region_sigungu: string | null;
  /** 대표자 주민등록상 주소 시도·시군구 (전체 주소는 받지 않음) */
  founder_region: string | null;
  founder_sigungu: string | null;
  /** micro·small·medium·midsize·large. 예비창업자는 null(해당 없음) */
  company_size: string | null;
  annual_revenue: number | null;
  employee_count: number | null;
  industry_ksic: string | null;
  industry_text: string | null;
};
/** 목록 한 줄: 프로필 전체 (완성도 계산에 씀) + 소유 정보 */
export type CompanyListRow = CompanyProfile & {
  id: number;
  owner_id: string | null;
  based_on: number | null;
  updated_at: string;
};
export type CompanyKind = "sample" | "copy" | "own";

const PROFILE_COLUMNS =
  "name, is_pre_founder, founded_at, founder_birth, business_status, is_registered, region, region_sigungu, founder_region, founder_sigungu, company_size, annual_revenue, employee_count, industry_ksic, industry_text";

export const companyKind = (c: { owner_id: string | null; based_on: number | null }): CompanyKind =>
  c.owner_id === null ? "sample" : c.based_on !== null ? "copy" : "own";
export const COMPANY_KIND_LABEL: Record<CompanyKind, string> = { sample: "샘플", copy: "내 사본", own: "직접 추가" };

/** 샘플 + 내 기업 (RLS). 사본이 있는 샘플은 사본 바로 앞에 둡니다 (FR-CO-01). */
export async function listCompanyRows(): Promise<CompanyListRow[]> {
  const { data, error } = await getSupabaseBrowserClient()
    .from("company_profiles")
    .select(`id, owner_id, based_on, updated_at, ${PROFILE_COLUMNS}`)
    .order("id");
  if (error) throw error;
  const rows = (data ?? []) as CompanyListRow[];
  return [...rows.filter((c) => c.owner_id === null), ...rows.filter((c) => c.owner_id !== null)];
}

export async function getCompany(id: number): Promise<(CompanyProfile & { id: number; owner_id: string | null; based_on: number | null }) | null> {
  const { data, error } = await getSupabaseBrowserClient()
    .from("company_profiles")
    .select(`id, owner_id, based_on, ${PROFILE_COLUMNS}`)
    .eq("id", id)
    .maybeSingle();
  if (error) throw error;
  return data as (CompanyProfile & { id: number; owner_id: string | null; based_on: number | null }) | null;
}

/**
 * 저장 후 기업 id. 새 기업은 insert, 내 기업은 update,
 * 샘플은 내 사본으로 저장(원본 유지). 사본이 이미 있으면(23505) 그 사본을 update (FR-CO-03·08, TC-CO-03).
 */
export async function saveCompany(target: { id: number; owner_id: string | null } | null, values: CompanyProfile): Promise<number> {
  await validateCompany(values);
  const supabase = getSupabaseBrowserClient();
  if (target && target.owner_id !== null) {
    const { error } = await supabase.from("company_profiles").update(values).eq("id", target.id);
    if (error) throw error;
    return target.id;
  }
  if (!target) {
    const { data, error } = await supabase.from("company_profiles").insert(values).select("id").single<{ id: number }>();
    if (error) throw error;
    return data.id;
  }
  // 샘플: 원본의 판정용 값(extra_fields·answers·plan_info 등)도 사본에 가져간다
  const { data: sample, error } = await supabase.from("company_profiles").select(COPY_COLUMNS).eq("id", target.id).single();
  if (error) throw error;
  const { data, error: insertError } = await supabase
    .from("company_profiles")
    .insert({ ...sample, ...values, based_on: target.id })
    .select("id")
    .single<{ id: number }>();
  if (!insertError) return data.id;
  if (insertError.code !== "23505") throw insertError;
  const existing = await findOwnCopy(target.id);
  if (!existing) throw insertError;
  const { error: updateError } = await supabase.from("company_profiles").update(values).eq("id", existing.id);
  if (updateError) throw updateError;
  return existing.id;
}

/** 필드별 오류. 400이면 이 오류를 던집니다 */
export class CompanyFieldError extends Error {
  constructor(readonly errors: Partial<Record<keyof CompanyProfile, string>>) {
    super("입력 값을 확인해 주세요");
    this.name = "CompanyFieldError";
  }
}

/** 저장 전 API 검사 (API_SPEC 7-3). DB check가 없는 시군구·시도 짝도 여기서 걸립니다. */
export async function validateCompany(values: CompanyProfile): Promise<void> {
  try {
    await apiFetch<{ ok: boolean }>("/v1/companies/validate", { method: "POST", json: values });
  } catch (e) {
    if (e instanceof ApiError && e.code === "INVALID_REQUEST") throw new CompanyFieldError(fieldErrors(e.details));
    throw e;
  }
}

/** details.errors[{loc: ["body", 필드], msg}] → {필드: 메시지} */
export function fieldErrors(details: Record<string, unknown> | undefined): Partial<Record<keyof CompanyProfile, string>> {
  const out: Partial<Record<keyof CompanyProfile, string>> = {};
  const list = (details?.errors ?? []) as { loc?: unknown[]; msg?: string }[];
  for (const e of list) {
    const key = e.loc?.[1];
    if (typeof key === "string" && key in EMPTY_COMPANY_FORM) out[key as keyof CompanyProfile] = (e.msg ?? "").replace(/^Value error, /, "") || "값을 확인해 주세요";
  }
  return out;
}

/** 기업 규모 선택지 "해당 없음(예비창업자)". 저장은 null */
export const SIZE_NOT_APPLICABLE = "none";
/** 시군구가 없는 시도 (options.sigungu가 빈 목록) */
export const NO_SIGUNGU_REGIONS = ["세종"];

/** 화면 입력 상태 (모두 문자열). 빈 문자열 = 모름 */
export type CompanyForm = Record<keyof CompanyProfile, string>;

export const EMPTY_COMPANY_FORM: CompanyForm = {
  name: "",
  is_pre_founder: "",
  founded_at: "",
  founder_birth: "",
  business_status: "",
  is_registered: "",
  region: "",
  region_sigungu: "",
  founder_region: "",
  founder_sigungu: "",
  company_size: "",
  annual_revenue: "",
  employee_count: "",
  industry_ksic: "",
  industry_text: "",
};

export const toCompanyForm = (c: CompanyProfile): CompanyForm => {
  const form = Object.fromEntries(
    Object.entries(EMPTY_COMPANY_FORM).map(([k]) => [k, c[k as keyof CompanyProfile] == null ? "" : String(c[k as keyof CompanyProfile])]),
  ) as CompanyForm;
  // 예비창업자의 빈 기업 규모는 "해당 없음"으로 보여 줍니다
  if (c.company_size == null && c.is_pre_founder === true) form.company_size = SIZE_NOT_APPLICABLE;
  return form;
};

/** 기업 규모를 고름. "해당 없음(예비창업자)"이면 예비창업자 여부도 '예'로 (판정은 둘 다 맞아야 규모를 묻지 않음, E2E N7) */
export const withCompanySize = (f: CompanyForm, size: string): CompanyForm => ({
  ...f,
  company_size: size,
  is_pre_founder: size === SIZE_NOT_APPLICABLE ? "true" : f.is_pre_founder,
});

/** 예비창업자 여부를 고름. '예'가 아니면 규모가 "해당 없음"일 수 없어 '모름'으로 되돌립니다 */
export const withPreFounder = (f: CompanyForm, value: string): CompanyForm => ({
  ...f,
  is_pre_founder: value,
  company_size: value !== "true" && f.company_size === SIZE_NOT_APPLICABLE ? "" : f.company_size,
});

const bool = (v: string) => (v === "" ? null : v === "true");
const text = (v: string) => v.trim() || null;

/** 폼 → 저장 값. 빈 값은 null(모름) (FR-CO-04). 숫자 오류는 필드별 메시지 */
export function parseCompanyForm(f: CompanyForm): { values: CompanyProfile; errors: Partial<Record<keyof CompanyForm, string>> } {
  const errors: Partial<Record<keyof CompanyForm, string>> = {};
  const num = (key: "annual_revenue" | "employee_count") => {
    const raw = f[key].replaceAll(",", "").trim();
    if (!raw) return null;
    if (!/^\d+$/.test(raw)) {
      errors[key] = "0 이상의 숫자만 입력해 주세요";
      return null;
    }
    return Number(raw);
  };
  if (!f.name.trim()) errors.name = "기업명을 입력해 주세요";
  const values: CompanyProfile = {
    name: f.name.trim(),
    is_pre_founder: bool(f.is_pre_founder),
    founded_at: text(f.founded_at),
    founder_birth: text(f.founder_birth),
    business_status: text(f.business_status),
    is_registered: bool(f.is_registered),
    region: text(f.region),
    // 시도가 없으면 시군구도 저장하지 않습니다
    region_sigungu: text(f.region) ? text(f.region_sigungu) : null,
    founder_region: text(f.founder_region),
    founder_sigungu: text(f.founder_region) ? text(f.founder_sigungu) : null,
    company_size: f.company_size === SIZE_NOT_APPLICABLE ? null : text(f.company_size),
    annual_revenue: num("annual_revenue"),
    employee_count: num("employee_count"),
    industry_ksic: text(f.industry_ksic),
    industry_text: text(f.industry_text),
  };
  return { values, errors };
}

/** 내 기업 삭제 · 내 사본이면 "샘플로 되돌리기" (FR-CO-03·07). RLS로 내 것만 지워집니다. */
export async function deleteCompany(id: number): Promise<void> {
  const { error } = await getSupabaseBrowserClient().from("company_profiles").delete().eq("id", id);
  if (error) throw error;
}

// ---- 정보 완성도 (리디자인: 검색·기업 관리·기업 수정 화면) ----
// 판정과 계획서에 쓰는 항목 중 채운 수. 기업명은 필수라 세지 않습니다

export const PROFILE_FIELDS: { key: keyof CompanyProfile; label: string }[] = [
  { key: "is_pre_founder", label: "예비창업자 여부" },
  { key: "founded_at", label: "개업일" },
  { key: "founder_birth", label: "대표자 생년월일" },
  { key: "business_status", label: "영업 상태" },
  { key: "is_registered", label: "사업자 등록" },
  { key: "region", label: "소재지" },
  { key: "region_sigungu", label: "소재지 시군구" },
  { key: "founder_region", label: "대표자 거주 시도" },
  { key: "founder_sigungu", label: "대표자 거주 시군구" },
  { key: "company_size", label: "기업 규모" },
  { key: "annual_revenue", label: "직전년도 매출" },
  { key: "employee_count", label: "상시근로자 수" },
  { key: "industry_ksic", label: "업종 (KSIC 대분류)" },
  { key: "industry_text", label: "사업 아이템" },
];

export function profileCompleteness(c: Partial<CompanyProfile>): { filled: number; total: number; percent: number; missing: string[] } {
  const isSet = (v: unknown) => v !== null && v !== undefined && v !== "";
  // 해당 없는 항목은 채운 것으로 봅니다: 예비창업자의 개업일·기업 규모, 세종의 시군구
  const notApplicable = (key: keyof CompanyProfile) =>
    ((key === "founded_at" || key === "company_size") && c.is_pre_founder === true) ||
    (key === "region_sigungu" && NO_SIGUNGU_REGIONS.includes(c.region ?? "")) ||
    (key === "founder_sigungu" && NO_SIGUNGU_REGIONS.includes(c.founder_region ?? ""));
  const missing = PROFILE_FIELDS.filter((f) => !(isSet(c[f.key]) || notApplicable(f.key))).map((f) => f.label);
  const total = PROFILE_FIELDS.length;
  const filled = total - missing.length;
  return { filled, total, percent: Math.round((filled / total) * 100), missing };
}
