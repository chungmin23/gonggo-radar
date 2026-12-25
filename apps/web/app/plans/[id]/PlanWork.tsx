"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type SyntheticEvent } from "react";
import { Badge, Button, ButtonLink, Card, ErrorState, Loading, PageHeader, Spinner, StatusBadge, useToast } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { formatDate } from "@/lib/format";
import {
  ADVISORY_CHECKS,
  CHECK_LABELS,
  DEFAULT_TEMPLATE_NOTE,
  planTemplateText,
  STEP_LABELS,
  STEP_ORDER,
  charCount,
  describeCheck,
  fullText,
  getPlanMeta,
  isBusy,
  keptKey,
  loadKept,
  needsBySection,
  PASS_GRADE,
  pendingCandidates,
  planApi,
  rewriteBody,
  rubricRows,
  saveKept,
  SECTION_STATE,
  scoreGain,
  sectionState,
  type CodeCheck,
  type NeedsInfo,
  type PlanDetail,
  type PlanMeta,
  type PlanSection,
  type PlanStep,
  type RubricGrade,
  type RubricRow,
  type VersionOut,
  type VersionSummary,
} from "@/lib/plans";
import type { StatusValue } from "@/lib/status";
import { CopyButton } from "../CopyButton";
import { PendingBanner } from "../PendingBanner";
import s from "../plans.module.css";
import { useExport } from "../useExport";

const POLL_MS = 2500;

