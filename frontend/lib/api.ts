export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
}

export function csrfToken(): string {
  const match = document.cookie.match(/(?:^|; )orbit_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

const PUBLIC_PAGES = ["/login", "/forgot-password", "/reset-password"];

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  const res = await fetch(`/api/v1${path}`, {
    credentials: "same-origin",
    ...rest,
    headers: {
      ...(json !== undefined ? { "Content-Type": "application/json" } : {}),
      "x-csrf-token": csrfToken(),
      ...headers,
    },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  // Sesion vencida o cerrada en otra pestana: volver al ingreso en vez de dejar la pantalla con un error tecnico.
  if (res.status === 401 && data?.detail === "not_authenticated" && !PUBLIC_PAGES.includes(window.location.pathname)) {
    window.location.assign("/login");
  }
  // Politica MFA_REQUIRED: sin verificacion en dos pasos solo se puede usar el perfil para activarla.
  if (res.status === 403 && data?.detail === "mfa_setup_required" && window.location.pathname !== "/profile") {
    window.location.assign("/profile?mfa=required");
  }
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? res.statusText);
  return data as T;
}

export type Me = { id: number; email: string; full_name: string; roles: string[]; permissions: string[]; mfa_enabled: boolean; email_notifications: boolean; whatsapp_number: string | null };
export type Page<T> = { total: number; items: T[] };
export type CaseRow = {
  id: number; name: string; client_id: number; materia: string | null; rol: string | null; rit: string | null;
  ruc: string | null; caratula: string | null; procedural_state: string | null; admin_state: string;
  strategic_state: string | null; description: string | null; is_restricted: boolean;
};
export type ClientRow = { id: number; name: string; rut: string | null; email: string | null; phone: string | null; status: string };
export type Extraction = {
  id: number; field: string; value: string; confidence: number; page: number | null; snippet: string | null;
  status: string; method: string; confirmed_by_id: number | null;
};
export type DocumentRow = {
  id: number; filename: string; mime: string; status: string; status_detail: string | null; page_count: number | null;
  case_id: number | null; suggested_case_id: number | null; created_at: string; extractions?: Extraction[];
};
export type EventRow = { id: number; kind: string; title: string; starts_at: string; all_day: boolean; status: string; case_id: number | null };

export function errorText(e: unknown): string {
  return e instanceof ApiError ? String(e.detail) : "Error inesperado";
}

export async function apiDownload(path: string, body: FormData): Promise<{ blob: Blob; filename: string }> {
  const res = await fetch(`/api/v1${path}`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "x-csrf-token": csrfToken() },
    body,
  });
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(res.status, data?.detail ?? res.statusText);
  }
  const disposition = res.headers.get("Content-Disposition") ?? "";
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  const plain = disposition.match(/filename="?([^";]+)"?/i)?.[1];
  return { blob: await res.blob(), filename: encoded ? decodeURIComponent(encoded) : (plain ?? "conciliacion") };
}
