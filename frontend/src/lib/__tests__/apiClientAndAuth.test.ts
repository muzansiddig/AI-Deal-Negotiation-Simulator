import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";

describe("authStore & apiClient", () => {
  beforeEach(() => {
    useAuthStore.getState().clearSession();
    vi.restoreAllMocks();
  });

  it("injects Authorization and X-Organization-Id headers for authenticated calls", async () => {
    useAuthStore.getState().setSession({
      user: { id: "u1", email: "buyer@example.com", full_name: "Buyer", is_active: true, created_at: "2026-01-01" },
      organizations: [
        {
          id: "org-1",
          name: "Acme Procurement",
          slug: "acme",
          plan_tier: "FREE_TRIAL",
          role: "OWNER",
          usage_limits: {},
          created_at: "2026-01-01",
        },
      ],
      activeOrganizationId: "org-1",
      accessToken: "test-jwt-token",
      refreshToken: "test-refresh-token",
    });

    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({ status: "ok" }),
    });
    vi.stubGlobal("fetch", mockFetch);

    const res = await apiRequest<{ status: string }>("/organizations/current");
    expect(res.status).toBe("ok");
    expect(mockFetch).toHaveBeenCalledTimes(1);
    const [, init] = mockFetch.mock.calls[0];
    const headers = init.headers as Headers;
    expect(headers.get("Authorization")).toBe("Bearer test-jwt-token");
    expect(headers.get("X-Organization-Id")).toBe("org-1");
  });

  it("clears session on 401 and surfaces structured API error envelope", async () => {
    useAuthStore.getState().setSession({
      user: { id: "u1", email: "buyer@example.com", full_name: "Buyer", is_active: true, created_at: "2026-01-01" },
      organizations: [],
      activeOrganizationId: "org-1",
      accessToken: "expired-token",
      refreshToken: "ref",
    });

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        json: async () => ({
          error: { code: "UNAUTHORIZED", message: "Token expired", request_id: "req-123" },
        }),
      }),
    );

    await expect(apiRequest("/deals")).rejects.toMatchObject({
      name: "Error",
      message: "Token expired",
      status: 401,
      code: "UNAUTHORIZED",
      requestId: "req-123",
    } satisfies Partial<ApiError>);

    expect(useAuthStore.getState().accessToken).toBeNull();
  });
});