/** 평가·개선 화면 (FR-PLN-09·10·11·16·17, API_SPEC 9-3~9-8). 본문을 먼저 보여 주고, 섹션 안에서 고치고 다시 개선합니다 */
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
  const written = plan.sections.some((sec) => sec.adopted);
  return (
    <>
      {crumb}
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end", gap: 16 }}>
        <PageHeader title="사업계획서 평가·개선" lead={`${lead} 기준`} />
        {!written && <Steps plan={plan} />}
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
      {busy && !written ? (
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
      {written && <Result plan={plan} reload={load} />}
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
  const [meta, setMeta] = useState<PlanMeta | null>(null);
  // '지금 버전 유지'는 아직 서버에 저장하지 않으므로 같은 탭 안에서만 기억합니다 (문서 보기와 함께 씀)
  const [kept, setKept] = useState<ReadonlySet<string>>(() => loadKept(plan.plan_id));
  const [openCompare, setOpenCompare] = useState<ReadonlySet<string>>(new Set());
  const [rewriting, setRewriting] = useState<string | null>(null);
  const [scrollTo, setScrollTo] = useState<{ key: string; n: number } | null>(null);

  useEffect(() => {
    getPlanMeta(plan.plan_id).then(setMeta, () => setMeta(null));
  }, [plan.plan_id]);

  // 다시 개선이 끝나면 그 섹션의 비교를 열고 그 자리로 이동
  if (rewriting && !busy) {
    setRewriting(null);
    setOpenCompare((prev) => new Set(prev).add(rewriting));
    setScrollTo((prev) => ({ key: rewriting, n: (prev?.n ?? 0) + 1 }));
  }
  useEffect(() => {
    if (scrollTo) document.getElementById(`sec-${scrollTo.key}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [scrollTo]);

  const toggleCompare = (key: string, open: boolean) =>
    setOpenCompare((prev) => {
      const next = new Set(prev);
      if (open) next.add(key);
      else next.delete(key);
      return next;
    });

  const unevaluated = plan.sections.filter((sec) => sec.adopted && !sec.adopted.scores);
  const needs = needsBySection(plan.needs_info);
  const pending = pendingCandidates(plan.sections, kept);
  const { rubric, official } = plan.totals;

  async function reevaluateAll() {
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
      <div className={s.workBar} role="toolbar" aria-label="계획서 도구">
        <div className={s.workTitle}>
          <strong>{meta ? `${meta.companyName} · ${meta.announcementTitle}` : "사업계획서"}</strong>
          <span className="note mono">
            {busy ? (
              <span className="row" style={{ gap: 6 }}>
                <Spinner /> AI 작업 중 · 끝나면 자동으로 갱신됩니다
              </span>
            ) : (
              <>
                글 완성도 {rubric.before ?? "평가 전"}
                {pending.length > 0 && rubric.after != null && rubric.after !== rubric.before && ` · 개선본 모두 적용 시 ${rubric.after}`}
                {official.available && ` · 공고 기준 AI 예상 ${official.total}/${official.max}`}
              </>
            )}
          </span>
        </div>
        {/* 문서 보기는 완성된 계획서만 보여 주므로, 작업 중·실패면 눌러도 막힘 화면으로 가지 않게 끔 */}
        {plan.status === "done" ? (
          <ButtonLink size="sm" variant="primary" href={`/plans/${plan.plan_id}/document`}>
            사업계획서 보기
          </ButtonLink>
        ) : (
          <Button size="sm" variant="primary" disabled title={busy ? "AI 작업이 끝나면 볼 수 있습니다" : "계획서가 완성되지 않았습니다"}>
            사업계획서 보기
          </Button>
        )}
        <CopyButton size="sm" onCopy={() => copy(fullText(plan.sections.map((sec) => ({ title: sec.title, text: sec.adopted?.text }))))}>
          전체 복사
        </CopyButton>
        <Button size="sm" onClick={downloadDocx} disabled={busy || downloading}>
          {downloading ? "만드는 중…" : "DOCX로 받기"}
        </Button>
      </div>

      <PendingBanner plan={plan} reload={reload} kept={kept} />

      {unevaluated.length > 0 && (
        <div className={s.warn}>
          <strong>직접 고친 섹션 {unevaluated.length}개는 점수를 아직 갱신하지 않았습니다</strong>
          <div className="row">
            <Button variant="primary" size="sm" onClick={reevaluateAll} disabled={busy}>
              모두 다시 평가
            </Button>
          </div>
        </div>
      )}

      <div className={s.workLayout}>
        <nav className={s.rail} aria-label="섹션 목록">
          <span className="note">섹션 {plan.sections.length}개</span>
          {plan.sections.map((sec) => {
            const count = needs.get(sec.key)?.length ?? 0;
            const state = sectionState(sec, count, sec.candidate ? kept.has(keptKey(sec.key, sec.candidate.version)) : false);
            const [label, tone] = SECTION_STATE[state];
            return (
              <a key={sec.key} href={`#sec-${sec.key}`}>
                <span className={s.railTitle}>{sec.title}</span>
                <span className="row" style={{ gap: 6 }}>
                  <Badge tone={tone}>{state === "needs" ? `${label} ${count}` : label}</Badge>
                  {sec.adopted?.scores && <span className="note mono">{sec.adopted.scores.rubric_total}</span>}
                </span>
              </a>
            );
          })}
        </nav>
        <div className={s.workMain}>
          {plan.sections.map((sec) => (
            <SectionCard
              key={sec.key}
              planId={plan.plan_id}
              section={sec}
              needs={needs.get(sec.key) ?? []}
              busy={busy}
              rewriting={rewriting === sec.key && busy}
              compareOpen={openCompare.has(sec.key)}
              kept={sec.candidate ? kept.has(keptKey(sec.key, sec.candidate.version)) : false}
              onCompare={(open) => toggleCompare(sec.key, open)}
              onKeep={(version) => {
                setKept((prev) => {
                  const next = new Set(prev).add(keptKey(sec.key, version));
                  saveKept(plan.plan_id, next);
                  return next;
                });
                toggleCompare(sec.key, false);
                toast("지금 버전을 그대로 씁니다");
              }}
              onRewrite={() => setRewriting(sec.key)}
              reload={reload}
              onCopy={copy}
            />
          ))}

          <details className={s.fold}>
            <summary>평가 상세 보기</summary>
            <div className={s.tiles} style={{ marginTop: 12 }}>
              <Card aria-labelledby="h-official">
                <h2 id="h-official">공고 기준 AI 예상 점수</h2>
                {official.available ? (
                  <div className={s.score}>
                    <span className={s.to}>{official.total}</span>
                    <span className={s.from}>/ {official.max}</span>
                  </div>
                ) : (
                  <p>공고 평가표 배점 없음</p>
                )}
                <p className="note">공고 평가표 배점으로 매긴 예상치입니다. 실제 심사 결과가 아닙니다 · AI는 등급과 근거만, 점수 환산은 코드가 합니다</p>
              </Card>
              <Card aria-labelledby="h-rubric">
                <h2 id="h-rubric">글 완성도</h2>
                {rubric.before == null ? (
                  <p>아직 평가 전</p>
                ) : (
                  <div className={s.score}>
                    <span className={s.to}>{rubric.before}</span>
                    <span className={s.from}>지금 문서</span>
                    {rubric.after != null && rubric.after !== rubric.before && (
                      <span className={s.plus}>
                        개선본 모두 적용 시 {rubric.after}
                      </span>
                    )}
                  </div>
                )}
                <p className="note">완전성·구체성·근거성 등 글의 완성도입니다 · 100점 기준 섹션 평균 · 심사 점수나 선정 가능성이 아니며 공고 기준 점수와 합산하지 않습니다</p>
              </Card>
            </div>
          </details>
        </div>
      </div>
    </>
  );
}

