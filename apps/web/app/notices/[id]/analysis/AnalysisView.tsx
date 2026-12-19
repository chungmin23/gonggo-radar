"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useSelectedCompany } from "@/components/CompanyContext";
import { Badge, Button, ButtonLink, Card, EmptyState, ErrorState, Loading, PageHeader, StatusBadge } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { statusOf } from "@/lib/status";
import {
  analysisApi,
  fetchNotice,
  PARSE_LABEL,
  SOURCE_LABEL,
  STEP_LABELS,
  type AnalysisJob,
  type AnalysisResult,
  type Notice,
} from "@/lib/analysis";
import { FailedBox, StepsBar, useRequestToast } from "../../AnalysisParts";
import s from "../../notices.module.css";
import { useAnalysisState } from "../../useAnalysisState";
import { Result } from "./Result";

/** 분석 진행·결과 화면 (FR-ANA-02·10·11·19, API_SPEC 6-2·6-3). */
export function AnalysisView({ id }: { id: number }) {
  const [notice, setNotice] = useState<Notice | null | undefined>(undefined);
  const { state, error, reload, request, requesting } = useAnalysisState(id);
  const notify = useRequestToast();
  const ask = async (force = false) => notify(await request(force));

  useEffect(() => {
    fetchNotice(id)
      .then(setNotice)
      .catch(() => setNotice(null));
  }, [id]);

  const crumb = (
    <nav className={s.crumb} aria-label="경로">
      <Link href="/analyzed">분석된 공고</Link> › <Link href={`/notices/${id}`}>공고 상세</Link> › 분석 결과
    </nav>
  );
  const head = notice ? (
    <div className="head">
      <div className={s.kicker}>
        <span className={`${s.src} ${notice.source === "kstartup" ? s.ks : ""}`}>{SOURCE_LABEL[notice.source]}</span>
        {state && (state.state === "done" ? <Badge tone="ok">✓ 분석 완료</Badge> : <StatusBadge kind="analysis" value={state.state} />)}
        <span>
          {[
            notice.category_std,
            `신청 ${
              notice.apply_start || notice.apply_end
                ? `${formatDate(notice.apply_start, "").slice(5)} ~ ${formatDate(notice.apply_end, "").slice(5)}`
                : (notice.apply_period_text ?? "원문 확인")
            }`,
            notice.ministry,
          ]
            .filter(Boolean)
            .join(" · ")}
        </span>
        <a href={notice.detail_url} target="_blank" rel="noopener noreferrer">
          원문 보기
        </a>
      </div>
      <PageHeader title={notice.title} />
    </div>
  ) : (
    <PageHeader title="공고 분석 결과" />
  );

  let body: React.ReactNode;
  if (error && !state) body = <ErrorState title="분석 상태를 불러오지 못했습니다" onRetry={reload} />;
  else if (!state) body = <Loading />;
  else if (state.state === "unsupported")
    body = (
      <EmptyState title="AI 분석 미지원" actions={<ButtonLink href={`/notices/${id}`}>공고 상세로</ButtonLink>}>
        기업마당과 연결되지 않은 K-Startup 공고는 첨부파일이 없어 AI가 읽을 수 없습니다.
      </EmptyState>
    );
  else if (state.state === "none")
    body = (
      <EmptyState
        title="아직 분석 전입니다"
        actions={
          <Button variant="primary" onClick={() => ask()} disabled={requesting}>
            AI 분석 요청
          </Button>
        }
      >
        첨부파일을 AI가 읽고 자격 조건 · 평가 기준 · 사업계획서 양식을 정리합니다.
      </EmptyState>
    );
  else if (state.state === "queued" || state.state === "running") body = <Progress jobId={state.job_id ?? null} step={state.step ?? null} />;
  else if (state.state === "failed") body = <FailedBox state={state} detailUrl={notice?.detail_url} onRetry={() => ask(true)} busy={requesting} />;
  else body = <ResultLoader id={state.analysis_target_id ?? id} stale={state.state === "stale"} onReanalyze={() => ask(true)} busy={requesting} />;

  return (
    <>
      {crumb}
      {head}
      {body}
      <p className={s.fine}>출처: 기업마당 (공공누리 제3유형). 원문은 변경하지 않고 링크로 제공하며, 분석 결과는 원문을 요약·구조화한 것입니다.</p>
    </>
  );
}

