// 자격 판정: API 호출(API_SPEC 8장)과 추가 질문 답 저장(API_SPEC 7-1, Supabase 직접). 화면은 여기만 부릅니다.
import { apiFetch } from "@/lib/api";
import { writableCompanyId } from "@/lib/companies";
import { formatManwon } from "@/lib/format";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import type { components } from "@/lib/types/api";

type S = components["schemas"];
export type EligibilityResult = S["EligibilityResponse"];
export type Condition = S["Condition"];
export type QuestionItem = S["QuestionItem"];
export type EligibilityStatus = Condition["status"];

export const eligibilityApi = {
  judge: (announcementId: number, companyId: number) =>
    apiFetch<EligibilityResult>("/v1/eligibility", { method: "POST", json: { announcement_id: announcementId, company_id: companyId } }),
};

export type CompanyItem = { id: number; name: string; owner_id: string | null; based_on: number | null };

/** 고를 수 있는 기업: 샘플 + 내 것 (RLS). 샘플을 먼저. */
export async function listCompanies(): Promise<CompanyItem[]> {
  const { data, error } = await getSupabaseBrowserClient().from("company_profiles").select("id, name, owner_id, based_on").order("id");
  if (error) throw error;
  const rows = (data ?? []) as CompanyItem[];
  return [...rows.filter((c) => c.owner_id === null), ...rows.filter((c) => c.owner_id !== null)];
}

export const REASON_LABEL: Record<string, string> = {
  missing_info: "정보 없음",
  ambiguous: "조건 모호 · 사람 확인 필요",
  qualitative: "정성 조건 · 사람 확인 필요",
};

export const LEANING_LABEL: Record<string, string> = {
  likely_met: "갖췄을 가능성 높음",
  likely_unmet: "갖추지 못했을 가능성 높음",
  unclear: "판단하기 어려움",
};

/** 판정 순서: 극복 불가 > 판단 불가 > 보완 가능 > 충족 */
export const STATUS_ORDER: EligibilityStatus[] = ["met", "remediable", "unknown", "unmet"];

export function countByStatus(result: EligibilityResult): Record<EligibilityStatus, number> {
  const counts = { met: 0, remediable: 0, unknown: 0, unmet: 0 } as Record<EligibilityStatus, number>;
  for (const c of result.conditions) counts[c.status] += 1;
  return counts;
}

/** 판정 요약 문장 (prototype 03·04) */
export function summaryText(result: EligibilityResult): string {
  const c = countByStatus(result);
  const missing = result.conditions.filter((x) => x.reason === "missing_info").length;
  const human = result.conditions.filter((x) => x.reason === "qualitative" || x.reason === "ambiguous").length;
  switch (result.overall) {
    case "unmet":
      return `극복할 수 없는 조건이 ${c.unmet}건 있습니다`;
    case "unknown":
      return [missing && `정보가 없는 조건 ${missing}건`, human && `사람 확인 ${human}건`].filter(Boolean).join(" · ") + "이 남았습니다";
    case "remediable":
      return "보완 계획대로 진행하면 신청할 수 있습니다";
    default:
      return "모든 조건을 충족합니다";
  }
}

/** 기업 값 표시: 금액은 만 원, 업력은 소수 1자리, 참거짓은 예/아니오 */
export function companyValueText(field: string, value: unknown): string {
  if (value === null || value === undefined) return "모름";
  if (field === "annual_revenue" && typeof value === "number") return formatManwon(value);
  if (field === "business_age_years" && typeof value === "number") return `${value}년`;
  if (field === "founder_age" && typeof value === "number") return `만 ${value}세`;
  if (field === "employee_count" && typeof value === "number") return `${value}명`;
  if (value === "not_started") return "개업 전";
  if (typeof value === "boolean") return value ? "예" : "아니오";
  if (Array.isArray(value)) return value.length ? value.join(", ") : "없음";
  return String(value);
}

// ---- 추가 질문 답 저장 (TRD 4-5 "추가 질문 답변 저장") ----

export type Answer = { value: unknown; by?: string | null };

/**
 * 질문의 target에 맞는 곳에 답을 저장하고, 저장한 기업 id를 돌려줍니다.
 * 샘플 기업이면 내 사본을 만들어 거기에 저장합니다 (샘플 자체는 고칠 수 없음).
 * - column: 해당 컬럼 / extra_fields: 정해진 키 / planned_changes: 보완 계획 / answers: 이 공고에만
 */
export async function saveAnswer(companyId: number, announcementId: number, q: QuestionItem, answer: Answer): Promise<number> {
  const supabase = getSupabaseBrowserClient();
  const id = await writableCompanyId(companyId);
  const { data: row, error } = await supabase
    .from("company_profiles")
    .select("extra_fields, planned_changes, answers")
    .eq("id", id)
    .single<{ extra_fields: Record<string, unknown> | null; planned_changes: { field: string }[] | null; answers: Record<string, Record<string, unknown>> | null }>();
  if (error) throw error;

  let patch: Record<string, unknown>;
  switch (q.target) {
    case "column":
      patch = { [q.key]: answer.value };
      break;
    case "extra_fields":
      patch = { extra_fields: { ...(row.extra_fields ?? {}), [q.key]: answer.value } };
      break;
    case "planned_changes":
      patch = {
        planned_changes: [...(row.planned_changes ?? []).filter((p) => p.field !== q.key), { field: q.key, value: answer.value, by: answer.by ?? null }],
      };
      break;
    default: {
      const key = String(announcementId);
      const mine = { ...(row.answers?.[key] ?? {}), [q.rule_id]: { answer: answer.value, answered_at: new Date().toISOString() } };
      patch = { answers: { ...(row.answers ?? {}), [key]: mine } };
    }
  }
  const { error: updateError } = await supabase.from("company_profiles").update(patch).eq("id", id);
  if (updateError) throw updateError;
  return id;
}
