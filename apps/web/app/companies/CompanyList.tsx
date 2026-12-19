"use client";

import { useCallback, useEffect, useState } from "react";
import { ButtonLink, Card, EmptyState, ErrorState, Loading, PageHeader } from "@/components/ui";
import { COMPANY_KIND_LABEL, companyKind, companyOptions, listCompanyRows, type CompanyListRow } from "@/lib/companies";
import { formatDate } from "@/lib/format";
import s from "./companies.module.css";

/** 기업 목록 — 샘플 / 내 사본 / 직접 추가 구분 (FR-CO-01, API_SPEC 7-1). */
export function CompanyList() {
  const [rows, setRows] = useState<CompanyListRow[] | null>(null);
  const [error, setError] = useState(false);
  const [ksic, setKsic] = useState<Record<string, string>>({});

  const load = useCallback(async () => {
    setError(false);
    try {
      setRows(await listCompanyRows());
    } catch {
      setError(true);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    listCompanyRows()
      .then((r) => !cancelled && setRows(r))
      .catch(() => !cancelled && setError(true));
    // 업종 이름은 표시용이라 실패해도 코드만 보여 준다
    companyOptions()
      .then((o) => !cancelled && setKsic(Object.fromEntries(o.industry_ksic.map((k) => [k.code, k.label]))))
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const head = (
    <PageHeader
      title="기업"
      lead="자격 판정과 사업계획서에 쓰는 기업 정보입니다. 샘플을 고쳐 저장하면 내 사본이 만들어지고 샘플 원본은 그대로 남습니다."
    />
  );
  if (error)
    return (
      <>
        {head}
        <ErrorState title="기업 목록을 불러오지 못했습니다" onRetry={load} />
      </>
    );
  if (!rows)
    return (
      <>
        {head}
        <Loading />
      </>
    );

  const copied = new Set(rows.map((r) => r.based_on).filter((v) => v !== null));
  return (
    <>
      {head}
      <div className={s.actions}>
        <ButtonLink variant="primary" href="/companies/new">
          새 기업 추가
        </ButtonLink>
        <span className="note">기업명만 있으면 저장할 수 있습니다. 모르는 값은 비워 두세요.</span>
      </div>
      {rows.length ? (
        <ul className={s.list} aria-label="기업 목록">
          {rows.map((row) => {
            const kind = companyKind(row);
            return (
              <Card as="li" key={row.id} className={s.item}>
                <div className="row">
                  <span className={s.tag}>{COMPANY_KIND_LABEL[kind]}</span>
                  {kind === "sample" && copied.has(row.id) && <span className="note">내 사본 있음</span>}
                  <span className={s.grow} />
                  <ButtonLink size="sm" href={`/companies/${row.id}`}>
                    {kind === "sample" ? "보기 · 사본으로 수정" : "수정"}
                  </ButtonLink>
                </div>
                <h2>{row.name}</h2>
                <div className={s.meta}>
                  <span>{row.is_pre_founder ? "예비창업자" : row.is_pre_founder === false ? "기창업" : "창업 여부 모름"}</span>
                  <span>소재지 {row.region ?? "모름"}</span>
                  <span>업종 {row.industry_ksic ? (ksic[row.industry_ksic] ?? row.industry_ksic) : "모름"}</span>
                  {kind !== "sample" && <span>수정 {formatDate(row.updated_at)}</span>}
                </div>
              </Card>
            );
          })}
        </ul>
      ) : (
        <EmptyState title="기업이 없습니다">새 기업을 추가해 주세요.</EmptyState>
      )}
    </>
  );
}
