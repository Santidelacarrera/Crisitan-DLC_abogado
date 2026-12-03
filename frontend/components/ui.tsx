export function PageTitle({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="mb-4 flex items-center justify-between">
      <h1 className="font-serif text-2xl font-medium">{children}</h1>
      {action}
    </div>
  );
}

// Sin color por estado: el texto va en tinta y solo lo que exige atencion usa el color de sello.
const ALERT = "border-oxblood text-oxblood";
const TONES: Record<string, string> = {
  draft: "border-slate-400 text-slate-700",
  active: "border-brand text-brand",
  proposed: "border-slate-400 text-slate-700",
  ambiguous: ALERT,
  confirmed: "border-brand text-brand",
  rejected: "border-slate-300 text-slate-500",
  needs_review: "border-slate-500 text-ink",
  needs_ocr: ALERT,
  approved: "border-brand text-brand",
  failed: ALERT,
  suggested: "border-slate-400 text-slate-700",
};

// Los codigos los define la API; la interfaz los muestra en espanol. Un codigo nuevo sin traduccion se ve tal cual.
const LABELS: Record<string, string> = {
  draft: "Borrador", active: "Activo", suspended: "Suspendido", closed: "Cerrado", archived: "Archivado",
  uploaded: "Subido", processing: "Procesando", needs_review: "Por revisar", needs_ocr: "Requiere OCR",
  approved: "Aprobado", failed: "Fallido", proposed: "Propuesto", ambiguous: "Ambiguo", confirmed: "Confirmado",
  rejected: "Rechazado", suggested: "Sugerido",
};

export const ADMIN_STATES = ["draft", "active", "suspended", "closed", "archived"];

export function statusLabel(value: string): string {
  return LABELS[value] ?? value;
}

export function Badge({ value }: { value: string }) {
  return (
    <span className={`whitespace-nowrap border-l-2 pl-1.5 text-xs font-medium ${TONES[value] ?? "border-slate-400 text-slate-700"}`}>
      {statusLabel(value)}
    </span>
  );
}

// Codigos genericos de la API que una pantalla no tradujo; los especificos los traduce cada pantalla antes de llegar aqui.
const GENERIC_ERRORS: Record<string, string> = {
  forbidden: "No tienes permiso para esta accion.",
  not_found: "No existe o no tienes acceso.",
  csrf_failed: "La sesion cambio en otra pestana: recarga la pagina e intenta de nuevo.",
  not_authenticated: "Tu sesion vencio: vuelve a ingresar.",
  rate_limited: "Demasiados intentos: espera un minuto.",
  mfa_setup_required: "Activa la verificacion en dos pasos en Mi cuenta para continuar.",
  "Internal Server Error": "Error del servidor: intenta de nuevo; si se repite, avisa al administrador.",
};

export function readableError(message: string): string {
  // Un 422 de validacion llega como lista de errores por campo.
  if (message.startsWith("[")) return "Hay datos invalidos o incompletos: revisa el formulario.";
  return GENERIC_ERRORS[message] ?? message;
}

export function ErrorBox({ message }: { message: string | null }) {
  return message ? <p role="alert" className="mb-3 rounded bg-red-50 p-2 text-sm text-red-700">{readableError(message)}</p> : null;
}
