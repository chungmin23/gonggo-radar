"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useSelectedCompany } from "@/components/CompanyContext";
import { Badge, Button, ButtonAnchor, ButtonLink, Card, EmptyState, ErrorState, Loading, PageHeader, StatusBadge } from "@/components/ui";
import { analysisApi, fetchNotice, SOURCE_LABEL, STEP_LABELS, type AnalysisResult, type Notice } from "@/lib/analysis";
import { dDay, formatDate } from "@/lib/format";
import { statusOf } from "@/lib/status";

type BasicInfo = NonNullable<NonNullable<AnalysisResult["basic"]>["value"]>;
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
      <Link href="/search">공고 검색</Link> › 공고 상세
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

  return <DetailBody notice={notice} crumb={crumb} />;
}

/** "12.12 ~ 12.21" (리디자인 상세는 연도를 빼고 짧게, 연도가 다르면 붙임) */
function shortPeriod(n: Notice): string {
  if (!n.apply_start && !n.apply_end) return n.apply_period_text ?? "원문 확인";
  const sameYear = n.apply_start?.slice(0, 4) === n.apply_end?.slice(0, 4);
  const fmt = (d: string | null) => (d ? (sameYear ? formatDate(d).slice(5) : formatDate(d)) : "");
  return `${fmt(n.apply_start)} ~ ${fmt(n.apply_end)}`.trim();
}

