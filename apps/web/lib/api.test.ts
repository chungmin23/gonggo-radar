import type { SupabaseClient } from "@supabase/supabase-js";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "./api";

function fakeSupabase(token = "t1", refreshed: string | null = "t2") {
  return {
    auth: {
      getSession: vi.fn(async () => ({ data: { session: { access_token: token } } })),
      refreshSession: vi.fn(async () => ({ data: { session: refreshed ? { access_token: refreshed } : null } })),
    },
  } as unknown as SupabaseClient;
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => vi.unstubAllGlobals());

describe("apiFetch", () => {
  it("토큰을 붙이고 JSON 바디를 보냄", async () => {
    const fetchMock = vi.fn(async () => json(200, { ok: true }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(apiFetch("/v1/search", { method: "POST", json: { q: "a" }, supabase: fakeSupabase() })).resolves.toEqual({ ok: true });
    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    const h = new Headers(init.headers);
    expect(h.get("Authorization")).toBe("Bearer t1");
    expect(h.get("Content-Type")).toBe("application/json");
    expect(init.body).toBe('{"q":"a"}');
  });

  it("401이면 세션 갱신 후 한 번만 다시 요청", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json(401, { error: { code: "UNAUTHORIZED", message: "x" } }))
      .mockResolvedValueOnce(json(200, { id: 1 }));
    vi.stubGlobal("fetch", fetchMock);
    const supabase = fakeSupabase();
    await expect(apiFetch("/v1/me", { supabase })).resolves.toEqual({ id: 1 });
    expect(supabase.auth.refreshSession).toHaveBeenCalledOnce();
    expect(new Headers((fetchMock.mock.calls[1][1] as RequestInit).headers).get("Authorization")).toBe("Bearer t2");
  });

  it("재요청도 401이면 ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(401, { error: { code: "UNAUTHORIZED", message: "인증 실패" } })));
    const err = await apiFetch("/v1/me", { supabase: fakeSupabase() }).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 401, code: "UNAUTHORIZED" });
  });

  it("오류 형식의 details를 보존", async () => {
    const details = { action: "search", limit: 30, resets_at: "2026-12-17T00:00:00+09:00" };
    vi.stubGlobal("fetch", vi.fn(async () => json(429, { error: { code: "QUOTA_EXCEEDED", message: "한도", details } })));
    await expect(apiFetch("/v1/search", { supabase: fakeSupabase() })).rejects.toMatchObject({ status: 429, code: "QUOTA_EXCEEDED", details });
  });

  it("네트워크 실패는 NETWORK", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("fetch failed"); }));
    await expect(apiFetch("/v1/me", { supabase: fakeSupabase() })).rejects.toMatchObject({ status: 0, code: "NETWORK" });
  });
});
