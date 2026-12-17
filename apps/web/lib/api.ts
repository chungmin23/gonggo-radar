import type { SupabaseClient } from "@supabase/supabase-js";
import { env } from "@/lib/env";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

/** API_SPEC 0-3 오류 코드. 네트워크 실패는 NETWORK (status 0). */
export type ApiErrorCode =
  | "INVALID_REQUEST"
  | "UNAUTHORIZED"
  | "NOT_FOUND"
  | "CONFLICT"
  | "ANALYSIS_REQUIRED"
  | "ELIGIBILITY_UNMET"
  | "PLAN_EXISTS"
  | "PLAN_BUSY"
  | "TEMPLATE_BLOCKED"
  | "INPUTS_MISSING"
  | "ANALYSIS_NOT_SUPPORTED"
  | "QUOTA_EXCEEDED"
  | "INTERNAL"
  | "NETWORK"
  | (string & {});

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: ApiErrorCode,
    message: string,
    readonly details?: Record<string, unknown>,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export type ApiFetchInit = Omit<RequestInit, "body"> & {
  /** 객체를 주면 JSON으로 보냅니다. */
  json?: unknown;
  body?: BodyInit | null;
  /** 서버에서 부를 때 createSupabaseServerClient() 결과를 넘깁니다. 기본은 브라우저 클라이언트. */
  supabase?: SupabaseClient;
};

/** API 서버 호출 (TRD 4-3 ④). 토큰을 붙이고, 401이면 세션을 갱신해 한 번만 다시 요청합니다. */
export async function apiFetch<T>(path: string, init: ApiFetchInit = {}): Promise<T> {
  return request(path, init, async (res) => (res.status === 204 ? (undefined as T) : ((await res.json()) as T)));
}

/** 파일 내려받기 (예: 계획서 DOCX). 파일 이름은 Content-Disposition에서 읽습니다. */
export async function apiDownload(path: string, init: ApiFetchInit = {}): Promise<{ blob: Blob; filename: string | null }> {
  return request(path, init, async (res) => ({
    blob: await res.blob(),
    filename: filenameFromDisposition(res.headers.get("Content-Disposition")),
  }));
}

/** `filename*=UTF-8''…`(RFC 5987)을 먼저, 없으면 `filename="…"`을 씁니다. */
export function filenameFromDisposition(header: string | null): string | null {
  if (!header) return null;
  const star = header.match(/filename\*=UTF-8''([^;]+)/i);
  if (star) {
    try {
      return decodeURIComponent(star[1].trim());
    } catch {
      // 잘못 인코딩된 값이면 아래 filename을 씁니다
    }
  }
  return header.match(/filename="?([^";]+)"?/i)?.[1] ?? null;
}

async function request<T>(path: string, init: ApiFetchInit, read: (res: Response) => Promise<T>): Promise<T> {
  const { json, supabase = getSupabaseBrowserClient(), headers, ...rest } = init;
  const body = json !== undefined ? JSON.stringify(json) : rest.body;

  const send = (token: string | undefined) => {
    const h = new Headers(headers);
    if (json !== undefined) h.set("Content-Type", "application/json");
    if (token) h.set("Authorization", `Bearer ${token}`);
    return fetch(`${env.apiUrl}${path}`, { ...rest, body, headers: h });
  };

  try {
    const { data } = await supabase.auth.getSession();
    let res = await send(data.session?.access_token);
    if (res.status === 401) {
      const { data: refreshed } = await supabase.auth.refreshSession();
      if (refreshed.session) res = await send(refreshed.session.access_token);
    }
    if (!res.ok) throw await toApiError(res);
    return await read(res);
  } catch (e) {
    if (e instanceof ApiError) throw e;
    throw new ApiError(0, "NETWORK", "서버에 연결하지 못했습니다.");
  }
}

async function toApiError(res: Response): Promise<ApiError> {
  const body = (await res.json().catch(() => null)) as {
    error?: { code?: string; message?: string; details?: Record<string, unknown> };
  } | null;
  const err = body?.error;
  return new ApiError(
    res.status,
    err?.code ?? (res.status >= 500 ? "INTERNAL" : `HTTP_${res.status}`),
    err?.message ?? `요청이 실패했습니다 (${res.status}).`,
    err?.details,
  );
}
