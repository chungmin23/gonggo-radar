import { dDay } from "@/lib/format";
import s from "./ui.module.css";

export function DDay({ applyEnd, today, noDateText }: { applyEnd: string | null | undefined; today?: Date; noDateText?: string }) {
  const { label, tone } = dDay(applyEnd, today, noDateText);
  return <span className={tone === "default" ? s.dday : `${s.dday} ${s[tone]}`}>{label}</span>;
}
