// Calls the Django REST API on the same origin with the session cookie (D91).
// No token is ever stored in the browser; CSRF comes from Django's cookie.

export class ApiError extends Error {
  constructor(
    public status: number,
    public data: ApiErrorBody | null,
  ) {
    super(data?.detail ?? `HTTP ${status}`);
  }
}

export type ApiErrorBody = {
  detail?: string;
  code?: string;
  errors?: Record<string, string[]>;
  matches?: { id: number; uic: string; nickname: string; home_site: string }[];
};

function csrfToken(): string {
  const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

/** Where to send someone the API refused with 401. */
function signInPath(code?: string): string {
  if (code === "two_factor_required") return "/2fa/verify/";
  if (code === "password_change_required") return "/password/change/";
  return `/login/?next=${encodeURIComponent(window.location.pathname)}`;
}

export async function api<T = unknown>(
  path: string,
  options: { method?: "GET" | "POST"; body?: unknown } = {},
): Promise<T> {
  const method = options.method ?? "GET";
  if (method !== "GET" && !csrfToken()) {
    await fetch("/api/v1/csrf/", { credentials: "same-origin" });
  }
  const response = await fetch(`/api/v1/${path}`, {
    method,
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      ...(options.body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...(method !== "GET" ? { "X-CSRFToken": csrfToken() } : {}),
    },
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });
  const data = (await response.json().catch(() => null)) as ApiErrorBody | null;
  if (response.status === 401) {
    window.location.href = signInPath(data?.code);
    throw new ApiError(401, data);
  }
  if (!response.ok) throw new ApiError(response.status, data);
  return data as T;
}

export const fetcher = <T,>(path: string) => api<T>(path);

export function post<T = unknown>(path: string, body: unknown = {}) {
  return api<T>(path, { method: "POST", body });
}

/** Sign out through Django, which ends the session and logs the event. */
export async function signOut() {
  if (!csrfToken()) await fetch("/api/v1/csrf/", { credentials: "same-origin" });
  const form = new FormData();
  form.append("csrfmiddlewaretoken", csrfToken());
  await fetch("/logout/", { method: "POST", body: form, credentials: "same-origin" });
  window.location.href = "/login/";
}
