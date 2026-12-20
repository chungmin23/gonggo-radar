"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, ButtonLink, Card, EmptyState, ErrorState, Loading, PageHeader, StatusBadge } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { ownCopyId, savePlanInfo } from "@/lib/companies";
import { formatManwon } from "@/lib/format";
import type { StatusValue } from "@/lib/status";
import { DEFAULT_TEMPLATE_NOTE, PLAN_INFO_EXAMPLES, PLAN_INFO_LABELS, planApi, type MissingInput, type PrepareResponse } from "@/lib/plans";
import s from "../plans.module.css";

const STEP_TEXT: Record<string, [string, string]> = {
  designated: ["지정 양식", "공고가 준 사업계획서 양식 파일"],
  guideline: ["공고문 작성 지침", "공고문에 적힌 목차·분량 지침으로 섹션 구성"],
  default: ["분야별 기본 양식", "공고에 양식이 없을 때 분야에 맞는 기본 양식"],
  blocked: ["생성 차단", "양식을 읽지 못했거나 사업계획서를 받지 않는 공고"],
};
const RESULT_TEXT: Record<string, string> = { used: "사용", skipped: "건너뜀", not_applicable: "해당 없음" };
const BLOCKED_TEXT: Record<string, string> = {
  parse_failed: "양식 파일을 읽지 못했습니다. 지정 양식이 있을 수 있어 기본 양식을 자동으로 쓰지 않습니다.",
  no_plan_required: "이 공고는 사업계획서를 받지 않습니다.",
};

type BudgetRowInput = { item: string; man: string };

const toId = (v: string | null) => (v && /^\d+$/.test(v) ? Number(v) : null);

/** 사업계획서 준비: 양식 결정 · 빈 정보만 입력 · 생성 (FR-PLN-01·02·19·20·21, API_SPEC 9-1·9-2) */
export function PlanSetup() {
  const params = useSearchParams();
  const announcementId = toId(params.get("announcement_id"));
  const companyId = toId(params.get("company_id"));
  if (announcementId === null || companyId === null) {
    return (
      <>
        <PageHeader title="사업계획서 준비" />
        <EmptyState
          title="공고와 기업을 먼저 고르세요"
          actions={
            <ButtonLink variant="primary" href="/search">
              공고 찾으러 가기
            </ButtonLink>
          }
        >
          공고의 자격 판정 화면에서 “사업계획서 생성”을 누르면 이 화면으로 옵니다.
        </EmptyState>
      </>
    );
  }
  return <ResolveCompany announcementId={announcementId} companyId={companyId} />;
}

/**
 * 샘플 기업에 내 사본이 이미 있으면 사본 기준으로 엽니다. 표준 키 답과 계획서가 사본에 있으므로
 * 샘플 기준으로 열면 이미 답한 것을 다시 묻고, 기존 계획서를 못 찾아 생성이 PLAN_EXISTS로 막힙니다.
 */
function ResolveCompany({ announcementId, companyId }: { announcementId: number; companyId: number }) {
  const router = useRouter();
  const [resolved, setResolved] = useState(false);
  useEffect(() => {
    let cancelled = false;
    ownCopyId(companyId)
      .then((copy) => {
        if (cancelled) return;
        if (copy !== null) router.replace(`/plans/new?announcement_id=${announcementId}&company_id=${copy}`);
        else setResolved(true);
      })
      .catch(() => !cancelled && setResolved(true)); // 확인 실패 시 받은 기업 그대로
    return () => {
      cancelled = true;
    };
  }, [announcementId, companyId, router]);
  if (!resolved) return <Loading />;
  return <Setup announcementId={announcementId} companyId={companyId} />;
}

