"use client";

import { useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Badge, Card, StatusBadge } from "@/components/ui";
import {
  BLOCKED_REASON_TEXT,
  describeRule,
  evidenceRef,
  flattenRules,
  SEGMENT_LABEL,
  TEMPLATE_SOURCE_LABEL,
  WARNING_LABEL,
  type AnalysisResult,
  type Evidence,
} from "@/lib/analysis";
import { formatDate } from "@/lib/format";
import { StepsBar } from "../../AnalysisParts";
import s from "../../notices.module.css";

type FieldStatus = "found" | "not_found" | "not_applicable" | "unavailable";
type TabKey = "elig" | "basic" | "pref" | "eval" | "form" | "docs";

const REF_DATE: Record<string, string> = {
  date: "지정일",
  notice_date: "공고일",
  deadline: "마감일",
  agreement_date: "협약일",
};

/** 분석 결과: 탭 6개 → 접힌 분석 상세 (prototype 02). 판정 요약은 자격 판정 화면에서. */
export function Result({ result }: { result: AnalysisResult }) {
  const names = useMemo(() => new Map((result.files ?? []).map((f) => [f.file_id, f.name])), [result.files]);
  const rules = flattenRules(result);
  const prefs = result.preferences?.value ?? [];
  const stages = result.evaluation_criteria.value?.stages ?? [];
  const evalCount = stages.reduce((n, st) => n + (st.items ?? []).length, 0);
  const variants = result.template_sections.variants ?? [];
  const docs = result.required_documents?.value ?? [];

  const tabs: [TabKey, string][] = [
    ["elig", `자격·제외 ${rules.length}`],
    ["basic", "지원 내용"],
    ["pref", `우대 ${prefs.length}`],
    ["eval", `평가 기준 ${evalCount}`],
    ["form", variants.length > 1 ? `계획서 양식 ${variants.length}종` : "계획서 양식"],
    ["docs", `제출서류 ${docs.length}`],
  ];
  const [cur, setCur] = useState<TabKey>("elig");
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const onKey = (e: KeyboardEvent, i: number) => {
    const n = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!n) return;
    e.preventDefault();
    const next = tabs[(i + n + tabs.length) % tabs.length][0];
    setCur(next);
    refs.current[next]?.focus();
  };
  const ev = (list: Evidence[] | undefined) => <Refs list={list ?? []} names={names} />;

  const panels: Record<TabKey, ReactNode> = {
    elig: (
      <>
        <PanelHead title="자격 · 제외 조건" status={result.eligibility_rules.status as FieldStatus}>
          {result.eligibility_rules.reference_date && result.eligibility_rules.reference_date.type !== "not_found"
            ? `판단 기준일: ${REF_DATE[result.eligibility_rules.reference_date.type]}${
                result.eligibility_rules.reference_date.value ? ` (${formatDate(result.eligibility_rules.reference_date.value)})` : ""
              } 기준`
            : "판단 기준일: 공고에 없음 → 마감일 기준으로 판정"}
        </PanelHead>
        {rules.length ? (
          <div className={s.tbl}>
            <table>
              <thead>
                <tr>
                  <th>조건</th>
                  <th>공고 기준</th>
                  <th>원문 근거</th>
                </tr>
              </thead>
              <tbody>
                {rules.map(({ rule, group }) => (
                  <tr key={rule.id}>
                    <th scope="row">
                      {group?.first && <span className={s.groupTag}>다음 중 하나 ({group.size}개)</span>}
                      {group && !group.first && <span className={s.groupTag}>또는</span>}
                      <div className="row">
                        {rule.text}
                        {rule.kind === "exclusion" && <Badge tone="no">제외 대상</Badge>}
                        {rule.remediable && <Badge tone="fix">보완 가능</Badge>}
                      </div>
                    </th>
                    <td>
                      {describeRule(rule)}
                      {rule.remediation && <span className={s.ref}>보완: {rule.remediation.text}</span>}
                    </td>
                    <td>{ev(rule.evidence)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <NotFound status={result.eligibility_rules.status as FieldStatus} what="자격 조건" />
        )}
      </>
    ),
    basic: (
      <>
        <PanelHead title="지원 내용" status={(result.basic?.status ?? "not_found") as FieldStatus} />
        {result.basic?.value ? (
          <div className={s.tbl}>
            <table>
              <tbody>
                <InfoRow label="지원 규모·금액" value={result.basic.value.amount} />
                <InfoRow label="지원 내용" value={result.basic.value.support_content} />
                <InfoRow label="신청 방법" value={result.basic.value.apply_method} />
                <InfoRow label="일정" value={result.basic.value.schedule?.length ? result.basic.value.schedule.join("\n") : null} />
              </tbody>
            </table>
            {ev(result.basic.evidence)}
          </div>
        ) : (
          <NotFound status={(result.basic?.status ?? "not_found") as FieldStatus} what="지원 내용" />
        )}
      </>
    ),
    pref: (
      <>
        <PanelHead title="우대 조건" status={(result.preferences?.status ?? "not_found") as FieldStatus}>
          자격이 아니라 계획서 평가에 반영됩니다
        </PanelHead>
        {prefs.length ? (
          <div className={s.tbl}>
            <table>
              <thead>
                <tr>
                  <th>구분</th>
                  <th>내용</th>
                  <th className={s.num}>점수</th>
                  <th>근거</th>
                </tr>
              </thead>
              <tbody>
                {prefs.map((p, i) => (
                  <tr key={i}>
                    <th scope="row">{result.preferences?.type === "priority_rank" ? "우선 선정" : "가점"}</th>
                    <td>{p.text}</td>
                    <td className={s.num}>{p.points != null ? `${p.points}점` : "—"}</td>
                    <td>{ev(p.evidence)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <NotFound status={(result.preferences?.status ?? "not_found") as FieldStatus} what="우대 조건" />
        )}
      </>
    ),
    eval: (
      <>
        <PanelHead title="평가 기준" status={result.evaluation_criteria.status as FieldStatus} />
        {stages.length ? (
          stages.map(({ items = [], ...st }) => (
            <div key={st.order} className={s.tbl}>
              <h3>
                {st.order}. {st.name}
                {st.method && <span className="note"> · {st.method}</span>}
                {st.pass_rule && <span className="note"> · {st.pass_rule}</span>}
              </h3>
              {items.length > 0 && (
                <table>
                  <thead>
                    <tr>
                      <th>평가 항목</th>
                      <th>세부 기준</th>
                      <th className={s.num}>배점</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((it) => (
                      <tr key={it.id}>
                        <th scope="row">{it.name}</th>
                        <td className={s.quote}>{it.description ?? ""}</td>
                        <td className={s.num}>{it.points ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                  {items.every((it) => it.points != null) && (
                    <tfoot>
                      <tr>
                        <th scope="row">합계</th>
                        <td />
                        <td className={s.num}>{items.reduce((n, it) => n + (it.points ?? 0), 0)}</td>
                      </tr>
                    </tfoot>
                  )}
                </table>
              )}
            </div>
          ))
        ) : (
          <NotFound status={result.evaluation_criteria.status as FieldStatus} what="평가 기준" />
        )}
        {stages.length > 0 && ev(result.evaluation_criteria.evidence)}
      </>
    ),
    form: <TemplatePanel result={result} names={names} />,
    docs: (
      <>
        <PanelHead title="제출서류" status={(result.required_documents?.status ?? "not_found") as FieldStatus} />
        {docs.length ? (
          <>
            <ul className={s.chips}>
              {docs.map((d, i) => (
                <li key={i}>
                  {d.name}
                  {!d.required && <span className="note"> (해당자)</span>}
                  {d.note && <span className="note"> · {d.note}</span>}
                </li>
              ))}
            </ul>
            {ev(result.required_documents?.evidence)}
          </>
        ) : (
          <NotFound status={(result.required_documents?.status ?? "not_found") as FieldStatus} what="제출서류" />
        )}
      </>
    ),
  };

  return (
    <>
      <Card className="pad0" aria-label="분석 항목" style={{ padding: 0, gap: 0 }}>
        <div className={s.tabs} role="tablist" aria-label="분석 항목">
          {tabs.map(([k, label], i) => (
            <button
              key={k}
              ref={(el) => {
                refs.current[k] = el;
              }}
              type="button"
              role="tab"
              id={`tab-${k}`}
              aria-selected={cur === k}
              aria-controls={`panel-${k}`}
              tabIndex={cur === k ? 0 : -1}
              onClick={() => setCur(k)}
              onKeyDown={(e) => onKey(e, i)}
            >
              {label}
            </button>
          ))}
        </div>
        <div className={s.panel} role="tabpanel" id={`panel-${cur}`} aria-labelledby={`tab-${cur}`} tabIndex={0}>
          {panels[cur]}
        </div>
      </Card>
      <Details result={result} />
    </>
  );
}

function PanelHead({ title, status, children }: { title: string; status: FieldStatus; children?: ReactNode }) {
  return (
    <div className={s.panelHead}>
      <h2>{title}</h2>
      <span className="row">
        {children && <span className="note">{children}</span>}
        <StatusBadge kind="extraction" value={status} />
      </span>
    </div>
  );
}

/** not_found를 "조건 없음"으로 읽지 않게 (FR-ANA-09). */
function NotFound({ status, what }: { status: FieldStatus; what: string }) {
  const text =
    status === "unavailable"
      ? `${what}이(가) 있을 파일을 읽지 못해 확인할 수 없습니다. 원문에서 확인해 주세요.`
      : status === "not_applicable"
        ? `이 공고에는 ${what}이(가) 해당하지 않습니다.`
        : `문서에서 ${what}을(를) 찾지 못했습니다. 없다는 뜻이 아니니 원문에서 확인해 주세요.`;
  return <p className="note">{text}</p>;
}

function InfoRow({ label, value }: { label: string; value: string | null | undefined }) {
  if (!value) return null;
  return (
    <tr>
      <th scope="row">{label}</th>
      <td className={s.pre}>{value}</td>
    </tr>
  );
}

function Refs({ list, names }: { list: Evidence[]; names: Map<number, string> }) {
  if (!list.length) return null;
  return (
    <div>
      {list.map((e, i) => (
        <div key={i}>
          <span className={s.quote}>“{e.quote}”</span>
          <span className={s.ref}>{evidenceRef(e, names)}</span>
        </div>
      ))}
    </div>
  );
}

function TemplatePanel({ result, names }: { result: AnalysisResult; names: Map<number, string> }) {
  const variants = result.template_sections.variants ?? [];
  const [pick, setPick] = useState(0);
  const v = variants[Math.min(pick, variants.length - 1)];
  const source = result.template_source;
  const ref = result.template_ref && /^\d+$/.test(result.template_ref) ? names.get(Number(result.template_ref)) : null;
  return (
    <>
      <div className={s.panelHead}>
        <h2>사업계획서 양식</h2>
        <Badge tone={source === "blocked" ? "no" : source === "default" ? "fix" : "ok"}>
          {TEMPLATE_SOURCE_LABEL[source]}
          {ref ? ` · ${ref}` : ""}
        </Badge>
      </div>
      {source === "blocked" && <p className="note">{BLOCKED_REASON_TEXT[result.blocked_reason ?? ""] ?? "계획서를 만들 수 없는 공고입니다."}</p>}
      {source === "default" && <p className="note">공고에서 사업계획서 양식을 찾지 못해 기본 양식(PSST)으로 만듭니다. 공고 요구와 다를 수 있습니다.</p>}
      {variants.length > 1 && (
        <div className="row" role="group" aria-label="양식 종류">
          <span className="note">공고가 대상에 따라 양식 {variants.length}종을 줍니다</span>
          {variants.map((x, i) => (
            <button key={x.name} type="button" className={s.tag} aria-pressed={i === pick} onClick={() => setPick(i)} style={{ minHeight: 36 }}>
              {x.name}
            </button>
          ))}
        </div>
      )}
      {v && (
        <ol className={s.secGrid}>
          {v.sections.map((sec) => (
            <li key={sec.key}>
              <strong>{sec.title}</strong>
              {sec.guidance && <span>{sec.guidance}</span>}
              <span>
                {[sec.max_chars ? `${sec.max_chars.toLocaleString("ko-KR")}자 이내` : null, sec.blind ? "블라인드" : null, sec.official_criteria?.length ? `평가: ${sec.official_criteria.map((c) => c.name).join(", ")}` : null]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            </li>
          ))}
        </ol>
      )}
    </>
  );
}

function Details({ result }: { result: AnalysisResult }) {
  const warnings = result.warnings ?? [];
  const segments = (result.files ?? []).flatMap((f) => (f.segments ?? []).map((seg) => ({ file: f.name, ...seg })));
  return (
    <details className={s.fold}>
      <summary>
        <strong>분석 상세</strong>
        <span className="note">
          처리 과정 · 문서 구간 {segments.length}개 · 확인 필요 {warnings.length}건
        </span>
      </summary>
      <div className={s.foldBody}>
        <div>
          <p className="note">{formatDate(result.analyzed_at)} 분석 · 모든 사용자가 이 결과를 같이 씁니다 · 추출 형식 {result.schema_version}</p>
          <StepsBar step="store" done />
        </div>
        <div className={s.tbl}>
          <h3>문서 구간 분류</h3>
          <p className="note">파일을 구간으로 나눠 공고당 하나로 합쳤습니다. 내용이 다르면 공고문 &gt; 시행지침 &gt; 기타 순서로 따릅니다.</p>
          <table>
            <thead>
              <tr>
                <th>파일</th>
                <th>구간 (줄)</th>
                <th>문서 유형</th>
              </tr>
            </thead>
            <tbody>
              {segments.map((seg, i) => (
                <tr key={i}>
                  <th scope="row" style={{ fontWeight: 500 }}>
                    {seg.file}
                  </th>
                  <td className="mono">
                    {seg.lines[0]}~{seg.lines[1]}
                  </td>
                  <td>
                    {SEGMENT_LABEL[seg.type] ?? seg.type}
                    {seg.variant && <span className="note"> ({seg.variant})</span>}
                    {seg.duplicate_of && <span className="note"> · 별도 서식 파일과 같은 내용</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {warnings.length > 0 && (
          <div>
            <h3>확인 필요 {warnings.length}건</h3>
            <ul style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {warnings.map((w, i) => (
                <li key={i} className={s.warnBox}>
                  <strong>{WARNING_LABEL[w.code] ?? w.code}</strong>
                  <span>{w.message}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </details>
  );
}
