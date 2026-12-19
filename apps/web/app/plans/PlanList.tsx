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
      lead="기업·공고 조합마다 1개씩 만들어지고, 열면 섹션마다 고친 버전을 볼 수 있어요."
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
        <Card className={s.emptyHero}>
          <span className={s.emptyArt} aria-hidden="true">
            <i />
            <i />
            <i />
            <i />
            <b>+</b>
          </span>
          <div className={s.emptyText}>
            <h2>아직 만든 사업계획서가 없어요</h2>
            <p>공고를 고르고 자격을 확인한 뒤 ‘사업계획서 만들기’를 누르면, 양식을 정하고 부족한 정보만 물어봐요.</p>
            <ButtonLink variant="primary" href="/search">
              공고 찾으러 가기
            </ButtonLink>
          </div>
        </Card>
        <ol className={s.howSteps}>
          {(
            [
              ["공고 고르기", "공고 검색이나 분석된 공고에서 신청할 공고를 골라요."],
              ["자격 확인", "고른 기업 기준 판정을 보고, 극복 불가면 연습용으로만 만들 수 있어요."],
              ["양식 · 정보 입력", "양식을 정하고 빠진 정보만 채우면 약 3분 만에 초안이 나와요."],
            ] as const
          ).map(([title, body], i) => (
            <li key={title}>
              <span>{i + 1}단계</span>
              <strong>{title}</strong>
              <p>{body}</p>
            </li>
          ))}
        </ol>
      </>
    );

  const shown = rows.filter((r) => matchesFilter(r, filter));
  return (
    <>
      {head}
      <div className="row" style={{ gap: 12 }}>
        <div className={s.filters} role="group" aria-label="상태로 거르기">
          {FILTERS.map(([key, label]) => (
            <button key={key} type="button" className={s.tog} aria-pressed={filter === key} onClick={() => setFilter(key)}>
              {label} <span className="mono">{rows.filter((r) => matchesFilter(r, key)).length}</span>
            </button>
          ))}
        </div>
        <span className={s.grow} />
        <ButtonLink size="sm" href="/search">
          + 공고에서 새로 만들기
        </ButtonLink>
      </div>
      <div className={s.cols}>
        <section className={s.main} aria-label="사업계획서 목록" style={{ gap: 12 }}>
          <p className="note" style={{ fontSize: 14 }}>
            <strong style={{ color: "var(--ink)" }}>{shown.length}건</strong> · 최근 수정순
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
        </section>
        <aside className={s.side} aria-label="안내">
          <Card>
            <h2 style={{ fontSize: 16 }}>새 계획서 만들기</h2>
            <p className="note" style={{ fontSize: 14 }}>
              분석된 공고를 열고 “사업계획서 생성”을 누르면 양식을 정하고 부족한 정보만 묻습니다. 같은 기업 · 공고 조합은 다시 생성하면 기존 계획서를
              대체합니다.
            </p>
            <ButtonLink size="sm" href="/search" style={{ alignSelf: "flex-start" }}>
              공고 보기
            </ButtonLink>
          </Card>
          <p className={s.fine}>계획서는 이 브라우저의 익명 계정 소유입니다. 다른 브라우저나 시크릿 창에서는 보이지 않습니다.</p>
        </aside>
      </div>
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
      <div className={`row ${s.foot}`}>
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
