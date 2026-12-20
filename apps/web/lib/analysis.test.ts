import { describe, expect, it } from "vitest";
import { describeRule, evidenceRef, flattenRules, type AnalysisResult, type Rule } from "./analysis";

const rule = (r: Partial<Rule>): Rule =>
  ({
    id: "r1",
    kind: "eligibility",
    field: "custom",
    op: null,
    value: null,
    unit: null,
    custom_key: null,
    qualitative: false,
    remediable: false,
    remediation: null,
    text: "조건",
    evidence: [],
    ...r,
  }) as Rule;

describe("describeRule — 코드가 비교하는 값을 화면 문장으로", () => {
  it.each([
    [{ field: "business_age_years", op: "lte", value: 3, unit: "year" }, "업력 3년 이하"],
    [{ field: "founder_age", op: "lte", value: 39, unit: "year" }, "대표자 나이 만 39세 이하"],
    [{ field: "annual_revenue", op: "lte", value: 1_000_000_000, unit: "won" }, "연매출 10억 원 이하"],
    [{ field: "region", op: "in", value: ["서울", "경기"] }, "소재지 서울 · 경기"],
    [{ field: "region", op: "in", value: ["대구 동구"] }, "소재지 대구 동구"],
    [{ field: "founder_region", op: "in", value: ["경북 경주시"] }, "대표자 주소 경북 경주시"],
    [{ field: "company_size", op: "in", value: ["micro", "small", "medium"] }, "기업 규모 소상공인 · 소기업 · 중기업"],
    [{ field: "business_status", op: "in", value: ["suspended", "closed"] }, "영업 상태 휴업 · 폐업"],
    [{ field: "employee_count", op: "between", value: [5, 50], unit: "person" }, "직원 수 5명 ~ 50명"],
    [{ field: "is_pre_founder", op: "eq", value: true }, "예비창업자"],
    [{ field: "custom", custom_key: "tax_delinquent", op: "eq", value: true }, "국세·지방세 체납 있음"],
    [{ field: "custom", custom_key: "certifications", op: "in", value: ["venture"] }, "보유 인증 벤처기업"],
    [{ field: "custom", qualitative: true }, "정성 조건 (사람 판단)"],
    [{ field: "custom" }, "신청자 확인 조건"],
  ] as [Partial<Rule>, string][])("%o → %s", (r, expected) => {
    expect(describeRule(rule(r))).toBe(expected);
  });
});

describe("flattenRules — AND/OR 1단계 트리를 표 행으로", () => {
  it("그룹 첫 행에 묶음 정보, 단일 조건은 그룹 없음", () => {
    const result = {
      eligibility_rules: {
        status: "found",
        root: {
          op: "AND",
          items: [
            { id: "g1", op: "OR", rules: [rule({ id: "r1" }), rule({ id: "r2" })] },
            rule({ id: "r3", kind: "exclusion" }),
          ],
        },
      },
    } as unknown as AnalysisResult;
    const rows = flattenRules(result);
    expect(rows.map((r) => [r.rule.id, r.group?.first ?? null, r.group?.size ?? null])).toEqual([
      ["r1", true, 2],
      ["r2", false, 2],
      ["r3", null, null],
    ]);
  });

  it("조건을 못 찾았으면 빈 목록", () => {
    expect(flattenRules({ eligibility_rules: { status: "not_found", root: null } } as unknown as AnalysisResult)).toEqual([]);
  });
});

describe("evidenceRef", () => {
  const names = new Map([[5, "공고문.hwp"]]);
  it("HWP는 줄, PDF는 쪽", () => {
    expect(evidenceRef({ file_id: 5, line: 42, page: null, quote: "q" }, names)).toBe("공고문.hwp 42줄");
    expect(evidenceRef({ file_id: 9, line: null, page: 3, quote: "q" }, names)).toBe("파일 9 3쪽");
  });
});