/** 진행: 단계 + 파일별 읽기 상태. 상태 훅이 2.5초마다 state를 다시 읽고, 여기서는 그때마다 작업 상세를 읽는다. */
function Progress({ jobId, step }: { jobId: number | null; step: AnalysisJob["step"] }) {
  const [job, setJob] = useState<AnalysisJob | null>(null);
  useEffect(() => {
    if (!jobId) return;
    let cancelled = false;
    analysisApi
      .job(jobId)
      .then((j) => !cancelled && setJob(j))
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [jobId, step]);

  const current = job?.step ?? step;
  return (
    <>
      <Card className={s.status} aria-label="분석 진행 상태" aria-live="polite">
        <div className={s.statusMain}>
          <span className={`${s.checkDot} ${s.run}`} aria-hidden="true" />
          <div>
            <strong>{current ? `${STEP_LABELS[current]} 중` : job?.queue_position ? `대기 ${job.queue_position}번째` : "차례를 기다리는 중"}</strong>
            <div className="note">약 1~2분 · 이 화면을 떠나도 분석은 계속됩니다</div>
          </div>
        </div>
        <StepsBar step={current} />
      </Card>
      {job && job.files.length > 0 && (
        <Card aria-labelledby="h-files">
          <h2 id="h-files">분석 대상 파일</h2>
          <ul className={s.fileList}>
            {job.files.map((f) => (
              <li key={f.file_id} className={f.parent_file_id ? s.child : undefined}>
                <span>{f.name}</span>
                <span className="note">{PARSE_LABEL[f.parse_status]}</span>
              </li>
            ))}
          </ul>
          <p className={s.fine}>같은 공고를 다른 사용자가 요청하면 이 작업에 합류합니다.</p>
        </Card>
      )}
    </>
  );
}

function ResultLoader({ id, stale, onReanalyze, busy }: { id: number; stale: boolean; onReanalyze: () => void; busy: boolean }) {
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const toError = (e: unknown) => (e instanceof ApiError ? e : new ApiError(0, "NETWORK", ""));
  useEffect(() => {
    let cancelled = false;
    analysisApi
      .result(id)
      .then((r) => !cancelled && setResult(r))
      .catch((e) => !cancelled && setError(toError(e)));
    return () => {
      cancelled = true;
    };
  }, [id]);
  const load = () => {
    setError(null);
    analysisApi.result(id).then(setResult).catch((e) => setError(toError(e)));
  };

  if (error) return <ErrorState title="분석 결과를 불러오지 못했습니다" onRetry={load} />;
  if (!result) return <Loading label="분석 결과 불러오는 중" />;
  return (
    <>
      {stale && (
        <Card tone="fix">
          <div className="row">
            <StatusBadge kind="analysis" value="stale" />
            <span className="note">분석한 뒤 공고 내용이 바뀌었습니다. 아래는 이전 결과입니다.</span>
          </div>
          <div className="row">
            <Button variant="primary" onClick={onReanalyze} disabled={busy}>
              다시 분석
            </Button>
          </div>
        </Card>
      )}
      <VerdictCard id={id} />
      <Result result={result} />
    </>
  );
}

/** 판정 요약: 헤더에서 고른 기업 기준 공고 결과 (코드 판정, API_SPEC 5-2 eligibility_overall). 근거는 자격 판정 화면에서. */
function VerdictCard({ id }: { id: number }) {
  const { selected } = useSelectedCompany();
  const [verdict, setVerdict] = useState<{ companyId: number; overall: string | null } | null>(null);
  useEffect(() => {
    if (!selected) return;
    let cancelled = false;
    const companyId = selected.id;
    analysisApi
      .state(id, companyId)
      .then((st) => !cancelled && setVerdict({ companyId, overall: st.eligibility_overall ?? null }))
      .catch(() => !cancelled && setVerdict({ companyId, overall: null }));
    return () => {
      cancelled = true;
    };
  }, [id, selected]);

  const name = selected?.name ?? "기업";
  const overall = verdict && verdict.companyId === selected?.id ? verdict.overall : undefined;
  const st = overall ? statusOf("eligibility", overall as "met") : null;
  const text: Record<string, string> = {
    met: "모든 조건을 충족해요. 계획서를 만들어 신청을 준비해 보세요.",
    remediable: "보완할 조건이 있어요. 기한 안에 준비하면 신청할 수 있어요.",
    unknown: "정보가 부족하거나 사람이 확인할 조건이 있어요. 판정 근거에서 확인해 보세요.",
    unmet: "극복할 수 없는 조건이 있어요. 계획서는 확인 후 연습용으로만 만들 수 있어요.",
  };
  return (
    <Card className={s.verdict} aria-label={`${name} 기준 판정 요약`}>
      <span className={`${s.verdictIcon} ${st ? s[st.tone] : s.gray}`} aria-hidden="true">
        {overall === "unmet" ? "✕" : overall === "met" ? "✓" : overall === "remediable" ? "!" : "?"}
      </span>
      <div className={s.verdictL}>
        <span className="note">{name} 기준 판정 · 가장 나쁜 조건 기준</span>
        {overall === undefined ? (
          <span className="note">판정 확인 중…</span>
        ) : st ? (
          <strong className={`${s.verdictText} ${s[`${st.tone}Text`]}`}>{st.label}</strong>
        ) : (
          <strong className={s.verdictText}>판정 없음</strong>
        )}
        <span className={s.verdictDesc}>{overall ? text[overall] : "자격 판정 화면에서 기업을 골라 다시 확인해 보세요."}</span>
      </div>
      <div className={s.verdictBtns}>
        <ButtonLink href={`/eligibility?announcement_id=${id}`}>판정 근거 자세히</ButtonLink>
        {selected && (
          <ButtonLink variant="primary" href={`/plans/new?announcement_id=${id}&company_id=${selected.id}`}>
            사업계획서 만들기
          </ButtonLink>
        )}
      </div>
    </Card>
  );
}
