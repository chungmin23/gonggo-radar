import Link from "next/link";
import type { ComponentProps } from "react";
import s from "./ui.module.css";

type Variant = "primary" | "secondary" | "ghost";
type Common = { variant?: Variant; size?: "md" | "sm" };

const cls = ({ variant = "secondary", size = "md" }: Common, extra?: string) =>
  [s.btn, variant === "primary" && s.primary, variant === "ghost" && s.ghost, size === "sm" && s.sm, extra]
    .filter(Boolean)
    .join(" ");

export function Button({ variant, size, className, type = "button", ...props }: Common & ComponentProps<"button">) {
  return <button type={type} className={cls({ variant, size }, className)} {...props} />;
}

/** 버튼 모양의 링크 */
export function ButtonLink({ variant, size, className, ...props }: Common & ComponentProps<typeof Link>) {
  return <Link className={cls({ variant, size }, className)} {...props} />;
}

/** 버튼 모양의 외부 링크 (원문 보기 등). 새 탭으로 열고 opener를 끊습니다. */
export function ButtonAnchor({ variant, size, className, ...props }: Common & Omit<ComponentProps<"a">, "target" | "rel">) {
  return <a className={cls({ variant, size }, className)} target="_blank" rel="noopener noreferrer" {...props} />;
}
