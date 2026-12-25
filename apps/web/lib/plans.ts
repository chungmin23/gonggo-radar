// 사업계획서: API 호출(API_SPEC 9장)과 화면에서 쓰는 계산. 화면 컴포넌트는 여기만 부릅니다.
import { apiDownload, apiFetch } from "@/lib/api";
import type { Tone } from "@/lib/status";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import type { components } from "@/lib/types/api";

type S = components["schemas"];
export type PrepareResponse = S["PrepareResponse"];
export type MissingInput = S["MissingInput"];
export type PlanDetail = S["PlanDetail"];
export type PlanSection = S["PlanSectionOut"];
export type VersionSummary = S["VersionSummary"];
export type CodeCheck = S["CodeCheck"];
export type NeedsInfo = S["NeedsInfo"];
export type VersionOut = S["VersionOut"];
export type SectionOut = S["SectionOut"];
export type SectionDraft = S["SectionDraft"];
export type PlanTemplate = S["PlanTemplateOut"];

export type PlanStatus = "queued" | "running" | "done" | "failed";
export type PlanStep = "load" | "generate" | "code_check" | "evaluate" | "improve" | "finalize";

const enc = encodeURIComponent;

export const planApi = {
  prepare: (announcementId: number, companyId: number) =>
    apiFetch<PrepareResponse>(`/v1/plans/prepare?announcement_id=${announcementId}&company_id=${companyId}`),
  create: (body: S["CreatePlanRequest"]) => apiFetch<S["CreatePlanResponse"]>("/v1/plans", { method: "POST", json: body }),
  get: (id: number) => apiFetch<PlanDetail>(`/v1/plans/${id}`),
  versions: (id: number, key: string) => apiFetch<S["VersionsResponse"]>(`/v1/plans/${id}/sections/${enc(key)}/versions`),
  adopt: (id: number, key: string, version: number) =>
    apiFetch<S["AdoptResponse"]>(`/v1/plans/${id}/sections/${enc(key)}/adopt`, { method: "POST", json: { version } }),
  edit: (id: number, key: string, text: string) =>
    apiFetch<S["EditResponse"]>(`/v1/plans/${id}/sections/${enc(key)}`, { method: "PATCH", json: { text } }),
  reevaluate: (id: number, sectionKeys?: string[]) =>
    apiFetch<S["JobAccepted"]>(`/v1/plans/${id}/reevaluate`, { method: "POST", json: sectionKeys ? { section_keys: sectionKeys } : {} }),
  rewrite: (id: number, key: string, inputs: Record<string, unknown>, profile: Record<string, unknown> = {}) =>
    apiFetch<S["JobAccepted"]>(`/v1/plans/${id}/sections/${enc(key)}/rewrite`, { method: "POST", json: { inputs, profile } }),
  exportDocx: (id: number) => apiDownload(`/v1/plans/${id}/export.docx`),
};

export const isBusy = (status: string) => status === "queued" || status === "running";

/** 진행 단계 표시 (business_plans.step). 개발 용어 대신 화면 용어로. */
export const STEP_LABELS: Record<PlanStep, string> = {
  load: "정보 불러오기",
  generate: "초안 작성",
  code_check: "작성 조건 확인",
  evaluate: "평가",
  improve: "개선",
  finalize: "마무리",
};
export const STEP_ORDER: PlanStep[] = ["load", "generate", "code_check", "evaluate", "improve", "finalize"];

/** 코드 검증 이름 (DATA_MODEL 6-11 code_checks.check) */
export const CHECK_LABELS: Record<string, string> = {
  missing: "본문 누락",
  length: "섹션 분량",
  budget_sum: "예산 합계 = 총액",
  blind: "블라인드 (기업명·대표자명)",
  unknown_number: "입력하지 않은 수치·실적",
  style_structure: "개조식 (긴 줄글 문단)",
  kpi: "측정 가능한 목표 수치",
};

/** 참고 검사: 실패해도 미달이 아니라 회색 '참고'로 보여 줌 (API plans/code_check.ADVISORY_CHECKS) */
export const ADVISORY_CHECKS: ReadonlySet<string> = new Set(["style_structure", "kpi"]);

