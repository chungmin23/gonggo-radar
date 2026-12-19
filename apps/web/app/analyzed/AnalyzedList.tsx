"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useSelectedCompany } from "@/components/CompanyContext";
import c from "@/components/NoticeCard.module.css";
import { Pager } from "@/components/Pager";
import { Badge, ButtonLink, Card, DDay, EmptyState, ErrorState, Loading, PageHeader, StatusBadge } from "@/components/ui";
import { analysisApi, SOURCE_LABEL } from "@/lib/analysis";
import { formatDate } from "@/lib/format";
import { listAnalyzed, PAGE_SIZE, type AnalyzedRow, type TemplateSource } from "@/lib/notices";
import type { Tone } from "@/lib/status";
import s from "./analyzed.module.css";

type Overall = "met" | "remediable" | "unknown" | "unmet";
type Group = "all" | "can" | "unk" | "no";

const GROUPS: [Group, string][] = [
  ["all", "전체"],
  ["can", "신청 가능"],
  ["unk", "판단 불가"],
  ["no", "극복 불가"],
];
// 판정이 아직 없으면(null) 판단 불가 쪽으로 셉니다
const inGroup = (g: Group, o: Overall | null | undefined) =>
  g === "all" || (g === "can" ? o === "met" || o === "remediable" : g === "no" ? o === "unmet" : o === "unknown" || o == null);

const TEMPLATE: Record<TemplateSource, [Tone, string]> = {
  designated: ["ok", "지정 양식"],
  guideline: ["acc", "작성 지침"],
  default: ["fix", "기본 양식"],
  blocked: ["no", "생성 차단"],
};

/** 분석된 공고 — 고른 기업 기준 판정으로 거르기 (prototype 02-0). 판정은 코드만으로 계산합니다 (API_SPEC 5-2 eligibility_overall). */
export function AnalyzedList() {
  const { selected } = useSelectedCompany();
  const [rows, setRows] = useState<AnalyzedRow[] | null>(null);
  const [error, setError] = useState(false);
  const [verdicts, setVerdicts] = useState<{ companyId: number; map: Record<number, Overall | null> } | null>(null);
  // 거르기·찾기·페이지는 주소에 둡니다: /analyzed?group=can&q=창업&page=2 (뒤로 가기·새로고침 때 그대로)
  const params = useSearchParams();
  const router = useRouter();
  const groupParam = params.get("group");
  const group: Group = GROUPS.some(([k]) => k === groupParam) ? (groupParam as Group) : "all";
  const query = params.get("q") ?? "";
  const pageParam = Number(params.get("page"));
  const page = Number.isInteger(pageParam) && pageParam > 1 ? pageParam : 1;
  const go = (next: { group?: Group; q?: string; page?: number }, replace = false) => {
    const g = next.group ?? group;
    const q = next.q ?? query;
    const n = next.page ?? 1;
    const sp = new URLSearchParams();
    if (g !== "all") sp.set("group", g);
    if (q) sp.set("q", q);
    if (n > 1) sp.set("page", String(n));
    const url = `/analyzed${sp.size ? `?${sp}` : ""}`;
    if (replace) router.replace(url, { scroll: false });
    else router.push(url);
  };

  useEffect(() => {
    let cancelled = false;
    listAnalyzed()
      .then((r) => !cancelled && setRows(r))
      .catch(() => !cancelled && setError(true));
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!rows || !selected) return;
    let cancelled = false;
    const companyId = selected.id;
    Promise.all(
      rows.map((r) =>
        analysisApi
          .state(r.announcement_id, companyId)
          .then((st) => [r.announcement_id, (st.eligibility_overall ?? null) as Overall | null] as const)
          .catch(() => [r.announcement_id, null] as const),
      ),
    ).then((pairs) => !cancelled && setVerdicts({ companyId, map: Object.fromEntries(pairs) }));
    return () => {
      cancelled = true;
    };
  }, [rows, selected]);

  const name = selected?.name ?? "기업";
  const head = (
    <PageHeader
      title="분석된 공고"
      lead={
        <>
          AI가 첨부파일까지 읽고 정리한 공고입니다. 한 번 분석한 공고는 모든 사용자가 다시 씁니다. 판정은 지금 선택한 <strong>{name}</strong> 기준입니다.
        </>
      }
    />
  );
  if (error)
    return (
      <>
        {head}
        <ErrorState title="분석된 공고를 불러오지 못했습니다" onRetry={() => location.reload()} />
      </>
    );
  if (!rows)
    return (
      <>
        {head}
        <Loading />
      </>
    );

  // 다른 기업으로 바꾼 직후에는 이전 판정을 쓰지 않습니다
  const map = verdicts && verdicts.companyId === selected?.id ? verdicts.map : null;
  const verdictOf = (r: AnalyzedRow) => map?.[r.announcement_id];
  const q = query.trim();
  const filtered = rows.filter((r) => inGroup(group, verdictOf(r))).filter((r) => !q || r.announcement.title.includes(q));
  // 판정별 개수가 맞도록 전체를 받은 뒤 화면에서 20건씩 나눕니다 (판정이 오기 전에는 1페이지만)
  const lastPage = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const shownPage = Math.min(page, lastPage);
  const shown = filtered.slice((shownPage - 1) * PAGE_SIZE, shownPage * PAGE_SIZE);
  const count = (g: Group) => rows.filter((r) => inGroup(g, verdictOf(r))).length;
  const tplCount = (t: TemplateSource) => rows.filter((r) => r.template_source === t).length;

  return (
    <>
      {head}
      <div className="row" style={{ gap: 12 }}>
        <div className={s.searchBox}>
          <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true">
            <circle cx="9" cy="9" r="6.5" stroke="var(--muted)" strokeWidth="1.8" />
            <path d="M14 14l4 4" stroke="var(--muted)" strokeWidth="1.8" strokeLinecap="round" />
          </svg>
          <label htmlFor="alq" className="sr-only">
            분석된 공고에서 찾기
          </label>
          <input id="alq" type="search" placeholder="분석된 공고에서 공고명으로 찾기" value={query} onChange={(e) => go({ q: e.target.value }, true)} />
        </div>
        <div className="row" role="group" aria-label="판정으로 거르기">
          {GROUPS.map(([k, label]) => (
            <button key={k} type="button" className={s.tog} aria-pressed={group === k} onClick={() => go({ group: k })}>
              {label} <span className="mono">{map ? count(k) : "·"}</span>
            </button>
          ))}
        </div>
      </div>

      <div className={s.cols}>
        <section className={s.main} aria-label="분석된 공고 목록">
          <p className="note" style={{ fontSize: 14 }} aria-live="polite">
            <strong style={{ color: "var(--ink)" }}>{filtered.length}건</strong>
            {lastPage > 1 && ` · ${shownPage} / ${lastPage}페이지`} · 마감 임박순 · 날짜 없는 공고는 뒤쪽에
          </p>
          {shown.length ? (
            <ul className={c.list}>
              {shown.map((r) => (
                <AnalyzedCard key={r.announcement_id} row={r} name={name} overall={map ? (verdictOf(r) ?? null) : undefined} />
              ))}
            </ul>
          ) : null}
          {shown.length > 0 && lastPage > 1 && <Pager page={shownPage} last={lastPage} onGo={(n) => go({ page: n })} />}
          {shown.length ? null : (
            <EmptyState title={rows.length ? "조건에 맞는 공고가 없습니다" : "아직 분석된 공고가 없습니다"}>
              {rows.length ? "다른 판정으로 거르거나 검색어를 지워 보세요." : "공고 상세에서 AI 분석을 요청하면 이곳에 쌓입니다."}
            </EmptyState>
          )}
        </section>
        <aside className={s.side} aria-label="요약">
          <Card>
            <h2 style={{ fontSize: 16 }}>{name} 기준 요약</h2>
            <div className={s.tiles}>
              <Tile tone="ok" label="신청 가능" value={map ? count("can") : null} />
              <Tile tone="unk" label="판단 불가" value={map ? count("unk") : null} />
              <Tile tone="no" label="극복 불가" value={map ? count("no") : null} />
              <Tile tone="gray" label="전체" value={rows.length} />
            </div>
            <p className="note" style={{ fontSize: 14 }}>
              극복 불가 공고는 지원이 어렵습니다. 판단 불가는 기업 정보를 채우거나 사람이 확인하면 바뀔 수 있습니다.
            </p>
            {selected && (
              <ButtonLink size="sm" href={`/companies/${selected.id}`}>
                기업 정보 수정
              </ButtonLink>
            )}
          </Card>
          <Card>
            <h2 style={{ fontSize: 16 }}>양식 상태</h2>
            <ul className={s.tplList}>
              {(Object.keys(TEMPLATE) as TemplateSource[]).map((t) => (
                <li key={t}>
                  <Badge tone={TEMPLATE[t][0]}>{TEMPLATE[t][1]}</Badge>
                  <span className="mono">{tplCount(t)}</span>
                </li>
              ))}
            </ul>
            <p className={s.fine}>기본 양식은 공고 요구와 다를 수 있고, 생성 차단 공고는 계획서를 만들 수 없습니다.</p>
          </Card>
        </aside>
      </div>
    </>
  );
}

