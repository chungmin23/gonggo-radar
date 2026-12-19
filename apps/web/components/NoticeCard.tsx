import Link from "next/link";
import { Badge, DDay } from "@/components/ui";
import { SOURCE_LABEL } from "@/lib/analysis";
import { formatDate } from "@/lib/format";
import type { NoticeRow } from "@/lib/notices";
import s from "./NoticeCard.module.css";

export const noticeListClass = s.list;

/** 공고 목록 카드 1장 (prototype 01 검색 결과 카드). 제목 링크가 카드 전체를 덮어 공고 상세로 이동합니다. */
export function NoticeCard({ row }: { row: NoticeRow }) {
  const region = row.region?.length ? row.region.join(" · ") : "지역 정보 없음";
  const period = row.apply_period_text ?? (row.apply_end ? `~ ${formatDate(row.apply_end)}` : null);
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
        {row.source === "kstartup" ? (
          <>
            <Badge tone="gray">AI 분석 미지원</Badge>
            <span className="note">K-Startup은 첨부파일을 제공하지 않습니다</span>
          </>
        ) : (
          <span className="note">공고를 열면 AI 분석 결과를 보거나 분석을 요청할 수 있습니다</span>
        )}
      </div>
    </li>
  );
}
