import type { ReactNode } from "react";
import { Button } from "./Button";
import { Card } from "./Card";
import s from "./ui.module.css";

export function ErrorState({
  title = "문제가 생겼습니다",
  children,
  onRetry,
  retryLabel = "다시 시도",
  actions,
}: {
  title?: string;
  children?: ReactNode;
  onRetry?: () => void;
  retryLabel?: string;
  actions?: ReactNode;
}) {
  return (
    <Card className={s.error} role="alert">
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {(onRetry || actions) && (
        <div className={s.actions}>
          {onRetry && (
            <Button variant="primary" onClick={onRetry}>
              {retryLabel}
            </Button>
          )}
          {actions}
        </div>
      )}
    </Card>
  );
}
