// 공고 목록 (Supabase 직접, 공개 읽기 — API_SPEC 5-1). 검색 API(4-1)가 생기기 전 목록 모드를 대신합니다.
import type { Notice } from "@/lib/analysis";
import { toKstDateString } from "@/lib/format";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

export type NoticeRow = Pick<
  Notice,
  "id" | "source" | "title" | "category_std" | "organization" | "region" | "apply_end" | "apply_period_text" | "first_seen_at"
>;

const ROW_COLUMNS = "id, source, title, category_std, organization, region, apply_end, apply_period_text, first_seen_at";

/** 최근 수집된 공고부터. 다른 출처와 연결된 중복 공고(duplicate_of)는 원본 하나만 보여 줍니다. */
export async function fetchRecentNotices(limit = 30): Promise<NoticeRow[]> {
  const { data, error } = await getSupabaseBrowserClient()
    .from("announcements")
    .select(ROW_COLUMNS)
    .is("duplicate_of", null)
    .order("first_seen_at", { ascending: false })
    .order("id", { ascending: false })
    .limit(limit);
  if (error) throw error;
  return (data ?? []) as NoticeRow[];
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
  open_only: boolean;
  region: string | null;
  category_std: string | null;
  source: Notice["source"] | null;
};
export const DEFAULT_FILTERS: NoticeFilters = { open_only: true, region: null, category_std: null, source: null };
export const PAGE_SIZE = 20;

/**
 * 필터만 적용한 목록, 마감 임박순 (FR-SRC-01·02). 날짜 없는 공고는 뒤로.
 * 지역을 고르면 그 지역 + 전국 + 지역 정보 없는 공고를 보여 줍니다.
 */
export async function browseNotices(filters: NoticeFilters, offset = 0, now = new Date()): Promise<{ items: NoticeRow[]; total: number }> {
  let q = getSupabaseBrowserClient().from("announcements").select(ROW_COLUMNS, { count: "exact" }).is("duplicate_of", null);
  if (filters.open_only) q = q.or(`apply_end.gte.${toKstDateString(now)},apply_end.is.null`);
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
