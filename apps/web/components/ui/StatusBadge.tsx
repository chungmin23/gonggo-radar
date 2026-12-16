import type { ReactNode } from "react";
import { statusOf, type StatusKind, type StatusValue, type Tone } from "@/lib/status";
import s from "./ui.module.css";

const toneClass: Record<Tone, string> = { ok: s.ok, fix: s.fixTone, unk: s.unkTone, no: s.noTone, gray: s.gray, acc: s.acc };

export function Badge({ tone, children, title }: { tone: Tone; children: ReactNode; title?: string }) {
  return (
    <span className={`${s.badge} ${toneClass[tone]}`} title={title}>
      {children}
    </span>
  );
}

/** API 상태 값을 PRD 상태 용어로 표시합니다. 예: <StatusBadge kind="eligibility" value="remediable" prefix="A사" /> → "A사 · 보완 가능" */
export function StatusBadge<K extends StatusKind>({ kind, value, prefix }: { kind: K; value: StatusValue<K>; prefix?: string }) {
  const { label, tone } = statusOf(kind, value);
  return <Badge tone={tone}>{prefix ? `${prefix} · ${label}` : label}</Badge>;
}
