// 공고 상세·분석: API 호출(API_SPEC 5·6장)과 화면 표기. 화면 컴포넌트는 여기만 부릅니다.
import { apiFetch } from "@/lib/api";
import { formatManwon } from "@/lib/format";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import type { components } from "@/lib/types/api";

type S = components["schemas"];
export type AnalysisState = S["AnalysisState"];
export type AnalysisJob = S["AnalysisJob"];
export type AnalysisResult = S["AnalysisResponse"];
export type AnalysisRequestResult = S["AnalysisRequestResult"];
export type Rule = S["Rule"];
export type RuleGroup = S["RuleGroup"];
export type Evidence = S["Evidence"];
export type AnalysisWarning = S["AnalysisWarning"];
export type JobStep = NonNullable<AnalysisJob["step"]>;

export const analysisApi = {
  state: (id: number, companyId?: number) =>
    apiFetch<AnalysisState>(`/v1/announcements/${id}/analysis/state${companyId ? `?company_id=${companyId}` : ""}`),
  request: (id: number, force = false) =>
    apiFetch<AnalysisRequestResult>(`/v1/announcements/${id}/analysis`, { method: "POST", json: { force } }),
  job: (jobId: number) => apiFetch<AnalysisJob>(`/v1/analysis-jobs/${jobId}`),
  result: (id: number) => apiFetch<AnalysisResult>(`/v1/announcements/${id}/analysis`),
};

export const isRunning = (state: string | null | undefined) => state === "queued" || state === "running";

// ---- 공고 원문 (API_SPEC 5-1: Supabase 직접, 공개 읽기) ----

export type NoticeFile = { id: number; kind: "notice" | "file"; seq: number; name: string };
export type Notice = {
  id: number;
  source: "bizinfo" | "kstartup";
  title: string;
  category: string | null;
  category_std: string;
  organization: string | null;
  ministry: string | null;
  target: string | null;
  region: string[] | null;
  apply_start: string | null;
  apply_end: string | null;
  apply_period_text: string | null;
  summary: string | null;
  apply_method: string | null;
  contact: string | null;
  detail_url: string;
  apply_url: string | null;
  first_seen_at: string;
  duplicate_of: number | null;
  announcement_files: NoticeFile[];
};

const NOTICE_COLUMNS = `id, source, title, category, category_std, organization, ministry, target, region,
  apply_start, apply_end, apply_period_text, summary, apply_method, contact,
  detail_url, apply_url, first_seen_at, duplicate_of,
  announcement_files ( id, kind, seq, name )`;

/** 없는 공고면 null (PGRST116 → 404 화면). */
export async function fetchNotice(id: number): Promise<Notice | null> {
  const { data, error } = await getSupabaseBrowserClient()
    .from("announcements")
    .select(NOTICE_COLUMNS)
    .eq("id", id)
    .is("announcement_files.parent_file_id", null)
    .maybeSingle();
  if (error) throw error;
  if (!data) return null;
  const notice = data as unknown as Notice;
  notice.announcement_files = [...(notice.announcement_files ?? [])].sort((a, b) =>
    a.kind === b.kind ? a.seq - b.seq : a.kind === "notice" ? -1 : 1,
  );
  return notice;
}

export const SOURCE_LABEL: Record<Notice["source"], string> = { bizinfo: "기업마당", kstartup: "K-Startup" };

// ---- 진행 단계·실패 사유 (TRD 4-4 진행 표시) ----

export const STEP_LABELS: Record<JobStep, string> = {
  download: "첨부 내려받기",
  parse: "문서 읽기",
  segment: "문서 구간 나누기",
  extract: "조건·평가 기준 뽑기",
  verify: "근거 확인",
  template: "양식 정리",
  store: "저장",
};

export const ERROR_TEXT: Record<string, string> = {
  download_failed: "첨부파일을 내려받지 못했습니다.",
  download_expired: "첨부 다운로드 주소가 만료되어 받지 못했습니다.",
  parse_failed_all: "첨부 문서를 하나도 읽지 못했습니다 (형식 오류 또는 스캔본).",
  cost_cap_reached: "분석 비용 상한에 도달해 멈췄습니다.",
  server_restarted: "서버가 다시 시작되어 분석이 멈췄습니다.",
  stalled: "분석이 오래 멈춰 있어 중단했습니다.",
  internal: "분석 중 서버 오류가 났습니다.",
};

export const PARSE_LABEL: Record<string, string> = {
  pending: "대기",
  done: "읽기 완료",
  failed: "읽기 실패",
  skipped: "본문 아님",
};

export const SEGMENT_LABEL: Record<string, string> = {
  notice: "공고문",
  application_form: "신청서",
  plan_template: "사업계획서 양식",
  evaluation_table: "평가표",
  guideline: "시행지침·규정",
  faq: "FAQ",
  pledge: "서약·확약서",
  consent: "동의서",
  other: "기타",
};

export const WARNING_LABEL: Record<string, string> = {
  file_conflict: "파일 간 내용 다름",
  file_failed: "읽지 못한 파일",
  guideline_referenced: "시행지침 포함",
  input_truncated: "분량 초과로 일부 제외",
  cost_cap_reached: "비용 상한 도달",
  evidence_invalid: "근거 확인 실패로 뺀 값",
  rule_normalized: "직접 확인 조건으로 바꾼 조건",
  extract_failed: "추출 실패",
  exclusions_missing: "제외 조건을 찾지 못함 · 원문 확인",
};

