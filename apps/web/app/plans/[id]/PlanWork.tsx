"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type SyntheticEvent } from "react";
import { Badge, Button, ButtonLink, Card, ErrorState, Loading, PageHeader, Spinner, StatusBadge, useToast } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { formatDate } from "@/lib/format";
import {
  CHECK_LABELS,
  DEFAULT_TEMPLATE_NOTE,
  planTemplateText,
  STEP_LABELS,
  STEP_ORDER,
  describeCheck,
  fullText,
  isBusy,
  planApi,
  type CodeCheck,
  type NeedsInfo,
  type PlanDetail,
  type PlanSection,
  type PlanStep,
  type VersionOut,
  type VersionSummary,
} from "@/lib/plans";
import type { StatusValue } from "@/lib/status";
import { PendingBanner } from "../PendingBanner";
import s from "../plans.module.css";
import { useExport } from "../useExport";

const POLL_MS = 2500;

/** 평가·개선 화면 (FR-PLN-10·11·16·17, API_SPEC 9-3~9-8) */
export function PlanWork({ planId }: { planId: number }) {
  const [plan, setPlan] = useState<PlanDetail | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  const load = useCallback(async () => {
    try {
      setPlan(await planApi.get(planId));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "NETWORK", "서버에 연결하지 못했습니다."));
    }
  }, [planId]);

  useEffect(() => {
    let cancelled = false;
    planApi
      .get(planId)
      .then((p) => !cancelled && setPlan(p))
      .catch((e) => !cancelled && setError(e instanceof ApiError ? e : new ApiError(0, "NETWORK", "")));
    return () => {
      cancelled = true;
    };
  }, [planId]);

  // 생성·평가 중이면 상태를 계속 확인 (FR-PLN-16)
  const busy = plan ? isBusy(plan.status) : false;
  useEffect(() => {
    if (!busy) return;
    const timer = setTimeout(load, POLL_MS);
    return () => clearTimeout(timer);
  }, [busy, plan, load]);

  const crumb = (
    <nav className={s.crumb} aria-label="경로">
      <Link href="/plans">사업계획서</Link> / 평가·개선
    </nav>
  );
  if (error && !plan) {
    return (
      <>
        {crumb}
        <PageHeader title="사업계획서 평가·개선" />
        <ErrorState title={error.code === "NOT_FOUND" ? "계획서를 찾을 수 없습니다" : "계획서를 불러오지 못했습니다"} onRetry={error.code === "NOT_FOUND" ? undefined : load} />
      </>
    );
  }
  if (!plan)
    return (
      <>
        {crumb}
        <PageHeader title="사업계획서 평가·개선" />
        <Loading />
      </>
    );

  const setupHref = `/plans/new?announcement_id=${plan.announcement_id}&company_id=${plan.company_id}`;
  const lead = planTemplateText(plan.template);
  return (
    <>
      {crumb}
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end", gap: 16 }}>
        <PageHeader title="사업계획서 평가·개선" lead={`${lead} 기준`} />
        <Steps plan={plan} />
      </div>
      {plan.template.default_notice && (
        <div className={s.warn}>
          <strong>기본 양식 · 공고 요구와 다를 수 있음</strong>
          <span>{DEFAULT_TEMPLATE_NOTE}</span>
        </div>
      )}
      {(plan.template.source === "custom" || plan.template.edited) && (
        <div className={s.warn}>
          <strong>{plan.template.source === "custom" ? "직접 입력한 목차로 만든 계획서" : "공고 목차를 고쳐서 만든 계획서"} · 공고 양식과 다를 수 있음</strong>
          <span>제출 전에 공고 원문 양식의 목차·분량과 같은지 확인하세요.</span>
        </div>
      )}
      {plan.stale && (
        <div className={`${s.warn} ${s.warnFix}`}>
          <strong>기업 정보나 공고가 바뀌었습니다 · 다시 생성 권장</strong>
          <span>계획서를 만든 뒤 바뀐 내용이 반영되지 않았습니다.</span>
          <span>
            <Link href={setupHref}>사업계획서 준비로 가서 다시 생성</Link>
          </span>
        </div>
      )}
      {busy ? (
        <Progress plan={plan} />
      ) : plan.status === "failed" ? (
        <ErrorState
          title="계획서를 끝까지 만들지 못했습니다"
          actions={
            <ButtonLink variant="primary" href={setupHref}>
              다시 생성하기
            </ButtonLink>
          }
        >
          {plan.error_code === "server_restarted" ? "서버가 다시 시작되어 작업이 멈췄습니다." : "작업 중 오류가 났습니다."} 이미 저장된 섹션은 아래에 남아 있습니다.
        </ErrorState>
      ) : null}
      {plan.sections.some((sec) => sec.adopted) && <Result plan={plan} reload={load} />}
    </>
  );
}

