"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useSelectedCompany } from "@/components/CompanyContext";
import { Badge, ButtonLink, Card, EmptyState, ErrorState, Loading, PageHeader, StatusBadge, useToast } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { analysisApi, evidenceRef, fetchNotice, valueLabel } from "@/lib/analysis";
import {
  ambiguousNote,
  companyValueText,
  countByStatus,
  eligibilityApi,
  LEANING_LABEL,
  nextStepText,
  REASON_LABEL,
  saveAnswer,
  STATUS_ORDER,
  summaryText,
  unknownBreakdown,
  type Condition,
  type EligibilityResult,
  type QuestionItem,
} from "@/lib/eligibility";
import { formatDate } from "@/lib/format";
import { statusOf } from "@/lib/status";
import s from "./eligibility.module.css";

const OPINION_REFRESH_MS = 5000;
const OPINION_REFRESH_LIMIT = 3;

const toId = (v: string | null) => (v && /^\d+$/.test(v) ? Number(v) : null);

/** 자격 판정 화면 (FR-ELG-01·05·06·08, prototype 03·04). /eligibility?announcement_id=…&company_id=… */
export function EligibilityView() {
  const params = useSearchParams();
  const announcementId = toId(params.get("announcement_id"));
  const queryCompanyId = toId(params.get("company_id"));
  // 판정 기업은 헤더에서 고른 기업. 링크에 company_id가 있으면 처음 한 번 그 기업으로 맞춥니다
  const { selected, select, reload } = useSelectedCompany();
  const companyId = selected?.id ?? null;
  const [result, setResult] = useState<EligibilityResult | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [nonce, setNonce] = useState(0);
  const synced = useRef(false);

  useEffect(() => {
    if (synced.current || !queryCompanyId) return;
    synced.current = true;
    select(queryCompanyId);
  }, [queryCompanyId, select]);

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

  // 다른 기업으로 바꾼 직후에는 이전 기업 결과를 보이지 않습니다
  const shownResult = result && result.company_id === companyId ? result : null;

  // AI 의견 일부는 응답 뒤 서버가 채웁니다(opinion_partial). 잠시 뒤 다시 불러 캐시로 보여 줍니다 (최대 3번)
  const opinionRefreshes = useRef(0);
  useEffect(() => {
    opinionRefreshes.current = 0;
  }, [announcementId, companyId]);
  const opinionsPending = !!shownResult?.warnings?.includes("opinion_partial");
  useEffect(() => {
    if (!opinionsPending || opinionRefreshes.current >= OPINION_REFRESH_LIMIT) return;
    const t = setTimeout(() => {
      opinionRefreshes.current += 1;
      setNonce((n) => n + 1);
    }, OPINION_REFRESH_MS);
    return () => clearTimeout(t);
  }, [opinionsPending, shownResult]);
  const crumb = (
    <nav className={s.crumb} aria-label="경로">
      <Link href="/analyzed">분석된 공고</Link> › <Link href={`/notices/${announcementId ?? ""}`}>공고 상세</Link> › 자격 판정
    </nav>
  );

  if (!announcementId)
    return (
      <>
        {crumb}
        <PageHeader title="자격 판정" />
        <EmptyState title="공고를 먼저 고르세요" actions={<ButtonLink href="/analyzed">분석된 공고로</ButtonLink>} />
      </>
    );

  if (!companyId)
    return (
      <>
        {crumb}
        <PageHeader title="자격 판정" lead="헤더에서 판정할 기업을 고르세요." />
        <Loading />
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
  } else if (!shownResult) body = <Loading label="판정 중 (정성 조건 의견은 몇 초 걸릴 수 있습니다)" />;
  else
    body = (
      <Verdict
        result={shownResult}
        onSaved={async (newId) => {
          // 샘플에 답하면 내 사본이 생기므로 목록을 다시 읽고 사본을 고릅니다
          if (newId !== companyId) {
            await reload();
            select(newId);
          }
          setNonce((n) => n + 1);
        }}
      />
    );

  return (
    <>
      {crumb}
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <PageHeader title={`${selected?.name ?? "기업"} 자격 판정`} />
        <ButtonLink size="sm" href={`/companies/${companyId}`}>
          기업 정보 수정
        </ButtonLink>
      </div>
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
  const [title, setTitle] = useState<string | null>(null);
  useEffect(() => {
    fetchNotice(result.announcement_id)
      .then((n) => setTitle(n?.title ?? null))
      .catch(() => undefined);
  }, [result.announcement_id]);
  const [showAll, setShowAll] = useState(false);
  const overall = statusOf("eligibility", result.overall);
  const total = STATUS_ORDER.reduce((n, k) => n + counts[k], 0) || 1;
  const remediable = result.conditions.filter((c) => c.status === "remediable");
  const human = result.conditions.filter((c) => c.reason === "qualitative" || c.reason === "ambiguous");
  const questions = result.questions ?? [];
  const unknown = unknownBreakdown(result);
  const nextStep = nextStepText(result);
  const planHref = `/plans/new?announcement_id=${result.announcement_id}&company_id=${result.company_id}`;
  return (
    <>
      <p className="lead" style={{ marginTop: -14 }}>
        {title && `${title} · `}판단 기준일 {formatDate(result.reference_date.value)} ({result.reference_date.label}) — 나이·업력은 이 날짜로 계산해요.
      </p>
      {result.stale_analysis && <Badge tone="fix">공고가 수정되어 이전 분석으로 판정했습니다 · 다시 분석 권장</Badge>}

      <Card aria-label="판정 요약" className={s.verdictCard}>
        <div className={s.verdict}>
          <div className={s.verdictL}>
            <span className="note">공고 단위 결과 · 가장 나쁜 조건 기준</span>
            <div className="row" style={{ gap: 12 }}>
              <strong className={`${s.big} ${s[`${overall.tone}Text`]}`}>{overall.label}</strong>
              <span style={{ color: "var(--ink-2)" }}>{summaryText(result)}</span>
            </div>
          </div>
          <div className={s.tiles}>
            {STATUS_ORDER.map((k) => (
              <div key={k} className={`${s.tile} ${s[statusOf("eligibility", k).tone]}`}>
                <div className={s.tileNum}>{counts[k]}</div>
                <div className={s.tileLabel}>{statusOf("eligibility", k).label}</div>
                {/* 판단 불가는 이유별로: 답하면 판정되는 것과 사람이 확인할 것 */}
                {k === "unknown" && counts.unknown > 0 && (
                  <div className={s.tileSub}>
                    답하면 판정 {unknown.missing} · 사람 확인 {unknown.human}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
        {/* 조건 수 비율 막대: 충족 · 보완 가능 · 판단 불가 · 극복 불가 */}
        <div className={s.ratio} aria-hidden="true">
          {STATUS_ORDER.map((k) =>
            counts[k] ? <span key={k} className={s[`${statusOf("eligibility", k).tone}Bar`]} style={{ flexGrow: counts[k] / total }} /> : null,
          )}
        </div>
        {nextStep && (
          <p className={s.nextStep}>
            {nextStep}
            {questions.length > 0 && (
              <>
                {" "}
                <a href="#h-q">질문으로 이동</a>
              </>
            )}
          </p>
        )}
        <p className="note">판정 순서: 극복 불가 › 판단 불가 › 보완 가능 › 충족 · 판단 불가는 “아니오”가 아니라 아직 모른다는 뜻이에요</p>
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

      {human.length > 0 && <h2 className={s.sectionTitle}>사람 확인이 필요한 조건 · {human.length}</h2>}
      {human.length > 0 && (
        <div className={s.grid}>
          {(showAll ? human : human.slice(0, 6)).map((c) => (
            <Card key={c.rule_id} className={s.humanCard}>
              <Badge tone="unk">판단 불가 · {c.reason === "qualitative" ? "정성 조건" : "조건 모호"}</Badge>
              <h3>{c.text}</h3>
              {c.opinion ? (
                <div className={s.opinion}>
                  <strong>
                    AI 의견 · 참고용 <Badge tone="gray">{LEANING_LABEL[c.opinion.leaning]}</Badge>
                  </strong>
                  <span>{c.opinion.reason}</span>
                  <span className={s.fine}>판정 상태는 코드만 정합니다. AI 의견은 상태를 바꾸지 않습니다.</span>
                </div>
              ) : c.reason === "ambiguous" ? (
                <p className="note">{ambiguousNote(c.company_value)}</p>
              ) : (
                <p className="note">{result.warnings?.includes("opinion_partial") ? "AI 의견을 만드는 중입니다. 잠시 뒤 자동으로 채워집니다." : "AI 의견이 없습니다."}</p>
              )}
              <p className="note">사람 확인 필요 · 공고 수행기관에 문의하세요.</p>
            </Card>
          ))}
        </div>
      )}
      {human.length > 6 && !showAll && (
        <button type="button" className={s.moreBtn} onClick={() => setShowAll(true)}>
          나머지 {human.length - 6}개 더 보기
        </button>
      )}

      <h2 id="h-all" className={s.sectionTitle}>
        조건별 판정 근거
      </h2>
      <Card className={s.pad0} aria-labelledby="h-all">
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
    // 예/아니요 질문은 누른 버튼의 값을 씁니다
    const submitter = (e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
    const form = new FormData(e.currentTarget, submitter);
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
    <Card aria-labelledby="h-q">
      <div className={s.qHead}>
        <h2 id="h-q">답하면 바로 다시 판정해요 · {questions.length}개</h2>
        <span className="note">비워 둔 값은 ‘아니오’가 아니라 ‘모름’으로 봐요. 저장하면 다른 공고에서 다시 묻지 않아요.</span>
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
                {q.input !== "boolean" && (
                  <button type="submit" className={s.darkBtn} disabled={busy !== null}>
                    저장하고 재판정
                  </button>
                )}
              </div>
              {q.target === "answers" && <span className={s.fine}>이 답은 이 공고에만 써요.</span>}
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
      <div className="row" id={id} role="group" aria-label={q.label}>
        <button type="submit" name="value" value="false" className={s.choice}>
          아니요
        </button>
        <button type="submit" name="value" value="true" className={s.choice}>
          예
        </button>
      </div>
    );
  if (q.input === "select" && q.options)
    return (
      <select id={id} name="value" className={s.input} defaultValue="">
        <option value="" disabled>
          고르세요
        </option>
        {q.options.map((o) => (
          <option key={o} value={o}>
            {valueLabel(o)}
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
