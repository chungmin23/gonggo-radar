"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { companyMeta, useSelectedCompany } from "@/components/CompanyContext";
import { ButtonLink, Card, Loading, PageHeader, useToast } from "@/components/ui";
import { COMPANY_KIND_LABEL, companyKind, profileCompleteness, type CompanyListRow } from "@/lib/companies";
import { formatManwon } from "@/lib/format";
import s from "./companies.module.css";

/** 기업 첫 글자 동그라미. 목록 순서대로 파랑·노랑을 번갈아 씁니다 */
export function Avatar({ name, index, size = "md" }: { name: string; index: number; size?: "md" | "lg" }) {
  return (
    <span className={`${s.avatar} ${index % 2 ? s.avatarAlt : ""} ${size === "lg" ? s.avatarLg : ""}`} aria-hidden="true">
      {name.slice(0, 1)}
    </span>
  );
}

const LOCK_NOTE = (
  <div className={s.lockNote} role="note">
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <rect x="5" y="10" width="14" height="10" rx="2" stroke="currentColor" strokeWidth="1.8" />
      <path d="M8 10V7a4 4 0 0 1 8 0v3" stroke="currentColor" strokeWidth="1.8" />
    </svg>
    <p>
      <strong>이 브라우저의 익명 계정에 저장돼요.</strong> 로그인 없이 발급된 익명 계정 소유로 저장되어 다른 사람에게는 보이지 않아요. 다른 브라우저·시크릿 창,
      브라우저 데이터를 지운 뒤에는 보이지 않아요. <em>시연 서비스이므로 실제 개인정보(실명, 실제 매출 등)는 입력하지 마세요.</em>
    </p>
  </div>
);

/** 기업 관리 첫 화면 (리디자인 7쪽): 기업 카드 그리드 — 샘플 / 내 사본 / 직접 추가 (FR-CO-01, API_SPEC 7-1) */
export function CompanyGrid() {
  const { companies, selected, select } = useSelectedCompany();
  const toast = useToast();
  return (
    <>
      <div className={s.headRow}>
        <PageHeader
          title="기업 관리"
          lead="자격 판정과 사업계획서는 여기 입력한 정보만 써요. 비워 둔 칸은 ‘모름’으로 저장되고 판정에서는 판단 불가가 돼요."
        />
        <ButtonLink variant="primary" href="/companies/new">
          + 새 기업 추가
        </ButtonLink>
      </div>
      {LOCK_NOTE}
      {!companies ? (
        <Loading />
      ) : (
        <ul className={s.grid} aria-label="기업 목록">
          {companies.map((c, i) => {
            const kind = companyKind(c);
            const done = profileCompleteness(c);
            const current = c.id === selected?.id;
            return (
              <li key={c.id} className={`${s.coCard} ${current ? s.current : ""}`}>
                <div className={s.coTop}>
                  <Avatar name={c.name} index={i} />
                  <div className={s.coName}>
                    <strong>{c.name}</strong>
                    <span>{companyMeta(c)}</span>
                  </div>
                  <span className={s.tag}>{COMPANY_KIND_LABEL[kind]}</span>
                </div>
                <div className={s.doneRow}>
                  <span>정보 완성도</span>
                  <b>{done.percent}%</b>
                </div>
                <div className={s.bar} aria-hidden="true">
                  <span style={{ width: `${done.percent}%` }} />
                </div>
                <p className={s.coItem}>
                  {[c.industry_text, c.employee_count != null ? `직원 ${c.employee_count}명` : null, c.annual_revenue ? `매출 ${formatManwon(c.annual_revenue)}` : null]
                    .filter(Boolean)
                    .join(" · ") || "사업 아이템 미입력"}
                </p>
                <div className={s.coFoot}>
                  {current ? (
                    <span className={s.selectedMark}>● 지금 선택됨</span>
                  ) : (
                    <button
                      type="button"
                      className={s.switchBtn}
                      onClick={() => {
                        select(c.id);
                        toast(`${c.name} 기준으로 바꿨습니다`);
                      }}
                    >
                      이 기업으로 전환
                    </button>
                  )}
                  <Link href={`/companies/${c.id}`}>{kind === "sample" ? "보기 · 수정" : "수정"} →</Link>
                </div>
              </li>
            );
          })}
          <li>
            <Link className={s.addCard} href="/companies/new">
              <span>+</span>
              <strong>새 기업 추가</strong>
              <small>기업명만 있으면 저장할 수 있어요</small>
            </Link>
          </li>
        </ul>
      )}
      <p className="note">샘플은 모두가 함께 보는 공용 데이터예요. 고치면 내 사본으로 저장되고 원본 샘플은 그대로 남아요.</p>
    </>
  );
}

/** 기업 추가·수정 화면 틀 (리디자인 9·12쪽): 왼쪽 입력 양식 · 오른쪽 완성도와 다른 기업 */
export function CompanyEditLayout({
  selected,
  head,
  side,
  children,
}: {
  selected: number | "new";
  head: ReactNode;
  side?: ReactNode;
  children: ReactNode;
}) {
  return (
    <>
      {head}
      <div className={s.cols}>
        <div className={s.main}>{children}</div>
        <aside className={s.side} aria-label="기업 정보 요약">
          {side}
          <OtherCompanies selected={selected} />
        </aside>
      </div>
    </>
  );
}

function OtherCompanies({ selected }: { selected: number | "new" }) {
  const { companies } = useSelectedCompany();
  if (!companies) return null;
  const others = companies.map((c, i) => [c, i] as [CompanyListRow, number]).filter(([c]) => c.id !== selected);
  return (
    <Card>
      <h2 className={s.sideTitle}>{selected === "new" ? `내 기업 ${companies.length}곳` : "다른 기업"}</h2>
      <ul className={s.otherList}>
        {others.map(([c, i]) => (
          <li key={c.id}>
            <Link href={`/companies/${c.id}`}>
              <Avatar name={c.name} index={i} />
              <strong>{c.name}</strong>
              <span>{companyMeta(c)}</span>
            </Link>
          </li>
        ))}
      </ul>
      {selected !== "new" && (
        <Link className={s.addSmall} href="/companies/new">
          + 새 기업 추가
        </Link>
      )}
    </Card>
  );
}
