"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, ButtonAnchor, ButtonLink, Card, DDay, EmptyState, ErrorState, Loading, PageHeader, StatusBadge } from "@/components/ui";
import { fetchNotice, SOURCE_LABEL, STEP_LABELS, type Notice } from "@/lib/analysis";
import { formatDate } from "@/lib/format";
import { FailedBox, StepsBar, useRequestToast } from "../AnalysisParts";
import s from "../notices.module.css";
import { useAnalysisState } from "../useAnalysisState";

/** 공고 상세 (API_SPEC 5-1·5-2, FR-ANA-01·02·12·19). 원문 정보 + AI 분석 칸. */
export function NoticeDetail({ id }: { id: number }) {
  const [notice, setNotice] = useState<Notice | null | undefined>(undefined);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetchNotice(id)
      .then((n) => !cancelled && setNotice(n))
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, [id]);
  const load = useCallback(() => {
    setFailed(false);
    fetchNotice(id)
      .then(setNotice)
      .catch(() => setFailed(true));
  }, [id]);

  const crumb = (
    <nav className={s.crumb} aria-label="경로">
      <Link href="/search">공고 검색</Link> / 공고 상세
    </nav>
  );
  if (failed)
    return (
      <>
        {crumb}
        <ErrorState title="공고를 불러오지 못했습니다" onRetry={load} />
      </>
    );
  if (notice === undefined)
    return (
      <>
        {crumb}
        <Loading />
      </>
    );
  if (notice === null)
    return (
      <>
        {crumb}
        <PageHeader title="공고를 찾을 수 없습니다" />
        <EmptyState title="없는 공고입니다" actions={<ButtonLink href="/search">공고 검색으로</ButtonLink>}>
          주소가 바뀌었거나 삭제된 공고입니다.
        </EmptyState>
      </>
    );

  const period = notice.apply_start || notice.apply_end
    ? `${formatDate(notice.apply_start, "")} ~ ${formatDate(notice.apply_end, "")}`.trim()
    : notice.apply_period_text ?? "원문 확인";
  return (
    <>
      {crumb}
      <Card as="article" className={s.detail} aria-labelledby="notice-title">
        <div className={s.dHead}>
          <div className="head" style={{ minWidth: 0 }}>
            <span className={s.dCat}>{[notice.category, notice.category_std].filter(Boolean).join(" · ")}</span>
            <PageHeaderInline title={notice.title} />
          </div>
          <span className={`${s.src} ${notice.source === "kstartup" ? s.ks : ""}`}>{SOURCE_LABEL[notice.source]}</span>
        </div>
        <div className={s.dPosted}>
          <span>등록 {formatDate(notice.first_seen_at.slice(0, 10))}</span>
          {notice.duplicate_of && <span>다른 출처에도 게시됨</span>}
        </div>
        <dl className={s.rows}>
          <Row label="소관부처·지자체">{notice.ministry ?? "—"}</Row>
          <Row label="사업수행기관">{notice.organization ?? "—"}</Row>
          <Row label="신청기간">
            {period} <DDay applyEnd={notice.apply_end} noDateText="" />
          </Row>
          <Row label="사업개요">
            <span className={s.pre}>{notice.summary ?? "—"}</span>
          </Row>
          <Row label="사업신청 방법">{notice.apply_method ?? "—"}</Row>
          {notice.apply_url && (
            <Row label="사업신청 사이트">
              <ButtonAnchor className={s.apply} href={notice.apply_url}>
                온라인신청 바로가기
              </ButtonAnchor>
            </Row>
          )}
          <Row label="문의처">{notice.contact ?? "—"}</Row>
          <Row label="첨부파일">
            {notice.announcement_files.length ? (
              <ul className={s.files}>
                {notice.announcement_files.map((f) => (
                  <li key={f.id}>
                    <span className={s.tag}>{f.kind === "notice" ? "공고문" : "첨부"}</span>
                    <span className={s.fname}>{f.name}</span>
                    <a href={notice.detail_url} target="_blank" rel="noopener noreferrer">
                      원문에서 보기
                    </a>
                  </li>
                ))}
              </ul>
            ) : (
              <span className="note">첨부 미제공</span>
            )}
          </Row>
        </dl>
      </Card>
      <AnalysisCard notice={notice} />
      <p className={s.fine}>
        출처: {notice.source === "bizinfo" ? "기업마당 (공공누리 제3유형 · 출처 표시, 변경 금지)" : "K-Startup"}. 공고 내용은 원문 그대로
        보여 주며, 최신 정보는 <a href={notice.detail_url} target="_blank" rel="noopener noreferrer">기관 사이트 원문</a>에서 확인하세요.
      </p>
    </>
  );
}

