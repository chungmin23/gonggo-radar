import Link from "next/link";
import { Card, DDay } from "@/components/ui";
import { SOURCE_LABEL } from "@/lib/analysis";
import { formatDate } from "@/lib/format";
import type { NoticeRow } from "@/lib/notices";
import s from "./NoticeCard.module.css";

export const noticeListClass = s.list;

/** 공고 목록 카드 1장. 제목 링크가 카드 전체를 덮어 공고 상세로 이동합니다. */
export function NoticeCard({ row }: { row: NoticeRow }) {
  const region = row.region?.length ? row.region.join(" · ") : "지역 정보 없음";
  return (
    <Card as="li" className={s.item}>
      <div className="row">
        <span className={s.tag}>{SOURCE_LABEL[row.source]}</span>
        {row.category_std && <span className="note">{row.category_std}</span>}
        <span className={s.grow} />
        <DDay applyEnd={row.apply_end} noDateText={row.apply_period_text ?? undefined} />
      </div>
      <h2>
        <Link href={`/notices/${row.id}`}>{row.title}</Link>
      </h2>
      <div className={s.meta}>
        {row.organization && <span>{row.organization}</span>}
        <span>{region}</span>
        {row.apply_end && <span>마감 {formatDate(row.apply_end)}</span>}
        {row.source === "kstartup" && <span>AI 분석 미지원 (첨부 없음)</span>}
      </div>
    </Card>
  );
}