function Steps({ plan }: { plan: PlanDetail }) {
  const done = plan.status === "done";
  const current = STEP_ORDER.indexOf((plan.step ?? "load") as PlanStep);
  return (
    <ol className={s.steps} aria-label="진행 단계">
      {STEP_ORDER.map((step, i) => {
        const cls = done || i < current ? s.done : i === current ? s.now : undefined;
        return (
          <li key={step} className={cls} aria-current={!done && i === current ? "step" : undefined}>
            {STEP_LABELS[step]}
          </li>
        );
      })}
    </ol>
  );
}

function Progress({ plan }: { plan: PlanDetail }) {
  const step = (plan.step ?? "load") as PlanStep;
  return (
    <Card aria-live="polite">
      <div className="row">
        <Spinner />
        <strong>{plan.status === "queued" ? "차례를 기다리는 중" : `${STEP_LABELS[step]} 중`}</strong>
      </div>
      {plan.status === "queued" && (
        <p className="note">계획서는 한 번에 하나씩 만들어요. 앞선 계획서가 끝나면 바로 시작하고, 이 화면을 닫아도 계속 진행됩니다.</p>
      )}
      <p className="note">
        개선 {plan.iteration}/2회차 · 쓰는 AI와 다른 AI가 평가합니다 · 단계마다 섹션 버전을 저장해 중간에 멈춰도 남습니다
      </p>
    </Card>
  );
}

function Result({ plan, reload }: { plan: PlanDetail; reload: () => Promise<void> }) {
  const toast = useToast();
  const { copy, downloadDocx, downloading } = useExport(plan.plan_id);
  const busy = isBusy(plan.status);
  const unevaluated = plan.sections.filter((sec) => sec.adopted && !sec.adopted.scores);
  const { rubric, official } = plan.totals;

  async function reevaluate() {
    try {
      await planApi.reevaluate(plan.plan_id);
      toast("다시 평가를 시작했습니다");
      await reload();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "다시 평가를 시작하지 못했습니다");
    }
  }

  return (
    <>
      <PendingBanner plan={plan} reload={reload} />
      <Card aria-labelledby="h-export">
        <div className="row" style={{ gap: "12px 16px" }}>
          <div style={{ flex: "1 1 320px" }}>
            <h2 id="h-export">결과물 받기</h2>
            <p className="note">섹션마다 고른 채택 버전만 들어갑니다. 공고 지정 양식(HWP·HWPX)에 옮겨 제출하세요.</p>
          </div>
          <ButtonLink variant="primary" href={`/plans/${plan.plan_id}/document`}>
            사업계획서 보기
          </ButtonLink>
          <Button onClick={() => copy(fullText(plan.sections.map((sec) => ({ title: sec.title, text: sec.adopted?.text }))))}>전체 복사</Button>
          <Button onClick={downloadDocx} disabled={busy || downloading}>
            {downloading ? "만드는 중…" : "DOCX로 받기"}
          </Button>
        </div>
      </Card>

      <div className={s.tiles}>
        <Card aria-labelledby="h-official">
          <h2 id="h-official">공식 평가 점수</h2>
          {official.available ? (
            <div className={s.score}>
              <span className={s.to}>{official.total}</span>
              <span className={s.from}>/ {official.max}</span>
            </div>
          ) : (
            <p>공식 배점 없음</p>
          )}
          <p className="note">공고 평가표 배점으로 매긴 예상치 · 실제 심사 결과와 다를 수 있습니다 · AI는 등급과 근거만, 점수 환산은 코드가 합니다</p>
        </Card>
        <Card aria-labelledby="h-rubric">
          <h2 id="h-rubric">글 품질 점수 (공통 루브릭)</h2>
          {rubric.before == null ? (
            <p>아직 평가 전</p>
          ) : (
            <div className={s.score}>
              <span className={s.from}>{rubric.before}</span>→<span className={s.to}>{rubric.after}</span>
              {rubric.after != null && rubric.after > rubric.before && <span className={s.plus}>+{Math.round((rubric.after - rubric.before) * 10) / 10}</span>}
            </div>
          )}
          <p className="note">
            완전성·구체성·근거성 등 글의 완성도입니다. 심사 점수나 선정 가능성이 아닙니다 · 지금 버전 → AI 개선본을 쓰면 · 100점 기준 섹션
            평균 · 공식 점수와 합산하지 않습니다
          </p>
        </Card>
      </div>

      {unevaluated.length > 0 && (
        <div className={s.warn}>
          <strong>직접 고친 섹션 {unevaluated.length}개는 아직 평가하지 않았습니다</strong>
          <div className="row">
            <Button variant="primary" size="sm" onClick={reevaluate} disabled={busy}>
              다시 평가
            </Button>
          </div>
        </div>
      )}

      {plan.needs_info.length > 0 && <NeedsInfoCard plan={plan} reload={reload} />}

      {plan.sections.map((sec) => (
        <SectionCard key={sec.key} planId={plan.plan_id} section={sec} busy={busy} reload={reload} onCopy={copy} />
      ))}
    </>
  );
}

