"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useSelectedCompany } from "@/components/CompanyContext";
import { CompletenessCard } from "@/components/CompletenessCard";
import { Pager } from "@/components/Pager";
import { NoticeCard, noticeListClass, type CardAnalysis } from "@/components/NoticeCard";
import { Button, Card, EmptyState, ErrorState, Loading, PageHeader } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { analysisApi } from "@/lib/analysis";
import {
  analyzedIds,
  browseNotices,
  CATEGORY_OPTIONS,
  DEFAULT_FILTERS,
  isAskMode,
  listStateFromParams,
  listStateToQuery,
  PAGE_SIZE,
  REGION_OPTIONS,
  rowsByIds,
  SOURCE_OPTIONS,
  type NoticeFilters,
  type NoticeRow,
} from "@/lib/notices";
import { searchApi, type AnswerResponse } from "@/lib/search";
import { useRequestToast } from "../notices/AnalysisParts";
import { AnswerPanel } from "./AnswerPanel";
import s from "./search.module.css";

/** 공고 목록 — 질문 없이 필터만, 마감 임박순 (FR-SRC-01·02). 프롬프트 검색(mode=ask)은 근거 답변 API로 답과 근거 공고를 보여 줍니다 (FR-SRC-12) */
export function NoticeList() {
  // 필터·페이지는 주소에서 읽습니다 (뒤로 가기·새로고침·링크 공유 때 같은 목록)
  const params = useSearchParams();
  const { filters, page } = listStateFromParams(params);
  const ask = isAskMode(params);
  const key = listStateToQuery(filters, page, ask);
  const [loaded, setLoaded] = useState<
    { key: string; items: NoticeRow[]; total: number; answer?: AnswerResponse } | { key: string; error: ApiError | null } | null
  >(null);
  const [nonce, setNonce] = useState(0);
  // 다른 필터·페이지로 바꾼 직후에는 이전 목록을 보이지 않습니다
  const current = loaded?.key === key ? loaded : null;
  const rows = current && "items" in current ? current.items : null;
  const total = current && "items" in current ? current.total : 0;
  const error = !!current && "error" in current;
  const apiError = current && "error" in current ? current.error : null;
  const answer = current && "items" in current ? current.answer : undefined;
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
    const params = new URLSearchParams(key);
    const { filters, page } = listStateFromParams(params);
    const load = !isAskMode(params)
      ? browseNotices(filters, (page - 1) * PAGE_SIZE)
      : !filters.q
        ? Promise.resolve({ items: [], total: 0 })
        : // 근거로 쓴 검색 결과는 카드에 필요한 열(시작일·원문 링크)이 없어 같은 순서로 다시 읽습니다
          searchApi.answer(filters).then(async (res) => {
            const items = await rowsByIds(res.items.map((i) => i.id));
            return { items, total: items.length, answer: res };
          });
    load
      .then((r) => !cancelled && setLoaded({ key, ...r }))
      .catch((e) => !cancelled && setLoaded({ key, error: e instanceof ApiError ? e : null }));
    return () => {
      cancelled = true;
    };
  }, [key, nonce]);

  const go = (next: NoticeFilters, nextPage = 1, nextAsk = ask) => router.push(`/search${listStateToQuery(next, nextPage, nextAsk)}`);
  const change = (next: NoticeFilters) => go(next);
  const set = <K extends keyof NoticeFilters>(key: K, value: NoticeFilters[K]) => change({ ...filters, [key]: value });
  const changed = JSON.stringify(filters) !== JSON.stringify(DEFAULT_FILTERS);

  const name = selected?.name ?? "우리 회사";
  // 이 페이지에 보이는 분석 완료 공고를 고른 기업 판정으로 셉니다
  const verdicts = rows ? rows.map((r) => analysis[r.id]).filter((a): a is CardAnalysis => !!a?.done) : [];
  const countOf = (...v: (CardAnalysis["overall"] | null)[]) => verdicts.filter((a) => v.includes(a.overall ?? null)).length;

  return (
    <>
      <PageHeader
        title={`오늘 ${name}가 볼 만한 지원사업`}
        lead={
          ask
            ? "질문으로 찾은 공고의 본문만 근거로 AI가 답하고, 원문 문장을 함께 보여 줘요."
            : `기업마당 · K-Startup 공고 ${rows ? total.toLocaleString() : "…"}건을 마감 순으로 모았어요.`
        }
      />
      <div className={s.searchArea}>
        <div className={s.tabs} role="tablist" aria-label="검색 방식">
          {/* 탭을 바꾸면 검색어는 비웁니다 (질문 한 번에 AI 호출 비용이 들어 저절로 실행하지 않음) */}
          <button type="button" role="tab" aria-selected={!ask} onClick={() => ask && go({ ...filters, q: "" }, 1, false)}>
            <SearchIcon size={14} /> 일반 검색
          </button>
          <button type="button" role="tab" aria-selected={ask} onClick={() => !ask && go({ ...filters, q: "" }, 1, true)}>
            ✧ 프롬프트 검색
          </button>
        </div>
        <form
          key={filters.q}
          className={s.searchBox}
          role="search"
          onSubmit={(e) => {
            e.preventDefault();
            const q = String(new FormData(e.currentTarget).get("q") ?? "").trim();
            change({ ...filters, q });
          }}
        >
          <SearchIcon size={18} />
          <label htmlFor="q" className="sr-only">
            {ask ? "질문" : "공고명·기관명 키워드"}
          </label>
          {ask ? (
            <input
              id="q"
              name="q"
              type="search"
              required
              maxLength={200}
              defaultValue={filters.q}
              placeholder="궁금한 것을 문장으로 (예: 경북 경주에서 청년 창업 지원받을 수 있는 사업 있어?)"
            />
          ) : (
            <input id="q" name="q" type="search" defaultValue={filters.q} placeholder="공고명, 기관명, 키워드 (예: 창업보육센터, 삼척)" />
          )}
          <Button type="submit" variant="primary">
            {ask ? "질문하기" : "검색"}
          </Button>
        </form>
      </div>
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
          {filters.open_only && "✓ "}모집 중만
        </button>
        {changed && (
          <button type="button" className={s.reset} onClick={() => change(DEFAULT_FILTERS)}>
            초기화
          </button>
        )}
        <span className={s.grow} />
        <span className="note">
          정렬: <strong style={{ color: "var(--ink)" }}>{ask ? "질문과 관련 높은 순" : "마감 임박순"}</strong>
        </span>
      </div>

      <div className={s.cols}>
        <section className={s.colMain} aria-label="검색 결과">
          {filters.region && <p className="note">{filters.region} 공고와 함께 전국 공고, 지역 정보가 없는 공고도 보여 줍니다.</p>}
          {error ? (
            <ErrorState
              title={apiError?.code === "QUOTA_EXCEEDED" ? "오늘 사용할 수 있는 횟수를 넘었어요" : ask ? "답을 받지 못했습니다" : "공고를 불러오지 못했습니다"}
              onRetry={() => setNonce((n) => n + 1)}
            >
              {ask && apiError?.message}
            </ErrorState>
          ) : !rows ? (
            <Loading label={ask ? "공고 본문을 읽고 답을 쓰는 중이에요 (6~8초)" : "공고 불러오는 중"} />
          ) : ask && !filters.q ? (
            <EmptyState title="궁금한 것을 문장으로 물어보세요">
              찾은 공고의 본문만 근거로 답하고, 추천마다 원문 문장을 붙여요. 예: “전북에서 수출에 필요한 외국 인증 비용을 지원받을 수 있나요?”
            </EmptyState>
          ) : ask ? (
            <>
              {answer && <AnswerPanel res={answer} />}
              {rows.length > 0 && (
                <>
                  <h2 style={{ fontSize: 15, marginTop: 8 }}>근거로 쓴 검색 결과 {rows.length}건</h2>
                  <ul className={noticeListClass} aria-label="근거로 쓴 공고">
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
                </>
              )}
            </>
          ) : !rows.length && page > 1 ? (
            <EmptyState title="이 페이지에는 공고가 없습니다" actions={<Button onClick={() => go(filters)}>1페이지로</Button>} />
          ) : !rows.length ? (
            <EmptyState
              title="조건에 맞는 공고가 없습니다"
              actions={changed ? <Button onClick={() => change(DEFAULT_FILTERS)}>필터 모두 빼기</Button> : undefined}
            >
              키워드나 조건을 줄이거나 마감된 공고도 함께 보세요.
            </EmptyState>
          ) : (
            <>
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
          <CompletenessCard />
          {selected && !ask && (
            <Card>
              <h2 style={{ fontSize: 15 }}>{selected.name} 기준 분석 현황</h2>
              <div className={s.tiles}>
                <div className={s.okTile}>
                  <b>{countOf("met", "remediable")}</b>
                  <span>신청 가능</span>
                </div>
                <div className={s.grayTile}>
                  <b>{countOf("unknown", null)}</b>
                  <span>판단 불가</span>
                </div>
                <div className={s.noTile}>
                  <b>{countOf("unmet")}</b>
                  <span>극복 불가</span>
                </div>
              </div>
              <p className="note">이 페이지에서 분석이 끝난 공고 {verdicts.length}건 기준</p>
            </Card>
          )}
          <p className={s.fine}>출처: 기업마당(공공누리 제3유형), K-Startup. 공고 원문은 각 기관 사이트에서 확인하세요.</p>
        </aside>
      </div>
    </>
  );
}

function SearchIcon({ size }: { size: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="9" cy="9" r="6.5" stroke="currentColor" strokeWidth="1.8" />
      <path d="M14 14l4 4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

/** 알약 모양 선택: "지역 · 전체 ▾" */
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
    <select className={`${s.pill} ${value ? s.pillOn : ""}`} aria-label={label} value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
      <option value="">{label} · 전체</option>
      {options.map(([v, l]) => (
        <option key={v} value={v}>
          {label} · {l}
        </option>
      ))}
    </select>
  );
}
