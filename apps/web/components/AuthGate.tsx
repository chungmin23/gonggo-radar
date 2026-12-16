"use client";

import { isAuthApiError, isAuthRetryableFetchError, type SupabaseClient, type User } from "@supabase/supabase-js";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { ErrorState, Loading } from "@/components/ui";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

type AuthState = { status: "loading" } | { status: "ready"; user: User } | { status: "error"; message: string };

const AuthContext = createContext<AuthState>({ status: "loading" });

/** 현재 익명 사용자. AuthGate 안에서는 status가 항상 "ready"입니다. */
export const useAuth = () => useContext(AuthContext);

const isNetworkError = (e: unknown) => isAuthRetryableFetchError(e) || e instanceof TypeError;

function messageFor(e: unknown): string {
  if (isAuthApiError(e) && (e.status === 429 || e.code === "over_request_rate_limit")) {
    return "요청이 많아 잠시 막혔습니다. 잠시 후 다시 시도해 주세요.";
  }
  if (isAuthApiError(e) && e.code === "captcha_failed") return "보안 확인에 실패했습니다. 다시 시도해 주세요.";
  return "서버에 연결하지 못했습니다. 네트워크를 확인하고 다시 시도해 주세요.";
}

async function signInAnonymously(supabase: SupabaseClient): Promise<User> {
  // API_SPEC 3-1: 네트워크 실패는 1회 자동 재시도 후 안내
  for (let attempt = 0; ; attempt++) {
    try {
      const { data, error } = await supabase.auth.signInAnonymously();
      if (error) throw error;
      if (!data.user) throw new Error("익명 사용자를 만들지 못했습니다.");
      return data.user;
    } catch (e) {
      if (attempt === 0 && isNetworkError(e)) continue;
      throw e;
    }
  }
}

async function ensureUser(): Promise<User> {
  const supabase = getSupabaseBrowserClient();
  const { data } = await supabase.auth.getSession();
  return data.session?.user ?? signInAnonymously(supabase);
}

/** 첫 방문이면 익명 계정을 만들고(TRD 4-3 ①), 세션이 사라지면 다시 만듭니다(③). */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: "loading" });

  const start = useCallback(async () => {
    try {
      setState({ status: "ready", user: await ensureUser() });
    } catch (e) {
      setState({ status: "error", message: messageFor(e) });
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    let unsubscribe = () => {};
    ensureUser()
      .then((user) => !cancelled && setState({ status: "ready", user }))
      .catch((e) => !cancelled && setState({ status: "error", message: messageFor(e) }));

    try {
      const { data } = getSupabaseBrowserClient().auth.onAuthStateChange((event, session) => {
        // 콜백 안에서 Supabase 호출을 await하면 잠김이 생길 수 있어 다음 틱으로 미룹니다.
        if (event === "SIGNED_OUT") setTimeout(start, 0);
        else if (session) setState({ status: "ready", user: session.user });
      });
      unsubscribe = () => data.subscription.unsubscribe();
    } catch {
      // 환경 변수가 없으면 위 ensureUser가 오류 상태로 보여 줍니다.
    }
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, [start]);

  const retry = useCallback(() => {
    setState({ status: "loading" });
    void start();
  }, [start]);

  return (
    <AuthContext.Provider value={state}>
      <RetryContext.Provider value={retry}>{children}</RetryContext.Provider>
    </AuthContext.Provider>
  );
}

const RetryContext = createContext<() => void>(() => {});

/** 세션이 준비될 때까지 화면 대신 로딩·오류를 보여 줍니다. */
export function AuthGate({ children }: { children: ReactNode }) {
  const state = useAuth();
  const retry = useContext(RetryContext);
  if (state.status === "loading") return <Loading label="접속 준비 중" />;
  if (state.status === "error") {
    return (
      <ErrorState title="접속하지 못했습니다" onRetry={retry}>
        {state.message}
      </ErrorState>
    );
  }
  return children;
}
