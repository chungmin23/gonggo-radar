"use client";

import { useCallback, useEffect, useState } from "react";
import { NoticeCard, noticeListClass } from "@/components/NoticeCard";
import { ButtonLink, EmptyState, ErrorState, Loading } from "@/components/ui";
import { fetchRecentNotices, type NoticeRow } from "@/lib/notices";

/** 최근 수집된 공고 목록. 누르면 공고 상세(분석 → 판정 → 계획서)로 이어집니다. */
export function RecentNotices() {
  const [rows, setRows] = useState<NoticeRow[] | null>(null);
  const [error, setError] = useState(false);

  const load = useCallback(async () => {
    setError(false);
    try {
      setRows(await fetchRecentNotices());
    } catch {
      setError(true);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetchRecentNotices()
      .then((r) => !cancelled && setRows(r))
      .catch(() => !cancelled && setError(true));
    return () => {
      cancelled = true;
    };
  }, []);

  if (error) return <ErrorState title="공고를 불러오지 못했습니다" onRetry={load} />;
  if (!rows) return <Loading label="최근 공고 불러오는 중" />;
  if (!rows.length) return <EmptyState title="아직 수집된 공고가 없습니다">수집이 끝나면 이곳에 최근 공고가 보입니다.</EmptyState>;

  return (
    <section aria-labelledby="recent-title">
      <div className="row">
        <h2 id="recent-title">최근 공고</h2>
        <span style={{ flex: 1 }} />
        <ButtonLink size="sm" href="/search">
          전체 공고 보기
        </ButtonLink>
      </div>
      <p className="note">
        <strong>{rows.length}건</strong> · 최근 수집순
      </p>
      <ul className={noticeListClass} aria-label="최근 공고 목록">
        {rows.map((row) => (
          <NoticeCard key={row.id} row={row} />
        ))}
      </ul>
    </section>
  );
}
