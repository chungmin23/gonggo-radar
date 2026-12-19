"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError } from "@/lib/api";
import { analysisApi, isRunning, type AnalysisState } from "@/lib/analysis";

const POLL_MS = 2500;

/** 공고의 AI 분석 상태 (API_SPEC 5-2). 대기·진행 중이면 2.5초마다 다시 읽고, 요청도 여기서 한다. */
export function useAnalysisState(announcementId: number) {
  const [state, setState] = useState<AnalysisState | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [requesting, setRequesting] = useState(false);

  const load = useCallback(async () => {
    try {
      setState(await analysisApi.state(announcementId));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "NETWORK", "서버에 연결하지 못했습니다."));
    }
  }, [announcementId]);

  useEffect(() => {
    let cancelled = false;
    analysisApi
      .state(announcementId)
      .then((s) => !cancelled && setState(s))
      .catch((e) => !cancelled && setError(e instanceof ApiError ? e : new ApiError(0, "NETWORK", "")));
    return () => {
      cancelled = true;
    };
  }, [announcementId]);

  const running = isRunning(state?.state);
  useEffect(() => {
    if (!running) return;
    const timer = setTimeout(load, POLL_MS);
    return () => clearTimeout(timer);
  }, [running, state, load]);

  /** 분석 요청 (FR-ANA-01). force = "다시 분석" (FR-ANA-19) */
  const request = useCallback(
    async (force = false): Promise<{ joined: boolean } | ApiError> => {
      setRequesting(true);
      try {
        const res = await analysisApi.request(announcementId, force);
        await load();
        return { joined: Boolean(res.joined) };
      } catch (e) {
        const err = e instanceof ApiError ? e : new ApiError(0, "NETWORK", "서버에 연결하지 못했습니다.");
        await load();
        return err;
      } finally {
        setRequesting(false);
      }
    },
    [announcementId, load],
  );

  return { state, error, reload: load, request, requesting };
}
