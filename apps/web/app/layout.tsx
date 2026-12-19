import type { Metadata } from "next";
import type { ReactNode } from "react";
import { AuthGate, AuthProvider } from "@/components/AuthGate";
import { CompanyProvider } from "@/components/CompanyContext";
import { Header } from "@/components/Header";
import { ToastProvider } from "@/components/ui";
import "@/styles/globals.css";

export const metadata: Metadata = {
  title: { default: "공고 레이더", template: "%s · 공고 레이더" },
  description: "정부지원사업 공고를 찾고, 자격을 확인하고, 사업계획서 초안을 만듭니다.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="ko">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="" />
        {/* eslint-disable-next-line @next/next/no-page-custom-font -- App Router 루트 레이아웃이라 모든 화면에 적용됨 */}
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+KR:wght@400;500;600;700&family=IBM+Plex+Mono:wght@500;600&display=swap"
        />
      </head>
      <body>
        <a className="skip" href="#main">
          본문 바로가기
        </a>
        <ToastProvider>
          <AuthProvider>
            <CompanyProvider>
              <Header />
              <main className="wrap" id="main" tabIndex={-1}>
                <AuthGate>{children}</AuthGate>
              </main>
            </CompanyProvider>
          </AuthProvider>
        </ToastProvider>
      </body>
    </html>
  );
}
