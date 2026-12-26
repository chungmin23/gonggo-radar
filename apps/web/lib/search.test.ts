import { beforeEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn();
vi.mock("@/lib/api", () => ({ apiFetch: (...args: unknown[]) => apiFetch(...args) }));
vi.mock("@/lib/supabase/client", () => ({ getSupabaseBrowserClient: () => ({}) }));

import { DEFAULT_FILTERS } from "./notices";
import { answerView, searchApi, toApiFilters, type AnswerResponse } from "./search";

const res = (r: Partial<AnswerResponse>): AnswerResponse =>
  ({
    answer: "경주 공고를 먼저 보세요.",
    recommendations: [],
    not_found: { value: false, reason: null },
    warnings: [],
    interpreted: null,
    items: [],
    elapsed_ms: { search: 2000, answer: 4000, total: 6000 },
    ...r,
  }) as AnswerResponse;

describe("프롬프트 검색 요청 (FR-SRC-12)", () => {
  beforeEach(() => apiFetch.mockReset().mockResolvedValue(res({})));

  it("화면 필터를 API 배열 필터로, 고르지 않은 값은 null", () => {
    expect(toApiFilters({ ...DEFAULT_FILTERS, region: "경북", source: "bizinfo" })).toEqual({
      open_only: true,
      region: ["경북"],
      category_std: null,
      source: ["bizinfo"],
    });
  });

  it("질문·필터·근거 5건으로 /v1/search/answer를 부름", async () => {
    await searchApi.answer({ ...DEFAULT_FILTERS, q: "경북 경주 청년 창업", category_std: "창업·사업화", open_only: false });
    expect(apiFetch).toHaveBeenCalledWith("/v1/search/answer", {
      method: "POST",
      json: {
        query: "경북 경주 청년 창업",
        filters: { open_only: false, region: null, category_std: ["창업·사업화"], source: null },
        top_k: 5,
      },
    });
  });
});

describe("answerView — 답 상자에 보여 줄 것", () => {
  it("답이 있으면 답", () => {
    expect(answerView(res({}))).toEqual({ kind: "answer", text: "경주 공고를 먼저 보세요." });
  });

  it("맞는 공고가 없으면 이유와 함께 (답 문장이 있으면 같이)", () => {
    expect(answerView(res({ answer: null, not_found: { value: true, reason: "우주 관련 공고가 없음" } }))).toEqual({
      kind: "not_found",
      text: null,
      reason: "우주 관련 공고가 없음",
    });
  });

  it("답이 null이면 검색 결과만 보라고, 시간 초과는 따로 표시", () => {
    expect(answerView(res({ answer: null, warnings: ["answer_timeout"] }))).toEqual({ kind: "no_answer", timeout: true });
    expect(answerView(res({ answer: null, warnings: ["answer_removed"] }))).toEqual({ kind: "no_answer", timeout: false });
  });
});
