"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { AuthGate } from "@/components/AuthGate";
import { Header } from "@/components/Header";

/** 모든 화면이 앱 헤더를 씁니다. 랜딩(/)은 전체 폭 구성이라 본문 폭·익명 로그인 확인 없이 그대로 그립니다. */
export function AppChrome({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  if (pathname === "/")
    return (
      <>
        <Header />
        <main id="main" tabIndex={-1}>
          {children}
        </main>
      </>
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
