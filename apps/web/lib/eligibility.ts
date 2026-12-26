// 자격 판정: API 호출(API_SPEC 8장)과 추가 질문 답 저장(API_SPEC 7-1, Supabase 직접). 화면은 여기만 부릅니다.
import { apiFetch } from "@/lib/api";
import { valueLabel } from "@/lib/analysis";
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

export const REASON_LABEL: Record<string, string> = {
  missing_info: "정보 없음",
  ambiguous: "조건 모호 · 사람 확인 필요",
  qualitative: "정성 조건 · 사람 확인 필요",
};

/** 조건 모호(ambiguous)는 AI 의견을 만들지 않는 조건. 왜 코드가 정하지 않았는지 기업 값과 함께 알려 줍니다 (E2E N7). */
export function ambiguousNote(companyValue: unknown): string {
  const base = "코드로 판정하지 않은 조건이에요.";
  if (typeof companyValue === "string" && companyValue.startsWith("예비창업자")) {
    return `${base} ${companyValue} — 예비창업자도 신청할 수 있는지 확인이 필요해요.`;
  }
  return `${base} 공고 원문을 확인해 주세요.`;
}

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

/** 판단 불가를 이유별로 나눔: 답하면 판정되는 조건(정보 없음)과 사람 확인 조건(정성·모호). 상태는 바꾸지 않습니다 (NFR-ELG-03) */
export function unknownBreakdown(result: EligibilityResult) {
  const missing = result.conditions.filter((c) => c.status === "unknown" && c.reason === "missing_info").length;
  const human = result.conditions.filter((c) => c.status === "unknown" && c.reason !== "missing_info").length;
  const checked = result.conditions.filter((c) => c.status !== "unknown");
  const remediable = checked.filter((c) => c.status === "remediable").length;
  return { missing, human, checked: checked.length, remediable, checkedOk: checked.every((c) => c.status !== "unmet") };
}

/** 판단 불가일 때 다음에 할 일. 코드로 비교한 조건에 극복 불가가 없으면 충족·보완 가능 개수를 먼저 알려 줍니다. 판단 불가가 아니면 null */
export function nextStepText(result: EligibilityResult): string | null {
  if (result.overall !== "unknown") return null;
  const { missing, human, checked, remediable, checkedOk } = unknownBreakdown(result);
  const questions = result.questions?.length ?? 0;
  const met = checked - remediable;
  const summary = !remediable
    ? `코드로 비교한 조건 ${checked}개는 모두 충족했어요. `
    : met
      ? `코드로 비교한 조건 ${checked}개 중 ${met}개는 충족, ${remediable}개는 보완 가능이에요. `
      : `코드로 비교한 조건 ${checked}개는 보완 가능이에요. `;
  const head = checked && checkedOk ? summary : "";
  if (missing && questions) return `${head}아래 질문 ${questions}개에 답하면 바로 다시 판정해요.${human ? ` 사람 확인 ${human}개는 수행기관에 문의하세요.` : ""}`;
  if (human) return `${head}남은 ${human}개는 코드가 판단하지 않는 조건이라 공고 수행기관에 확인하세요.`;
  return head ? head.trim() : null;
}

/** 기업 값 표시: 금액은 만 원, 업력은 소수 1자리, 참거짓은 예/아니오 */
export function companyValueText(field: string, value: unknown): string {
  if (value === null || value === undefined) return "모름";
  if (field === "annual_revenue" && typeof value === "number") return formatManwon(value);
  if (field === "business_age_years" && typeof value === "number") return `${value}년`;
  if (field === "founder_age" && typeof value === "number") return `만 ${value}세`;
  if (field === "employee_count" && typeof value === "number") return `${value}명`;
  if (value === "not_started") return "개업 전";
  if (field === "company_size" && typeof value === "string") return valueLabel(value);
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
