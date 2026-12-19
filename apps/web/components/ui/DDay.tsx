import { dDay } from "@/lib/format";
import s from "./ui.module.css";

export function DDay({ applyEnd, today, noDateText }: { applyEnd: string | null | undefined; today?: Date; noDateText?: string }) {
  const { label, tone } = dDay(applyEnd, today, noDateText);
  return <span className={tone === "default" ? s.dday : `${s.dday} ${s[tone]}`}>{label}</span>;
}

/** 카드 왼쪽 마감 상자 (리디자인): 위 "마감", 아래 D-1. 1일 이하면 주황, 날짜가 없으면 상시·미정 */
export function DDayBox({ applyEnd, periodText, today }: { applyEnd: string | null | undefined; periodText?: string | null; today?: Date }) {
  const d = dDay(applyEnd, today, periodText?.includes("상시") ? "상시" : "미정");
  const hot = d.days !== null && d.days >= 0 && d.days <= 1;
  return (
    <span className={`${s.dbox} ${hot ? s.dboxHot : ""}`} aria-label={`마감 ${d.label}`}>
      <small aria-hidden="true">마감</small>
      <b aria-hidden="true">{d.label}</b>
    </span>
  );
}
