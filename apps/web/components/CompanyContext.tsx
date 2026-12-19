"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useAuth } from "@/components/AuthGate";
import { listCompanyRows, type CompanyListRow } from "@/lib/companies";

// 헤더에서 고른 기업 (prototype "샘플 기업" 선택). 검색·분석된 공고·판정이 이 기업 기준으로 보입니다.
// 고른 기업 id는 이 브라우저에만 기억합니다 (다음 방문 때 편의용)
const STORAGE_KEY = "gonggo-radar:company";

type CompanyState = {
  companies: CompanyListRow[] | null;
  selected: CompanyListRow | null;
  select: (id: number) => void;
  reload: () => Promise<void>;
};

const CompanyContext = createContext<CompanyState>({ companies: null, selected: null, select: () => {}, reload: async () => {} });

export const useSelectedCompany = () => useContext(CompanyContext);

function readStored(): number | null {
  try {
    const v = Number(localStorage.getItem(STORAGE_KEY));
    return Number.isInteger(v) && v > 0 ? v : null;
  } catch {
    return null;
  }
}

function store(id: number) {
  try {
    localStorage.setItem(STORAGE_KEY, String(id));
  } catch {
    // 저장소를 못 쓰면 이번 방문 동안만 기억
  }
}

export function CompanyProvider({ children }: { children: ReactNode }) {
  const auth = useAuth();
  const [companies, setCompanies] = useState<CompanyListRow[] | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const reload = useCallback(async () => {
    try {
      setCompanies(await listCompanyRows());
    } catch {
      setCompanies([]);
    }
  }, []);

  useEffect(() => {
    if (auth.status !== "ready") return;
    let cancelled = false;
    listCompanyRows()
      .then((rows) => !cancelled && setCompanies(rows))
      .catch(() => !cancelled && setCompanies([]));
    return () => {
      cancelled = true;
    };
  }, [auth.status]);

  const select = useCallback((id: number) => {
    setSelectedId(id);
    store(id);
  }, []);

  // 고른 기업이 없거나 지워졌으면 기억한 기업 → 첫 기업 순으로
  const pick = selectedId ?? readStored();
  const selected = companies?.find((c) => c.id === pick) ?? companies?.[0] ?? null;

  return <CompanyContext.Provider value={{ companies, selected, select, reload }}>{children}</CompanyContext.Provider>;
}

/** 만 나이·업력처럼 날짜부터 오늘까지 꽉 찬 햇수 */
export function fullYears(from: string, today = new Date()): number {
  const f = new Date(from);
  let years = today.getFullYear() - f.getFullYear();
  if (today.getMonth() < f.getMonth() || (today.getMonth() === f.getMonth() && today.getDate() < f.getDate())) years--;
  return Math.max(years, 0);
}

/** 헤더 버튼 이름: "A사 · 예비창업자" / "B사 · 업력 9년" */
export function companyLabel(c: Pick<CompanyListRow, "name" | "is_pre_founder" | "founded_at">, today = new Date()): string {
  if (c.is_pre_founder) return `${c.name} · 예비창업자`;
  if (!c.founded_at) return c.name;
  return `${c.name} · 업력 ${fullYears(c.founded_at, today)}년`;
}

/** 헤더 칩 보조 글: "예비창업자 · 경기" / "업력 9년 · 서울" */
export function companyMeta(c: Pick<CompanyListRow, "is_pre_founder" | "founded_at" | "region">, today = new Date()): string {
  const stage = c.is_pre_founder ? "예비창업자" : c.founded_at ? `업력 ${fullYears(c.founded_at, today)}년` : c.is_pre_founder === false ? "기창업" : "창업 여부 모름";
  return c.region ? `${stage} · ${c.region}` : stage;
}
