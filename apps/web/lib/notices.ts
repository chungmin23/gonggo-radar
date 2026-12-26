// 공고 목록 (Supabase 직접, 공개 읽기 — API_SPEC 5-1). 검색 API(4-1)가 생기기 전 목록 모드를 대신합니다.
import type { Notice } from "@/lib/analysis";
import { toKstDateString } from "@/lib/format";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

export type NoticeRow = Pick<
  Notice,
  "id" | "source" | "title" | "category_std" | "organization" | "region" | "apply_start" | "apply_end" | "apply_period_text" | "first_seen_at" | "detail_url"
>;

const ROW_COLUMNS = "id, source, title, category_std, organization, region, apply_start, apply_end, apply_period_text, first_seen_at, detail_url";

/** 목록에 보인 공고 중 분석이 끝난 공고 id (announcement_analysis 공개 읽기). 카드에 "분석 완료"·"AI 분석 요청"을 나눠 보여 줍니다. */
export async function analyzedIds(ids: number[]): Promise<Set<number>> {
  if (!ids.length) return new Set();
  const { data, error } = await getSupabaseBrowserClient().from("announcement_analysis").select("announcement_id").in("announcement_id", ids);
  if (error) throw error;
  return new Set((data ?? []).map((r: { announcement_id: number }) => r.announcement_id));
}

/** id 목록의 공고를 그 순서대로 (프롬프트 검색의 근거 결과를 카드로 보여 줄 때). 없어진 공고는 뺍니다 */
export async function rowsByIds(ids: number[]): Promise<NoticeRow[]> {
  if (!ids.length) return [];
  const { data, error } = await getSupabaseBrowserClient().from("announcements").select(ROW_COLUMNS).in("id", ids);
  if (error) throw error;
  return orderByIds(ids, (data ?? []) as NoticeRow[]);
}

export function orderByIds<T extends { id: number }>(ids: number[], rows: T[]): T[] {
  const byId = new Map(rows.map((r) => [r.id, r]));
  return ids.flatMap((id) => byId.get(id) ?? []);
}

// ---- 목록 모드 필터 (API_SPEC 4-1 filters, 4-2 선택지) ----
// GET /v1/search/filters가 생기면 그 값으로 바꿉니다. 지금은 4-2 응답 예시와 같은 값

export const CATEGORY_OPTIONS = ["자금", "기술개발", "창업·사업화", "인력", "수출·글로벌", "판로·내수", "경영·컨설팅·교육", "시설·공간", "기타"];
export const REGION_OPTIONS = ["서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"];
export const SOURCE_OPTIONS: { value: Notice["source"]; label: string }[] = [
  { value: "bizinfo", label: "기업마당" },
  { value: "kstartup", label: "K-Startup" },
];

export type NoticeFilters = {
  /** 공고명·기관명 키워드 (질문 검색이 아니라 글자 포함 검색) */
  q: string;
  open_only: boolean;
  region: string | null;
  category_std: string | null;
  source: Notice["source"] | null;
};
export const DEFAULT_FILTERS: NoticeFilters = { q: "", open_only: true, region: null, category_std: null, source: null };
export const PAGE_SIZE = 20;

// ---- 주소(URL)에 필터·페이지를 둡니다: 뒤로 가기·새로고침·링크 공유 때 같은 목록으로 ----
// /search?q=창업&region=서울&category=창업·사업화&source=bizinfo&closed=1&page=3 (closed=1이면 마감 지난 공고도)
// 프롬프트 검색은 mode=ask (q가 질문)

export function listStateFromParams(params: URLSearchParams): { filters: NoticeFilters; page: number } {
  const pick = (key: string, allowed: readonly string[]) => {
    const v = params.get(key);
    return v && allowed.includes(v) ? v : null;
  };
  const page = Number(params.get("page"));
  return {
    filters: {
      q: (params.get("q") ?? "").trim().slice(0, 200),
      open_only: params.get("closed") !== "1",
      region: pick("region", REGION_OPTIONS),
      category_std: pick("category", CATEGORY_OPTIONS),
      source: pick("source", SOURCE_OPTIONS.map((o) => o.value)) as NoticeFilters["source"],
    },
    page: Number.isInteger(page) && page > 1 ? page : 1,
  };
}