function PageHeaderInline({ title }: { title: string }) {
  // PageHeader와 같은 포커스 동작. id는 article의 aria-labelledby 대상
  return (
    <div id="notice-title">
      <PageHeader title={title} />
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** AI 분석 칸 (API_SPEC 5-2 state별 화면). */
function AnalysisCard({ notice }: { notice: Notice }) {
  const { state, error, reload, request, requesting } = useAnalysisState(notice.id);
  const notify = useRequestToast();
  const ask = async (force = false) => notify(await request(force));
  const resultHref = `/notices/${notice.id}/analysis`;

  if (error && !state) return <ErrorState title="AI 분석 상태를 불러오지 못했습니다" onRetry={reload} />;
  if (!state) return <Loading label="AI 분석 상태 확인 중" />;

  let body: React.ReactNode;
  switch (state.state) {
    case "unsupported":
      body = (
        <div className="row">
          <StatusBadge kind="analysis" value="unsupported" />
          <span className="note">기업마당과 연결되지 않은 K-Startup 공고는 첨부파일이 없어 AI가 읽을 수 없습니다. 원문에서 확인해 주세요.</span>
        </div>
      );
      break;
    case "none":
      body = (
        <div className="row">
          <div className={s.grow}>
            <strong>아직 분석 전입니다</strong>
            <p className="note">
              첨부 {notice.announcement_files.length}개를 AI가 읽고 자격 조건 · 평가 기준 · 사업계획서 양식을 정리합니다. 약 1~2분 걸립니다.
            </p>
          </div>
          <Button variant="primary" onClick={() => ask()} disabled={requesting}>
            AI 분석 요청
          </Button>
        </div>
      );
      break;
    case "queued":
    case "running":
      body = (
        <>
          <div className="row" aria-live="polite">
            <StatusBadge kind="analysis" value="running" />
            <span>{state.step ? `${STEP_LABELS[state.step]} 중` : "차례를 기다리는 중"}</span>
            <span className={s.grow} />
            <ButtonLink size="sm" href={resultHref}>
              진행 화면 보기
            </ButtonLink>
          </div>
          <StepsBar step={state.step} />
          <p className="note">이 화면을 떠나도 분석은 계속됩니다. 같은 공고를 다른 사용자가 요청하면 이 작업에 합류합니다.</p>
        </>
      );
      break;
    case "failed":
      body = <FailedBox state={state} detailUrl={notice.detail_url} onRetry={() => ask(true)} busy={requesting} />;
      break;
    case "stale":
      body = (
        <>
          <div className="row">
            <StatusBadge kind="analysis" value="stale" />
            <span className="note">분석한 뒤 공고 내용이 바뀌었습니다. 이전 결과는 참고용입니다.</span>
          </div>
          <div className="row">
            <ButtonLink href={resultHref}>이전 분석 결과 보기</ButtonLink>
            <Button variant="primary" onClick={() => ask(true)} disabled={requesting}>
              다시 분석
            </Button>
          </div>
        </>
      );
      break;
    default:
      body = (
        <>
          <div className="row">
            <StatusBadge kind="analysis" value="done" />
            {state.analyzed_at && <span className="note">{formatDate(state.analyzed_at)} 분석 · 모든 사용자가 이 결과를 같이 씁니다</span>}
          </div>
          <div className="row">
            <ButtonLink variant="primary" href={resultHref}>
              분석 결과 보기
            </ButtonLink>
            <ButtonLink href={`/eligibility?announcement_id=${state.analysis_target_id ?? notice.id}`}>자격 판정</ButtonLink>
          </div>
        </>
      );
  }
  return (
    <Card aria-label="AI 분석">
      {body}
      {state.analysis_target_id && state.analysis_target_id !== notice.id && (
        <Badge tone="gray">연결된 기업마당 공고 기준으로 분석합니다</Badge>
      )}
    </Card>
  );
}
