import { describe, expect, it, vi } from "vitest";
import { ADVISORY_CHECKS, CUSTOM_BASE_KEYS, loadKept, saveKept, PLAN_INFO_EXAMPLES, bodyBlocks, charCount, draftErrors, newDraftRow, planTemplateText, requiredKeysFor, toDraftRows, toSectionsPayload, budgetItems, describeCheck, fullText, matchesFilter, pendingCandidates, planHref, rewriteBody, rubricRows, starterDraftRows, needsBySection, scoreGain, sectionState, staleReason, templateLabel, type PlanListRow } from "./plans";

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
  it("참고 검사 (FR-PLN-04)", () => {
    expect(describeCheck({ check: "style_structure", ok: false, value: 2, limit: 300 })).toBe("300자 넘는 줄글 2개 · 개조식으로 나누면 읽기 쉬워요");
    expect(describeCheck({ check: "kpi", ok: true, value: 3 })).toBe("3개");
    expect(ADVISORY_CHECKS.has("kpi") && !ADVISORY_CHECKS.has("unknown_number")).toBe(true);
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
  it("유지한 개선본은 같은 탭의 다른 화면과 함께 씀, 저장소가 없거나 깨지면 빈 목록", () => {
    const store = new Map<string, string>();
    vi.stubGlobal("sessionStorage", { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) });
    saveKept(7, new Set(["s1:3"]));
    expect([...loadKept(7)]).toEqual(["s1:3"]);
    expect(loadKept(8).size).toBe(0);
    store.set("gonggo-radar:plan-kept:9", "{깨짐");
    expect(loadKept(9).size).toBe(0);
    vi.unstubAllGlobals();
    expect(loadKept(7).size).toBe(0); // sessionStorage 없음 (서버·막힌 환경)
  });
  it("이 화면에서 유지한 개선본은 빼고, 그 뒤 새 개선본은 다시 안내", () => {
    const sections = [{ key: "s1", title: "개요", adopted: v(1), candidate: v(3, "improved") }];
    expect(pendingCandidates(sections, new Set(["s1:3"]))).toEqual([]);
    expect(pendingCandidates([{ ...sections[0], candidate: v(4, "improved") }], new Set(["s1:3"]))).toHaveLength(1);
  });
});

describe("섹션 다시 개선 (FR-PLN-09·10)", () => {
  const ver = (rubric: number | null) => ({ version: 1, source: "generated", text: "본문", scores: rubric == null ? null : { rubric_total: rubric, rubric_max: 100 }, code_checks: null });
  it("scoreGain: 개선본 점수 − 지금 점수, 평가 전이면 null", () => {
    expect(scoreGain({ adopted: ver(64), candidate: ver(72.5) })).toBe(8.5);
    expect(scoreGain({ adopted: ver(null), candidate: ver(72) })).toBeNull();
    expect(scoreGain({ adopted: ver(64), candidate: null })).toBeNull();
  });
  it("sectionState: 개선본 대기 → 점수 갱신 전 → 보완 질문 → 완료 순으로 하나만", () => {
    expect(sectionState({ adopted: null, candidate: null }, 2, false)).toBe("missing");
    expect(sectionState({ adopted: ver(null), candidate: ver(70) }, 2, false)).toBe("pending");
    expect(sectionState({ adopted: ver(null), candidate: ver(70) }, 0, true)).toBe("unevaluated"); // 유지한 개선본은 대기 아님
    expect(sectionState({ adopted: ver(64), candidate: null }, 3, false)).toBe("needs");
    expect(sectionState({ adopted: ver(64), candidate: null }, 0, false)).toBe("done");
  });
  it("rubricRows: 항목 순서대로 지금·개선본 등급, 무효 항목 표시, 형식이 틀린 값은 버림 (FR-PLN-06·10)", () => {
    const g = (item: string, grade: number) => ({ item, grade, quote: "인용", reason: "이유", suggestion: null });
    const rows = rubricRows({ rubric: [g("specificity", 2), { item: "evidence" }], invalid: [] }, { rubric: [g("specificity", 4)], invalid: ["differentiation"] });
    expect(rows.map((r) => r.label)).toEqual(["완전성", "구체성", "근거성", "일관성", "실현 가능성", "차별성"]);
    expect([rows[1].now?.grade, rows[1].next?.grade]).toEqual([2, 4]);
    expect(rows[2].now).toBeNull();
    expect([rows[5].nowInvalid, rows[5].nextInvalid]).toEqual([false, true]);
    expect(rubricRows(null).every((r) => r.now === null && r.next === null)).toBe(true);
  });
  it("needsBySection: 섹션별로 묶음", () => {
    const n = (section_key: string, key: string) => ({ section_key, key, label: key, scope: "plan" as const });
    const map = needsBySection([n("s1", "a"), n("s2", "b"), n("s1", "c")]);
    expect(map.get("s1")?.map((x) => x.key)).toEqual(["a", "c"]);
    expect(map.get("s3")).toBeUndefined();
  });
  it("rewriteBody: 답한 것만 scope별로, 답이 없으면 빈 바디 (지금 버전으로 다시 개선)", () => {
    const items = [
      { section_key: "s1", key: "market", label: "시장 규모", scope: "plan" as const },
      { section_key: "s1", key: "founder_career", label: "경력", scope: "profile" as const },
    ];
    expect(rewriteBody(items, { market: " 3조 원 (통계청) ", founder_career: "  " })).toEqual({ inputs: { market: "3조 원 (통계청)" }, profile: {} });
    expect(rewriteBody(items, {})).toEqual({ inputs: {}, profile: {} });
  });
});

