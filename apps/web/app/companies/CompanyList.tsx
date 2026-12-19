"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { ButtonLink, Card, ErrorState, Loading } from "@/components/ui";
import { COMPANY_KIND_LABEL, companyKind, listCompanyRows, type CompanyListRow } from "@/lib/companies";
import s from "./companies.module.css";

/**
 * 기업 관리 화면 틀 (prototype 기업 관리): 제목 · 저장 위치 안내 · 왼쪽 기업 목록 · 오른쪽 내용.
 * selected는 목록에서 강조할 기업 id, 새 기업 추가 중이면 "new".
 */
export function CompanyShell({ selected, head, children }: { selected: number | "new" | null; head: ReactNode; children: ReactNode }) {
  return (
    <>
      {head}
      <div className={s.warnbox} role="note">
        <strong>이 브라우저의 익명 계정에 저장됩니다</strong>
        <span>
          로그인 없이 발급된 익명 계정 소유로 저장되어 다른 사람에게는 보이지 않습니다. 다른 브라우저나 시크릿 창, 브라우저 데이터를 지운 뒤에는 보이지
          않습니다.
        </span>
        <span>
          <strong>시연 서비스이므로 실제 개인정보(실명, 실제 매출 등)는 입력하지 마세요.</strong>
        </span>
      </div>
      <div className={s.cols}>
        <aside className={s.side} aria-label="기업 목록">
          <CompanyList selected={selected} />
        </aside>
        <div className={s.main}>{children}</div>
      </div>
    </>
  );
}

/** 기업 목록 — 샘플 / 내 사본 / 직접 추가 구분 (FR-CO-01, API_SPEC 7-1). */
function CompanyList({ selected }: { selected: number | "new" | null }) {
  const [rows, setRows] = useState<CompanyListRow[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    listCompanyRows()
      .then((r) => !cancelled && setRows(r))
      .catch(() => !cancelled && setError(true));
    return () => {
      cancelled = true;
    };
  }, []);

  const copied = new Set(rows?.map((r) => r.based_on).filter((v) => v !== null));
  return (
    <Card>
      <div className={s.cardHead}>
        <h2 style={{ fontSize: 16 }}>기업 목록</h2>
        {rows && <span className="note">{rows.length}곳</span>}
      </div>
      {error ? (
        <ErrorState title="기업 목록을 불러오지 못했습니다" onRetry={() => location.reload()} />
      ) : !rows ? (
        <Loading />
      ) : (
        <ul className={s.colist}>
          {rows.map((row) => {
            const kind = companyKind(row);
            return (
              <li key={row.id}>
                <Link href={`/companies/${row.id}`} aria-current={row.id === selected ? "page" : undefined}>
                  <span className="row" style={{ justifyContent: "space-between", width: "100%" }}>
                    <strong>{row.name}</strong>
                    <span className={s.tag}>{COMPANY_KIND_LABEL[kind]}</span>
                  </span>
                  <span className="note">
                    {row.is_pre_founder ? "예비창업자" : row.is_pre_founder === false ? "기창업" : "창업 여부 모름"} · 소재지 {row.region ?? "모름"}
                    {kind === "sample" && copied.has(row.id) && " · 내 사본 있음"}
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      <ButtonLink variant={selected === "new" ? "primary" : "secondary"} href="/companies/new">
        + 새 기업 추가
      </ButtonLink>
      <p className={s.fine}>샘플은 모두가 함께 보는 공용 데이터입니다. 고치면 내 사본으로 저장되고 원본 샘플은 그대로 남습니다.</p>
    </Card>
  );
}
