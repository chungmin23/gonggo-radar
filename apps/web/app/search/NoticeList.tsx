"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useSelectedCompany } from "@/components/CompanyContext";
import { CompanyProfileCard } from "@/components/CompanyProfileCard";
import { NoticeCard, noticeListClass, type CardAnalysis } from "@/components/NoticeCard";
import { Button, Card, EmptyState, ErrorState, Loading, PageHeader } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { analysisApi } from "@/lib/analysis";
import {
  analyzedIds,
  browseNotices,
  CATEGORY_OPTIONS,
  DEFAULT_FILTERS,
  listStateFromParams,
  listStateToQuery,
  PAGE_SIZE,
  pageNumbers,
  REGION_OPTIONS,
  SOURCE_OPTIONS,
  type NoticeFilters,
  type NoticeRow,
} from "@/lib/notices";
import { useRequestToast } from "../notices/AnalysisParts";
import s from "./search.module.css";

/** 공고 목록 — 질문 없이 필터만, 마감 임박순 (FR-SRC-01·02). 질문 검색은 검색 API(4-1)가 생기면 이 위에 붙습니다. */
export function NoticeList() {
  // 필터·페이지는 주소에서 읽습니다 (뒤로 가기·새로고침·링크 공유 때 같은 목록)
  const params = useSearchParams();
  const { filters, page } = listStateFromParams(params);
  const key = listStateToQuery(filters, page);
  const [loaded, setLoaded] = useState<{ key: string; items: NoticeRow[]; total: number } | { key: string; error: true } | null>(null);
  const [nonce, setNonce] = useState(0);
  // 다른 필터·페이지로 바꾼 직후에는 이전 목록을 보이지 않습니다
  const current = loaded?.key === key ? loaded : null;
  const rows = current && "items" in current ? current.items : null;
  const total = current && "items" in current ? current.total : 0;
  const error = !!current && "error" in current;
  const lastPage = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const [analysis, setAnalysis] = useState<Record<number, CardAnalysis>>({});
  const [requesting, setRequesting] = useState<number | null>(null);
  const { selected } = useSelectedCompany();
  const notify = useRequestToast();
  const router = useRouter();

  // 보이는 기업마당 공고 중 분석이 끝난 공고를 찾고, 그 공고만 고른 기업 판정(코드 판정)을 붙입니다
  useEffect(() => {
    if (!rows) return;
    let cancelled = false;
    const ids = rows.filter((r) => r.source === "bizinfo").map((r) => r.id);
    const companyId = selected?.id;
    analyzedIds(ids)
      .then(async (done) => {
        const overall = await Promise.all(
          [...done].map((id) =>
            companyId
              ? analysisApi
                  .state(id, companyId)
                  .then((st) => [id, st.eligibility_overall ?? null] as const)
                  .catch(() => [id, null] as const)
              : ([id, null] as const),
          ),
        );
        const byId = Object.fromEntries(overall);
        if (!cancelled)
          setAnalysis(Object.fromEntries(ids.map((id) => [id, { done: done.has(id), overall: byId[id] as CardAnalysis["overall"] }])));
      })
      .catch(() => !cancelled && setAnalysis(Object.fromEntries(ids.map((id) => [id, { done: false }]))));
    return () => {
      cancelled = true;
    };
  }, [rows, selected?.id]);

  const request = async (id: number) => {
    setRequesting(id);
    let result: { joined: boolean } | ApiError;
    try {
      result = { joined: !!(await analysisApi.request(id)).joined };
    } catch (e) {
      result = e instanceof ApiError ? e : new ApiError(0, "NETWORK", "네트워크를 확인해 주세요.");
    }
    notify(result);
    setRequesting(null);
    // 요청하면 진행 상황을 볼 수 있게 분석 화면으로 (prototype과 같게)
    if (!(result instanceof ApiError)) router.push(`/notices/${id}/analysis`);
  };

  useEffect(() => {
    let cancelled = false;
    const { filters, page } = listStateFromParams(new URLSearchParams(key));
    browseNotices(filters, (page - 1) * PAGE_SIZE)
      .then((r) => !cancelled && setLoaded({ key, items: r.items, total: r.total }))
      .catch(() => !cancelled && setLoaded({ key, error: true }));
    return () => {
      cancelled = true;
    };
  }, [key, nonce]);

  const go = (next: NoticeFilters, nextPage = 1) => router.push(`/search${listStateToQuery(next, nextPage)}`);
  const change = (next: NoticeFilters) => go(next);
  const set = <K extends keyof NoticeFilters>(key: K, value: NoticeFilters[K]) => change({ ...filters, [key]: value });
  const changed = JSON.stringify(filters) !== JSON.stringify(DEFAULT_FILTERS);

  return (
    <>
      <PageHeader title="지원사업 공고 검색" lead="찾는 지원사업을 문장으로 적으면 기업마당·K-Startup 공고를 한 번에 찾아 줍니다." />
      {/* 질문 검색은 검색 API(4-1)가 생기면 켭니다. 그 전에는 모양만 두고 아래 필터 목록을 씁니다 */}
      <form className={s.search} role="search" onSubmit={(e) => e.preventDefault()}>
        <label htmlFor="q" className="sr-only">
          찾는 지원사업
        </label>
        <div className={s.searchBox}>
          <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
            <circle cx="9" cy="9" r="6.5" stroke="var(--muted)" strokeWidth="1.8" />
            <path d="M14 14l4 4" stroke="var(--muted)" strokeWidth="1.8" strokeLinecap="round" />
          </svg>
          <input id="q" type="search" disabled placeholder="질문 검색은 준비 중입니다 · 지금은 아래 필터로 골라 보세요" />
        </div>
        <Button type="submit" variant="primary" disabled>
          검색
        </Button>
      </form>
      <div className="row" role="group" aria-label="필터">
        <Select label="지역" value={filters.region} options={REGION_OPTIONS.map((v) => [v, v])} onChange={(v) => set("region", v)} />
        <Select label="분야" value={filters.category_std} options={CATEGORY_OPTIONS.map((v) => [v, v])} onChange={(v) => set("category_std", v)} />
        <Select
          label="출처"
          value={filters.source}
          options={SOURCE_OPTIONS.map((o) => [o.value, o.label])}
          onChange={(v) => set("source", v as NoticeFilters["source"])}
        />
        <button
          type="button"
          className={`${s.tog} ${filters.open_only ? s.onDark : ""}`}
          aria-pressed={filters.open_only}
          onClick={() => set("open_only", !filters.open_only)}
        >
          모집 중만
        </button>
        {changed && (
          <Button size="sm" onClick={() => change(DEFAULT_FILTERS)}>
            필터 초기화
          </Button>
        )}
        <span className={s.grow} />
        <span className="note">정렬 · 마감 임박순</span>
      </div>

      <div className={s.cols}>
        <section className={s.colMain} aria-label="검색 결과">
          {filters.region && <p className="note">{filters.region} 공고와 함께 전국 공고, 지역 정보가 없는 공고도 보여 줍니다.</p>}
          {error ? (
            <ErrorState title="공고를 불러오지 못했습니다" onRetry={() => setNonce((n) => n + 1)} />
          ) : !rows ? (
            <Loading label="공고 불러오는 중" />
          ) : !rows.length && page > 1 ? (
            <EmptyState title="이 페이지에는 공고가 없습니다" actions={<Button onClick={() => go(filters)}>1페이지로</Button>} />
          ) : !rows.length ? (
            <EmptyState
              title="조건에 맞는 공고가 없습니다"
              actions={changed ? <Button onClick={() => change(DEFAULT_FILTERS)}>필터 모두 빼기</Button> : undefined}
            >
              조건을 줄이거나 마감된 공고도 함께 보세요.
            </EmptyState>
          ) : (
            <>
              <p className="note" style={{ fontSize: 14 }} aria-live="polite">
                <strong style={{ color: "var(--ink)" }}>{total.toLocaleString()}건</strong> · {page} / {lastPage}페이지 · 마감 임박순 (날짜 없는 공고는 뒤쪽)
              </p>
              <ul className={noticeListClass} aria-label="공고 목록">
                {rows.map((row) => (
                  <NoticeCard
                    key={row.id}
                    row={row}
                    analysis={analysis[row.id]}
                    companyName={selected?.name}
                    onRequest={() => request(row.id)}
                    requesting={requesting === row.id}
                  />
                ))}
              </ul>
              {lastPage > 1 && <Pager page={page} last={lastPage} onGo={(n) => go(filters, n)} />}
            </>
          )}
        </section>
        <aside className={s.colSide} aria-label="선택한 기업">
          <CompanyProfileCard />
          <Card>
            <h2 style={{ fontSize: 16 }}>사전 확인(참고)</h2>
            <p className="note" style={{ fontSize: 14 }}>
              분석 전 공고는 목록 정보만 보여 줍니다. 자격 판정은 AI가 공고문과 첨부파일을 읽은 뒤에 합니다.
            </p>
          </Card>
          <p className={s.fine}>
            출처: 기업마당(공공누리 제3유형 · 출처 표시, 변경 금지), K-Startup. 공고 원문은 각 기관 사이트에서 확인하세요.
          </p>
        </aside>
      </div>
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

/** 페이지 번호 줄: ‹ 이전 1 … 4 5 6 … 59 다음 › */
function Pager({ page, last, onGo }: { page: number; last: number; onGo: (page: number) => void }) {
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
