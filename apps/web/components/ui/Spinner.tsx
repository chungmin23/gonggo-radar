import s from "./ui.module.css";

export function Spinner() {
  return <span className={s.spinner} aria-hidden="true" />;
}

export function Loading({ label = "불러오는 중" }: { label?: string }) {
  return (
    <div className={s.loading} role="status" aria-live="polite">
      <Spinner />
      <span>{label}</span>
    </div>
  );
}
