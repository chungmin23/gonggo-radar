import { describe, expect, it } from "vitest";
import { ambiguousNote, companyValueText, countByStatus, nextStepText, summaryText, unknownBreakdown, type EligibilityResult } from "./eligibility";

const cond = (status: string, reason: string | null = null) => ({ rule_id: "r", kind: "eligibility", text: "t", field: "custom", status, reason });
const result = (overall: string, conditions: ReturnType<typeof cond>[]) => ({ overall, conditions }) as unknown as EligibilityResult;

describe("판정 요약", () => {
  it("상태별 개수", () => {
    expect(countByStatus(result("unknown", [cond("met"), cond("unknown", "missing_info"), cond("unknown", "qualitative")]))).toEqual({
      met: 1,
      remediable: 0,
      unknown: 2,
      unmet: 0,
    });
  });
  it.each([
    ["unmet", [cond("unmet"), cond("unmet")], "극복할 수 없는 조건이 2건 있습니다"],
    ["unknown", [cond("unknown", "missing_info"), cond("unknown", "qualitative")], "정보가 없는 조건 1건 · 사람 확인 1건이 남았습니다"],
    ["remediable", [cond("remediable")], "보완 계획대로 진행하면 신청할 수 있습니다"],
    ["met", [cond("met")], "모든 조건을 충족합니다"],
  ])("%s", (overall, conditions, text) => {
    expect(summaryText(result(overall, conditions))).toBe(text);
  });
});

describe("판단 불가 나눠 보기 (FR-ELG-04·06, NFR-ELG-03)", () => {
  const withQ = (r: EligibilityResult, n: number) => ({ ...r, questions: Array(n).fill({}) }) as EligibilityResult;

  it("이유별 개수와 코드로 비교한 조건이 모두 충족인지", () => {
    const r = result("unknown", [cond("met"), cond("remediable"), cond("unknown", "missing_info"), cond("unknown", "qualitative"), cond("unknown", "ambiguous")]);
    expect(unknownBreakdown(r)).toEqual({ missing: 1, human: 2, checked: 2, remediable: 1, checkedOk: true });
  });

  it("비교한 조건이 모두 충족이면 먼저 알리고, 질문과 사람 확인을 안내", () => {
    const r = withQ(result("unknown", [cond("met"), cond("met"), cond("unknown", "missing_info"), cond("unknown", "qualitative")]), 1);
    expect(nextStepText(r)).toBe("코드로 비교한 조건 2개는 모두 충족했어요. 아래 질문 1개에 답하면 바로 다시 판정해요. 사람 확인 1개는 수행기관에 문의하세요.");
  });

  it("보완 가능은 충족과 따로 셈 (FR-ELG-04)", () => {
    const r = withQ(result("unknown", [cond("met"), cond("met"), cond("remediable"), cond("unknown", "missing_info")]), 1);
    expect(nextStepText(r)).toBe("코드로 비교한 조건 3개 중 2개는 충족, 1개는 보완 가능이에요. 아래 질문 1개에 답하면 바로 다시 판정해요.");
  });

  it("보완 가능만 있으면 충족 0개라고 쓰지 않음", () => {
    expect(nextStepText(result("unknown", [cond("remediable"), cond("unknown", "qualitative")]))).toBe(
      "코드로 비교한 조건 1개는 보완 가능이에요. 남은 1개는 코드가 판단하지 않는 조건이라 공고 수행기관에 확인하세요.",
    );
  });

  it("사람 확인만 남으면 수행기관 확인 안내", () => {
    expect(nextStepText(result("unknown", [cond("met"), cond("unknown", "qualitative")]))).toBe(
      "코드로 비교한 조건 1개는 모두 충족했어요. 남은 1개는 코드가 판단하지 않는 조건이라 공고 수행기관에 확인하세요.",
    );
  });

  it("판단 불가가 아니면 안내 없음", () => {
    expect(nextStepText(result("met", [cond("met")]))).toBeNull();
  });
});

