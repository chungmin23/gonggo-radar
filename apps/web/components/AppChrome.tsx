"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { AuthGate } from "@/components/AuthGate";
import { Header } from "@/components/Header";

/** 랜딩(/)은 자체 헤더·전체 폭 구성을 쓰고, 나머지 화면은 앱 헤더 + 본문 폭 + 익명 로그인 확인을 씁니다. */
export function AppChrome({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  if (pathname === "/")
    return (
      <main id="main" tabIndex={-1}>
        {children}
      </main>
    );
  return (
    <>
      <Header />
      <main className="wrap" id="main" tabIndex={-1}>
        <AuthGate>{children}</AuthGate>
      </main>
    </>
  );
}
