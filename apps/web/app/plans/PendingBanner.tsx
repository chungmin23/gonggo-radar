"use client";

import { useState } from "react";
import { Button, ButtonLink, useToast } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { adoptAll, pendingCandidates, type PlanDetail } from "@/lib/plans";
import s from "./plans.module.css";

/**
 * 채택을 기다리는 AI 개선본 안내 (FR-PLN-10). 결정은 사용자가 하되, 비교 화면을 건너뛰어도
 * 개선본이 있다는 것을 놓치지 않게 평가·개선 화면과 문서 보기에 함께 보여 줍니다.
 */
export function PendingBanner({
  plan,
  reload,
  compareHref,
  kept,
}: {
  plan: PlanDetail;
  reload: () => Promise<void>;
  compareHref?: string;
  /** 이 화면에서 '지금 버전 유지'를 고른 개선본 (`key:version`) */
  kept?: ReadonlySet<string>;
}) {
  const toast = useToast();
  const [adopting, setAdopting] = useState(false);
  const pending = pendingCandidates(plan.sections, kept);
  if (!pending.length) return null;

  async function adopt() {
    setAdopting(true);
    try {
      await adoptAll(plan.plan_id, pending);
      toast(`AI 개선본 ${pending.length}개를 계획서에 씁니다`);
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "바꾸지 못했습니다");
    } finally {
      setAdopting(false);
      await reload(); // 일부만 바뀌었어도 지금 상태를 보여 줌
    }
  }

  return (
    <div className={`${s.warn} ${s.warnFix} ${s.noPrint}`} role="note">
      <strong>AI 개선본 {pending.length}개가 아직 결과물에 들어가지 않았어요</strong>
      <span>고르지 않은 섹션은 처음 작성본으로 문서·DOCX가 만들어집니다 · {pending.map((p) => p.title).join(", ")}</span>
      <div className="row">
        <Button variant="primary" size="sm" onClick={adopt} disabled={adopting || plan.status !== "done"}>
          {adopting ? "바꾸는 중…" : "개선본 모두 쓰기"}
        </Button>
        {compareHref && (
          <ButtonLink size="sm" href={compareHref}>
            섹션별로 비교하기
          </ButtonLink>
        )}
      </div>
    </div>
  );
}
