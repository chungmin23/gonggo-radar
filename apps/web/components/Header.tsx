"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { companyMeta, useSelectedCompany } from "@/components/CompanyContext";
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
  const router = useRouter();
  const { companies, selected, select } = useSelectedCompany();
  const toast = useToast();

  return (
    <header className={s.top}>
      <div className={`wrap ${s.row}`}>
        <Link className={s.brand} href="/">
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
        {/* 기업 칩: 겉모양은 칩, 실제 선택은 위에 겹친 select (키보드 위아래·스크린리더 그대로) */}
        <div className={s.coChip}>
          <span className={s.avatar} aria-hidden="true">
            {selected?.name.slice(0, 1) ?? "?"}
          </span>
          <span className={s.coName}>{selected?.name ?? (companies ? "기업 없음" : "불러오는 중")}</span>
          {selected && <span className={s.coMeta}>{companyMeta(selected)}</span>}
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
            <path d="M3 4.5l3 3 3-3" stroke="currentColor" strokeWidth="1.5" fill="none" strokeLinecap="round" />
          </svg>
          <label className="sr-only" htmlFor="company-select">
            기준 기업 선택
          </label>
          <select
            id="company-select"
            className={s.coSelect}
            value={selected?.id ?? ""}
            onChange={(e) => {
              if (e.target.value === "new") return router.push("/companies/new");
              const c = companies?.find((x) => x.id === Number(e.target.value));
              if (!c) return;
              select(c.id);
              toast(`${c.name} 기준으로 바꿨습니다`);
            }}
          >
            {!companies?.length && <option value="">{companies ? "기업 없음" : "불러오는 중…"}</option>}
            {(companies ?? []).map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} · {companyMeta(c)}
                {/* 샘플과 그 사본은 이름이 같아 종류를 붙여 구분 */}
                {c.owner_id === null ? " (샘플)" : c.based_on !== null ? " (내 사본)" : ""}
              </option>
            ))}
            <option value="new">+ 새 기업 추가</option>
          </select>
        </div>
      </div>
    </header>
  );
}
