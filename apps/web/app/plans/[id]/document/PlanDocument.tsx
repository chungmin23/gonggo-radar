"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Button, ButtonLink, Card, ErrorState, Loading, PageHeader, useToast } from "@/components/ui";
import { formatDate, formatManwon } from "@/lib/format";
import { bodyBlocks, budgetItems, charCount, fullText, getPlanMeta, loadKept, planApi, planTemplateText, type BudgetItem, type PlanDetail, type PlanMeta } from "@/lib/plans";
import { CopyButton } from "../../CopyButton";
import { PendingBanner } from "../../PendingBanner";
import s from "../../plans.module.css";
import { useExport } from "../../useExport";

/** 문서 보기: 채택 버전만으로 만든 제출용 화면. 점수·비교·편집은 넣지 않습니다 (FR-PLN-23·25, TC-PLN-14·16). */
export function PlanDocument({ planId }: { planId: number }) {
  const toast = useToast();
  const { copy, downloadDocx, downloading } = useExport(planId);
  const [plan, setPlan] = useState<PlanDetail | null>(null);
  const [meta, setMeta] = useState<PlanMeta | null>(null);
  const [error, setError] = useState(false);

  const fetchAll = useCallback(() => Promise.all([planApi.get(planId), getPlanMeta(planId)]), [planId]);
  const load = useCallback(async () => {
    setError(false);
    try {
      const [p, m] = await fetchAll();
      setPlan(p);
      setMeta(m);
    } catch {
      setError(true);
    }
  }, [fetchAll]);

  useEffect(() => {
    let cancelled = false;
    fetchAll()
      .then(([p, m]) => {
        if (cancelled) return;
        setPlan(p);
        setMeta(m);
      })
      .catch(() => !cancelled && setError(true));
    return () => {
      cancelled = true;
    };
  }, [fetchAll]);

  const crumb = (
    <nav className={s.crumb} aria-label="경로">
      <Link href="/plans">사업계획서</Link> / 문서 보기
    </nav>
  );
  if (error)
    return (
      <>
        {crumb}
        <PageHeader title="사업계획서" />
        <ErrorState title="계획서를 불러오지 못했습니다" onRetry={load} />
      </>
    );
  if (!plan || !meta)
    return (
      <>
        {crumb}
        <PageHeader title="사업계획서" />
        <Loading />
      </>
    );

  const title = `${meta.companyName} 사업계획서`;
  if (plan.status !== "done") {
    const running = plan.status === "queued" || plan.status === "running";
    return (
      <>
        {crumb}
        <PageHeader title={title} />
        <Card>
          <h2>{running ? "계획서를 만드는 중입니다" : "아직 완성된 계획서가 없습니다"}</h2>
          <p className="note">{running ? "생성 · 평가 · 개선이 끝나면 여기에서 완성된 문서를 볼 수 있습니다." : "생성이 끝나지 않았습니다. 평가·개선 화면에서 상태를 확인하세요."}</p>
          <div className="row">
            <ButtonLink variant="primary" href={`/plans/${planId}`}>
              {running ? "진행 상황 보기" : "평가·개선 화면"}
            </ButtonLink>
            <ButtonLink href="/plans">목록으로</ButtonLink>
          </div>
        </Card>
      </>
    );
  }

  const sections = plan.sections.map((sec) => ({ key: sec.key, title: sec.title, text: sec.adopted?.text ?? null }));
  const budget = budgetItems(meta.planInfo);
  const budgetKey = budget.length ? findBudgetSection(plan) : null;
  const unevaluated = plan.sections.filter((sec) => sec.adopted && !sec.adopted.scores).length;

  function print() {
    try {
      window.print();
    } catch {
      toast("이 화면에서는 인쇄를 쓸 수 없습니다. DOCX로 받아 인쇄하세요");
    }
  }

  return (
    <>
      {crumb}
      <PageHeader title={title} lead={`${meta.announcementTitle} · 섹션마다 고른 버전으로 만든 문서입니다`} />
      {plan.stale && (
        <div className={`${s.warn} ${s.warnFix}`}>
          <strong>기업 정보나 공고가 바뀌었습니다 · 다시 생성 권장</strong>
          <span>계획서를 만든 뒤 바뀐 내용이 반영되지 않았습니다.</span>
        </div>
      )}
      <PendingBanner plan={plan} reload={load} compareHref={`/plans/${planId}`} kept={loadKept(planId)} />
      <div className={s.docBar} role="toolbar" aria-label="문서 도구">
        <ButtonLink size="sm" href="/plans">
          목록
        </ButtonLink>
        <ButtonLink size="sm" href={`/plans/${planId}`}>
          평가·개선 화면
        </ButtonLink>
        <span className={s.grow} />
        {unevaluated > 0 && <span className="note">미평가 섹션 {unevaluated}개</span>}
        <CopyButton size="sm" onCopy={() => copy(fullText(sections))}>
          전체 복사
        </CopyButton>
        <Button size="sm" onClick={print}>
          인쇄
        </Button>
        <Button size="sm" variant="primary" onClick={downloadDocx} disabled={downloading}>
          {downloading ? "만드는 중…" : "DOCX로 받기"}
        </Button>
      </div>

      <div className={s.docLayout}>
        <nav className={s.toc} aria-label="목차">
          <span className="note">목차</span>
          {sections.map((sec) => (
            <a key={sec.key} href={`#doc-${sec.key}`}>
              {sec.title}
              {sec.text && <span className={s.tocCount}>{charCount(sec.text)}</span>}
            </a>
          ))}
        </nav>
        <article className={s.paper} aria-label="사업계획서 본문">
          <p className={s.draftNote}>
            AI 초안 · 제출 전 공고 지정 양식과 원문을 확인하세요. 입력하지 않은 수치·실적은 넣지 않았습니다.
            {plan.template.default_notice && " 기본 양식 · 공고 요구와 다를 수 있습니다."}
            {(plan.template.source === "custom" || plan.template.edited) && " 직접 입력·수정한 목차 · 공고 양식과 다를 수 있습니다."}
          </p>
          <div className={s.docTitle}>사업계획서</div>
          <table className={s.docMeta}>
            <tbody>
              <tr>
                <th scope="row">공고명</th>
                <td>{meta.announcementTitle}</td>
              </tr>
              <tr>
                <th scope="row">신청 기업</th>
                <td>{meta.companyName}</td>
              </tr>
              <tr>
                <th scope="row">양식</th>
                <td>{planTemplateText(plan.template)}</td>
              </tr>
              <tr>
                <th scope="row">작성일</th>
                <td>{formatDate(new Date())}</td>
              </tr>
            </tbody>
          </table>
          {sections.map((sec) => (
            <section key={sec.key} id={`doc-${sec.key}`} aria-labelledby={`dh-${sec.key}`}>
              <h2 id={`dh-${sec.key}`}>
                {sec.title}
                <span className={s.grow} />
                {sec.text && (
                  <CopyButton size="sm" className={s.noPrint} onCopy={() => copy(sec.text ?? "")} aria-label={`${sec.title} 복사`} />
                )}
              </h2>
              {sec.text ? <Body text={sec.text} keepTables={sec.key !== budgetKey} /> : <p className="note">(작성되지 않음)</p>}
              {sec.key === budgetKey && <BudgetTable items={budget} />}
            </section>
          ))}
          <p className={s.docFoot}>
            공고 레이더에서 생성한 초안입니다. 공고 원문: 기업마당(공공누리 제3유형 · 출처 표시). 공고 지정 양식(HWP·HWPX)에 옮겨 제출하세요.
          </p>
        </article>
      </div>
    </>
  );
}

