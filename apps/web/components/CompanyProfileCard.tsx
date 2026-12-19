"use client";

import { useEffect, useState } from "react";
import { fullYears, useSelectedCompany } from "@/components/CompanyContext";
import { ButtonLink, Card, Loading } from "@/components/ui";
import { COMPANY_KIND_LABEL, companyKind, getCompany } from "@/lib/companies";
import { formatManwon } from "@/lib/format";
import s from "./CompanyProfileCard.module.css";

type Company = NonNullable<Awaited<ReturnType<typeof getCompany>>>;

/** 헤더에서 고른 기업 프로필 (prototype 01 오른쪽 "A사 프로필"). 비어 있는 값은 "모름"으로 보입니다. */
export function CompanyProfileCard() {
  const { selected } = useSelectedCompany();
  const [company, setCompany] = useState<Company | null>(null);
  const [failed, setFailed] = useState<number | null>(null);

  useEffect(() => {
    if (!selected) return;
    let cancelled = false;
    getCompany(selected.id)
      .then((c) => !cancelled && setCompany(c))
      .catch(() => !cancelled && setFailed(selected.id));
    return () => {
      cancelled = true;
    };
  }, [selected]);

  if (!selected) return null;
  // 다른 기업으로 바꾼 직후에는 이전 기업 프로필을 보이지 않습니다
  const c = company?.id === selected.id ? company : null;
  const status = c ? (c.is_pre_founder ? "예비창업자" : c.founded_at ? `기창업 · 업력 ${fullYears(c.founded_at)}년` : c.is_pre_founder === false ? "기창업" : "모름") : "";
  const rows: [string, string][] = c
    ? [
        ["상태", status],
        ["대표자", c.founder_birth ? `${fullYears(c.founder_birth)}세` : "모름"],
        ["소재지", c.region ?? "모름"],
        ["매출 · 직원", `${formatManwon(c.annual_revenue)} · ${c.employee_count == null ? "모름" : c.employee_count === 0 ? "대표 1인" : `${c.employee_count}명`}`],
        ["아이템", c.industry_text || "미입력"],
      ]
    : [];

  return (
    <Card>
      <div className={s.head}>
        <h2>{selected.name} 프로필</h2>
        <span className={s.tag}>{COMPANY_KIND_LABEL[companyKind(selected)]}</span>
      </div>
      {failed === selected.id ? (
        <p className="note">기업 정보를 불러오지 못했습니다.</p>
      ) : !c ? (
        <Loading />
      ) : (
        <dl className={s.kv}>
          {rows.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      )}
      <ButtonLink size="sm" href={`/companies/${selected.id}`}>
        기업 정보 수정
      </ButtonLink>
    </Card>
  );
}