describe("기업 값 표시 — 모르는 값은 '모름'", () => {
  it.each([
    ["annual_revenue", 8_500_000_000, "85억 원"],
    ["annual_revenue", null, "모름"],
    ["business_age_years", 9.6, "9.6년"],
    ["founder_age", 29, "만 29세"],
    ["business_status", "not_started", "개업 전"],
    ["company_size", "midsize", "중견기업"],
    ["region", "경북 경주시", "경북 경주시"],
    ["custom", false, "아니오"],
    ["custom", [], "없음"],
  ])("%s %o → %s", (field, value, text) => {
    expect(companyValueText(field, value)).toBe(text);
  });
});

// ---- 추가 질문 답 저장: 저장 위치별 (TRD 4-5 표) ----
import { vi, beforeEach } from "vitest";

const db = vi.hoisted(() => ({
  row: {} as Record<string, unknown>,
  updates: [] as { id: number; patch: Record<string, unknown> }[],
}));

vi.mock("@/lib/companies", () => ({ writableCompanyId: vi.fn(async (id: number) => (id === 1 ? 77 : id)) }));
vi.mock("@/lib/supabase/client", () => ({
  getSupabaseBrowserClient: () => ({
    from: () => ({
      select: () => ({ eq: () => ({ single: async () => ({ data: db.row, error: null }) }) }),
      update: (patch: Record<string, unknown>) => ({
        eq: async (_col: string, id: number) => {
          db.updates.push({ id, patch });
          return { error: null };
        },
      }),
    }),
  }),
}));

const { saveAnswer } = await import("./eligibility");
const q = (target: string, key: string, rule_id = "r4") => ({ rule_id, target, key, label: "l", input: "boolean" }) as never;

describe("saveAnswer", () => {
  beforeEach(() => {
    db.row = { extra_fields: { business_type: "individual" }, planned_changes: [{ field: "region", value: "부산", by: null }], answers: { "9": { r1: { answer: true } } } };
    db.updates = [];
  });

  it("샘플이면 내 사본 id에 저장하고 그 id를 돌려준다", async () => {
    expect(await saveAnswer(1, 10, q("column", "annual_revenue"), { value: 5 })).toBe(77);
    expect(db.updates).toEqual([{ id: 77, patch: { annual_revenue: 5 } }]);
  });

  it("정해진 키는 extra_fields에 합친다 (다른 공고에서 재사용)", async () => {
    await saveAnswer(5, 10, q("extra_fields", "tax_delinquent"), { value: false });
    expect(db.updates[0].patch).toEqual({ extra_fields: { business_type: "individual", tax_delinquent: false } });
  });

  it("보완 계획은 같은 필드 계획을 바꾼다", async () => {
    await saveAnswer(5, 10, q("planned_changes", "region"), { value: "서울", by: "2027-02-28" });
    expect(db.updates[0].patch).toEqual({ planned_changes: [{ field: "region", value: "서울", by: "2027-02-28" }] });
  });

  it("키 없는 조건 답은 그 공고에만", async () => {
    await saveAnswer(5, 10, q("answers", "r7", "r7"), { value: true });
    const answers = db.updates[0].patch.answers as Record<string, Record<string, { answer: unknown }>>;
    expect(answers["9"]).toEqual({ r1: { answer: true } });
    expect(answers["10"].r7.answer).toBe(true);
  });
});

describe("조건 모호 안내 (E2E N7)", () => {
  it("규모를 비운 예비창업자는 이유를 함께 보여 줌", () => {
    expect(ambiguousNote("예비창업자 (기업 규모 해당 없음)")).toBe(
      "코드로 판정하지 않은 조건이에요. 예비창업자 (기업 규모 해당 없음) — 예비창업자도 신청할 수 있는지 확인이 필요해요.",
    );
  });
  it("그 밖의 모호한 조건(업종 정규화 실패 등)은 원문 확인 안내", () => {
    expect(ambiguousNote(null)).toBe("코드로 판정하지 않은 조건이에요. 공고 원문을 확인해 주세요.");
  });
});
