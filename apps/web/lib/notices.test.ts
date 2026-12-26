import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/supabase/client", () => ({ getSupabaseBrowserClient: () => ({}) }));

import { DEFAULT_FILTERS, isAskMode, keywordPattern, listStateFromParams, listStateToQuery, orderByIds, pageNumbers } from "./notices";

describe("목록 주소 ↔ 필터·페이지 (FR-SRC-01·02)", () => {
  it("기본 필터·1페이지는 빈 주소", () => {
    expect(listStateToQuery(DEFAULT_FILTERS)).toBe("");
    expect(listStateFromParams(new URLSearchParams(""))).toEqual({ filters: DEFAULT_FILTERS, page: 1 });
  });

  it("주소로 바꿨다가 다시 읽으면 같은 필터·페이지", () => {
    const filters = { q: "창업", open_only: false, region: "서울", category_std: "창업·사업화", source: "bizinfo" as const };
    const query = listStateToQuery(filters, 3);
    expect(listStateFromParams(new URLSearchParams(query))).toEqual({ filters, page: 3 });
  });

  it("목록에 없는 값·잘못된 페이지는 무시", () => {
    const { filters, page } = listStateFromParams(new URLSearchParams("region=화성&source=x&page=-2"));
    expect(filters).toEqual(DEFAULT_FILTERS);
    expect(page).toBe(1);
  });
});

describe("pageNumbers", () => {
  it("적으면 모두", () => {
    expect(pageNumbers(1, 3)).toEqual([1, 2, 3]);
  });
  it("가운데면 처음·끝 사이를 …(null)로", () => {
    expect(pageNumbers(5, 59)).toEqual([1, null, 4, 5, 6, null, 59]);
  });
  it("한 칸만 비면 …대신 그 번호", () => {
    expect(pageNumbers(3, 59)).toEqual([1, 2, 3, 4, null, 59]);
  });
});

describe("프롬프트 검색 주소 (FR-SRC-12)", () => {
  it("mode=ask를 주소에 남기고 다시 읽음, 질문은 200자까지", () => {
    const q = "가".repeat(250);
    const query = listStateToQuery({ ...DEFAULT_FILTERS, q }, 1, true);
    const params = new URLSearchParams(query);
    expect(isAskMode(params)).toBe(true);
    expect(listStateFromParams(params).filters.q).toHaveLength(200);
    expect(isAskMode(new URLSearchParams(listStateToQuery(DEFAULT_FILTERS)))).toBe(false);
  });
});

describe("orderByIds — 근거 공고를 검색 순위대로", () => {
  it("받은 id 순서를 지키고 없어진 공고는 뺌", () => {
    expect(orderByIds([3, 9, 1], [{ id: 1 }, { id: 3 }])).toEqual([{ id: 3 }, { id: 1 }]);
  });
});

describe("keywordPattern", () => {
  it("PostgREST 문법 글자를 빼고 *…* 패턴으로", () => {
    expect(keywordPattern("창업,보육(센터)")).toBe("*창업 보육 센터*");
    expect(keywordPattern("  ")).toBeNull();
    expect(keywordPattern("%_*")).toBeNull();
  });
});
