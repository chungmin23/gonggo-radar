"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Badge, ButtonLink, Card, EmptyState, ErrorState, Loading, PageHeader, StatusBadge } from "@/components/ui";
import { formatDate } from "@/lib/format";
import { listMyPlans, matchesFilter, planHref, staleReason, templateLabel, type PlanFilter, type PlanListRow } from "@/lib/plans";
import s from "./plans.module.css";

const FILTERS: [PlanFilter, string][] = [
  ["all", "전체"],
  ["done", "작성 완료"],
  ["work", "생성 중 · 실패"],
];

/** 사업계획서 목록 (FR-PLN-26, API_SPEC 9-0, TC-PLN-17) */
export function PlanList() {
  const [rows, setRows] = useState<PlanListRow[] | null>(null);
  const [error, setError] = useState(false);
  const [filter, setFilter] = useState<PlanFilter>("all");

  const load = useCallback(async () => {
    setError(false);
    try {
      setRows(await listMyPlans());
    } catch {
      setError(true);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    listMyPlans()
      .then((r) => !cancelled && setRows(r))
      .catch(() => !cancelled && setError(true));
    return () => {
      cancelled = true;
    };
  }, []);

  const head = (
    <PageHeader
      title="사업계획서"
      lead="이 브라우저의 익명 계정으로 만든 사업계획서입니다. 기업 · 공고 조합마다 1개씩 만들어지고, 열면 섹션마다 고른 버전으로 된 문서를 봅니다."
    />
  );
  if (error)
    return (
      <>
        {head}
        <ErrorState title="목록을 불러오지 못했습니다" onRetry={load} />
      </>
    );
  if (!rows)
    return (
      <>
        {head}
        <Loading />
      </>
    );
  if (!rows.length)
    return (
      <>
        {head}
        <EmptyState
          title="아직 생성한 계획서가 없습니다"
          actions={
            <ButtonLink variant="primary" href="/search">
              공고 찾으러 가기
            </ButtonLink>
          }
        >
          공고를 고르고 자격을 확인한 뒤 “사업계획서 생성”을 누르면 양식을 정하고 부족한 정보만 묻습니다.
        </EmptyState>
      </>
    );

  const shown = rows.filter((r) => matchesFilter(r, filter));
  return (
    <>
      {head}
      <div className={s.filters} role="group" aria-label="상태로 거르기">
        {FILTERS.map(([key, label]) => (
          <button key={key} type="button" className={s.tog} aria-pressed={filter === key} onClick={() => setFilter(key)}>
            {label} <span className="mono">{rows.filter((r) => matchesFilter(r, key)).length}</span>
          </button>
        ))}
      </div>
      <p className="note">
        <strong>{shown.length}건</strong> · 최근 수정순
      </p>
      {shown.length ? (
        <ul className={s.list} aria-label="사업계획서 목록">
          {shown.map((row) => (
            <PlanCard key={row.id} row={row} />
          ))}
        </ul>
      ) : (
        <EmptyState title="조건에 맞는 사업계획서가 없습니다" />
      )}
    </>
  );
}

function PlanCard({ row }: { row: PlanListRow }) {
  const stale = row.status === "done" ? staleReason(row) : null;
  return (
    <Card as="li" className={s.item}>
      <div className="row">
        <span className={s.tag}>{row.company?.name ?? "삭제된 기업"}</span>
        {row.announcement?.category_std && <span className="note">{row.announcement.category_std}</span>}
        <span className={s.grow} />
        {stale ? (
          <Badge tone="fix">{stale === "company" ? "기업 정보 바뀜" : "공고 변경"} · 다시 생성 권장</Badge>
        ) : (
          <StatusBadge kind="plan" value={row.status} />
        )}
      </div>
      <h2>
        <Link href={planHref(row)}>{row.announcement?.title ?? "삭제된 공고"}</Link>
      </h2>
      <div className={s.meta}>
        <span>양식: {templateLabel(row)}</span>
        <span>수정 {formatDate(row.updated_at)}</span>
      </div>
      <div className="row">
        {row.template_source === "default" && <span className="note">기본 양식 · 공고 요구와 다를 수 있음</span>}
        <span className={s.grow} />
        {row.status === "done" && (
          <ButtonLink size="sm" href={`/plans/${row.id}`} className={s.onTop}>
            평가·개선 화면
          </ButtonLink>
        )}
        <span className={`note ${s.onTop}`} aria-hidden="true">
          {row.status === "done" ? "문서 보기" : "진행 상황 보기"} →
        </span>
      </div>
    </Card>
  );
}
