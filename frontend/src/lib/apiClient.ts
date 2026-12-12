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
    credentials: "include",
    headers,
  });

  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && !options.skipAuth) {
      clearSession();
    }
    const errObj = data?.error;
    let message: string;
    if (res.status >= 500) {
      message = "Something went wrong on our side. Please try again shortly.";
    } else if (errObj?.message) {
      message = errObj.message;
    } else if (Array.isArray(data?.detail)) {
      message = data.detail
        .map((d: { msg?: string }) => (d.msg || "").replace(/^Value error,\s*/i, ""))
        .filter(Boolean)
        .join(". ");
    } else if (typeof data?.detail === "string") {
      message = data.detail;
    } else {
      message = "Unable to complete this request. Please check your inputs and try again.";
    }
    throw new ApiError(message, res.status, errObj?.code || "HTTP_ERROR", errObj?.request_id);
  }

  return data as T;
}
