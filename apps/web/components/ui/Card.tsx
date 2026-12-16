import type { ComponentProps } from "react";
import s from "./ui.module.css";

type Tone = "default" | "highlight" | "fix" | "unk" | "no";
const toneClass: Record<Tone, string | undefined> = { default: undefined, highlight: s.hl, fix: s.fix, unk: s.unk, no: s.no };

/** 카드 안에 링크를 중첩하지 않습니다 (카드 전체 링크가 필요하면 제목 링크 하나로). */
export function Card({
  as: As = "section",
  tone = "default",
  className,
  ...props
}: { as?: "section" | "article" | "div" | "li"; tone?: Tone } & Omit<ComponentProps<"section">, "ref">) {
  return <As className={[s.card, toneClass[tone], className].filter(Boolean).join(" ")} {...props} />;
}
