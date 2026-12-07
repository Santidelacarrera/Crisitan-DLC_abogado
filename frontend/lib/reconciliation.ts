export type MatchStatus = "CONCILIADO" | "DIFERENCIA_MONTO" | "SOLO_NOTIFICACIONES" | "SOLO_PAGOS";
export type PaidMark = "SI" | "OK" | "SIN_MARCA" | "OTRO";
export type Flag =
  | "MULTIPLES_NOTIFICACIONES"
  | "MULTIPLES_PAGOS"
  | "POSIBLE_DUPLICADO"
  | "MONTO_INVALIDO"
  | "PAGO_MARCADO_SIN_RESPALDO";

export type NotificationRow = {
  row: number; claim_id: string; company: string | null; folder: string | null; court: string | null; rol: string | null;
  amount: string | null; amount_raw: string | null; sent_on: string | null; sent_on_raw: string | null;
  paid_mark: PaidMark; paid_raw: string | null;
};
export type PaymentRow = {
  row: number; claim_id: string; payee: string | null; rut: string | null; paid_on: string | null; paid_on_raw: string | null;
  check_amount: string | null; check_amount_raw: string | null; taxable_amount: string | null; document_number: string | null;
  concept: string; description_raw: string | null;
};
export type SkippedRow = { source: string; row: number; reason: string };
export type ClaimResult = {
  claim_id: string; status: MatchStatus; notifications_total: string; payments_total: string; difference: string;
  notification_count: number; payment_count: number; paid_marks: PaidMark[]; concepts: string[]; folders: string[];
  rols: string[]; courts: string[]; flags: Flag[]; notifications: NotificationRow[]; payments: PaymentRow[];
};
export type Summary = {
  claims_total: number; conciliado: number; diferencia_monto: number; solo_notificaciones: number;
  solo_notificaciones_marcadas: number; solo_notificaciones_sin_marca: number; solo_pagos: number; with_flags: number;
  notifications_amount: string; payments_amount: string; taxable_amount: string; net_difference: string;
  notification_rows: number; payment_rows: number; skipped_rows: number;
};
export type SourceInfo = { filename: string; sha256: string; sheet: string; header_row: number };
export type ReconciliationResult = {
  tolerance: string; notifications_source: SourceInfo; payments_source: SourceInfo; summary: Summary;
  claims: ClaimResult[]; skipped: SkippedRow[];
};

export const STATUS_LABELS: Record<MatchStatus, string> = {
  CONCILIADO: "Conciliado",
  DIFERENCIA_MONTO: "Con diferencia",
  SOLO_NOTIFICACIONES: "Solo notificaciones",
  SOLO_PAGOS: "Solo pagos",
};

export const STATUS_TONES: Record<MatchStatus, string> = {
  CONCILIADO: "bg-emerald-100 text-emerald-800",
  DIFERENCIA_MONTO: "bg-red-100 text-red-800",
  SOLO_NOTIFICACIONES: "bg-amber-100 text-amber-800",
  SOLO_PAGOS: "bg-sky-100 text-sky-800",
};

export const FLAG_LABELS: Record<Flag, string> = {
  MULTIPLES_NOTIFICACIONES: "Varias notificaciones",
  MULTIPLES_PAGOS: "Varios pagos",
  POSIBLE_DUPLICADO: "Posible duplicado",
  MONTO_INVALIDO: "Monto ilegible",
  PAGO_MARCADO_SIN_RESPALDO: "Marcado pagado sin respaldo",
};

export const PAID_MARK_LABELS: Record<PaidMark, string> = {
  SI: "SI",
  OK: "OK",
  SIN_MARCA: "Sin marca",
  OTRO: "Otro valor",
};

export const STATUS_ORDER: MatchStatus[] = ["DIFERENCIA_MONTO", "SOLO_NOTIFICACIONES", "SOLO_PAGOS", "CONCILIADO"];

const clp = new Intl.NumberFormat("es-CL", { style: "currency", currency: "CLP", maximumFractionDigits: 0 });
const clpDecimals = new Intl.NumberFormat("es-CL", { style: "currency", currency: "CLP", minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function formatCLP(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "-";
  const n = Number(value);
  if (!Number.isFinite(n)) return value;
  // ICU es-CL escribe "$-10.000"; en planillas y en el estudio se lee "-$10.000".
  const text = (Number.isInteger(n) ? clp : clpDecimals).format(Math.abs(n));
  return n < 0 ? `-${text}` : text;
}

export function formatDate(value: string | null, raw?: string | null): string {
  if (!value) return raw ?? "-";
  const [y, m, d] = value.split("-");
  return `${d}-${m}-${y}`;
}

export function normalizeText(value: string): string {
  return value.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
}

export type ClaimFilter = { query: string; status: MatchStatus | ""; flagsOnly?: boolean };

export function filterClaims(claims: ClaimResult[], { query, status, flagsOnly = false }: ClaimFilter): ClaimResult[] {
  // Cada palabra debe aparecer en algun campo, en cualquier orden: "civil 4" encuentra "4 Juzgado Civil".
  const words = normalizeText(query).split(/\s+/).filter(Boolean);
  return claims.filter((c) => {
    if (status && c.status !== status) return false;
    if (flagsOnly && c.flags.length === 0) return false;
    if (words.length === 0) return true;
    const haystack = [
      c.claim_id, ...c.folders, ...c.rols, ...c.courts, ...c.concepts,
      ...c.notifications.flatMap((n) => [n.folder, n.rol, n.court]),
      ...c.payments.flatMap((p) => [p.description_raw, p.payee]),
    ];
    const text = haystack.filter(Boolean).map((v) => normalizeText(v as string)).join(" | ");
    return words.every((w) => text.includes(w));
  });
}

const SOURCE_LABELS: Record<string, string> = {
  notifications: "gastos de notificación",
  payments: "pagos / recuperos",
};

export function reconciliationErrorMessage(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (!detail || typeof detail !== "object") return "Error inesperado";
  const { code, source, missing } = detail as { code?: string; source?: string; missing?: string[] };
  const name = source ? SOURCE_LABELS[source] : undefined;
  const file = name ? `El archivo de ${name}` : "El archivo";
  switch (code) {
    case "invalid_file":
      return `${file} no es un Excel .xlsx válido o no se puede leer.`;
    case "file_too_large":
      return `${file} supera el tamaño máximo de 10 MB.`;
    case "header_not_found":
      return missing?.length
        ? `${source === "payments" ? "Al archivo de pagos" : "Al archivo de notificaciones"} le faltan las columnas: ${missing.join(", ")}`
        : `No se encontró la fila de encabezados en ${name ? `el archivo de ${name}` : "el archivo"}.`;
    case "too_many_rows":
      return `${file} supera el máximo de 20.000 filas de datos.`;
    case "invalid_tolerance":
      return "La tolerancia debe ser un número en CLP mayor o igual a 0.";
    default:
      return typeof code === "string" ? code : "Error inesperado";
  }
}
