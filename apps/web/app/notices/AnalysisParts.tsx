"use client";

import { Button, ButtonAnchor, ErrorState, useToast } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { ERROR_TEXT, STEP_LABELS, type AnalysisState, type JobStep } from "@/lib/analysis";
import s from "./notices.module.css";

const ORDER = Object.keys(STEP_LABELS) as JobStep[];

/** 진행 단계 7개. 지금 단계는 강조, 지난 단계는 완료 표시 (FR-ANA-02). */
export function StepsBar({ step, done = false }: { step: JobStep | null | undefined; done?: boolean }) {
  const at = step ? ORDER.indexOf(step) : -1;
  return (
    <ol className={s.steps} aria-label="분석 단계">
      {ORDER.map((k, i) => {
        const past = done || i < at;
        const cls = past ? s.done : i === at ? s.now : undefined;
        // prototype처럼 단계 사이에 잇는 선(완료 구간은 초록)
        return [
          i > 0 && <li key={`${k}-bar`} className={`${s.bar} ${past || (i === at && !done) ? s.done : ""}`} aria-hidden="true" />,
          <li key={k} className={`${s.step} ${cls ?? ""}`} aria-current={i === at && !done ? "step" : undefined}>
            {i + 1} {STEP_LABELS[k]}
          </li>,
        ];
      })}
    </ol>
  );
}

/** 실패: 사유 + 원문 링크 + 다시 요청 (FR-ANA-11). */
export function FailedBox({
  state,
  detailUrl,
  onRetry,
  busy,
}: {
  state: Pick<AnalysisState, "error_code" | "error">;
  detailUrl: string | null | undefined;
  onRetry: () => void;
  busy: boolean;
}) {
  const reason = (state.error_code && ERROR_TEXT[state.error_code]) || state.error || "분석에 실패했습니다.";
  return (
    <ErrorState
      title="분석에 실패했습니다"
      actions={
        <>
          <Button variant="primary" onClick={onRetry} disabled={busy}>
            다시 분석 요청
          </Button>
          {detailUrl && <ButtonAnchor href={detailUrl}>원문에서 직접 보기</ButtonAnchor>}
        </>
      }
    >
      {reason} 지정 양식이 있을 수 있어 기본 양식을 자동으로 쓰지 않습니다.
    </ErrorState>
  );
}

/** 요청 결과를 토스트로 알린다. 합류면 "이미 분석 중인 작업에 합류". */
export function useRequestToast() {
  const toast = useToast();
  return (result: { joined: boolean } | ApiError) => {
    if (result instanceof ApiError) {
      toast(result.code === "ANALYSIS_NOT_SUPPORTED" ? "이 공고는 AI 분석을 지원하지 않습니다." : `분석을 요청하지 못했습니다. ${result.message}`);
    } else {
      toast(result.joined ? "이미 분석 중인 작업에 합류했습니다." : "분석을 요청했습니다. 약 1~2분 걸립니다.");
    }
  };
}
