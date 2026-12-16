import { describe, expect, it } from "vitest";
import { dDay, formatDate, formatManwon } from "./format";

describe("formatDate", () => {
  it("날짜·월·시각을 점 형식으로", () => {
    expect(formatDate("2026-12-10")).toBe("2026.12.10");
    expect(formatDate("2027-03")).toBe("2027.03");
    expect(formatDate("2026-12-12 15:02")).toBe("2026.12.12 15:02");
  });
  it("시간대가 있는 시각은 KST로", () => {
    expect(formatDate("2026-12-12T06:02:00Z")).toBe("2026.12.12 15:02");
    expect(formatDate("2026-12-31T15:30:00+00:00")).toBe("2027.01.01 00:30");
  });
  it("Date는 KST 날짜로", () => {
    expect(formatDate(new Date("2026-12-09T16:00:00Z"))).toBe("2026.12.10");
  });
  it("값이 없으면 fallback", () => {
    expect(formatDate(null)).toBe("");
    expect(formatDate(undefined, "날짜 미정")).toBe("날짜 미정");
    expect(formatDate("", "-")).toBe("-");
  });
  it("날짜가 아닌 원문은 그대로", () => {
    expect(formatDate("상시 접수")).toBe("상시 접수");
  });
});

describe("formatManwon", () => {
  it("PRD 예시", () => {
    expect(formatManwon(50_000_000)).toBe("5,000만 원");
    expect(formatManwon(8_500_000_000)).toBe("85억 원");
    expect(formatManwon(120_000_000)).toBe("1억 2,000만 원");
  });
  it("없음·모름", () => {
    expect(formatManwon(0)).toBe("없음");
    expect(formatManwon(null)).toBe("모름");
    expect(formatManwon(undefined)).toBe("모름");
  });
  it("만 원 미만과 반올림", () => {
    expect(formatManwon(9_000)).toBe("9,000원");
    expect(formatManwon(10_000)).toBe("1만 원");
    expect(formatManwon(12_345_678)).toBe("1,235만 원");
    expect(formatManwon(199_999_999)).toBe("2억 원");
  });
  it("큰 금액", () => {
    expect(formatManwon(1_234_567_890_000)).toBe("12,345억 6,789만 원");
  });
  it("음수", () => {
    expect(formatManwon(-2_000_000)).toBe("-200만 원");
  });
});

describe("dDay", () => {
  const today = new Date("2026-12-12T03:00:00Z"); // KST 2026-12-12 12:00

  it("남은 일수에 따른 색", () => {
    expect(dDay("2026-12-12", today)).toEqual({ label: "D-0", tone: "soon", days: 0 });
    expect(dDay("2026-12-19", today)).toEqual({ label: "D-7", tone: "soon", days: 7 });
    expect(dDay("2026-12-20", today)).toEqual({ label: "D-8", tone: "mid", days: 8 });
    expect(dDay("2027-01-11", today)).toEqual({ label: "D-30", tone: "mid", days: 30 });
    expect(dDay("2027-01-12", today)).toEqual({ label: "D-31", tone: "default", days: 31 });
  });
  it("지난 공고는 마감", () => {
    expect(dDay("2026-12-11", today)).toEqual({ label: "마감", tone: "past", days: -1 });
  });
  it("마감일 없음", () => {
    expect(dDay(null, today)).toEqual({ label: "날짜 미정", tone: "none", days: null });
    expect(dDay(undefined, today, "상시 접수").label).toBe("상시 접수");
  });
  it("오늘은 KST 기준", () => {
    const lateUtc = new Date("2026-12-11T16:00:00Z"); // KST 2026-12-12 01:00
    expect(dDay("2026-12-12", lateUtc).days).toBe(0);
  });
});
