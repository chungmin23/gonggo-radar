// 첫 화면 최근 공고 목록 (API_SPEC 5-1: Supabase 직접, 공개 읽기). 검색 화면(A)이 들어오기 전 진입로.
import type { Notice } from "@/lib/analysis";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

export type NoticeRow = Pick<Notice, "id" | "source" | "title" | "category_std" | "organization" | "apply_end" | "first_seen_at">;

/** 최근 수집된 공고부터. 다른 출처와 연결된 중복 공고(duplicate_of)는 원본 하나만 보여 줍니다. */
export async function fetchRecentNotices(limit = 30): Promise<NoticeRow[]> {
  const { data, error } = await getSupabaseBrowserClient()
    .from("announcements")
    .select("id, source, title, category_std, organization, apply_end, first_seen_at")
    .is("duplicate_of", null)
    .order("first_seen_at", { ascending: false })
    .order("id", { ascending: false })
    .limit(limit);
  if (error) throw error;
  return (data ?? []) as NoticeRow[];
}