export const TEMPLATE_SOURCE_LABEL: Record<string, string> = {
  designated: "지정 양식 확인",
  guideline: "지침의 작성 항목",
  default: "기본 양식(PSST) 사용 예정",
  blocked: "계획서 생성 불가",
};

export const BLOCKED_REASON_TEXT: Record<string, string> = {
  parse_failed: "사업계획서 양식 파일을 읽지 못했습니다. 지정 양식이 있을 수 있어 기본 양식을 자동으로 쓰지 않습니다.",
  no_plan_required: "이 공고는 사업계획서를 받지 않습니다.",
};

// ---- 자격 조건 표기 ----

const FIELD_LABEL: Record<string, string> = {
  business_age_years: "업력",
  region: "소재지",
  annual_revenue: "연매출",
  employee_count: "직원 수",
  founder_age: "대표자 나이",
  industry: "업종",
  business_status: "영업 상태",
  is_pre_founder: "예비창업자",
  company_size: "기업 규모",
  founder_region: "대표자 주소",
  custom: "기타",
};

const CUSTOM_KEY_LABEL: Record<string, string> = {
  business_type: "사업자 유형",
  tax_delinquent: "국세·지방세 체납",
  participation_restricted: "정부사업 참여 제한",
  prior_support: "이전 정부지원 수혜",
  certifications: "보유 인증",
  founder_gender: "대표자 성별",
  is_restart: "재창업",
  ip_count: "지식재산권 수",
};

const VALUE_LABEL: Record<string, string> = {
  operating: "영업 중",
  suspended: "휴업",
  closed: "폐업",
  corporation: "법인",
  individual: "개인",
  venture: "벤처기업",
  innobiz: "이노비즈",
  mainbiz: "메인비즈",
  women: "여성기업",
  social: "사회적기업",
  female: "여성",
  male: "남성",
  micro: "소상공인",
  small: "소기업",
  medium: "중기업",
  midsize: "중견기업",
  large: "대기업",
};

/** 저장 코드의 사람용 이름 (영업 상태·기업 규모·인증 등). 모르는 값은 그대로 */
export function valueLabel(v: string): string {
  return VALUE_LABEL[v] ?? v;
}

const OP_TEXT: Record<string, string> = { lte: "이하", gte: "이상", eq: "", neq: "아님", in: "", not_in: "제외" };

function valueText(field: string, v: unknown, unit: string | null | undefined): string {
  if (Array.isArray(v)) return v.map((x) => valueText(field, x, unit)).join(" · ");
  if (typeof v === "boolean") return v ? "예" : "아니오";
  if (typeof v === "number") {
    if (unit === "won" || field === "annual_revenue") return formatManwon(v);
    if (unit === "year") return field === "founder_age" ? `만 ${v}세` : `${v}년`;
    if (unit === "person" || field === "employee_count") return `${v}명`;
    return `${v}`;
  }
  if (typeof v === "string") return valueLabel(v);
  return "";
}

/** 코드가 비교하는 구조화 값의 사람용 표현. 예: "업력 3년 이하", "소재지 서울 · 경기" */
export function describeRule(rule: Rule): string {
  const name = rule.custom_key ? CUSTOM_KEY_LABEL[rule.custom_key] ?? rule.custom_key : FIELD_LABEL[rule.field];
  if (rule.field === "custom" && !rule.custom_key) return rule.qualitative ? "정성 조건 (사람 판단)" : "신청자 확인 조건";
  if (rule.field === "is_pre_founder") return rule.value === false ? "예비창업자 아님" : "예비창업자";
  if (rule.op === "between" && Array.isArray(rule.value)) {
    const [lo, hi] = rule.value as number[];
    return `${name} ${valueText(rule.field, lo, rule.unit)} ~ ${valueText(rule.field, hi, rule.unit)}`;
  }
  if (typeof rule.value === "boolean") return `${name} ${rule.value === (rule.op !== "neq") ? "있음" : "없음"}`;
  const op = rule.op ? OP_TEXT[rule.op] : "";
  return [name, valueText(rule.field, rule.value, rule.unit), op].filter(Boolean).join(" ");
}

/** 근거 위치: "공고문.hwp 42줄" / "평가표.pdf 3쪽" */
export function evidenceRef(ev: Evidence, fileNames: Map<number, string>): string {
  const name = fileNames.get(ev.file_id) ?? `파일 ${ev.file_id}`;
  if (ev.page != null) return `${name} ${ev.page}쪽`;
  if (ev.line != null) return `${name} ${ev.line}줄`;
  return name;
}

export type RuleRow = { rule: Rule; group: { id: string; op: string; size: number; first: boolean } | null };

/** 조건 트리(AND/OR 1단계)를 표 행으로 편다. 그룹은 첫 행에 "다음 중 하나" 표시. */
export function flattenRules(result: AnalysisResult): RuleRow[] {
  const root = result.eligibility_rules.root;
  if (!root) return [];
  const rows: RuleRow[] = [];
  for (const item of root.items) {
    if ("rules" in item) {
      item.rules.forEach((rule, i) =>
        rows.push({ rule, group: { id: item.id ?? "", op: item.op, size: item.rules.length, first: i === 0 } }),
      );
    } else {
      rows.push({ rule: item, group: null });
    }
  }
  return rows;
}