describe("budgetItems", () => {
  it("형식이 맞는 항목만", () => {
    expect(budgetItems({ budget: [{ item: "개발", amount: 1 }, { item: "x" }, null] })).toEqual([{ item: "개발", amount: 1 }]);
    expect(budgetItems(null)).toEqual([]);
  });
});

describe("charCount (FR-PLN-25)", () => {
  it("공백·줄바꿈 포함, 천 단위 쉼표", () => {
    expect(charCount("가 나\n다")).toBe("5자");
    expect(charCount("가".repeat(1420))).toBe("1,420자");
    expect(charCount("")).toBe("0자");
  });
});

describe("starterDraftRows (FR-PLN-27)", () => {
  it("기본 양식 섹션의 제목·지침·분량·사업비를 채우고 key는 비움 (새 섹션)", () => {
    const rows = starterDraftRows([
      { key: "s1", title: "창업 아이템 개요", guidance: "한 줄 요약", max_chars: 1500, budget: false, blind: false, required_keys: [] },
      { key: "s4", title: "성장 전략", guidance: null, max_chars: null, budget: true, blind: false, required_keys: [] },
    ] as unknown as Parameters<typeof starterDraftRows>[0]);
    expect(rows.map((r) => [r.key, r.title, r.guidance, r.maxChars, r.budget])).toEqual([
      [null, "창업 아이템 개요", "한 줄 요약", "1500", false],
      [null, "성장 전략", "", "", true],
    ]);
  });
});

describe("목차 편집 (FR-PLN-27)", () => {
  const original = [
    { key: "s1", title: "개요", guidance: "요약", max_chars: 800, budget: false, blind: false, required_keys: ["item_name", "hiring_plan"] },
    { key: "s3", title: "사업비", guidance: null, max_chars: null, budget: true, blind: false, required_keys: ["budget_total"] },
  ];

  it("공고 섹션을 편집 행으로", () => {
    expect(toDraftRows(original)[0]).toMatchObject({ key: "s1", title: "개요", guidance: "요약", maxChars: "800", budget: false });
  });

  it("남긴 섹션은 원래 입력, 새 섹션은 기본 질문 세트, 사업비 섹션은 총액·항목", () => {
    const rows = [...toDraftRows(original).slice(0, 1), newDraftRow({ title: "새 섹션", budget: true })];
    const keys = requiredKeysFor(rows, original);
    expect(keys).toEqual(new Set(["item_name", "hiring_plan", ...CUSTOM_BASE_KEYS, "budget_total", "budget"]));
  });

  it("입력 제한 (Q17)", () => {
    expect(draftErrors([])).toContain("섹션을 1개 이상 넣어 주세요.");
    expect(draftErrors([newDraftRow({ title: " " })])).toContain("1번 섹션 제목을 입력해 주세요.");
    expect(draftErrors([newDraftRow({ title: "가".repeat(61) })])).toContain("1번 섹션 제목은 60자까지입니다.");
    expect(draftErrors([newDraftRow({ title: "a", maxChars: "50" })])).toContain("1번 섹션 분량은 100~10,000자로 적어 주세요.");
    expect(draftErrors(Array.from({ length: 21 }, (_, i) => newDraftRow({ title: `s${i}` })))).toContain("섹션은 20개까지 넣을 수 있습니다.");
    expect(draftErrors([newDraftRow({ title: "정상", maxChars: "1000" })])).toEqual([]);
  });

  it("API로 보내는 형식", () => {
    const rows = [...toDraftRows(original).slice(0, 1), newDraftRow({ title: " 새 섹션 ", guidance: "" })];
    expect(toSectionsPayload(rows)).toEqual([
      { key: "s1", title: "개요", guidance: "요약", max_chars: 800, budget: false },
      { key: null, title: "새 섹션", guidance: null, max_chars: null, budget: false },
    ]);
  });

  it("양식 표시: 직접 입력한 목차, 고친 공고 목차", () => {
    expect(planTemplateText({ source: "custom", variant: null, edited: false })).toBe("직접 입력한 목차");
    expect(planTemplateText({ source: "designated", variant: "예비창업자용", edited: true })).toBe("지정 양식 · 예비창업자용 · 목차 수정");
    expect(planTemplateText({ source: "guideline", variant: null, edited: false })).toBe("공고문 작성 지침");
    expect(templateLabel({ template_source: "custom", variant: null })).toBe("직접 입력한 목차");
  });
});
