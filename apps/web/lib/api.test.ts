import type { SupabaseClient } from "@supabase/supabase-js";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiDownload, apiFetch, filenameFromDisposition } from "./api";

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

describe("apiDownload", () => {
  it("파일과 한글 파일 이름을 돌려줌", async () => {
    const name = encodeURIComponent("사업계획서_에이랩_1_20261217.docx");
    const res = new Response(new Blob(["docx"]), {
      status: 200,
      headers: { "Content-Disposition": `attachment; filename="plan-1.docx"; filename*=UTF-8''${name}` },
    });
    vi.stubGlobal("fetch", vi.fn(async () => res));
    const { blob, filename } = await apiDownload("/v1/plans/1/export.docx", { supabase: fakeSupabase() });
    expect(await blob.text()).toBe("docx");
    expect(filename).toBe("사업계획서_에이랩_1_20261217.docx");
  });

  it("오류 응답은 ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => json(409, { error: { code: "PLAN_BUSY", message: "생성 중" } })));
    await expect(apiDownload("/v1/plans/1/export.docx", { supabase: fakeSupabase() })).rejects.toMatchObject({ code: "PLAN_BUSY" });
  });
});

describe("filenameFromDisposition", () => {
  it("filename*가 없으면 filename", () => {
    expect(filenameFromDisposition('attachment; filename="a.docx"')).toBe("a.docx");
    expect(filenameFromDisposition(null)).toBeNull();
  });
});
