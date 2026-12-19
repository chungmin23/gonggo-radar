"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { Badge, Button, ButtonLink, Card, EmptyState, ErrorState, Loading, PageHeader, StatusBadge, useToast } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { analysisApi, evidenceRef } from "@/lib/analysis";
import {
  companyValueText,
  countByStatus,
  eligibilityApi,
  LEANING_LABEL,
  listCompanies,
  REASON_LABEL,
  saveAnswer,
  STATUS_ORDER,
  summaryText,
  type CompanyItem,
  type Condition,
  type EligibilityResult,
  type QuestionItem,
} from "@/lib/eligibility";
import { formatDate } from "@/lib/format";
import { statusOf } from "@/lib/status";
import s from "./eligibility.module.css";

const toId = (v: string | null) => (v && /^\d+$/.test(v) ? Number(v) : null);

/** 자격 판정 화면 (FR-ELG-01·05·06·08, prototype 03·04). /eligibility?announcement_id=…&company_id=… */
export function EligibilityView() {
  const params = useSearchParams();
  const router = useRouter();
  const announcementId = toId(params.get("announcement_id"));
  const companyId = toId(params.get("company_id"));
  const [companies, setCompanies] = useState<CompanyItem[] | null>(null);
  const [result, setResult] = useState<EligibilityResult | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    listCompanies()
      .then(setCompanies)
      .catch(() => setCompanies([]));
  }, [nonce]);

  useEffect(() => {
    if (!announcementId || !companyId) return;
    let cancelled = false;
    eligibilityApi
      .judge(announcementId, companyId)
      .then((r) => {
        if (cancelled) return;
        setResult(r);
        setError(null);
      })
      .catch((e) => !cancelled && setError(e instanceof ApiError ? e : new ApiError(0, "NETWORK", "")));
    return () => {
      cancelled = true;
    };
  }, [announcementId, companyId, nonce]);

  const go = (cid: number) => {
    setResult(null);
    router.replace(`/eligibility?announcement_id=${announcementId}&company_id=${cid}`);
  };
  const company = companies?.find((c) => c.id === companyId);
  const crumb = (
    <nav className={s.crumb} aria-label="경로">
      <Link href="/search">공고 검색</Link> / <Link href={`/notices/${announcementId ?? ""}`}>공고 상세</Link> / 자격 판정
    </nav>
  );

  if (!announcementId)
    return (
      <>
        {crumb}
        <PageHeader title="자격 판정" />
        <EmptyState title="공고를 먼저 고르세요" actions={<ButtonLink href="/search">공고 검색으로</ButtonLink>} />
      </>
    );

  const picker = (
    <div className="row" role="group" aria-label="판정할 기업">
      <span className="note">판정할 기업</span>
      {(companies ?? []).map((c) => (
        <button key={c.id} type="button" className={s.pick} aria-pressed={c.id === companyId} onClick={() => go(c.id)}>
          {c.name}
          {c.owner_id === null ? " (샘플)" : c.based_on ? " (내 사본)" : ""}
        </button>
      ))}
      <Link className="note" href="/companies/new">
        + 기업 추가
      </Link>
    </div>
  );

  if (!companyId)
    return (
      <>
        {crumb}
        <PageHeader title="자격 판정" lead="어느 기업으로 판정할지 고르세요." />
        {companies ? picker : <Loading />}
      </>
    );

  let body: React.ReactNode;
  if (error) {
    const msg: Record<string, string> = {
      ANALYSIS_REQUIRED: "이 공고는 아직 분석 전입니다. 공고 상세에서 AI 분석을 먼저 요청하세요.",
      ANALYSIS_NOT_SUPPORTED: "기업마당과 연결되지 않은 K-Startup 공고는 판정할 수 없습니다.",
      NOT_FOUND: "공고나 기업을 찾을 수 없습니다.",
    };
    body = (
      <ErrorState
        title="판정하지 못했습니다"
        onRetry={error.code === "NETWORK" || error.code === "INTERNAL" ? () => setNonce((n) => n + 1) : undefined}
        actions={<ButtonLink href={`/notices/${announcementId}`}>공고 상세로</ButtonLink>}
      >
        {msg[error.code] ?? error.message}
      </ErrorState>
    );
  } else if (!result) body = <Loading label="판정 중 (정성 조건 의견은 몇 초 걸릴 수 있습니다)" />;
  else
    body = (
      <Verdict
        result={result}
        onSaved={(newId) => {
          if (newId !== companyId) {
            setNonce((n) => n + 1);
            go(newId);
          } else setNonce((n) => n + 1);
        }}
      />
    );

  return (
    <>
      {crumb}
      <div className="row" style={{ justifyContent: "space-between" }}>
        <PageHeader title={`${company?.name ?? "기업"} 자격 판정`} />
        <ButtonLink size="sm" href={`/companies/${companyId}`}>
          기업 정보 수정
        </ButtonLink>
      </div>
      {picker}
      {body}
    </>
  );
}

