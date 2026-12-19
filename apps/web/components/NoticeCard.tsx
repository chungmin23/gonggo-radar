import Link from "next/link";
import { Badge, ButtonAnchor, ButtonLink, DDayBox, StatusBadge } from "@/components/ui";
import { SOURCE_LABEL } from "@/lib/analysis";
import type { NoticeRow } from "@/lib/notices";
import s from "./NoticeCard.module.css";

export const noticeListClass = s.list;

/** 카드 오른쪽에 쓰는 분석 상태. undefined면 아직 확인 중 */
export type CardAnalysis = { done: boolean; overall?: "met" | "remediable" | "unknown" | "unmet" | null };

type Props = {
  row: NoticeRow;
  analysis?: CardAnalysis;
  companyName?: string;
  onRequest?: () => void;
  requesting?: boolean;
};

/** "12.08 ~ 12.20" (리디자인 카드는 연도를 빼고 짧게) */
const shortDate = (d: string | null) => (d ? d.slice(5, 10).replace("-", ".") : "");

/** 공고 목록 카드 1장 (리디자인 3쪽): 왼쪽 마감 상자 · 가운데 공고 · 오른쪽 상태와 버튼. 제목 링크가 카드 전체를 덮어 공고 상세로 이동합니다. */
export function NoticeCard({ row, analysis, companyName, onRequest, requesting }: Props) {
  const period = row.apply_start || row.apply_end ? `${shortDate(row.apply_start)} ~ ${shortDate(row.apply_end)}`.trim() : row.apply_period_text;
  const where = row.region?.length ? row.region.join(" · ") : null;
  return (
    <li className={s.item}>
      <DDayBox applyEnd={row.apply_end} periodText={row.apply_period_text} />
      <div className={s.body}>
        <div className={s.kicker}>
          <span className={row.source === "kstartup" ? s.ks : s.biz}>{SOURCE_LABEL[row.source]}</span>
          {[row.category_std, where].filter(Boolean).map((v) => (
            <span key={v}> · {v}</span>
          ))}
        </div>
        <h2>
          <Link href={`/notices/${row.id}`}>{row.title}</Link>
        </h2>
        <div className={s.meta}>{[period, row.organization].filter(Boolean).join(" · ")}</div>
      </div>
      <div className={s.side}>
        <Side row={row} analysis={analysis} companyName={companyName} onRequest={onRequest} requesting={requesting} />
      </div>
    </li>
  );
}

function Side({ row, analysis, companyName, onRequest, requesting }: Props) {
  if (row.source === "kstartup")
    return (
      <>
        <Badge tone="gray">첨부 미제공</Badge>
        {row.detail_url && (
          <ButtonAnchor size="sm" href={row.detail_url} className={s.onTop}>
            원문 보기
          </ButtonAnchor>
        )}
      </>
    );
  if (!analysis) return <span className="note">확인 중…</span>;
  if (analysis.done)
    return (
      <>
        {analysis.overall && companyName ? <StatusBadge kind="eligibility" value={analysis.overall} /> : <Badge tone="ok">✓ 분석 완료</Badge>}
        <ButtonLink size="sm" href={`/notices/${row.id}/analysis`} className={s.onTop}>
          분석 결과
        </ButtonLink>
      </>
    );
  return (
    <>
      <Badge tone="gray">AI 분석 전</Badge>
      {onRequest && (
        <button type="button" className={`${s.dark} ${s.onTop}`} onClick={onRequest} disabled={requesting}>
          {requesting ? "요청 중…" : "AI 분석 요청"}
        </button>
      )}
    </>
  );
}
