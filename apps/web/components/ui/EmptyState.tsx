import type { ReactNode } from "react";
import { Card } from "./Card";
import s from "./ui.module.css";

export function EmptyState({ title, children, actions }: { title: string; children?: ReactNode; actions?: ReactNode }) {
  return (
    <Card className={s.empty}>
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {actions && <div className={s.actions}>{actions}</div>}
    </Card>
  );
}