function Verdict({ result, onSaved }: { result: EligibilityResult; onSaved: (companyId: number) => void }) {
  const counts = countByStatus(result);
  const [names, setNames] = useState<Map<number, string>>(new Map());
  useEffect(() => {
    // 판정 응답에는 파일 이름이 없어 분석 결과에서 가져온다 (근거 위치 표시용)
    analysisApi
      .result(result.announcement_id)
      .then((a) => setNames(new Map((a.files ?? []).map((f) => [f.file_id, f.name]))))
      .catch(() => undefined);
  }, [result.announcement_id]);
  const overall = statusOf("eligibility", result.overall);
  const remediable = result.conditions.filter((c) => c.status === "remediable");
  const human = result.conditions.filter((c) => c.reason === "qualitative" || c.reason === "ambiguous");
  const questions = result.questions ?? [];
  const planHref = `/plans/new?announcement_id=${result.announcement_id}&company_id=${result.company_id}`;
  return (
    <>
      <div className="row">
        <Badge tone="gray">판단 기준일 {formatDate(result.reference_date.value)} · {result.reference_date.label}</Badge>
        <span className="note">나이·업력은 이 날짜로 계산합니다.</span>
      </div>
      {result.stale_analysis && <Badge tone="fix">공고가 수정되어 이전 분석으로 판정했습니다 · 다시 분석 권장</Badge>}

      <Card aria-label="판정 요약" className={s.verdict} tone={result.overall === "unmet" ? "no" : "default"}>
        <div className={s.verdictL}>
          <span className="note">공고 단위 결과 (가장 나쁜 조건 기준)</span>
          <div className="row" style={{ gap: 12 }}>
            <span className={`${s.big} ${s[overall.tone]}`}>{overall.label}</span>
            <span>{summaryText(result)}</span>
          </div>
          <p className="note">판정 순서: 극복 불가 &gt; 판단 불가 &gt; 보완 가능 &gt; 충족</p>
        </div>
        <div className={s.tiles}>
          {STATUS_ORDER.map((k) => (
            <div key={k} className={`${s.tile} ${s[statusOf("eligibility", k).tone]}`}>
              <div className={s.tileLabel}>{statusOf("eligibility", k).label}</div>
              <div className={s.tileNum}>{counts[k]}</div>
            </div>
          ))}
        </div>
      </Card>

      {questions.length > 0 && <Questions result={result} questions={questions} onSaved={onSaved} />}

      {remediable.length > 0 && (
        <div className={s.grid}>
          {remediable.map((c) => (
            <Card key={c.rule_id} tone="fix">
              <div className={s.cardHead}>
                <h2>{c.text}</h2>
                <StatusBadge kind="eligibility" value="remediable" />
              </div>
              <dl className={s.mini}>
                <dt>방법</dt>
                <dd>{c.remediation?.text}</dd>
                {c.remediation?.plan && (
                  <>
                    <dt>내 계획</dt>
                    <dd>
                      {String(c.remediation.plan.value)} · {formatDate(c.remediation.plan.by, "시기 미정")}
                    </dd>
                  </>
                )}
              </dl>
              {c.remediation?.deadline_unclear && <p className={s.fixNote}>기한이 날짜가 아니라(예: 협약 전) 보완 가능으로 봤습니다 · 기한 확인 필요</p>}
            </Card>
          ))}
        </div>
      )}

      {human.length > 0 && (
        <div className={s.grid}>
          {human.map((c) => (
            <Card key={c.rule_id} tone="unk">
              <div className={s.cardHead}>
                <h2>{c.text}</h2>
                <Badge tone="unk">판단 불가 · {c.reason === "qualitative" ? "정성 조건" : "조건 모호"}</Badge>
              </div>
              {c.opinion ? (
                <div className={s.opinion}>
                  <strong>
                    AI 의견 · 참고용 <Badge tone="gray">{LEANING_LABEL[c.opinion.leaning]}</Badge>
                  </strong>
                  <span>{c.opinion.reason}</span>
                  <span className={s.fine}>판정 상태는 코드만 정합니다. AI 의견은 상태를 바꾸지 않습니다.</span>
                </div>
              ) : (
                <p className="note">{result.warnings?.includes("opinion_partial") ? "AI 의견은 다시 판정하면 이어서 만듭니다." : "AI 의견이 없습니다."}</p>
              )}
              <p className="note">사람 확인 필요 · 공고 수행기관에 문의하세요.</p>
            </Card>
          ))}
        </div>
      )}

      <Card className={s.pad0} aria-labelledby="h-all">
        <div className={s.cardHead} style={{ padding: "18px 22px" }}>
          <h2 id="h-all">조건별 판정 근거</h2>
          <span className="note">고정 필드·정해진 키는 코드로 비교 · 업종은 KSIC 대분류 · 정성 조건은 AI 의견 + 판단 불가</span>
        </div>
        <div className={s.tbl}>
          <table>
            <thead>
              <tr>
                <th>조건</th>
                <th>공고 원문</th>
                <th>기업 값</th>
                <th>판정</th>
              </tr>
            </thead>
            <tbody>
              {[...result.conditions]
                .sort((a, b) => STATUS_ORDER.indexOf(b.status) - STATUS_ORDER.indexOf(a.status))
                .map((c) => (
                  <ConditionRow key={c.rule_id} c={c} names={names} />
                ))}
            </tbody>
          </table>
        </div>
      </Card>

      <section className={s.nextRow} aria-label="우대와 다음 단계">
        <Card>
          <h2>우대 · 가점</h2>
          {result.preferences?.length ? (
            <ul className={s.prefs}>
              {result.preferences.map((p, i) => (
                <li key={i}>
                  <Badge tone={p.applies === true ? "ok" : p.applies === false ? "gray" : "unk"}>{p.applies === true ? "해당" : p.applies === false ? "해당 없음" : "모름"}</Badge> {p.text}
                </li>
              ))}
            </ul>
          ) : (
            <p className="note">우대 조건이 없거나 찾지 못했습니다.</p>
          )}
          <p className={s.fine}>자격 판정에는 영향이 없고, 사업계획서 평가에 반영됩니다.</p>
        </Card>
        {/* prototype의 어두운 다음 단계 카드 */}
        <div className={s.darkCard}>
          <p>
            {result.overall === "unmet"
              ? "극복 불가 조건이 있습니다. 계획서는 확인 후 연습용으로만 만들 수 있습니다."
              : `${result.template_variant ? `양식: ${result.template_variant.name}. ` : ""}보완 가능 항목을 처리할 계획이라면 계획서를 먼저 준비해 보세요.`}
          </p>
          <div className="row">
            <ButtonLink href={planHref} className={s.onDark}>
              사업계획서 생성
            </ButtonLink>
            <Link className={s.onDarkLink} href={`/notices/${result.announcement_id}/analysis`}>
              분석 결과 보기
            </Link>
          </div>
        </div>
      </section>
    </>
  );
}

