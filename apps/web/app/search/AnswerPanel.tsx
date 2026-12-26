import Link from "next/link";
import { Badge, DDay } from "@/components/ui";
import { answerView, type AnswerResponse } from "@/lib/search";
import s from "./search.module.css";

/** 프롬프트 검색 답변 (API_SPEC 4-3, FR-SRC-12). 답·이유는 AI 문장이라 원문 인용과 함께 보여 줍니다. 인용은 코드가 원문에서 확인한 것만 옵니다 */
export function AnswerPanel({ res }: { res: AnswerResponse }) {
  const view = answerView(res);
  const keywords = res.interpreted?.keywords ?? [];
  return (
    <section className={s.answer} aria-label="AI 답변">
      {keywords.length > 0 && (
        <p className={s.chips}>
          <span className="note">이렇게 찾았어요</span>
          {keywords.map((k) => (
            <span key={k} className={s.chip}>
              {k}
            </span>
          ))}
          {res.interpreted?.fallback && <span className="note">(질문 해석 없이 단어로)</span>}
        </p>
      )}
      <div className={s.answerBox}>
        <h2>✧ AI 답변</h2>
        {view.kind === "no_answer" ? (
          <p>{view.timeout ? "답을 쓰는 데 시간이 너무 걸려 멈췄어요." : "답을 만들지 못했어요."} 아래 검색 결과를 확인해 주세요.</p>
        ) : (
          <>
            {view.text && <p className={s.answerText}>{view.text}</p>}
            {/* 답 문장이 이미 없다고 말하면 이유는 겹쳐서 뺍니다 */}
            {view.kind === "not_found" && (
              <p>
                <Badge tone="gray">맞는 공고 없음</Badge>
              </p>
            )}
            {view.kind === "not_found" && !view.text && view.reason && <p>{view.reason}</p>}
          </>
        )}
        <p className={s.fine}>AI가 쓴 문장이에요. 인용은 원문에 있는지 확인했어요. 신청 자격은 공고 분석·자격 판정에서 확인하세요.</p>
      </div>
      {res.recommendations.length > 0 && (
        <ol className={s.recs} aria-label="추천 공고">
          {res.recommendations.map((r) => (
            <li key={r.announcement_id} className={s.rec}>
              <div className={s.recHead}>
                <b className={s.rank}>{r.rank}</b>
                <Link href={`/notices/${r.announcement_id}`}>{r.title}</Link>
                <DDay applyEnd={r.apply_end} noDateText={r.apply_period_text?.includes("상시") ? "상시" : "미정"} />
                {!r.grounded && <Badge tone="unk">근거 부족</Badge>}
              </div>
              <p>{r.reason}</p>
              {r.citations.map((c) => (
                <blockquote key={c.ref} className={s.quote}>
                  “{c.quote}” <small>원문 {c.ref}</small>
                </blockquote>
              ))}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