export function describeCheck(c: CodeCheck): string {
  if (c.check === "length") return `${c.value ?? 0}자 / 최대 ${c.limit ?? "-"}자`;
  if (c.check === "budget_sum") return c.ok ? "일치" : `항목 합계 ${won(c.value)} ≠ 총액 ${won(c.expected)}`;
  if (c.check === "blind") return c.ok ? "노출 없음" : `노출: ${(c.found ?? []).join(", ")}`;
  if (c.check === "unknown_number") return c.ok ? "0건" : (c.numbers ?? []).map((n) => n.text).join(", ");
  if (c.check === "style_structure") return c.ok ? "통과" : `${c.limit ?? 300}자 넘는 줄글 ${c.value ?? 0}개 · 개조식으로 나누면 읽기 쉬워요`;
  if (c.check === "kpi") return c.ok ? `${c.value ?? 0}개` : "없음 · 수치가 있으면 '보완하면 좋은 점'에 답해 주세요";
  return c.ok ? "통과" : "본문이 비어 있음";
}

const won = (v: number | null | undefined) => (v == null ? "-" : `${v.toLocaleString("ko-KR")}원`);

/** 기본 양식 안내 (FR-PLN-13). MVP의 기본 양식은 창업 1종뿐이라, 다른 분야 공고에서는 목차가 맞지 않을 수 있음을 알립니다 */
export const DEFAULT_TEMPLATE_NOTE =
  "공고가 계획서 양식이나 작성 지침을 주지 않아 창업 공고용 기본 양식(아이템 개요·문제·해결·성장·팀)을 씁니다. 기술개발·수출·판로 공고라면 공고문이 요구하는 목차와 다를 수 있으니 원문을 확인하세요.";

/** 채택을 기다리는 AI 개선본. 고르지 않으면 결과물(문서·DOCX)에는 처음 작성본이 들어갑니다 (FR-PLN-10) */
export function pendingCandidates(sections: Pick<PlanSection, "key" | "title" | "adopted" | "candidate">[], kept: ReadonlySet<string> = new Set()) {
  return sections.flatMap((sec) =>
    sec.adopted && sec.candidate && !kept.has(keptKey(sec.key, sec.candidate.version)) ? [{ key: sec.key, title: sec.title, version: sec.candidate.version }] : [],
  );
}

/**
 * '지금 버전 유지'로 닫은 개선본 (섹션 key:버전). 서버에 저장하지 않으므로 같은 탭 안에서만
 * 평가·개선 화면과 문서 보기가 함께 씁니다. 저장소를 못 쓰면 비어 있는 것으로 봅니다.
 */
const keptStorageKey = (planId: number) => `gonggo-radar:plan-kept:${planId}`;
export const keptKey = (key: string, version: number) => `${key}:${version}`;