function AnalyzedCard({ row, name, overall }: { row: AnalyzedRow; name: string; overall: Overall | null | undefined }) {
  const n = row.announcement;
  const [tone, label] = TEMPLATE[row.template_source];
  return (
    <li className={c.item}>
      <div className="row">
        <span className={`${c.src} ${n.source === "kstartup" ? c.ks : c.biz}`}>{SOURCE_LABEL[n.source]}</span>
        {n.category_std && <span className="note">{[n.category_std, n.region?.join(" · ")].filter(Boolean).join(" · ")}</span>}
        <span className={c.grow} />
        <DDay applyEnd={n.apply_end} noDateText={n.apply_period_text ?? undefined} />
      </div>
      <h2>
        <Link href={`/notices/${n.id}/analysis`}>{n.title}</Link>
      </h2>
      <div className={c.meta}>
        <span>분석 {formatDate(row.analyzed_at)}</span>
        <span>파일 {row.source_file_ids.length}개</span>
        <span>
          양식: <Badge tone={tone}>{label}</Badge>
        </span>
      </div>
      <div className={c.foot}>
        {overall === undefined ? (
          <span className="note">{name} 판정 확인 중…</span>
        ) : overall === null ? (
          <Badge tone="gray">{name} · 판정 없음</Badge>
        ) : (
          <StatusBadge kind="eligibility" value={overall} prefix={name} />
        )}
        <span className={c.grow} />
        <span className="note" aria-hidden="true">
          상세 보기 →
        </span>
      </div>
    </li>
  );
}

function Tile({ tone, label, value }: { tone: "ok" | "unk" | "no" | "gray"; label: string; value: number | null }) {
  return (
    <div className={`${s.tile} ${s[tone]}`}>
      <div className={s.tileLabel}>{label}</div>
      <div className={s.tileNum}>{value ?? "·"}</div>
    </div>
  );
}
