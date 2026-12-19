"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/components/AuthGate";
import s from "./Header.module.css";

// prototype 메뉴 순서·이름. 공고 상세·분석·자격 판정은 "공고 검색" 아래 화면으로 봅니다
const MENU = [
  { href: "/search", label: "공고 검색", also: ["/notices", "/eligibility"] },
  { href: "/plans", label: "사업계획서", also: [] },
  { href: "/companies", label: "기업 관리", also: [] },
];

const under = (pathname: string, href: string) => pathname === href || pathname.startsWith(`${href}/`);

export function Header() {
  const pathname = usePathname();
  const auth = useAuth();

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
          {MENU.map((m) => {
            const current = [m.href, ...m.also].some((h) => under(pathname, h));
            return (
              <Link key={m.href} href={m.href} aria-current={current ? "page" : undefined}>
                {m.label}
              </Link>
            );
          })}
        </nav>
        {auth.status === "ready" && (
          <span className={s.anon} title="익명 사용자 · 이 브라우저에만 저장됩니다">
            <span className={s.dot} aria-hidden="true" />
            익명 · {auth.user.id.replaceAll("-", "").slice(0, 6)}
          </span>
        )}
      </div>
    </header>
  );
}