function SectionCard({
  planId,
  section,
  busy,
  reload,
  onCopy,
}: {
  planId: number;
  section: PlanSection;
  busy: boolean;
  reload: () => Promise<void>;
  onCopy: (text: string) => void;
}) {
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const { adopted, candidate } = section;

  async function adopt(version: number) {
    try {
      await planApi.adopt(planId, section.key, version);
      toast("AI 개선본을 계획서에 씁니다");
      await reload();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "바꾸지 못했습니다");
    }
  }

  async function save() {
    setSaving(true);
    try {
      await planApi.edit(planId, section.key, draft);
      toast("저장했습니다 · 다시 평가를 눌러 점수를 갱신하세요");
      setEditing(false);
      await reload();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "저장하지 못했습니다");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card aria-labelledby={`h-${section.key}`}>
      <div className={s.cardHead}>
        <h2 id={`h-${section.key}`}>{section.title}</h2>
        <div className="row">
          {adopted && <StatusBadge kind="sectionVersion" value={adopted.source as StatusValue<"sectionVersion">} />}
          {adopted && !adopted.scores && <Badge tone="gray">미평가 · 다시 평가 필요</Badge>}
          {adopted?.scores && <ScoreText v={adopted} />}
        </div>
      </div>

      {!adopted ? (
        <p className="note">(작성되지 않음)</p>
      ) : editing ? (
        <div className={s.field}>
          <label htmlFor={`ed-${section.key}`} className="note">
            직접 편집 · 저장하면 새 버전이 되어 계획서에 쓰입니다
          </label>
          <textarea id={`ed-${section.key}`} className={s.editor} value={draft} onChange={(e) => setDraft(e.target.value)} />
        </div>
      ) : candidate ? (
        <div className={s.cmp}>
          <div className={s.before}>
            <span className={s.lbl}>지금 쓰는 버전 · {versionName(adopted)}</span>
            <p className={s.body}>{adopted.text}</p>
          </div>
          <div className={s.after}>
            <span className={s.lbl}>AI 개선본 {candidate.scores && <ScoreText v={candidate} />}</span>
            <p className={s.body}>{candidate.text}</p>
            <Checks checks={candidate.code_checks} />
          </div>
        </div>
      ) : (
        <p className={s.body}>{adopted.text}</p>
      )}

      {adopted && !editing && <Checks checks={adopted.code_checks} title="코드 검증 (지금 버전)" />}

      {adopted && (
        <div className="row">
          {candidate && !editing && (
            <div className={s.seg} role="group" aria-label="이 섹션에 쓸 버전">
              <button type="button" aria-pressed={false} onClick={() => adopt(candidate.version)} disabled={busy}>
                AI 개선본 쓰기
              </button>
              <button type="button" aria-pressed onClick={() => toast("지금 버전을 그대로 씁니다")}>
                지금 버전 유지
              </button>
            </div>
          )}
          <span className={s.grow} />
          {editing ? (
            <>
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                취소
              </Button>
              <Button size="sm" variant="primary" onClick={save} disabled={saving || !draft.trim() || busy}>
                {saving ? "저장 중…" : "저장"}
              </Button>
            </>
          ) : (
            <>
              <Button size="sm" onClick={() => onCopy(adopted.text)} aria-label={`${section.title} 복사`}>
                복사
              </Button>
              <Button
                size="sm"
                disabled={busy}
                onClick={() => {
                  setDraft(adopted.text);
                  setEditing(true);
                }}
              >
                직접 수정
              </Button>
            </>
          )}
        </div>
      )}
      {adopted && <VersionHistory planId={planId} sectionKey={section.key} busy={busy} onAdopt={adopt} />}
    </Card>
  );
}

function ScoreText({ v }: { v: VersionSummary }) {
  if (!v.scores) return null;
  const { rubric_total, official_total, official_max } = v.scores;
  return (
    <span className="note mono">
      루브릭 {rubric_total}
      {official_max != null ? ` · 공식 ${official_total}/${official_max}` : ""}
    </span>
  );
}

const versionName = (v: { source: string }) =>
  ({ generated: "처음 작성", improved: "AI 개선", user_edit: "직접 수정" })[v.source] ?? v.source;

