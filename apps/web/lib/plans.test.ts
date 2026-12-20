import { describe, expect, it } from "vitest";
import { PLAN_INFO_EXAMPLES, bodyBlocks, budgetItems, describeCheck, fullText, matchesFilter, pendingCandidates, planHref, staleReason, templateLabel, type PlanListRow } from "./plans";

const row = (over: Partial<PlanListRow> = {}): PlanListRow => ({
  id: 57,
  status: "done",
  step: "finalize",
  template_source: "designated",
  template_ref: "5122",
  variant: "예비창업자용",
  updated_at: "2026-12-17T03:00:00+00:00",
  company_updated_at: "2026-12-17T01:00:00+00:00",
  analyzed_hash: "h1",
  company: { id: 7, name: "에이랩", updated_at: "2026-12-17T10:00:00+09:00" },
  announcement: { id: 1, title: "AI 초기창업", category_std: "창업", announcement_analysis: [{ analyzed_hash: "h1" }] },
  ...over,
});

describe("staleReason (TC-PLN-13·17)", () => {
  it("시각 표기가 달라도 같은 시각이면 최신", () => {
    expect(staleReason(row())).toBeNull();
  });
  it("기업 정보가 바뀌면 company", () => {
    expect(staleReason(row({ company: { id: 7, name: "에이랩", updated_at: "2026-12-18T00:00:00+00:00" } }))).toBe("company");
  });
  it("공고를 다시 분석하면 analysis (객체 형태 응답도)", () => {
    const a = row().announcement!;
    expect(staleReason(row({ announcement: { ...a, announcement_analysis: { analyzed_hash: "h2" } } }))).toBe("analysis");
  });
});

describe("목록 필터·열기", () => {
  it("작성 완료 / 작성 전·생성 중", () => {
    expect(matchesFilter({ status: "done" }, "done")).toBe(true);
    expect(matchesFilter({ status: "running" }, "done")).toBe(false);
    expect(matchesFilter({ status: "failed" }, "work")).toBe(true);
    expect(matchesFilter({ status: "queued" }, "all")).toBe(true);
  });
  it("완료는 문서 보기, 그 외는 평가·개선 화면", () => {
    expect(planHref({ id: 3, status: "done" })).toBe("/plans/3/document");
    expect(planHref({ id: 3, status: "running" })).toBe("/plans/3");
  });
  it("양식 표시에 개발 용어를 쓰지 않음", () => {
    expect(templateLabel(row())).toBe("지정 양식 · 예비창업자용");
    expect(templateLabel(row({ template_source: "default", variant: null }))).toBe("기본 양식");
  });
});

describe("fullText (API_SPEC 9-10)", () => {
  it("제목과 본문을 순서대로, 본문 없는 섹션은 뺌", () => {
    expect(
      fullText([
        { title: "문제 인식", text: "가" },
        { title: "성장 전략", text: null },
        { title: "팀 구성", text: "나" },
      ]),
    ).toBe("문제 인식\n가\n\n팀 구성\n나");
  });
});

describe("describeCheck", () => {
  it("예산 합계 실패를 금액으로", () => {
    expect(describeCheck({ check: "budget_sum", ok: false, value: 48_000_000, expected: 50_000_000 })).toBe(
      "항목 합계 48,000,000원 ≠ 총액 50,000,000원",
    );
  });
  it("없는 숫자는 본문 표현으로", () => {
    expect(describeCheck({ check: "unknown_number", ok: false, numbers: [{ text: "30억", normalized: "3000000000원" }] })).toBe("30억");
  });
});

describe("bodyBlocks", () => {
  const text = "첫 줄\n둘째 줄\n\n| 항목 | 금액 |\n|---|---|\n| 개발 | 3,000만 원 |\n끝 문단";
  it("문단과 표를 나눔", () => {
    expect(bodyBlocks(text)).toEqual([
      { kind: "para", text: "첫 줄\n둘째 줄" },
      { kind: "table", rows: [["항목", "금액"], ["개발", "3,000만 원"]] },
      { kind: "para", text: "끝 문단" },
    ]);
  });
  it("사업비 섹션은 본문 표를 뺌", () => {
    expect(bodyBlocks(text, { keepTables: false }).map((b) => b.kind)).toEqual(["para", "para"]);
  });
});

describe("PLAN_INFO_EXAMPLES (FR-PLN-19)", () => {
  it("글로 답하는 표준 키에는 숫자·근거가 들어간 예시가 있음", () => {
    for (const key of ["item_name", "item_summary", "target_customer", "problem", "solution", "business_model", "founder_career", "team"]) {
      expect(PLAN_INFO_EXAMPLES[key], key).toMatch(/^예: /);
    }
  });
});

describe("pendingCandidates (FR-PLN-10)", () => {
  const v = (version: number, source = "generated") => ({ version, source, text: "본문", scores: null, code_checks: null });
  it("채택 버전이 있고 AI 개선본이 기다리는 섹션만", () => {
    const sections = [
      { key: "s1", title: "개요", adopted: v(1), candidate: v(3, "improved") },
      { key: "s2", title: "문제", adopted: v(1), candidate: null },
      { key: "s3", title: "해결", adopted: null, candidate: null },
    ];
    expect(pendingCandidates(sections)).toEqual([{ key: "s1", title: "개요", version: 3 }]);
  });
});

describe("budgetItems", () => {
  it("형식이 맞는 항목만", () => {
    expect(budgetItems({ budget: [{ item: "개발", amount: 1 }, { item: "x" }, null] })).toEqual([{ item: "개발", amount: 1 }]);
    expect(budgetItems(null)).toEqual([]);
  });
});