export const isAskMode = (params: URLSearchParams) => params.get("mode") === "ask";

export function listStateToQuery(filters: NoticeFilters, page = 1, ask = false): string {
  const q = new URLSearchParams();
  if (ask) q.set("mode", "ask");
  if (filters.q) q.set("q", filters.q);
  if (filters.region) q.set("region", filters.region);
  if (filters.category_std) q.set("category", filters.category_std);
  if (filters.source) q.set("source", filters.source);
  if (!filters.open_only) q.set("closed", "1");
  if (page > 1) q.set("page", String(page));
  const s = q.toString();
  return s ? `?${s}` : "";
}

/** 페이지 번호 줄: 처음·끝·지금 앞뒤 1개, 사이가 비면 null(…). 예: 1 … 4 5 6 … 59 */
export function pageNumbers(current: number, last: number): (number | null)[] {
  const keep = new Set([1, last, current - 1, current, current + 1].filter((n) => n >= 1 && n <= last));
  const sorted = [...keep].sort((a, b) => a - b);
  const out: (number | null)[] = [];
  sorted.forEach((n, i) => {
    if (i > 0 && n - sorted[i - 1] > 2) out.push(null);
    else if (i > 0 && n - sorted[i - 1] === 2) out.push(n - 1);
    out.push(n);
  });
  return out;
}

/** PostgREST or() 문법을 깨는 글자(쉼표·괄호 등)와 와일드카드를 빼고 ilike 패턴으로. 남는 글자가 없으면 null */
export function keywordPattern(q: string): string | null {
  const clean = q.replace(/[,()*%_\\:."']/g, " ").trim().replace(/\s+/g, " ");
  return clean ? `*${clean}*` : null;
}

/**
 * 필터만 적용한 목록, 마감 임박순 (FR-SRC-01·02). 날짜 없는 공고는 뒤로.
 * 지역을 고르면 그 지역 + 전국 + 지역 정보 없는 공고를 보여 줍니다.
 */
export async function browseNotices(filters: NoticeFilters, offset = 0, now = new Date()): Promise<{ items: NoticeRow[]; total: number }> {
  let q = getSupabaseBrowserClient().from("announcements").select(ROW_COLUMNS, { count: "exact" }).is("duplicate_of", null);
  if (filters.open_only) q = q.or(`apply_end.gte.${toKstDateString(now)},apply_end.is.null`);
  const keyword = keywordPattern(filters.q);
  if (keyword) q = q.or(`title.ilike.${keyword},organization.ilike.${keyword}`);
  if (filters.region) q = q.or(`region.ov.{"${filters.region}","전국"},region.is.null`);
  if (filters.category_std) q = q.eq("category_std", filters.category_std);
  if (filters.source) q = q.eq("source", filters.source);
  const { data, error, count } = await q
    .order("apply_end", { ascending: true, nullsFirst: false })
    .order("id", { ascending: true })
    .range(offset, offset + PAGE_SIZE - 1);
  if (error) throw error;
  return { items: (data ?? []) as NoticeRow[], total: count ?? 0 };
}

// ---- 분석된 공고 (Supabase 직접, announcement_analysis 공개 읽기 — prototype 02-0) ----

export type TemplateSource = "designated" | "guideline" | "default" | "blocked";
export type AnalyzedRow = {
  announcement_id: number;
  template_source: TemplateSource;
  analyzed_at: string;
  source_file_ids: number[];
  announcement: Pick<Notice, "id" | "source" | "title" | "category_std" | "region" | "apply_end" | "apply_period_text">;
};

/** 분석이 끝난 공고. 마감 임박순, 날짜 없는 공고는 뒤로. */
export async function listAnalyzed(): Promise<AnalyzedRow[]> {
  const { data, error } = await getSupabaseBrowserClient()
    .from("announcement_analysis")
    .select("announcement_id, template_source, analyzed_at, source_file_ids, announcement:announcements!inner(id, source, title, category_std, region, apply_end, apply_period_text)")
    .order("analyzed_at", { ascending: false });
  if (error) throw error;
  const rows = (data ?? []) as unknown as AnalyzedRow[];
  const end = (r: AnalyzedRow) => r.announcement.apply_end ?? "9999-12-31";
  return [...rows].sort((a, b) => end(a).localeCompare(end(b)));
}