/** 공고 상세 본문 (리디자인 6쪽): 머리 · 요약 칸 4개 · 왼쪽 원문 정보 · 오른쪽 AI 분석 */
function DetailBody({ notice, crumb }: { notice: Notice; crumb: React.ReactNode }) {
  const analysis = useAnalysisState(notice.id);
  const { state } = analysis;
  const [basic, setBasic] = useState<BasicInfo | null>(null);
  const targetId = state?.analysis_target_id ?? notice.id;
  const analyzed = state?.state === "done" || state?.state === "stale";

  // 분석이 끝난 공고만 지원 금액·지원 대상 같은 요약을 분석 결과에서 가져옵니다
  useEffect(() => {
    if (!analyzed) return;
    let cancelled = false;
    analysisApi
      .result(targetId)
      .then((r) => !cancelled && setBasic(r.basic?.value ?? null))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [analyzed, targetId]);

  const d = dDay(notice.apply_end);
  return (
    <>
      {crumb}
      <div className="head">
        <div className={s.kicker}>
          <span className={`${s.srcPill} ${notice.source === "kstartup" ? s.ks : ""}`}>{SOURCE_LABEL[notice.source]}</span>
          <span>
            {[notice.category, notice.category_std].filter(Boolean).join(" · ")} · 등록 {formatDate(notice.first_seen_at.slice(0, 10))}
          </span>
          {notice.duplicate_of && <span>· 다른 출처에도 게시됨</span>}
        </div>
        <div id="notice-title">
          <PageHeader title={notice.title} />
        </div>
      </div>

      <dl className={s.stats}>
        <div>
          <dt>신청 기간</dt>
          <dd>{shortPeriod(notice)}</dd>
          {d.days !== null && d.days >= 0 && <span className={`${s.ddayPill} ${d.days <= 7 ? s.hot : ""}`}>마감 {d.label}</span>}
        </div>
        <div>
          <dt>지원 금액</dt>
          <dd className={s.pre}>{basic?.amount ?? (analyzed ? "공고문 확인" : "AI 분석 후 표시")}</dd>
        </div>
        <div>
          <dt>소관 부처·지자체</dt>
          <dd>{notice.ministry ?? "—"}</dd>
        </div>
        <div>
          <dt>사업 수행기관</dt>
          <dd>{notice.organization ?? "—"}</dd>
        </div>
      </dl>

      <div className={s.cols}>
        <div className={s.main}>
          <Card as="article" aria-labelledby="notice-title">
            <h2>사업 개요</h2>
            <p className={`${s.overview} ${s.pre}`}>{notice.summary ?? "원문에서 확인해 주세요."}</p>
            {(notice.target || basic?.support_content) && (
              <dl className={s.facts}>
                {notice.target && (
                  <div>
                    <dt>지원 대상</dt>
                    <dd className={s.pre}>{notice.target}</dd>
                  </div>
                )}
                {basic?.support_content && (
                  <div>
                    <dt>지원 내용</dt>
                    <dd className={s.pre}>{basic.support_content}</dd>
                  </div>
                )}
              </dl>
            )}
          </Card>
          <Card>
            <div className={s.twoCol}>
              <section>
                <h2>신청 방법</h2>
                <p className={s.pre}>{notice.apply_method ?? "원문에서 확인해 주세요."}</p>
                {notice.apply_url && (
                  <ButtonAnchor size="sm" variant="primary" href={notice.apply_url} style={{ alignSelf: "flex-start" }}>
                    온라인신청 바로가기
                  </ButtonAnchor>
                )}
              </section>
              <section>
                <h2>문의처</h2>
                <p className={s.pre}>{notice.contact ?? "—"}</p>
              </section>
            </div>
          </Card>
          <Card>
            <h2>첨부파일 {notice.announcement_files.length || ""}</h2>
            {notice.announcement_files.length ? (
              <ul className={s.files}>
                {notice.announcement_files.map((f) => (
                  <li key={f.id}>
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                      <path d="M7 3h7l4 4v14H7zM14 3v4h4" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
                    </svg>
                    <span className={`${s.tag} ${f.kind === "notice" ? s.tagAcc : ""}`}>{f.kind === "notice" ? "공고문" : "첨부"}</span>
                    <span className={s.fname}>{f.name}</span>
                    <a href={notice.detail_url} target="_blank" rel="noopener noreferrer">
                      원문에서 보기
                    </a>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="note">첨부 미제공 (K-Startup)</p>
            )}
          </Card>
        </div>
        <aside className={s.side} aria-label="AI 분석">
          <AnalysisCard notice={notice} analysis={analysis} />
          <p className={s.fine}>
            출처: {notice.source === "bizinfo" ? "기업마당(공공누리 제3유형 · 출처 표시, 변경 금지)" : "K-Startup"}. 공고 내용은 원문 그대로 보여 주며, 최신
            정보는{" "}
            <a href={notice.detail_url} target="_blank" rel="noopener noreferrer">
              기관 사이트 원문
            </a>
            에서 확인하세요.
          </p>
        </aside>
      </div>
    </>
  );
}

/** AI 분석 칸 (API_SPEC 5-2 state별 화면). 분석이 끝났으면 고른 기업 판정을 함께 보여 줍니다. */
function AnalysisCard({ notice, analysis }: { notice: Notice; analysis: ReturnType<typeof useAnalysisState> }) {
  const { state, error, reload, request, requesting } = analysis;
  const notify = useRequestToast();
  const ask = async (force = false) => notify(await request(force));
  const resultHref = `/notices/${notice.id}/analysis`;
  const targetId = state?.analysis_target_id ?? notice.id;

  if (error && !state) return <ErrorState title="AI 분석 상태를 불러오지 못했습니다" onRetry={reload} />;
  if (!state) return <Loading label="AI 분석 상태 확인 중" />;

  let body: React.ReactNode;
  switch (state.state) {
    case "unsupported":
      body = (
        <>
          <StatusBadge kind="analysis" value="unsupported" />
          <p className="note">기업마당과 연결되지 않은 K-Startup 공고는 첨부파일이 없어 AI가 읽을 수 없습니다. 원문에서 확인해 주세요.</p>
          <ButtonAnchor href={notice.detail_url}>원문 보기</ButtonAnchor>
        </>
      );
      break;
    case "none":
      body = (
        <>
          <Badge tone="gray">AI 분석 전</Badge>
          <p className={s.cardText}>
            첨부 {notice.announcement_files.length}개를 AI가 읽고 자격 조건 · 평가 기준 · 사업계획서 양식을 정리합니다. 약 1~2분 걸려요.
          </p>
          <button type="button" className={s.darkBtn} onClick={() => ask()} disabled={requesting}>
            {requesting ? "요청 중…" : "AI 분석 요청"}
          </button>
        </>
      );
      break;
    case "queued":
    case "running":
      body = (
        <>
          <div className="row" aria-live="polite">
            <StatusBadge kind="analysis" value="running" />
            <span className="note">{state.step ? `${STEP_LABELS[state.step]} 중` : "차례를 기다리는 중"}</span>
          </div>
          <StepsBar step={state.step} />
          <p className="note">이 화면을 떠나도 분석은 계속됩니다.</p>
          <ButtonLink href={resultHref}>진행 화면 보기</ButtonLink>
        </>
      );
      break;
    case "failed":
      body = <FailedBox state={state} detailUrl={notice.detail_url} onRetry={() => ask(true)} busy={requesting} />;
      break;
    default:
      body = (
        <>
          {state.state === "stale" ? <StatusBadge kind="analysis" value="stale" /> : <Badge tone="ok">✓ AI 분석 완료</Badge>}
          {state.analyzed_at && (
            <p className="note">
              {formatDate(state.analyzed_at)} 분석 · {state.state === "stale" ? "공고가 바뀌어 이전 결과는 참고용이에요" : "모든 사용자가 이 결과를 같이 써요"}
            </p>
          )}
          <CompanyVerdict announcementId={targetId} />
          <ButtonLink variant="primary" href={resultHref}>
            {state.state === "stale" ? "이전 분석 결과 보기" : "분석 결과 보기"}
          </ButtonLink>
          <ButtonLink href={`/eligibility?announcement_id=${targetId}`}>자격 판정 자세히</ButtonLink>
          {state.state === "stale" && (
            <Button variant="ghost" onClick={() => ask(true)} disabled={requesting}>
              다시 분석
            </Button>
          )}
        </>
      );
  }
  return (
    <Card className={s.aiCard}>
      {body}
      {state.analysis_target_id && state.analysis_target_id !== notice.id && <p className="note">연결된 기업마당 공고 기준으로 분석합니다.</p>}
    </Card>
  );
}

/** 고른 기업 기준 판정 상자 (코드 판정, API_SPEC 5-2 eligibility_overall) */
function CompanyVerdict({ announcementId }: { announcementId: number }) {
  const { selected } = useSelectedCompany();
  const [verdict, setVerdict] = useState<{ companyId: number; overall: string | null } | null>(null);
  useEffect(() => {
    if (!selected) return;
    let cancelled = false;
    const companyId = selected.id;
    analysisApi
      .state(announcementId, companyId)
      .then((st) => !cancelled && setVerdict({ companyId, overall: st.eligibility_overall ?? null }))
      .catch(() => !cancelled && setVerdict({ companyId, overall: null }));
    return () => {
      cancelled = true;
    };
  }, [announcementId, selected]);
  if (!selected) return null;
  const overall = verdict && verdict.companyId === selected.id ? verdict.overall : undefined;
  const st = overall ? statusOf("eligibility", overall as "met") : null;
  return (
    <div className={`${s.verdictBox} ${st ? s[st.tone] : ""}`}>
      <span className={s.verdictLabel}>{selected.name} 기준 판정</span>
      <strong>{overall === undefined ? "확인 중…" : (st?.label ?? "판정 없음")}</strong>
    </div>
  );
}