/** 사업비 표를 붙일 섹션: 예산 합계 검사를 한 섹션 (sections_def.budget이 있는 섹션) */
function findBudgetSection(plan: PlanDetail): string | null {
  const sec = plan.sections.find((x) => x.adopted?.code_checks?.some((c) => c.check === "budget_sum"));
  return sec?.key ?? null;
}

function Body({ text, keepTables }: { text: string; keepTables: boolean }) {
  return (
    <>
      {bodyBlocks(text, { keepTables }).map((b, i) =>
        b.kind === "para" ? (
          <p key={i} className={s.para}>
            {b.text}
          </p>
        ) : (
          <table key={i} className={s.docTable}>
            <tbody>
              {b.rows.map((row, r) => (
                <tr key={r}>
                  {row.map((cell, c) => (r === 0 ? <th key={c}>{cell}</th> : <td key={c}>{cell}</td>))}
                </tr>
              ))}
            </tbody>
          </table>
        ),
      )}
    </>
  );
}

function BudgetTable({ items }: { items: BudgetItem[] }) {
  const total = items.reduce((sum, b) => sum + b.amount, 0);
  return (
    <table className={s.docTable}>
      <caption className="sr-only">사업비 집행 계획</caption>
      <thead>
        <tr>
          <th scope="col">항목</th>
          <th scope="col" className={s.n}>
            금액
          </th>
          <th scope="col" className={s.n}>
            비율
          </th>
        </tr>
      </thead>
      <tbody>
        {items.map((b, i) => (
          <tr key={i}>
            <td>{b.item}</td>
            <td className={s.n}>{formatManwon(b.amount)}</td>
            <td className={s.n}>{total ? Math.round((b.amount / total) * 100) : 0}%</td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <td>합계</td>
          <td className={s.n}>{formatManwon(total)}</td>
          <td className={s.n}>100%</td>
        </tr>
      </tfoot>
    </table>
  );
}
