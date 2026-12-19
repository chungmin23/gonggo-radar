"use client";

import { useCallback, useEffect, useState } from "react";
import { NoticeCard, noticeListClass } from "@/components/NoticeCard";
import { Button, EmptyState, ErrorState, Loading, PageHeader } from "@/components/ui";
import {
  browseNotices,
  CATEGORY_OPTIONS,
  DEFAULT_FILTERS,
  PAGE_SIZE,
  REGION_OPTIONS,
  SOURCE_OPTIONS,
  type NoticeFilters,
  type NoticeRow,
} from "@/lib/notices";
import s from "./search.module.css";

/** 공고 목록 — 질문 없이 필터만, 마감 임박순 (FR-SRC-01·02). 질문 검색은 검색 API(4-1)가 생기면 이 위에 붙습니다. */
export function NoticeList() {
  const [filters, setFilters] = useState<NoticeFilters>(DEFAULT_FILTERS);
  const [rows, setRows] = useState<NoticeRow[] | null>(null);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState(false);
  const [more, setMore] = useState(false);

  useEffect(() => {
    let cancelled = false;
    browseNotices(filters)
      .then((r) => {
        if (cancelled) return;
        setRows(r.items);
        setTotal(r.total);
      })
      .catch(() => !cancelled && setError(true));
    return () => {
      cancelled = true;
    };
  }, [filters]);

  const loadMore = useCallback(async () => {
    if (!rows) return;
    setMore(true);
    try {
      const r = await browseNotices(filters, rows.length);
      setRows([...rows, ...r.items]);
      setTotal(r.total);
    } catch {
      setError(true);
    } finally {
      setMore(false);
    }
  }, [filters, rows]);

  // 필터가 바뀌면 목록을 비우고 다시 불러온다 (effect 안에서 상태를 비우지 않게 여기서)
  const change = (next: NoticeFilters) => {
    setRows(null);
    setError(false);
    setFilters(next);
  };
  const set = <K extends keyof NoticeFilters>(key: K, value: NoticeFilters[K]) => change({ ...filters, [key]: value });
  const changed = JSON.stringify(filters) !== JSON.stringify(DEFAULT_FILTERS);

  return (
    <>
      <PageHeader title="공고 목록" lead="수집한 정부지원사업 공고를 마감 임박순으로 보여 줍니다. 공고를 누르면 AI 분석 · 자격 판정 · 사업계획서로 이어집니다." />
      <div className={s.filters} role="group" aria-label="공고 거르기">
        <Select label="지역" value={filters.region} options={REGION_OPTIONS.map((v) => [v, v])} onChange={(v) => set("region", v)} />
        <Select label="분야" value={filters.category_std} options={CATEGORY_OPTIONS.map((v) => [v, v])} onChange={(v) => set("category_std", v)} />
        <Select
          label="출처"
          value={filters.source}
          options={SOURCE_OPTIONS.map((o) => [o.value, o.label])}
          onChange={(v) => set("source", v as NoticeFilters["source"])}
        />
        <label className={s.check}>
          <input type="checkbox" checked={filters.open_only} onChange={(e) => set("open_only", e.target.checked)} />
          마감 지난 공고 숨기기
        </label>
        {changed && (
          <Button size="sm" onClick={() => change(DEFAULT_FILTERS)}>
            필터 초기화
          </Button>
        )}
      </div>
      {filters.region && <p className="note">{filters.region} 공고와 함께 전국 공고, 지역 정보가 없는 공고도 보여 줍니다.</p>}

      {error ? (
        <ErrorState title="공고를 불러오지 못했습니다" onRetry={() => change({ ...filters })} />
      ) : !rows ? (
        <Loading label="공고 불러오는 중" />
      ) : !rows.length ? (
        <EmptyState
          title="조건에 맞는 공고가 없습니다"
          actions={changed ? <Button onClick={() => change(DEFAULT_FILTERS)}>필터 초기화</Button> : undefined}
        >
          필터를 줄이거나 마감 지난 공고도 함께 보세요.
        </EmptyState>
      ) : (
        <>
          <p className="note" aria-live="polite">
            <strong>{total.toLocaleString()}건</strong> · 마감 임박순 (날짜 없는 공고는 뒤쪽)
          </p>
          <ul className={noticeListClass} aria-label="공고 목록">
            {rows.map((row) => (
              <NoticeCard key={row.id} row={row} />
            ))}
          </ul>
          {rows.length < total && (
            <div className={s.more}>
              <Button onClick={loadMore} disabled={more}>
                {more ? "불러오는 중…" : `더 보기 (${Math.min(PAGE_SIZE, total - rows.length)}건)`}
              </Button>
            </div>
          )}
        </>
      )}
    </>
  );
}

function Select({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string | null;
  options: [string, string][];
  onChange: (value: string | null) => void;
}) {
  return (
    <label className={s.select}>
      <span>{label}</span>
      <select value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
        <option value="">전체</option>
        {options.map(([v, l]) => (
          <option key={v} value={v}>
            {l}
          </option>
        ))}
      </select>
    </label>
  );
}
