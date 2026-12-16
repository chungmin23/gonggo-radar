// PRD 부록 "화면 표기 규칙" — 날짜·금액·D-day

const KST = "Asia/Seoul";
const DAY_MS = 86_400_000;
const kstDate = new Intl.DateTimeFormat("en-CA", { timeZone: KST, year: "numeric", month: "2-digit", day: "2-digit" });
const kstTime = new Intl.DateTimeFormat("en-GB", { timeZone: KST, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

/** Date → KST 기준 "YYYY-MM-DD" */
export function toKstDateString(d: Date): string {
  return kstDate.format(d);
}

/**
 * 날짜 표기: `2026.12.10`, 시각이 있으면 `2026.12.12 15:02`, 월만 있으면 `2027.03`.
 * 시간대가 붙은 시각(timestamptz)은 KST로 바꿔 표시합니다. 값이 없으면 fallback.
 */
export function formatDate(value: string | Date | null | undefined, fallback = ""): string {
  if (value == null || value === "") return fallback;
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? fallback : toKstDateString(value).replaceAll("-", ".");

  const zoned = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})$/i.test(value);
  if (zoned) {
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) return fallback;
    return `${toKstDateString(d).replaceAll("-", ".")} ${kstTime.format(d)}`;
  }
  const m = value.match(/^(\d{4})-(\d{2})(?:-(\d{2}))?(?:[ T](\d{2}:\d{2}))?/);
  if (!m) return value;
  return [m[1], m[2], m[3]].filter(Boolean).join(".") + (m[4] ? ` ${m[4]}` : "");
}

/**
 * 금액(원) → `5,000만 원`, `85억 원`, `1억 2,000만 원`. 만 원 단위로 반올림합니다.
 * 1만 원 미만은 `9,000원`. null은 "모름", 0은 "없음" (prototype fmtWon과 같음).
 */
export function formatManwon(won: number | null | undefined): string {
  if (won == null || Number.isNaN(won)) return "모름";
  if (won === 0) return "없음";
  const sign = won < 0 ? "-" : "";
  const abs = Math.abs(won);
  if (abs < 10_000) return `${sign}${abs.toLocaleString("ko-KR")}원`;
  const man = Math.round(abs / 10_000);
  const eok = Math.floor(man / 10_000);
  const rest = man % 10_000;
  if (!eok) return `${sign}${rest.toLocaleString("ko-KR")}만 원`;
  return `${sign}${eok.toLocaleString("ko-KR")}억${rest ? ` ${rest.toLocaleString("ko-KR")}만` : ""} 원`;
}

export type DDayTone = "soon" | "mid" | "default" | "past" | "none";
export type DDay = { label: string; tone: DDayTone; days: number | null };

/**
 * 마감일 D-day. 7일 이하 soon(빨강) · 30일 이하 mid(주황) · 그 외 default · 지난 공고 "마감".
 * 마감일이 없으면 noDateText(기본 "날짜 미정", 예: "상시 접수"). 오늘은 KST 기준.
 */
export function dDay(applyEnd: string | null | undefined, today: Date = new Date(), noDateText = "날짜 미정"): DDay {
  const end = applyEnd?.match(/^(\d{4}-\d{2}-\d{2})/)?.[1];
  if (!end) return { label: noDateText, tone: "none", days: null };
  const days = Math.round((Date.parse(end) - Date.parse(toKstDateString(today))) / DAY_MS);
  if (days < 0) return { label: "마감", tone: "past", days };
  return { label: `D-${days}`, tone: days <= 7 ? "soon" : days <= 30 ? "mid" : "default", days };
}
