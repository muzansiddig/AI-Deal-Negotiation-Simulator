import { useAuthStore } from "./authStore";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";

export class ApiError extends Error {
  status: number;
  code: string;
  requestId?: string;

  constructor(message: string, status: number, code = "API_ERROR", requestId?: string) {
    super(message);
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit & { skipAuth?: boolean } = {},
): Promise<T> {
  const { accessToken, activeOrganizationId, clearSession } = useAuthStore.getState();
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (!options.skipAuth && accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }
  if (!options.skipAuth && activeOrganizationId) {
    headers.set("X-Organization-Id", activeOrganizationId);
  }

  const res = await fetch(`${API_BASE}/api/v1${path}`, {
    ...options,
    headers,
  });

  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && !options.skipAuth) {
      clearSession();
    }
    const errObj = data?.error;
    const message =
      errObj?.message ||
      (Array.isArray(data?.detail) ? data.detail.map((d: { msg?: string }) => d.msg).join(", ") : data?.detail) ||
      `HTTP ${res.status}`;
    throw new ApiError(message, res.status, errObj?.code || "HTTP_ERROR", errObj?.request_id);
  }

  return data as T;
}
