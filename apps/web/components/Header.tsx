"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/components/AuthGate";
import { companyLabel, useSelectedCompany } from "@/components/CompanyContext";
import { useToast } from "@/components/ui";
import s from "./Header.module.css";

// prototype 메뉴 순서·이름. 공고 상세는 "공고 검색", 분석 결과·자격 판정은 "분석된 공고" 아래 화면으로 봅니다
const MENU = [
  { href: "/search", label: "공고 검색", match: (p: string) => under(p, "/search") || (under(p, "/notices") && !p.endsWith("/analysis")) },
  { href: "/analyzed", label: "분석된 공고", match: (p: string) => under(p, "/analyzed") || p.endsWith("/analysis") || under(p, "/eligibility") },
  { href: "/plans", label: "사업계획서", match: (p: string) => under(p, "/plans") },
  { href: "/companies", label: "기업 관리", match: (p: string) => under(p, "/companies") },
];

const under = (pathname: string, href: string) => pathname === href || pathname.startsWith(`${href}/`);

export function Header() {
  const pathname = usePathname();
  const auth = useAuth();
  const { companies, selected, select } = useSelectedCompany();
  const toast = useToast();

  return (
    <header className={s.top}>
      <div className={`wrap ${s.row}`}>
        <Link className={s.brand} href="/search">
          <svg width="28" height="28" viewBox="0 0 28 28" fill="none" aria-hidden="true">
            <circle cx="14" cy="14" r="12" stroke="var(--accent)" strokeWidth="2" />
            <circle cx="14" cy="14" r="7" stroke="var(--accent)" strokeWidth="1.5" opacity=".5" />
            <path d="M14 14L22.5 5.5" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" />
            <circle cx="19" cy="17" r="2" fill="var(--accent)" />
          </svg>
          공고 레이더
        </Link>
        <nav className={s.menu} aria-label="주요 메뉴">
          {MENU.map((m) => (
            <Link key={m.href} href={m.href} aria-current={m.match(pathname) ? "page" : undefined}>
              {m.label}
            </Link>
          ))}
        </nav>
        <div className={s.coSwitch}>
          <span className="note">기업</span>
          <label className="sr-only" htmlFor="company-select">
            기준 기업 선택
          </label>
          <select
            id="company-select"
            className={s.coSelect}
            value={selected?.id ?? ""}
            disabled={!companies?.length}
            onChange={(e) => {
              const c = companies?.find((x) => x.id === Number(e.target.value));
              if (!c) return;
              select(c.id);
              toast(`${c.name} 기준으로 바꿨습니다`);
            }}
          >
            {!companies?.length && <option value="">{companies ? "기업 없음" : "불러오는 중…"}</option>}
            {(companies ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {companyLabel(c)}
                {/* 샘플과 그 사본은 이름이 같아 종류를 붙여 구분 */}
                {c.owner_id === null ? " (샘플)" : c.based_on !== null ? " (내 사본)" : ""}
              </option>
            ))}
          </select>
          <Link className={s.coAdd} href="/companies/new" aria-current={pathname === "/companies/new" ? "page" : undefined}>
            + 추가
          </Link>
          {auth.status === "ready" && (
            <span className={s.anon} title="익명 사용자 · 이 브라우저에만 저장됩니다">
              <span className={s.dot} aria-hidden="true" />
              익명 · {auth.user.id.replaceAll("-", "").slice(0, 6)}
            </span>
          )}
        </div>
      </div>
    </header>
  );
}