function ConditionRow({ c, names }: { c: Condition; names: Map<number, string> }) {
  return (
    <tr>
      <th scope="row">
        {c.text}
        {c.kind === "exclusion" && (
          <>
            {" "}
            <Badge tone="no">제외 대상</Badge>
          </>
        )}
      </th>
      <td className={s.quote}>
        {(c.evidence ?? []).slice(0, 1).map((e, i) => (
          <span key={i}>
            “{e.quote}”<span className={s.ref}>{evidenceRef(e, names)}</span>
          </span>
        ))}
      </td>
      <td>{companyValueText(c.field, c.company_value)}</td>
      <td>
        <StatusBadge kind="eligibility" value={c.status} />
        {c.reason && <span className={s.ref}>{REASON_LABEL[c.reason]}</span>}
      </td>
    </tr>
  );
}

/** 추가 질문 폼 (FR-ELG-06). 답은 저장 위치별로 저장하고 다시 판정한다. */
function Questions({ result, questions, onSaved }: { result: EligibilityResult; questions: QuestionItem[]; onSaved: (id: number) => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);

  const submit = async (e: FormEvent<HTMLFormElement>, q: QuestionItem) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const raw = form.get("value");
    let value: unknown = raw;
    if (q.input === "boolean") value = raw === "true";
    if (q.input === "number") {
      const n = Number(raw);
      if (raw === "" || Number.isNaN(n) || n < 0) return toast("0 이상의 숫자를 넣어 주세요.");
      value = q.key === "annual_revenue" ? Math.round(n * 10_000) : n; // 금액은 만 원으로 입력
    }
    if (value === "" || value === null) return toast("값을 넣어 주세요.");
    setBusy(`${q.target}:${q.key}`);
    try {
      const id = await saveAnswer(result.company_id!, result.announcement_id, q, { value, by: (form.get("by") as string) || null });
      toast(id !== result.company_id ? "샘플 기업의 내 사본에 저장하고 다시 판정했습니다." : "기업 정보에 저장하고 다시 판정했습니다.");
      onSaved(id);
    } catch {
      toast("저장하지 못했습니다. 다시 시도해 주세요.");
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card tone="unk" aria-labelledby="h-q">
      <div className={s.cardHead}>
        <h2 id="h-q">추가 질문 {questions.length}개</h2>
        <span className="note">비어 있는 값은 “아니오”가 아니라 “모름”으로 봅니다</span>
      </div>
      <div className={s.qList}>
        {questions.map((q) => {
          const id = `q-${q.target}-${q.key}`;
          return (
            <form key={id} className={s.q} onSubmit={(e) => submit(e, q)}>
              <label htmlFor={id}>{q.label}</label>
              <div className="row">
                <QuestionInput id={id} q={q} />
                {q.target === "planned_changes" && (
                  <>
                    <label className="note" htmlFor={`${id}-by`}>
                      언제까지
                    </label>
                    <input id={`${id}-by`} name="by" type="date" className={s.input} />
                  </>
                )}
                <Button size="sm" type="submit" disabled={busy !== null}>
                  저장하고 다시 판정
                </Button>
              </div>
              <span className={s.fine}>
                {q.target === "answers" ? "이 답은 이 공고에만 씁니다." : "기업 정보에 저장해 다른 공고에서 다시 묻지 않습니다."}
              </span>
            </form>
          );
        })}
      </div>
    </Card>
  );
}

function QuestionInput({ id, q }: { id: string; q: QuestionItem }) {
  if (q.input === "boolean")
    return (
      <select id={id} name="value" className={s.input} defaultValue="">
        <option value="" disabled>
          고르세요
        </option>
        <option value="true">예</option>
        <option value="false">아니오</option>
      </select>
    );
  if (q.input === "select" && q.options)
    return (
      <select id={id} name="value" className={s.input} defaultValue="">
        <option value="" disabled>
          고르세요
        </option>
        {q.options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    );
  if (q.input === "number")
    return (
      <span className="row">
        <input id={id} name="value" type="number" min={0} inputMode="numeric" className={s.input} />
        {q.key === "annual_revenue" && <span className="note">만 원</span>}
      </span>
    );
  return <input id={id} name="value" type={q.input === "date" ? "date" : "text"} className={s.input} />;
}
