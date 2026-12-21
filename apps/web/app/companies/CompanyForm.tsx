"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { Button, Card, EmptyState, ErrorState, Loading, PageHeader, useToast } from "@/components/ui";
import {
  COMPANY_KIND_LABEL,
  CompanyFieldError,
  companyKind,
  companyOptions,
  deleteCompany,
  getCompany,
  saveCompany,
  type CompanyKind,
  type CompanyOptions,
  EMPTY_COMPANY_FORM,
  parseCompanyForm,
  profileCompleteness,
  SIZE_NOT_APPLICABLE,
  toCompanyForm,
  withCompanySize,
  withPreFounder,
  type CompanyForm as Form,
} from "@/lib/companies";
import { useSelectedCompany } from "@/components/CompanyContext";
import { Avatar, CompanyEditLayout } from "./CompanyList";
import s from "./companies.module.css";

type Target = { id: number; owner_id: string | null; based_on: number | null };
/** 기업 추가 · 수정 (FR-CO-02·03·04·07). id가 없으면 새 기업. */
export function CompanyForm({ id }: { id: number | null }) {
  const router = useRouter();
  const toast = useToast();
  const { companies, reload, select } = useSelectedCompany();
  const [target, setTarget] = useState<Target | null | undefined>(id === null ? null : undefined);
  const [form, setForm] = useState<Form>(EMPTY_COMPANY_FORM);
  // 규모에서 "해당 없음"을 골라 예비창업자 여부를 함께 바꿨을 때만 안내
  const [preFounderNote, setPreFounderNote] = useState(false);
  const [options, setOptions] = useState<CompanyOptions | null>(null);
  const [failed, setFailed] = useState(false);
  const [errors, setErrors] = useState<Partial<Record<keyof Form, string>>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    companyOptions()
      .then((o) => !cancelled && setOptions(o))
      .catch(() => !cancelled && setFailed(true));
    if (id !== null)
      getCompany(id)
        .then((c) => {
          if (cancelled) return;
          setTarget(c ? { id: c.id, owner_id: c.owner_id, based_on: c.based_on } : null);
          if (c) setForm(toCompanyForm(c));
        })
        .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, [id]);

  const kind: CompanyKind | null = target ? companyKind(target) : null;
  const crumb = (
    <nav className={s.crumb} aria-label="경로">
      <Link href="/companies">기업 관리</Link> › {id === null ? "새 기업" : form.name || "기업 정보"}
    </nav>
  );
  const shell = (head: ReactNode, body: ReactNode, side?: ReactNode) => (
    <CompanyEditLayout
      selected={id ?? "new"}
      head={
        <>
          {crumb}
          {head}
        </>
      }
      side={side}
    >
      {body}
    </CompanyEditLayout>
  );
  if (failed) return shell(null, <ErrorState title="기업 정보를 불러오지 못했습니다" onRetry={() => location.reload()} />);
  if (target === undefined || !options) return shell(null, <Loading />);
  if (id !== null && target === null) return shell(null, <EmptyState title="없는 기업입니다">삭제되었거나 볼 수 없는 기업입니다.</EmptyState>);

  const set = (key: keyof Form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }));
  // 기업 규모 "해당 없음(예비창업자)"과 예비창업자 여부는 함께 바꿉니다
  const setSize = (e: { target: { value: string } }) => {
    setForm((f) => withCompanySize(f, e.target.value));
    setPreFounderNote(e.target.value === SIZE_NOT_APPLICABLE);
  };
  const setPreFounder = (e: { target: { value: string } }) => {
    setForm((f) => withPreFounder(f, e.target.value));
    setPreFounderNote(false);
  };
  // 시도를 바꾸면 그 시도에 없는 시군구는 지웁니다
  const setSido = (sido: "region" | "founder_region", sgg: "region_sigungu" | "founder_sigungu") => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [sido]: e.target.value, [sgg]: (options.sigungu[e.target.value] ?? []).includes(f[sgg]) ? f[sgg] : "" }));

  const save = async () => {
    const { values, errors } = parseCompanyForm(form);
    setErrors(errors);
    if (Object.keys(errors).length) return;
    setBusy(true);
    try {
      const savedId = await saveCompany(target, values);
      // 헤더 기업 목록을 새로 읽고, 저장한 기업(샘플이면 내 사본)을 기준 기업으로
      await reload();
      select(savedId);
      toast(kind === "sample" ? "내 사본으로 저장했습니다. 샘플 원본은 그대로입니다" : "저장했습니다");
      router.push("/companies");
    } catch (e) {
      if (e instanceof CompanyFieldError) {
        setErrors(e.errors);
        toast("입력 값을 확인해 주세요");
        setBusy(false);
        return;
      }
      const code = (e as { code?: string }).code;
      toast(code === "23514" ? "입력 값을 확인해 주세요 (허용되지 않는 값이 있습니다)" : "저장하지 못했습니다. 잠시 후 다시 시도해 주세요");
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!target) return;
    const msg = kind === "copy" ? "내 사본을 지우고 샘플로 되돌릴까요? 고친 값은 사라집니다." : "이 기업을 삭제할까요? 되돌릴 수 없습니다.";
    if (!window.confirm(msg)) return;
    setBusy(true);
    try {
      await deleteCompany(target.id);
      await reload();
      toast(kind === "copy" ? "샘플로 되돌렸습니다" : "삭제했습니다");
      router.push("/companies");
    } catch {
      toast("삭제하지 못했습니다");
      setBusy(false);
    }
  };

  const tri = (name: "is_pre_founder" | "is_registered", label: string) => (
    <label className={s.field}>
      <span>{label}</span>
      <select value={form[name]} onChange={name === "is_pre_founder" ? setPreFounder : set(name)}>
        <option value="">모름</option>
        <option value="true">예</option>
        <option value="false">아니오</option>
      </select>
    </label>
  );

  // 소재지·대표자 거주지 시군구: 시도를 고른 뒤 그 시도의 목록에서 고릅니다 (세종은 없음)
  const sigungu = (sido: "region" | "founder_region", sgg: "region_sigungu" | "founder_sigungu", label: string) => {
    const list = options.sigungu[form[sido]] ?? [];
    const none = form[sido] !== "" && list.length === 0;
    return (
      <label className={s.field}>
        <span>{label}</span>
        <select value={form[sgg]} onChange={set(sgg)} disabled={form[sido] === "" || none} aria-invalid={!!errors[sgg]}>
          <option value="">{form[sido] === "" ? "시도를 먼저 고르세요" : none ? "시군구 없음" : "모름"}</option>
          {list.map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
        {errors[sgg] && <span className={s.err}>{errors[sgg]}</span>}
      </label>
    );
  };

  const index = Math.max(0, companies?.findIndex((c) => c.id === id) ?? 0);
  const head = (
    <div className={s.formHead}>
      {id === null ? (
        <span className={s.avatarNew} aria-hidden="true">
          +
        </span>
      ) : (
        <Avatar name={form.name || "?"} index={index} size="lg" />
      )}
      <PageHeader
        title={id === null ? "새 기업 추가" : `${form.name || "기업"} 정보 수정`}
        lead={
          id === null
            ? "기업명만 있으면 저장할 수 있어요. 비워 둔 칸은 ‘모름’으로 저장되고 판정에서는 판단 불가가 돼요."
            : kind === "sample"
              ? "샘플 기업이에요. 고쳐서 저장하면 내 사본이 만들어지고 샘플 원본은 그대로 남아요."
              : "비워 둔 칸은 ‘모름’으로 저장되고 판정에서는 판단 불가가 돼요."
        }
      />
    </div>
  );
  // 입력 중인 값으로 완성도를 바로 계산합니다
  const done = profileCompleteness(parseCompanyForm(form).values);
  const side = (
    <Card>
      <span className="note">정보 완성도</span>
      <p className={s.bigPct}>
        {done.percent}%{" "}
        <span>
          {done.filled} / {done.total} 항목
        </span>
      </p>
      <div className={s.bar} aria-hidden="true">
        <span style={{ width: `${done.percent}%` }} />
      </div>
      {done.missing.length > 0 && (
        <>
          <h2 className={s.sideTitle}>{id === null ? "판정에 꼭 필요한 항목" : "채우면 판정이 바뀌는 항목"}</h2>
          <ul className={s.missing}>
            {done.missing.slice(0, 6).map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
  return shell(
    head,
    <>
      <Card aria-labelledby="h-c1">
        <div className={s.cardHead}>
          <h2 id="h-c1">기본 정보</h2>
          <span className="note">
            {kind && <span className={s.tag}>{COMPANY_KIND_LABEL[kind]}</span>} 자격 판정 · 코드 비교
          </span>
        </div>
        <div className={s.form}>
          <label className={s.field}>
            <span>
              기업명 <em>*</em>
            </span>
            <input value={form.name} onChange={set("name")} aria-invalid={!!errors.name} maxLength={100} placeholder="예: C사" />
            {errors.name && <span className={s.err}>{errors.name}</span>}
          </label>
          {tri("is_pre_founder", "예비창업자 여부")}
          <label className={s.field}>
            <span>개업일</span>
            <input type="date" value={form.founded_at} onChange={set("founded_at")} />
            <span className={s.hint}>업력은 공고 기준일로 계산합니다</span>
          </label>
          <label className={s.field}>
            <span>대표자 생년월일</span>
            <input type="date" value={form.founder_birth} onChange={set("founder_birth")} />
            <span className={s.hint}>나이는 기준일로 계산합니다</span>
          </label>
          <label className={s.field}>
            <span>영업 상태</span>
            <select value={form.business_status} onChange={set("business_status")}>
              <option value="">모름</option>
              {options.business_status.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
          {tri("is_registered", "사업자 등록")}
        </div>
      </Card>
      <Card aria-labelledby="h-c2">
        <div className={s.cardHead}>
          <h2 id="h-c2">규모 · 소재지</h2>
        </div>
        <div className={s.form}>
          <label className={s.field}>
            <span>기업 규모</span>
            <select value={form.company_size} onChange={setSize} aria-invalid={!!errors.company_size}>
              <option value="">모름</option>
              {options.company_size.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
              <option value={SIZE_NOT_APPLICABLE}>해당 없음 (예비창업자)</option>
            </select>
            {errors.company_size && <span className={s.err}>{errors.company_size}</span>}
            <span className={s.hint} role="status">
              {preFounderNote ? "예비창업자로 설정했어요" : "해당하는 가장 작은 범주 하나를 고르세요"}
            </span>
          </label>
          <label className={s.field}>
            <span>소재지 (본점)</span>
            <select value={form.region} onChange={setSido("region", "region_sigungu")}>
              <option value="">모름</option>
              {options.region.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </label>
          {sigungu("region", "region_sigungu", "소재지 시군구")}
          <label className={s.field}>
            <span>대표자 거주 시도</span>
            <select value={form.founder_region} onChange={setSido("founder_region", "founder_sigungu")}>
              <option value="">모름</option>
              {options.region.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
            <span className={s.hint}>주민등록상 주소의 시도·시군구만 받아요</span>
          </label>
          {sigungu("founder_region", "founder_sigungu", "대표자 거주 시군구")}
          <label className={s.field}>
            <span>
              직전년도 매출 <em>· 원</em>
            </span>
            <input
              inputMode="numeric"
              value={form.annual_revenue}
              onChange={set("annual_revenue")}
              aria-invalid={!!errors.annual_revenue}
              placeholder="모름 · 매출 없으면 0"
            />
            {errors.annual_revenue && <span className={s.err}>{errors.annual_revenue}</span>}
          </label>
          <label className={s.field}>
            <span>상시근로자 수</span>
            <input inputMode="numeric" value={form.employee_count} onChange={set("employee_count")} aria-invalid={!!errors.employee_count} placeholder="모름" />
            {errors.employee_count && <span className={s.err}>{errors.employee_count}</span>}
          </label>
          <label className={`${s.field} ${s.wide}`}>
            <span>업종 (KSIC 대분류)</span>
            <select value={form.industry_ksic} onChange={set("industry_ksic")}>
              <option value="">모름</option>
              {options.industry_ksic.map((o) => (
                <option key={o.code} value={o.code}>
                  {o.code} · {o.label}
                </option>
              ))}
            </select>
            <span className={s.hint}>자격 판정은 대분류 코드로 비교합니다</span>
          </label>
        </div>
      </Card>
      <Card aria-labelledby="h-c3">
        <div className={s.cardHead}>
          <h2 id="h-c3">사업 아이템</h2>
          <span className="note">사업계획서에 씀 · 판정에는 안 씀</span>
        </div>
        <label className={s.field}>
          <span>사업 아이템 · 업종 설명</span>
          <textarea value={form.industry_text} onChange={set("industry_text")} maxLength={1000} />
        </label>
      </Card>
      <div className={s.actions}>
        {kind && kind !== "sample" && (
          <Button variant="ghost" onClick={remove} disabled={busy}>
            {kind === "copy" ? "샘플로 되돌리기" : "기업 삭제"}
          </Button>
        )}
        <span className={s.grow} />
        <Button onClick={() => router.push("/companies")} disabled={busy}>
          취소
        </Button>
        <Button variant="primary" onClick={save} disabled={busy}>
          {kind === "sample" ? "내 사본으로 저장" : "저장"}
        </Button>
      </div>
    </>,
    side,
  );
}