export function loadKept(planId: number): Set<string> {
  try {
    const raw: unknown = JSON.parse(sessionStorage.getItem(keptStorageKey(planId)) ?? "[]");
    return new Set(Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

export function saveKept(planId: number, kept: ReadonlySet<string>) {
  try {
    sessionStorage.setItem(keptStorageKey(planId), JSON.stringify([...kept]));
  } catch {
    // 저장소를 못 쓰면 이 화면에서만 기억
  }
}

/** 개선본을 쓰면 오르는 글 완성도 점수. 둘 중 하나라도 평가 전이면 null */
export function scoreGain(sec: Pick<PlanSection, "adopted" | "candidate">): number | null {
  const now = sec.adopted?.scores?.rubric_total;
  const next = sec.candidate?.scores?.rubric_total;
  if (now == null || next == null) return null;
  return Math.round((next - now) * 10) / 10;
}

/**
 * 왼쪽 섹션 목록에 보일 상태 하나. 사용자가 고를 일(개선본) → 점수 갱신 → 선택 질문 순.
 * 보완 질문은 답하지 않아도 되는 선택 항목이라 가장 뒤에 둡니다.
 */
export type SectionState = "missing" | "pending" | "unevaluated" | "needs" | "done";

export const SECTION_STATE: Record<SectionState, readonly [string, Tone]> = {
  missing: ["작성 안 됨", "gray"],
  pending: ["개선본 대기", "acc"],
  unevaluated: ["점수 갱신 전", "gray"],
  needs: ["보완 질문", "fix"],
  done: ["완료", "ok"],
};

export function sectionState(sec: Pick<PlanSection, "adopted" | "candidate">, needsCount: number, kept: boolean): SectionState {
  if (!sec.adopted) return "missing";
  if (sec.candidate && !kept) return "pending";
  if (!sec.adopted.scores) return "unevaluated";
  if (needsCount > 0) return "needs";
  return "done";
}

/** 루브릭 6항목 이름·순서 (API plans/rubric RUBRIC_LABELS). 등급 3 미만이면 AI가 고칠 대상 */
export const RUBRIC_ITEMS: readonly (readonly [string, string])[] = [
  ["completeness", "완전성"],
  ["specificity", "구체성"],
  ["evidence", "근거성"],
  ["consistency", "일관성"],
  ["feasibility", "실현 가능성"],
  ["differentiation", "차별성"],
];
export const PASS_GRADE = 3;

export type RubricGrade = { grade: number; quote: string; reason: string; suggestion: string | null };
/** 평가 근거 한 줄: 지금 버전과 (있으면) 개선본의 같은 항목. invalid = 인용이 본문에 없어 무효 처리된 항목 */
export type RubricRow = { item: string; label: string; now: RubricGrade | null; next: RubricGrade | null; nowInvalid: boolean; nextInvalid: boolean };

function rubricOf(evaluation: unknown): { grades: Map<string, RubricGrade>; invalid: Set<string> } {
  const ev = (evaluation ?? {}) as { rubric?: unknown; invalid?: unknown };
  const grades = new Map<string, RubricGrade>();
  for (const g of Array.isArray(ev.rubric) ? ev.rubric : []) {
    if (!g || typeof g.item !== "string" || typeof g.grade !== "number") continue;
    grades.set(g.item, { grade: g.grade, quote: String(g.quote ?? ""), reason: String(g.reason ?? ""), suggestion: typeof g.suggestion === "string" ? g.suggestion : null });
  }
  const invalid = new Set(Array.isArray(ev.invalid) ? ev.invalid.filter((x): x is string => typeof x === "string") : []);
  return { grades, invalid };
}

/** 평가 근거 (VersionOut.evaluation): 루브릭 항목별 지금 버전 등급·근거와, 개선본이 있으면 같은 항목의 등급 (FR-PLN-06·10) */
export function rubricRows(now: unknown, next?: unknown): RubricRow[] {
  const a = rubricOf(now);
  const b = next === undefined ? null : rubricOf(next);
  return RUBRIC_ITEMS.map(([item, label]) => ({
    item,
    label,
    now: a.grades.get(item) ?? null,
    next: b?.grades.get(item) ?? null,
    nowInvalid: a.invalid.has(item),
    nextInvalid: b?.invalid.has(item) ?? false,
  }));
}

/** 추가 질문을 섹션별로 묶음 (섹션 카드 안에 보여 줌) */
export function needsBySection(needs: NeedsInfo[]): Map<string, NeedsInfo[]> {
  const map = new Map<string, NeedsInfo[]>();
  for (const n of needs) map.set(n.section_key, [...(map.get(n.section_key) ?? []), n]);
  return map;
}

/**
 * 다시 개선 요청 바디 (API_SPEC 9-8). 답한 질문만 보내고, 하나도 답하지 않으면 빈 바디로
 * 지금 버전(직접 고친 글 포함)을 다시 개선합니다. 표준 키(profile)는 서버가 기업 정보에 저장합니다.
 */
export function rewriteBody(items: NeedsInfo[], answers: Record<string, string>) {
  const inputs: Record<string, string> = {};
  const profile: Record<string, string> = {};
  for (const n of items) {
    const v = (answers[n.key] ?? "").trim();
    if (v) (n.scope === "profile" ? profile : inputs)[n.key] = v;
  }
  return { inputs, profile };
}

/** AI 개선본 모두 쓰기: 섹션마다 채택 API를 차례로 부릅니다 (섹션당 채택 1개, API_SPEC 9-5) */
export async function adoptAll(planId: number, items: { key: string; version: number }[]) {
  for (const c of items) await planApi.adopt(planId, c.key, c.version);
}

/** 섹션 복사·전체 복사에 쓰는 텍스트 (채택 버전만, API_SPEC 9-10) */
export function fullText(sections: { title: string; text: string | null | undefined }[]): string {
  return sections
    .filter((s) => s.text)
    .map((s) => `${s.title}\n${s.text}`)
    .join("\n\n");
}

/** 클립보드에 복사. 권한이 없으면 false (화면이 '직접 선택해 복사' 안내). */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

/** 글자 수 (공백·줄바꿈 포함). 공고 포털·한글 양식의 분량 제한과 같은 기준 */
export const charCount = (text: string) => `${text.length.toLocaleString("ko-KR")}자`;

/** Blob을 파일로 저장 */
export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ---- 계획서 목록 (API_SPEC 9-0, Supabase 직접 읽기 · RLS로 내 것만) ----

export type PlanListRow = {
  id: number;
  status: PlanStatus;
  step: PlanStep | null;
  template_source: "designated" | "guideline" | "default" | "custom";
  sections_edited?: boolean;
  template_ref: string | null;
  variant: string | null;
  updated_at: string;
  company_updated_at: string;
  analyzed_hash: string;
  company: { id: number; name: string; updated_at: string } | null;
  announcement: {
    id: number;
    title: string;
    category_std: string | null;
    announcement_analysis: { analyzed_hash: string }[] | { analyzed_hash: string } | null;
  } | null;
};

export async function listMyPlans(): Promise<PlanListRow[]> {
  const { data, error } = await getSupabaseBrowserClient()
    .from("business_plans")
    .select(
      `id, status, step, template_source, template_ref, variant, sections_edited, updated_at, company_updated_at, analyzed_hash,
       company:company_profiles ( id, name, updated_at ),
       announcement:announcements ( id, title, category_std, announcement_analysis ( analyzed_hash ) )`,
    )
    .order("updated_at", { ascending: false });
  if (error) throw error;
  return (data ?? []) as unknown as PlanListRow[];
}

/** 다시 생성 권장: 기업 정보가 바뀌었거나 공고를 다시 분석했을 때 (API_SPEC 9-0) */
export function staleReason(row: PlanListRow): "company" | "analysis" | null {
  if (row.company && !sameTime(row.company.updated_at, row.company_updated_at)) return "company";
  const a = row.announcement?.announcement_analysis;
  const hash = Array.isArray(a) ? a[0]?.analyzed_hash : a?.analyzed_hash;
  if (hash && hash !== row.analyzed_hash) return "analysis";
  return null;
}

const sameTime = (a: string, b: string) => new Date(a).getTime() === new Date(b).getTime();

export type PlanFilter = "all" | "done" | "work";
export const matchesFilter = (row: Pick<PlanListRow, "status">, f: PlanFilter) =>
  f === "all" || (f === "done" ? row.status === "done" : row.status !== "done");

/** 목록에서 열 화면: 완료 → 문서 보기, 그 외 → 평가·개선(진행) 화면 */
export const planHref = (row: Pick<PlanListRow, "id" | "status">) =>
  row.status === "done" ? `/plans/${row.id}/document` : `/plans/${row.id}`;

export function templateLabel(row: Pick<PlanListRow, "template_source" | "variant" | "sections_edited">): string {
  return planTemplateText({ source: row.template_source, variant: row.variant, edited: Boolean(row.sections_edited) });
}

/** 계획서 양식 표시 (목록·평가·문서 공통). 개발 용어 대신 화면 용어로 */
export function planTemplateText(t: Pick<PlanTemplate, "source" | "variant"> & { edited?: boolean }): string {
  if (t.source === "custom") return CUSTOM_TEMPLATE_LABEL;
  if (t.source === "default") return "기본 양식";
  const base = t.source === "designated" ? "지정 양식" : "공고문 작성 지침";
  return [base, t.variant, t.edited ? "목차 수정" : null].filter(Boolean).join(" · ");
}

// ---- 목차 직접 입력·편집 (FR-PLN-27, API_SPEC 9-1·9-2) ----

export const CUSTOM_TEMPLATE_LABEL = "직접 입력한 목차";
/** 새 섹션에 묻는 기본 질문 세트 (서버 plans/templates CUSTOM_BASE_KEYS와 같음) */
export const CUSTOM_BASE_KEYS = ["item_name", "item_summary", "target_customer", "problem", "solution", "founder_career"];
const BUDGET_KEYS = ["budget_total", "budget"];
export const SECTION_LIMITS = { count: 20, title: 60, guidance: 500, minChars: 100, maxChars: 10_000 };

/** 편집 중인 섹션 한 줄. key가 있으면 공고 양식 섹션을 고친 것, null이면 새 섹션 */
export type DraftRow = { id: string; key: string | null; title: string; guidance: string; maxChars: string; budget: boolean };

let rowSeq = 0;
export function newDraftRow(over: Partial<Omit<DraftRow, "id">> = {}): DraftRow {
  rowSeq += 1;
  return { id: `r${rowSeq}`, key: null, title: "", guidance: "", maxChars: "", budget: false, ...over };
}

export function toDraftRows(sections: SectionOut[]): DraftRow[] {
  return sections.map((s) =>
    newDraftRow({ key: s.key, title: s.title, guidance: s.guidance ?? "", maxChars: s.max_chars ? String(s.max_chars) : "", budget: Boolean(s.budget) }),
  );
}

/** 양식이 없는 공고에서 '목차 직접 입력'의 출발점: 기본 양식(PSST) 섹션을 새 섹션으로 채움 (FR-PLN-27) */
export function starterDraftRows(sections: SectionOut[]): DraftRow[] {
  return toDraftRows(sections).map((r) => ({ ...r, key: null }));
}

/** 이 목차로 만들 때 물어야 하는 입력 키: 남긴 섹션은 원래 입력, 새 섹션은 기본 세트, 사업비 섹션은 총액·항목 */
export function requiredKeysFor(rows: DraftRow[], original: SectionOut[]): Set<string> {
  const byKey = new Map(original.map((s) => [s.key, s]));
  const keys = new Set<string>();
  for (const r of rows) {
    const base = r.key ? byKey.get(r.key) : undefined;
    for (const k of base ? (base.required_keys ?? []) : CUSTOM_BASE_KEYS) keys.add(k);
    if (r.budget) for (const k of BUDGET_KEYS) keys.add(k);
  }
  return keys;
}

/** 입력 제한 (서버 SectionDraft와 같은 값). 빈 배열이면 통과 */
export function draftErrors(rows: DraftRow[]): string[] {
  const L = SECTION_LIMITS;
  const errors: string[] = [];
  if (rows.length === 0) errors.push("섹션을 1개 이상 넣어 주세요.");
  if (rows.length > L.count) errors.push(`섹션은 ${L.count}개까지 넣을 수 있습니다.`);
  rows.forEach((r, i) => {
    const n = i + 1;
    if (!r.title.trim()) errors.push(`${n}번 섹션 제목을 입력해 주세요.`);
    else if (r.title.trim().length > L.title) errors.push(`${n}번 섹션 제목은 ${L.title}자까지입니다.`);
    if (r.guidance.trim().length > L.guidance) errors.push(`${n}번 섹션 작성 지침은 ${L.guidance}자까지입니다.`);
    const chars = Number(r.maxChars);
    if (r.maxChars.trim() && (!Number.isInteger(chars) || chars < L.minChars || chars > L.maxChars))
      errors.push(`${n}번 섹션 분량은 100~10,000자로 적어 주세요.`);
  });
  return errors;
}

export function toSectionsPayload(rows: DraftRow[]): SectionDraft[] {
  return rows.map((r) => ({
    key: r.key,
    title: r.title.trim(),
    guidance: r.guidance.trim() || null,
    max_chars: r.maxChars.trim() ? Number(r.maxChars) : null,
    budget: r.budget,
  }));
}

// ---- 본문 표시 (문서 보기 · DOCX와 같은 규칙: 마크다운 표는 표로, 사업비 섹션은 plan_info 표만) ----

export type BodyBlock = { kind: "para"; text: string } | { kind: "table"; rows: string[][] };

const TABLE_ROW = /^\s*\|.*\|\s*$/;
const TABLE_RULE = /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/;

export function bodyBlocks(text: string, { keepTables = true } = {}): BodyBlock[] {
  const blocks: BodyBlock[] = [];
  let table: string[][] = [];
  let para: string[] = [];
  const flushPara = () => {
    if (para.length) blocks.push({ kind: "para", text: para.join("\n") });
    para = [];
  };
  for (const line of [...text.split("\n"), ""]) {
    if (TABLE_ROW.test(line)) {
      flushPara();
      if (!TABLE_RULE.test(line)) table.push(line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
      continue;
    }
    if (table.length) {
      if (keepTables) blocks.push({ kind: "table", rows: table });
      table = [];
    }
    if (line.trim()) para.push(line.trim());
    else flushPara();
  }
  return blocks;
}

export type BudgetItem = { item: string; amount: number };

/** plan_info.budget에서 올바른 항목만 */
export function budgetItems(planInfo: Record<string, unknown> | null | undefined): BudgetItem[] {
  const raw = planInfo?.budget;
  if (!Array.isArray(raw)) return [];
  return raw.filter(
    (b): b is BudgetItem => typeof b === "object" && b !== null && typeof b.item === "string" && typeof b.amount === "number",
  );
}

/** 문서 보기 표지·사업비 표에 필요한 값 (Supabase 직접 읽기, RLS) */
export type PlanMeta = { announcementTitle: string; companyName: string; planInfo: Record<string, unknown> };

export async function getPlanMeta(id: number): Promise<PlanMeta> {
  const { data, error } = await getSupabaseBrowserClient()
    .from("business_plans")
    .select("company:company_profiles ( name, plan_info ), announcement:announcements ( title )")
    .eq("id", id)
    .single();
  if (error) throw error;
  const row = data as unknown as {
    company: { name: string; plan_info: Record<string, unknown> | null } | null;
    announcement: { title: string } | null;
  };
  return {
    announcementTitle: row.announcement?.title ?? "",
    companyName: row.company?.name ?? "",
    planInfo: row.company?.plan_info ?? {},
  };
}

/** 준비 화면 상단에 보일 기업·공고 이름 (계획서가 아직 없어 공고·기업을 따로 읽음, RLS) */
export async function getPrepareMeta(announcementId: number, companyId: number): Promise<Pick<PlanMeta, "announcementTitle" | "companyName">> {
  const supabase = getSupabaseBrowserClient();
  const [a, c] = await Promise.all([
    supabase.from("announcements").select("title").eq("id", announcementId).single(),
    supabase.from("company_profiles").select("name").eq("id", companyId).single(),
  ]);
  if (a.error) throw a.error;
  if (c.error) throw c.error;
  return { announcementTitle: (a.data as { title: string }).title, companyName: (c.data as { name: string }).name };
}

/** 계획서 입력 칸 이름 (plan_info 표준 키, DATA_MODEL 3-9). 양식이 준 키는 서버의 label을 씁니다. */
export const PLAN_INFO_LABELS: Record<string, string> = {
  item_name: "창업 아이템명",
  item_summary: "아이템 한 줄 소개",
  target_customer: "목표 고객",
  problem: "고객이 겪는 문제",
  solution: "해결 방법과 핵심 기능",
  business_model: "수익 모델",
  founder_name: "대표자 이름",
  founder_career: "대표자 주요 경력",
  team: "팀 구성",
  budget_total: "총 사업비",
  budget: "사업비 항목별 금액",
};

/**
 * 입력 칸 예시 (FR-PLN-19). 계획서에는 입력한 숫자·실적만 들어가므로, 대상·수량·출처를 함께 적게 이끕니다.
 * 짧게 답하면 초안이 일반론이 되어 구체성·근거성 점수가 낮고 개선으로도 오르지 않습니다.
 */
export const PLAN_INFO_EXAMPLES: Record<string, string> = {
  item_name: "예: 동네 마트용 재고관리 앱 '재고콕'",
  item_summary: "예: 바코드 촬영만으로 입출고를 기록하는 소상공인용 재고관리 앱",
  target_customer: "예: 직원 5명 이하 동네 마트 점주. 아는 범위의 규모와 출처도 적어 주세요 (전국 ○만 곳, ○○ 통계)",
  problem: "예: 재고를 수기로 관리해 한 달에 2~3번 품절·과잉 발주가 생김 (점주 10명 인터뷰)",
  solution: "예: 바코드 입출고 기록, 품절 알림, 발주서 자동 작성. 협약 6개월 안에 시제품 완성",
  business_model: "예: 매장당 월 2만 원 구독, 첫 달 무료",
  founder_career: "예: 유통 대기업 MD 7년, 매장 재고관리 시스템 도입 프로젝트 리드",
  team: "예: 앱 개발자 1명(경력 5년), 협약 기간 안에 디자이너 1명 채용 예정",
};
