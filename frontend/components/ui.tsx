export function PageTitle({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="mb-4 flex items-center justify-between">
      <h1 className="text-xl font-semibold">{children}</h1>
      {action}
    </div>
  );
}

const TONES: Record<string, string> = {
  draft: "bg-amber-100 text-amber-800",
  active: "bg-emerald-100 text-emerald-800",
  proposed: "bg-sky-100 text-sky-800",
  ambiguous: "bg-red-100 text-red-800",
  confirmed: "bg-emerald-100 text-emerald-800",
  rejected: "bg-slate-200 text-slate-600",
  needs_review: "bg-amber-100 text-amber-800",
  needs_ocr: "bg-red-100 text-red-800",
  approved: "bg-emerald-100 text-emerald-800",
  failed: "bg-red-100 text-red-800",
  suggested: "bg-amber-100 text-amber-800",
};

export function Badge({ value }: { value: string }) {
  return <span className={`rounded px-2 py-0.5 text-xs font-medium ${TONES[value] ?? "bg-slate-100 text-slate-700"}`}>{value}</span>;
}

export function ErrorBox({ message }: { message: string | null }) {
  return message ? <p role="alert" className="mb-3 rounded bg-red-50 p-2 text-sm text-red-700">{message}</p> : null;
}