function Setup({ announcementId, companyId }: { announcementId: number; companyId: number }) {
  const router = useRouter();
  const [data, setData] = useState<PrepareResponse | null>(null);
  const [loadError, setLoadError] = useState<ApiError | null>(null);
  const [text, setText] = useState<Record<string, string>>({});
  const [budget, setBudget] = useState<BudgetRowInput[]>([{ item: "", man: "" }]);
  const [confirmUnmet, setConfirmUnmet] = useState(false);
  const [regenArmed, setRegenArmed] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoadError(null);
    try {
      setData(await planApi.prepare(announcementId, companyId));
    } catch (e) {
      setLoadError(e instanceof ApiError ? e : new ApiError(0, "NETWORK", "서버에 연결하지 못했습니다."));
    }
  }, [announcementId, companyId]);

  useEffect(() => {
    let cancelled = false;
    planApi
      .prepare(announcementId, companyId)
      .then((d) => !cancelled && setData(d))
      .catch((e) => !cancelled && setLoadError(e instanceof ApiError ? e : new ApiError(0, "NETWORK", "")));
    return () => {
      cancelled = true;
    };
  }, [announcementId, companyId]);

  const head = <PageHeader title="사업계획서 준비" lead="양식을 정하고, 계획서에 필요한데 아직 없는 정보만 입력해요." />;
  const crumb = (
    <nav className={s.crumb} aria-label="경로">
      <Link href="/plans">사업계획서</Link> › 준비
    </nav>
  );

  if (loadError) {
    const analysisNeeded = loadError.code === "ANALYSIS_REQUIRED";
    return (
      <>
        {crumb}
        {head}
        <ErrorState
          title={analysisNeeded ? "공고 분석을 먼저 해 주세요" : loadError.code === "NOT_FOUND" ? "공고나 기업을 찾을 수 없습니다" : "준비 정보를 불러오지 못했습니다"}
          onRetry={analysisNeeded || loadError.code === "NOT_FOUND" ? undefined : load}
        >
          {analysisNeeded ? "계획서 양식과 평가 기준은 공고 분석 결과에서 가져옵니다." : loadError.message}
        </ErrorState>
      </>
    );
  }
  if (!data)
    return (
      <>
        {crumb}
        {head}
        <Loading />
      </>
    );

  const t = data.template;
  const blocked = t.source === "blocked";
  const unmet = data.eligibility.overall === "unmet";
  const existing = data.existing_plan;
  const missing = data.missing_inputs;

  const valueOf = (m: MissingInput): unknown => {
    if (m.key === "budget") {
      const items = budget
        .filter((b) => b.item.trim() && Number(b.man) > 0)
        .map((b) => ({ item: b.item.trim(), amount: Math.round(Number(b.man) * 10_000) }));
      return items.length ? items : null;
    }
    const raw = (text[m.key] ?? "").trim();
    if (!raw) return null;
    if (m.key === "budget_total") return Number(raw) > 0 ? Math.round(Number(raw) * 10_000) : null;
    return raw;
  };
  const allFilled = missing.every((m) => valueOf(m) !== null);
  const canGenerate = !blocked && allFilled && (!unmet || confirmUnmet) && !submitting && !(existing && isBusyStatus(existing.status));

  async function generate() {
    if (existing && !regenArmed) {
      setRegenArmed(true);
      return;
    }
    setSubmitting(true);
    setSubmitError(null);
    try {
      const profile: Record<string, unknown> = {};
      const inputs: Record<string, unknown> = {};
      for (const m of missing) (m.scope === "profile" ? profile : inputs)[m.key] = valueOf(m);
      // 표준 키 답은 기업 정보에 저장 (샘플이면 내 사본을 만들어 그 기업으로 생성)
      const targetCompany = Object.keys(profile).length ? await savePlanInfo(companyId, profile) : companyId;
      const res = await planApi.create({
        announcement_id: announcementId,
        company_id: targetCompany,
        inputs,
        confirm_unmet: unmet && confirmUnmet,
        regenerate: Boolean(existing) && targetCompany === companyId,
      });
      router.push(`/plans/${res.plan_id}`);
    } catch (e) {
      setSubmitting(false);
      setRegenArmed(false);
      setSubmitError(submitMessage(e));
      if (e instanceof ApiError && ["INPUTS_MISSING", "PLAN_EXISTS", "ELIGIBILITY_UNMET"].includes(e.code)) void load();
    }
  }

  return (
    <>
      {crumb}
      {head}
      {unmet && (
        <div className={s.alert} role="note">
          <span className={s.alertIcon} aria-hidden="true">
            !
          </span>
          <div className={s.alertBody}>
            <strong>자격 극복 불가 · 만들기 전에 확인이 필요해요</strong>
            <p>이 기업은 공고의 자격 조건을 충족하지 못해요. 계획서를 만들어도 신청이 어려워요.</p>
            <label className={s.checkLine}>
              <input type="checkbox" checked={confirmUnmet} onChange={(e) => setConfirmUnmet(e.target.checked)} />
              알고 있으며 연습용으로 만들어요
            </label>
          </div>
        </div>
      )}
      {existing && (
        <div className={existing.stale ? `${s.warn} ${s.warnFix}` : s.warn}>
          <strong>
            이 기업·공고로 만든 계획서가 이미 있습니다{existing.stale ? " · 기업 정보나 공고가 바뀌어 다시 생성 권장" : ""}
          </strong>
          <span>기업·공고 조합당 계획서는 1개입니다. 다시 생성하면 기존 섹션 버전을 모두 지우고 새로 만듭니다.</span>
          <span>
            <Link href={`/plans/${existing.plan_id}`}>기존 계획서 보기</Link> · <StatusBadge kind="plan" value={existing.status as StatusValue<"plan">} />
          </span>
        </div>
      )}

      <div className={s.cols}>
        <div className={s.main}>
          <Card aria-labelledby="h-decide">
            <div className={s.cardHead}>
              <h2 id="h-decide">1. 양식 결정</h2>
              <span className="note">위에서부터 찾은 첫 번째 양식을 씁니다</span>
            </div>
            <ol className={s.ladder}>
              {data.decision_steps.map((step, i) => {
                const used = step.result === "used";
                const [name, desc] = STEP_TEXT[step.step] ?? [step.step, ""];
                const detail = used && step.step !== "blocked" ? [t.label, t.variant].filter(Boolean).join(" · ") : "";
                return (
                  <li key={step.step} className={used ? s.use : undefined}>
                    <span className={s.num}>{used ? "✓" : i + 1}</span>
                    <div className={s.txt}>
                      <strong>{name}</strong>
                      <span>{detail || desc}</span>
                    </div>
                    {used ? <span className={s.usePill}>사용</span> : <span className="note">{RESULT_TEXT[step.result] ?? step.result}</span>}
                  </li>
                );
              })}
            </ol>
            {t.default_notice && (
              <>
                <Badge tone="fix">기본 양식 · 공고 요구와 다를 수 있음</Badge>
                <p className="note">{DEFAULT_TEMPLATE_NOTE}</p>
              </>
            )}
          </Card>

          {blocked ? (
            <Card tone="no">
              <Badge tone="no">생성 차단</Badge>
              <p>{BLOCKED_TEXT[t.blocked_reason ?? ""] ?? "이 공고는 계획서를 생성할 수 없습니다."}</p>
              {t.detail_url && (
                <a href={t.detail_url} target="_blank" rel="noopener noreferrer">
                  기업마당 원문에서 양식 받기
                </a>
              )}
            </Card>
          ) : (
            <Card aria-labelledby="h-inputs">
              <div>
                <h2 id="h-inputs">2. 추가 입력 {missing.length}개</h2>
                <p className="note">
                  양식이 요구하지만 기업 정보에 없는 것만 묻습니다. 입력하지 않은 사실은 계획서에 만들어 넣지 않습니다.
                </p>
                <p className="note">
                  대상·수량·기간과 근거(인터뷰·통계·실적)를 함께 적을수록 구체적인 계획서가 됩니다. 만든 뒤에도 근거가 더 필요하면
                  “추가 정보 필요”로 한 번 더 물어볼 수 있어요.
                </p>
              </div>
              {missing.length === 0 && <p>필요한 정보가 모두 있습니다.</p>}
              {missing.map((m) => (
                <InputField
                  key={m.key}
                  m={m}
                  value={text[m.key] ?? ""}
                  onChange={(v) => setText((prev) => ({ ...prev, [m.key]: v }))}
                  budget={budget}
                  onBudget={setBudget}
                  sectionTitle={data.sections.find((x) => x.key === m.section)?.title}
                />
              ))}
            </Card>
          )}
        </div>

        <aside className={s.side} aria-label="미리 입력된 정보">
          <Card>
            <h2>이미 있는 정보</h2>
            {Object.keys(data.prefilled).length ? (
              <dl className={s.stack}>
                {Object.entries(data.prefilled).map(([k, v]) => (
                  <div key={k}>
                    <dt>{PLAN_INFO_LABELS[k] ?? "추가 정보"}</dt>
                    <dd>{showValue(k, v)}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="note">기업 정보에서 불러온 값이 없습니다.</p>
            )}
          </Card>
          {!blocked && (
            <Card>
              <h2>작성할 섹션 {data.sections.length}</h2>
              <ol className={s.plain}>
                {data.sections.map((sec) => (
                  <li key={sec.key}>{sec.title}</li>
                ))}
              </ol>
            </Card>
          )}
          {!blocked && (
            <Card className={s.genCard}>
              <Button variant="primary" disabled={!canGenerate} onClick={generate}>
                {submitting
                  ? "요청 중…"
                  : regenArmed
                    ? "한 번 더 누르면 기존 계획서를 지우고 다시 생성"
                    : `${existing ? "다시 생성" : "사업계획서 생성"} · 약 3분`}
              </Button>
              {(unmet && !confirmUnmet) || !allFilled ? (
                <ul className={s.todo}>
                  {unmet && !confirmUnmet && <li>자격 극복 불가 확인에 체크해 주세요.</li>}
                  {!allFilled && <li>추가 입력 {missing.length}개를 모두 채워 주세요.</li>}
                </ul>
              ) : (
                <p className="note">생성 · 평가 · 개선까지 약 3분 걸려요.</p>
              )}
              {submitError && (
                <p role="alert" className={s.bad}>
                  {submitError}
                </p>
              )}
            </Card>
          )}
        </aside>
      </div>
    </>
  );
}

function InputField({
  m,
  value,
  onChange,
  budget,
  onBudget,
  sectionTitle,
}: {
  m: MissingInput;
  value: string;
  onChange: (v: string) => void;
  budget: BudgetRowInput[];
  onBudget: (rows: BudgetRowInput[]) => void;
  sectionTitle?: string;
}) {
  const id = `in-${m.key}`;
  const label = (
    <label htmlFor={id}>
      {m.label} {sectionTitle && <span>· {sectionTitle}</span>}
      <span className={`${s.tag} ${m.scope === "profile" ? s.tagAcc : ""}`}>
        {m.scope === "profile" ? "기업 정보에 저장 · 다른 공고에서도 사용" : "이 공고 계획서에만 저장"}
      </span>
    </label>
  );
  if (m.key === "budget") {
    const update = (i: number, patch: Partial<BudgetRowInput>) => onBudget(budget.map((b, j) => (j === i ? { ...b, ...patch } : b)));
    return (
      <div className={s.field}>
        {label}
        {budget.map((b, i) => (
          <div key={i} className={s.budgetRow}>
            <input
              id={i === 0 ? id : undefined}
              aria-label={`항목 ${i + 1}`}
              placeholder="항목 (예: 외주 개발비)"
              value={b.item}
              onChange={(e) => update(i, { item: e.target.value })}
            />
            <input
              aria-label={`항목 ${i + 1} 금액 (만 원)`}
              inputMode="numeric"
              placeholder="만 원"
              value={b.man}
              onChange={(e) => update(i, { man: e.target.value.replace(/[^\d.]/g, "") })}
            />
            <Button size="sm" variant="ghost" onClick={() => onBudget(budget.filter((_, j) => j !== i))} disabled={budget.length === 1}>
              삭제
            </Button>
          </div>
        ))}
        <div className="row">
          <Button size="sm" onClick={() => onBudget([...budget, { item: "", man: "" }])}>
            + 항목 추가
          </Button>
          <span className="note">
            합계 {formatManwon(budget.reduce((sum, b) => sum + (Number(b.man) || 0), 0) * 10_000)}
          </span>
        </div>
      </div>
    );
  }
  if (m.key === "budget_total") {
    return (
      <div className={s.field}>
        {label}
        <input id={id} inputMode="numeric" placeholder="만 원 단위 (예: 5000)" value={value} onChange={(e) => onChange(e.target.value.replace(/[^\d.]/g, ""))} />
        {Number(value) > 0 && <span className="note">{formatManwon(Number(value) * 10_000)}</span>}
      </div>
    );
  }
  return (
    <div className={s.field}>
      {label}
      <textarea id={id} rows={3} placeholder={PLAN_INFO_EXAMPLES[m.key]} value={value} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}

function showValue(key: string, v: unknown): string {
  if (key === "budget_total" && typeof v === "number") return formatManwon(v);
  if (Array.isArray(v)) return `${v.length}개 항목`;
  return typeof v === "string" || typeof v === "number" ? String(v) : "입력됨";
}

const isBusyStatus = (status: string) => status === "queued" || status === "running";

function submitMessage(e: unknown): string {
  if (!(e instanceof ApiError)) return "저장하지 못했습니다. 다시 시도해 주세요.";
  switch (e.code) {
    case "INPUTS_MISSING":
      return "아직 비어 있는 입력이 있습니다. 화면을 새로 불러왔습니다.";
    case "ELIGIBILITY_UNMET":
      return "자격 극복 불가 공고입니다. 확인란에 체크한 뒤 다시 눌러 주세요.";
    case "PLAN_EXISTS":
      return "이미 만든 계획서가 있습니다. 다시 생성하려면 버튼을 한 번 더 눌러 주세요.";
    case "PLAN_BUSY":
      return "계획서를 만드는 중입니다. 끝난 뒤 다시 시도해 주세요.";
    case "TEMPLATE_BLOCKED":
      return "이 공고는 계획서를 생성할 수 없습니다.";
    case "QUOTA_EXCEEDED":
      return "오늘 생성 횟수를 모두 썼습니다.";
    default:
      return e.message;
  }
}