function Checks({ checks, title }: { checks: CodeCheck[] | null | undefined; title?: string }) {
  if (!checks?.length) return null;
  const failed = checks.filter((c) => !c.ok);
  return (
    <div>
      {title && <h3 className="note">{title}</h3>}
      {failed.length === 0 ? (
        <p className={`note ${s.ok}`}>모두 통과 ({checks.length}개)</p>
      ) : (
        <ul className={s.checks}>
          {failed.map((c) => (
            <li key={c.check}>
              <span>{CHECK_LABELS[c.check] ?? c.check}</span>
              <span className={s.bad}>{describeCheck(c)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function VersionHistory({
  planId,
  sectionKey,
  busy,
  onAdopt,
}: {
  planId: number;
  sectionKey: string;
  busy: boolean;
  onAdopt: (version: number) => void;
}) {
  const [items, setItems] = useState<VersionOut[] | null>(null);
  const [failed, setFailed] = useState(false);

  async function open(e: SyntheticEvent<HTMLDetailsElement>) {
    if (!e.currentTarget.open || items) return;
    try {
      setItems((await planApi.versions(planId, sectionKey)).items);
    } catch {
      setFailed(true);
    }
  }

  return (
    <details className={s.fold} onToggle={open}>
      <summary>버전 기록</summary>
      {failed && <p className="note">버전 기록을 불러오지 못했습니다.</p>}
      {!items && !failed && <Loading />}
      {items && (
        <ul className={s.versions}>
          {[...items].reverse().map((v) => (
            <li key={v.version}>
              <StatusBadge kind="sectionVersion" value={v.source as StatusValue<"sectionVersion">} />
              {v.adopted && <Badge tone="ok">채택</Badge>}
              <span className="note">{formatDate(v.created_at)}</span>
              {v.scores && <span className="note mono">루브릭 {v.scores.rubric_total}</span>}
              <span className={s.grow} />
              {!v.adopted && (
                <Button size="sm" disabled={busy} onClick={() => onAdopt(v.version)}>
                  이 버전 쓰기
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}

function NeedsInfoCard({ plan, reload }: { plan: PlanDetail; reload: () => Promise<void> }) {
  const toast = useToast();
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [sending, setSending] = useState<string | null>(null);
  const bySection = new Map<string, NeedsInfo[]>();
  for (const n of plan.needs_info) bySection.set(n.section_key, [...(bySection.get(n.section_key) ?? []), n]);
  const busy = isBusy(plan.status);

  async function rewrite(sectionKey: string, items: NeedsInfo[]) {
    const inputs: Record<string, string> = {};
    const profile: Record<string, string> = {};
    for (const n of items) {
      const v = (answers[`${sectionKey}:${n.key}`] ?? "").trim();
      if (v) (n.scope === "profile" ? profile : inputs)[n.key] = v;
    }
    setSending(sectionKey);
    try {
      // 표준 키(profile)는 서버가 기업 정보에 저장한다 (다시 생성 권장 표시가 잘못 뜨지 않게, API_SPEC 9-8)
      await planApi.rewrite(plan.plan_id, sectionKey, inputs, profile);
      toast("답을 반영해 이 섹션을 다시 쓰는 중입니다");
      await reload();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "다시 쓰기를 시작하지 못했습니다");
    } finally {
      setSending(null);
    }
  }

  return (
    <Card tone="fix" aria-labelledby="h-needs">
      <div>
        <h2 id="h-needs">추가 정보 필요</h2>
        <p className="note">입력하지 않은 사실은 계획서에 만들어 넣지 않았습니다. 답하면 그 섹션만 다시 씁니다 (결과는 AI 개선본으로 비교 후 고릅니다).</p>
      </div>
      {[...bySection.entries()].map(([key, items]) => {
        const title = plan.sections.find((sec) => sec.key === key)?.title ?? key;
        const ready = items.some((n) => (answers[`${key}:${n.key}`] ?? "").trim());
        return (
          <section key={key} className={s.stack}>
            <h3>{title}</h3>
            {items.map((n) => {
              const id = `need-${key}-${n.key}`;
              return (
                <div key={n.key} className={s.field}>
                  <label htmlFor={id}>
                    {n.label}
                    {n.reason && <span>· {n.reason}</span>}
                  </label>
                  <textarea
                    id={id}
                    rows={2}
                    value={answers[`${key}:${n.key}`] ?? ""}
                    onChange={(e) => setAnswers((prev) => ({ ...prev, [`${key}:${n.key}`]: e.target.value }))}
                  />
                </div>
              );
            })}
            <div className="row">
              <Button size="sm" variant="primary" disabled={!ready || busy || sending !== null} onClick={() => rewrite(key, items)}>
                {sending === key ? "요청 중…" : "답하고 이 섹션 다시 쓰기"}
              </Button>
            </div>
          </section>
        );
      })}
    </Card>
  );
}
