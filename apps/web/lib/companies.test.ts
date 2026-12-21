import { describe, expect, it } from "vitest";
import { companyKind, EMPTY_COMPANY_FORM, fieldErrors, parseCompanyForm, profileCompleteness, SIZE_NOT_APPLICABLE, toCompanyForm, withCompanySize, withPreFounder } from "./companies";

describe("parseCompanyForm (FR-CO-04)", () => {
  it("TC-CO-04: 기업명만 입력하면 나머지는 모두 null", () => {
    const { values, errors } = parseCompanyForm({ ...EMPTY_COMPANY_FORM, name: " 에이랩 " });
    expect(errors).toEqual({});
    expect(values.name).toBe("에이랩");
    expect(Object.entries(values).filter(([k]) => k !== "name").every(([, v]) => v === null)).toBe(true);
  });

  it("기업명이 없으면 오류", () => {
    expect(parseCompanyForm(EMPTY_COMPANY_FORM).errors.name).toBeTruthy();
  });

  it("숫자는 쉼표를 지우고, 음수·글자는 오류", () => {
    const ok = parseCompanyForm({ ...EMPTY_COMPANY_FORM, name: "a", annual_revenue: "300,000,000", employee_count: "0" });
    expect(ok.values.annual_revenue).toBe(300_000_000);
    expect(ok.values.employee_count).toBe(0);
    const bad = parseCompanyForm({ ...EMPTY_COMPANY_FORM, name: "a", annual_revenue: "-1", employee_count: "세 명" });
    expect(Object.keys(bad.errors).sort()).toEqual(["annual_revenue", "employee_count"]);
  });

  it("예/아니오/모름은 true/false/null", () => {
    const { values } = parseCompanyForm({ ...EMPTY_COMPANY_FORM, name: "a", is_pre_founder: "false", is_registered: "" });
    expect(values.is_pre_founder).toBe(false);
    expect(values.is_registered).toBeNull();
  });

  it("저장 값 → 폼 → 저장 값이 같다 (false·0 유지)", () => {
    const { values } = parseCompanyForm({ ...EMPTY_COMPANY_FORM, name: "a", is_pre_founder: "false", employee_count: "0", region: "서울" });
    expect(parseCompanyForm(toCompanyForm(values)).values).toEqual(values);
  });
});

describe("companyKind (FR-CO-01)", () => {
  it("샘플 / 내 사본 / 직접 추가", () => {
    expect(companyKind({ owner_id: null, based_on: null })).toBe("sample");
    expect(companyKind({ owner_id: "u", based_on: 1 })).toBe("copy");
    expect(companyKind({ owner_id: "u", based_on: null })).toBe("own");
  });
});

describe("profileCompleteness", () => {
  it("비어 있으면 0%, 빠진 항목 이름을 돌려줌", () => {
    const r = profileCompleteness({ name: "C사" });
    expect(r).toMatchObject({ filled: 0, total: 14, percent: 0 });
    expect(r.missing).toContain("소재지");
  });
  it("0·false도 채운 값으로 세고, 예비창업자면 개업일은 채운 것으로", () => {
    const r = profileCompleteness({ is_pre_founder: true, annual_revenue: 0, is_registered: false, region: "서울" });
    expect(r.filled).toBe(6);
    expect(r.missing).not.toContain("개업일");
  });
  it("예비창업자는 기업 규모를 빠진 정보로 세지 않고, 세종은 시군구가 없어 채운 것으로", () => {
    const pre = profileCompleteness({ is_pre_founder: true, company_size: null });
    expect(pre.missing).not.toContain("기업 규모");
    expect(profileCompleteness({ is_pre_founder: false }).missing).toContain("기업 규모");
    const sejong = profileCompleteness({ region: "세종", founder_region: "세종" });
    expect(sejong.missing).not.toContain("소재지 시군구");
    expect(sejong.missing).not.toContain("대표자 거주 시군구");
  });
});

describe("기업 규모 ↔ 예비창업자 여부 (FR-CO-04, E2E N7)", () => {
  const form = { ...EMPTY_COMPANY_FORM, name: "a" };

  it("해당 없음을 고르면 예비창업자 여부가 '예'가 되고 true·null로 저장된다", () => {
    for (const before of ["", "false", "true"]) {
      const next = withCompanySize({ ...form, is_pre_founder: before }, SIZE_NOT_APPLICABLE);
      expect(next.is_pre_founder).toBe("true");
      expect(parseCompanyForm(next).values).toMatchObject({ is_pre_founder: true, company_size: null });
    }
  });
  it("다른 규모나 모름을 고르면 예비창업자 여부는 그대로", () => {
    expect(withCompanySize({ ...form, is_pre_founder: "false" }, "small")).toMatchObject({ is_pre_founder: "false", company_size: "small" });
    expect(withCompanySize(form, "")).toMatchObject({ is_pre_founder: "", company_size: "" });
  });
  it("예비창업자 여부를 아니오·모름으로 바꾸면 해당 없음은 모름으로 돌아간다", () => {
    const na = withCompanySize(form, SIZE_NOT_APPLICABLE);
    for (const [value, saved] of [["false", false], ["", null]] as const) {
      const next = withPreFounder(na, value);
      expect(next).toMatchObject({ is_pre_founder: value, company_size: "" });
      expect(parseCompanyForm(next).values).toMatchObject({ is_pre_founder: saved, company_size: null });
    }
  });
  it("직접 고른 규모는 예비창업자 여부를 바꿔도 지우지 않는다", () => {
    for (const value of ["true", "false", ""]) expect(withPreFounder({ ...form, company_size: "small" }, value).company_size).toBe("small");
  });
  it("저장된 기업: 예비창업자 + null만 해당 없음, 그 밖의 null은 모름", () => {
    const { values } = parseCompanyForm(form);
    expect(toCompanyForm({ ...values, is_pre_founder: true }).company_size).toBe(SIZE_NOT_APPLICABLE);
    expect(toCompanyForm({ ...values, is_pre_founder: false }).company_size).toBe("");
    expect(toCompanyForm({ ...values, is_pre_founder: null }).company_size).toBe("");
    expect(toCompanyForm({ ...values, is_pre_founder: true, company_size: "micro" }).company_size).toBe("micro");
  });
});

describe("새 기업 칸 (기업 규모·시군구)", () => {
  it("해당 없음(예비창업자)은 null로 저장하고, 다시 열면 해당 없음으로 보인다", () => {
    const { values } = parseCompanyForm({ ...EMPTY_COMPANY_FORM, name: "a", is_pre_founder: "true", company_size: SIZE_NOT_APPLICABLE });
    expect(values.company_size).toBeNull();
    expect(toCompanyForm(values).company_size).toBe(SIZE_NOT_APPLICABLE);
  });
  it("시도가 없으면 시군구를 저장하지 않는다", () => {
    const { values } = parseCompanyForm({ ...EMPTY_COMPANY_FORM, name: "a", region_sigungu: "금천구", founder_region: "경기", founder_sigungu: "성남시" });
    expect(values.region_sigungu).toBeNull();
    expect(values.founder_sigungu).toBe("성남시");
  });
  it("검사 API 400의 details를 칸별 오류로 바꾼다", () => {
    const errors = fieldErrors({ errors: [{ loc: ["body", "founder_sigungu"], msg: "Value error, 시군구가 고른 시도에 속하지 않습니다" }, { loc: ["body"], msg: "x" }] });
    expect(errors).toEqual({ founder_sigungu: "시군구가 고른 시도에 속하지 않습니다" });
  });
});
