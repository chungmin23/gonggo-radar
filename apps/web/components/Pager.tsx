import { pageNumbers } from "@/lib/notices";
import s from "./Pager.module.css";

/** 페이지 번호 줄: ‹ 이전 1 … 4 5 6 … 59 다음 › (공고 검색 · 분석된 공고) */
export function Pager({ page, last, onGo }: { page: number; last: number; onGo: (page: number) => void }) {
  return (
    <nav className={s.pager} aria-label="페이지">
      <button type="button" onClick={() => onGo(page - 1)} disabled={page <= 1}>
        ‹ 이전
      </button>
      {pageNumbers(page, last).map((n, i) =>
        n === null ? (
          <span key={`gap-${i}`} className={s.gap} aria-hidden="true">
            …
          </span>
        ) : (
          <button key={n} type="button" aria-current={n === page ? "page" : undefined} aria-label={`${n}페이지`} onClick={() => onGo(n)}>
            {n}
          </button>
        ),
      )}
      <button type="button" onClick={() => onGo(page + 1)} disabled={page >= last}>
        다음 ›
      </button>
    </nav>
  );
}