function SectionCard({
  planId,
  section,
  needs,
  busy,
  rewriting,
  compareOpen,
  kept,
  onCompare,
  onKeep,
  onRewrite,
  reload,
  onCopy,
}: {
  planId: number;
  section: PlanSection;
  needs: NeedsInfo[];
  busy: boolean;
  rewriting: boolean;
  compareOpen: boolean;
  kept: boolean;
  onCompare: (open: boolean) => void;
  onKeep: (version: number) => void;
  onRewrite: () => void;
  reload: () => Promise<void>;
  onCopy: (text: string) => Promise<boolean>;
}) {
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const editorRef = useRef<HTMLTextAreaElement>(null);
  const { adopted, candidate } = section;
  const gain = scoreGain(section);
  const answered = needs.some((n) => (answers[n.key] ?? "").trim());

  useEffect(() => {
    if (editing) editorRef.current?.focus();
  }, [editing]);

  async function adopt(version: number) {
    try {
      await planApi.adopt(planId, section.key, version);
      toast("AI 개선본을 계획서에 씁니다");
      onCompare(false);
      await reload();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "바꾸지 못했습니다");
    }
  }

  async function save() {
    setSaving(true);
    try {
      await planApi.edit(planId, section.key, draft);
      toast("저장했습니다 · 이 내용으로 다시 평가하거나 AI로 다시 개선할 수 있습니다");
      setEditing(false);
      await reload();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "저장하지 못했습니다");
    } finally {
      setSaving(false);
    }
  }

  async function reevaluate() {
    try {
      await planApi.reevaluate(planId, [section.key]);
      toast("이 섹션을 다시 평가합니다");
      await reload();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "다시 평가를 시작하지 못했습니다");
    }
  }

  async function rewrite() {
    const { inputs, profile } = rewriteBody(needs, answers);
    try {
      await planApi.rewrite(planId, section.key, inputs, profile);
      toast(answered ? "답을 반영해 이 섹션을 다시 쓰는 중입니다" : "지금 버전을 바탕으로 이 섹션을 다시 쓰는 중입니다");
      setAnswers({});
      await reload(); // 작업 중(running)으로 바뀐 뒤에 표시해야 끝났을 때를 알 수 있음
      onRewrite();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "다시 개선을 시작하지 못했습니다");
    }
  }

  return (
    <Card id={`sec-${section.key}`} className={s.secCard} aria-labelledby={`h-${section.key}`}>
      <div className={s.cardHead}>
        <h2 id={`h-${section.key}`}>{section.title}</h2>
        <div className="row">
          {adopted && <StatusBadge kind="sectionVersion" value={adopted.source as StatusValue<"sectionVersion">} />}
          {adopted && !adopted.scores && <Badge tone="gray">점수 갱신 전</Badge>}
          {adopted?.scores && <ScoreText v={adopted} />}
          {candidate && !kept && <Badge tone="acc">AI 개선본 있음{gain != null && gain > 0 ? ` · +${gain}점` : ""}</Badge>}
          {candidate && kept && <Badge tone="gray">지금 버전 유지</Badge>}
        </div>
      </div>

      {!adopted ? (
        <p className="note">(작성되지 않음)</p>
      ) : rewriting ? (
        <div className={s.stack} aria-live="polite">
          <div className="row">
            <Spinner />
            <strong>AI가 이 섹션을 다시 쓰는 중</strong>
            <span className="note">개선 → 작성 조건 확인 → 평가 · 끝나면 비교가 열립니다</span>
          </div>
          <p className={`${s.body} ${s.dim}`}>{adopted.text}</p>
        </div>
      ) : editing ? (
        <div className={s.field}>
          <label htmlFor={`ed-${section.key}`} className="note">
            직접 수정 · 저장하면 새 버전이 되어 문서에 들어갑니다
          </label>
          <textarea ref={editorRef} id={`ed-${section.key}`} className={s.editor} value={draft} onChange={(e) => setDraft(e.target.value)} />
          <span className="note mono">{charCount(draft)}</span>
        </div>
      ) : candidate && compareOpen ? (
        <div className={s.cmp}>
          <div className={s.before}>
            <span className={s.lbl}>
              지금 문서에 들어간 버전 · {versionName(adopted)} {adopted.scores && <ScoreText v={adopted} />}
            </span>
            <p className={s.body}>{adopted.text}</p>
          </div>
          <div className={s.after}>
            <span className={s.lbl}>AI 개선본 {candidate.scores && <ScoreText v={candidate} />}</span>
            <p className={s.body}>{candidate.text}</p>
            <Checks checks={candidate.code_checks} title="작성 조건 확인 (개선본)" />
          </div>
        </div>
      ) : (
        <p className={s.body}>{adopted.text}</p>
      )}

      {adopted && !editing && !rewriting && <Checks checks={adopted.code_checks} title="작성 조건 확인" />}

      {adopted && needs.length > 0 && !editing && !rewriting && (
        <details className={`${s.fold} ${s.needs}`}>
          <summary>
            보완하면 좋은 점 {needs.length}개 · 답하면 다시 개선할 때 반영됩니다
          </summary>
          <p className="note">입력하지 않은 사실은 계획서에 만들어 넣지 않았습니다.</p>
          {needs.map((n) => {
            const id = `need-${section.key}-${n.key}`;
            return (
              <div key={n.key} className={s.field}>
                <label htmlFor={id}>
                  {n.label}
                  {n.reason && <span>· {n.reason}</span>}
                </label>
                <textarea id={id} rows={2} value={answers[n.key] ?? ""} onChange={(e) => setAnswers((prev) => ({ ...prev, [n.key]: e.target.value }))} />
              </div>
            );
          })}
        </details>
      )}

      {adopted && !rewriting && (
        <div className="row">
          {candidate && !editing && compareOpen && (
            <>
              <Button size="sm" variant="primary" onClick={() => adopt(candidate.version)} disabled={busy}>
                개선본 적용
              </Button>
              <Button size="sm" onClick={() => onKeep(candidate.version)}>
                지금 버전 유지
              </Button>
              <Button size="sm" variant="ghost" onClick={() => onCompare(false)}>
                접기
              </Button>
            </>
          )}
          {candidate && !editing && !compareOpen && (
            <Button size="sm" onClick={() => onCompare(true)}>
              AI 개선본과 비교
            </Button>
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
              <CopyButton size="sm" onCopy={() => onCopy(adopted.text)} aria-label={`${section.title} 복사`} />
              <Button
                size="sm"
                disabled={busy}
                onClick={() => {
                  setDraft(adopted.text);
                  setEditing(true);
                }}
              >
                수정
              </Button>
              {!adopted.scores && (
                <Button size="sm" onClick={reevaluate} disabled={busy}>
                  다시 평가
                </Button>
              )}
              <Button size="sm" variant={!adopted.scores || answered ? "primary" : undefined} onClick={rewrite} disabled={busy}>
                {answered ? "답하고 AI로 다시 개선" : "AI로 다시 개선"}
              </Button>
            </>
          )}
        </div>
      )}
      {adopted?.scores && !editing && !rewriting && <EvidenceFold planId={planId} sectionKey={section.key} candidateVersion={candidate?.version ?? null} />}
      {adopted && <VersionHistory planId={planId} sectionKey={section.key} busy={busy} onAdopt={adopt} />}
    </Card>
  );
}

