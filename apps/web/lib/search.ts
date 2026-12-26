// 프롬프트 검색: 근거 답변 API 호출(API_SPEC 4-3)과 화면 상태. 화면 컴포넌트는 여기만 부릅니다.
import { apiFetch } from "@/lib/api";
import type { NoticeFilters } from "@/lib/notices";
import type { components } from "@/lib/types/api";

type S = components["schemas"];
export type AnswerResponse = S["AnswerResponse"];
export type Recommendation = S["Recommendation"];
type ApiFilters = S["SearchFilters"];

/** 화면 필터(하나씩 고름)를 API 필터(배열)로. 값은 화면 선택지(lib/notices)에서만 오므로 그대로 넘깁니다 */
export function toApiFilters(f: NoticeFilters): ApiFilters {
  return {
    open_only: f.open_only,
    region: f.region ? ([f.region] as ApiFilters["region"]) : null,
    category_std: f.category_std ? ([f.category_std] as ApiFilters["category_std"]) : null,
    source: f.source ? [f.source] : null,
  };
}

export const searchApi = {
  /** 검색 상위 5건의 본문만 근거로 답과 추천 (FR-SRC-12). 약 6~8초 */
  answer: (filters: NoticeFilters) =>
    apiFetch<AnswerResponse>("/v1/search/answer", {
      method: "POST",
      json: { query: filters.q, filters: toApiFilters(filters), top_k: 5 } satisfies S["AnswerRequest"],
    }),
};

export type AnswerView =
  | { kind: "answer"; text: string }
  | { kind: "not_found"; text: string | null; reason: string | null }
  | { kind: "no_answer"; timeout: boolean };

/** 답 상자에 무엇을 보여 줄지. 답이 null이면(시간 초과·실패·근거 밖 추천) 검색 결과만 보라고 안내 */
export function answerView(res: AnswerResponse): AnswerView {
  if (res.not_found.value) return { kind: "not_found", text: res.answer, reason: res.not_found.reason };
  if (res.answer) return { kind: "answer", text: res.answer };
  return { kind: "no_answer", timeout: !!res.warnings?.includes("answer_timeout") };
}
