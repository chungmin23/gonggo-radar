import Link from "next/link";
import { Badge, ButtonLink, DDay, StatusBadge } from "@/components/ui";
import { SOURCE_LABEL } from "@/lib/analysis";
import { formatDate } from "@/lib/format";
import type { NoticeRow } from "@/lib/notices";
import s from "./NoticeCard.module.css";

export const noticeListClass = s.list;

/** 카드 아래 줄에 쓰는 분석 상태. undefined면 아직 확인 중 */
export type CardAnalysis = { done: boolean; overall?: "met" | "remediable" | "unknown" | "unmet" | null };

type Props = {
  row: NoticeRow;
  analysis?: CardAnalysis;
  companyName?: string;
  onRequest?: () => void;
  requesting?: boolean;
};

/** 공고 목록 카드 1장 (prototype 01 검색 결과 카드). 제목 링크가 카드 전체를 덮어 공고 상세로 이동합니다. */
export function NoticeCard({ row, analysis, companyName, onRequest, requesting }: Props) {
  const region = row.region?.length ? row.region.join(" · ") : "지역 정보 없음";
  const period =
    row.apply_start || row.apply_end ? `${formatDate(row.apply_start, "")} ~ ${formatDate(row.apply_end, "")}`.trim() : row.apply_period_text;
  return (
    <li className={s.item}>
      <div className="row">
        <span className={`${s.src} ${row.source === "kstartup" ? s.ks : s.biz}`}>{SOURCE_LABEL[row.source]}</span>
        {row.category_std && <span className="note">{row.category_std}</span>}
        <span className={s.grow} />
        <DDay applyEnd={row.apply_end} noDateText={row.apply_period_text ?? undefined} />
      </div>
      <h2>
        <Link href={`/notices/${row.id}`}>{row.title}</Link>
      </h2>
      <div className={s.meta}>
        {period && <span>{period}</span>}
        {row.organization && <span>{row.organization}</span>}
        <span>{region}</span>
      </div>
      <div className={s.foot}>
        <Foot row={row} analysis={analysis} companyName={companyName} onRequest={onRequest} requesting={requesting} />
      </div>
    </li>
  );
}

function Foot({ row, analysis, companyName, onRequest, requesting }: Omit<Props, never>) {
  if (row.source === "kstartup")
    return (
      <>
        <Badge tone="gray">AI 분석 미지원</Badge>
        <span className="note">K-Startup은 첨부파일을 제공하지 않습니다</span>
      </>
    );
  if (!analysis) return <span className="note">분석 상태 확인 중…</span>;
  if (analysis.done)
    return (
      <>
        <Badge tone="ok">✓ 분석 완료</Badge>
        {analysis.overall && companyName ? (
          <StatusBadge kind="eligibility" value={analysis.overall} prefix={companyName} />
        ) : (
          <span className="note">다른 사용자도 이 결과를 다시 씁니다</span>
        )}
        <span className={s.grow} />
        <ButtonLink size="sm" href={`/notices/${row.id}/analysis`} className={s.onTop}>
          분석 결과 보기
        </ButtonLink>
      </>
    );
  return (
    <>
      <Badge tone="gray">분석 전</Badge>
      <span className="note">첨부파일을 AI가 읽고 자격 조건 · 평가 기준 · 양식을 정리합니다 · 약 1~2분</span>
      <span className={s.grow} />
      {onRequest && (
        <button type="button" className={`${s.dark} ${s.onTop}`} onClick={onRequest} disabled={requesting}>
          {requesting ? "요청 중…" : "AI 분석 요청"}
        </button>
      )}
    </>
  );
}