function ScoreText({ v }: { v: VersionSummary }) {
  if (!v.scores) return null;
  const { rubric_total, official_total, official_max } = v.scores;
  return (
    <span className="note mono">
      글 완성도 {rubric_total}
      {official_max != null ? ` · 공고 기준 ${official_total}/${official_max}` : ""}
    </span>
  );
}

const versionName = (v: { source: string }) =>
  ({ generated: "처음 작성", improved: "AI 개선", user_edit: "직접 수정" })[v.source] ?? v.source;

function Checks({ checks, title }: { checks: CodeCheck[] | null | undefined; title?: string }) {
  if (!checks?.length) return null;
  // 참고 검사(문체·정량 지표)는 실패해도 빨간색이 아니라 '참고'로, 통과 개수는 필수 검사만 셉니다
  const required = checks.filter((c) => !ADVISORY_CHECKS.has(c.check));
  const failed = required.filter((c) => !c.ok);
  const hints = checks.filter((c) => ADVISORY_CHECKS.has(c.check) && !c.ok);
  return (
    <div>
      {title && <h3 className="note">{title}</h3>}
      {failed.length === 0 && <p className={`note ${s.ok}`}>모두 통과 ({required.length}개)</p>}
      {failed.length + hints.length > 0 && (
        <ul className={s.checks}>
          {failed.map((c) => (
            <li key={c.check}>
              <span>{CHECK_LABELS[c.check] ?? c.check}</span>
              <span className={s.bad}>{describeCheck(c)}</span>
            </li>
          ))}
          {hints.map((c) => (
            <li key={c.check}>
              <span>
                <Badge tone="gray">참고</Badge> {CHECK_LABELS[c.check] ?? c.check}
              </span>
              <span className="note">{describeCheck(c)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** 평가 근거: 루브릭 항목별 등급·인용·이유. 개선본이 있으면 항목별로 무엇이 올랐는지 나란히 (펼칠 때 읽음) */
function EvidenceFold({ planId, sectionKey, candidateVersion }: { planId: number; sectionKey: string; candidateVersion: number | null }) {
  const [rows, setRows] = useState<RubricRow[] | null>(null);
  const [failed, setFailed] = useState(false);
  const compare = candidateVersion !== null;

  async function open(e: SyntheticEvent<HTMLDetailsElement>) {
    if (!e.currentTarget.open) return;
    try {
      // 열 때마다 새로 읽음 (다시 평가·개선으로 바뀌었을 수 있음)
      const items = (await planApi.versions(planId, sectionKey)).items;
      const now = items.find((v) => v.adopted)?.evaluation;
      setRows(rubricRows(now, compare ? (items.find((v) => v.version === candidateVersion)?.evaluation ?? null) : undefined));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }

  const gradeText = (g: RubricGrade | null, invalid: boolean) => (invalid ? "인용 무효" : g ? `${g.grade}/5` : "-");
  return (
    <details className={s.fold} onToggle={open}>
      <summary>평가 근거 보기{compare ? " · 개선본과 항목별 비교" : ""}</summary>
      {failed && <p className="note">평가 근거를 불러오지 못했습니다.</p>}
      {!rows && !failed && <Loading />}
      {rows && (
        <ul className={s.evidence}>
          {rows.map((r) => {
            const diff = r.now && r.next && !r.nowInvalid && !r.nextInvalid ? r.next.grade - r.now.grade : null;
            const shown = compare && r.next ? r.next : r.now;
            return (
              <li key={r.item}>
                <div className={s.evHead}>
                  <strong>{r.label}</strong>
                  <span className="mono">
                    {gradeText(r.now, r.nowInvalid)}
                    {compare && ` → ${gradeText(r.next, r.nextInvalid)}`}
                  </span>
                  {diff !== null && diff !== 0 && <Badge tone={diff > 0 ? "ok" : "gray"}>{diff > 0 ? `+${diff}` : diff}</Badge>}
                </div>
                {shown?.reason && (
                  <p>
                    {compare && r.next && <span className="note">개선본 · </span>}
                    {shown.reason}
                  </p>
                )}
                {shown?.quote && <blockquote className={s.quote}>“{shown.quote}”</blockquote>}
                {shown?.suggestion && shown.grade < PASS_GRADE && <p className="note">고칠 점: {shown.suggestion}</p>}
                {(r.nowInvalid || r.nextInvalid) && <p className="note">평가 AI가 본문에 없는 문장을 인용해 이 항목은 점수에서 뺐습니다.</p>}
              </li>
            );
          })}
        </ul>
      )}
      <p className="note">등급 0~5 · {PASS_GRADE} 미만이면 AI가 고칠 대상으로 봅니다 · AI는 등급과 근거만 내고 점수 환산은 코드가 합니다</p>
    </details>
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
    if (!e.currentTarget.open) return;
    try {
      // 열 때마다 새로 읽음 (수정·다시 개선으로 버전이 늘었을 수 있음)
      setItems((await planApi.versions(planId, sectionKey)).items);
      setFailed(false);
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
              {v.adopted && <Badge tone="ok">문서에 들어감</Badge>}
              <span className="note">{formatDate(v.created_at)}</span>
              {v.scores && <span className="note mono">글 완성도 {v.scores.rubric_total}</span>}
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
