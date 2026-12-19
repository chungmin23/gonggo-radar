import { describe, expect, it } from "vitest";
import { companyKind, EMPTY_COMPANY_FORM, parseCompanyForm, profileCompleteness, toCompanyForm } from "./companies";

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
    expect(r).toMatchObject({ filled: 0, total: 10, percent: 0 });
    expect(r.missing).toContain("소재지");
  });
  it("0·false도 채운 값으로 세고, 예비창업자면 개업일은 채운 것으로", () => {
    const r = profileCompleteness({ is_pre_founder: true, annual_revenue: 0, is_registered: false, region: "서울" });
    expect(r.filled).toBe(5);
    expect(r.missing).not.toContain("개업일");
  });
});
