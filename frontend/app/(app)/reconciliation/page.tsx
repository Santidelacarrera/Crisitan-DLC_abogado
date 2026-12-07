"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, apiDownload, ApiError } from "@/lib/api";
import { ErrorBox, PageTitle } from "@/components/ui";
import {
  FLAG_LABELS, PAID_MARK_LABELS, STATUS_LABELS, STATUS_ORDER, STATUS_TONES, filterClaims, formatCLP, formatDate,
  reconciliationErrorMessage, type ClaimResult, type MatchStatus, type ReconciliationResult,
} from "@/lib/reconciliation";

const ENDPOINT = "/reconciliation/notification-expenses";

function StatusBadge({ status }: { status: MatchStatus }) {
  return <span className={`whitespace-nowrap rounded px-2 py-0.5 text-xs font-medium ${STATUS_TONES[status]}`}>{STATUS_LABELS[status]}</span>;
}

function Kpi({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <div className="card">
      <div className="text-xs text-slate-500">{label}</div>
      <div className="mt-1 text-lg font-semibold">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

function ClaimDetail({ claim, onClose }: { claim: ClaimResult; onClose: () => void }) {
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    panel.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      previous?.focus();
    };
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40" onClick={onClose}>
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby="claim-title"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="h-full w-full max-w-4xl overflow-y-auto bg-white p-4 shadow-xl focus:outline-none"
      >
        <div className="mb-3 flex items-start justify-between gap-2">
          <div>
            <h2 id="claim-title" className="text-lg font-semibold">Siniestro {claim.claim_id}</h2>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-sm">
              <StatusBadge status={claim.status} />
              <span>Notificaciones {formatCLP(claim.notifications_total)}</span>
              <span>Pagos {formatCLP(claim.payments_total)}</span>
              <span>Diferencia {formatCLP(claim.difference)}</span>
            </div>
          </div>
          <button type="button" className="btn-ghost" onClick={onClose}>Cerrar</button>
        </div>
        {claim.flags.length > 0 && (
          <ul className="mb-3 flex flex-wrap gap-1">
            {claim.flags.map((f) => <li key={f} className="rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-800">{FLAG_LABELS[f]}</li>)}
          </ul>
        )}

        <h3 className="mb-1 text-sm font-semibold">Notificaciones ({claim.notifications.length})</h3>
        <div className="mb-4 overflow-x-auto rounded border border-slate-200">
          <table className="w-full min-w-[640px]">
            <thead className="bg-slate-50">
              <tr>{["Fila", "Carpeta", "Juzgado", "ROL", "Monto", "Fecha envío", "PAGO original"].map((h) => <th key={h} className="th">{h}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {claim.notifications.length === 0 && <tr><td className="td text-slate-500" colSpan={7}>Sin filas de notificación.</td></tr>}
              {claim.notifications.map((n) => (
                <tr key={n.row}>
                  <td className="td">{n.row}</td>
                  <td className="td">{n.folder ?? "-"}</td>
                  <td className="td">{n.court ?? "-"}</td>
                  <td className="td">{n.rol ?? "-"}</td>
                  <td className="td whitespace-nowrap">{n.amount === null ? <span className="text-red-700">{n.amount_raw ?? "ilegible"}</span> : formatCLP(n.amount)}</td>
                  <td className="td whitespace-nowrap">{formatDate(n.sent_on, n.sent_on_raw)}</td>
                  <td className="td">{n.paid_raw ?? PAID_MARK_LABELS[n.paid_mark]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <h3 className="mb-1 text-sm font-semibold">Pagos y recuperos ({claim.payments.length})</h3>
        <div className="overflow-x-auto rounded border border-slate-200">
          <table className="w-full min-w-[900px]">
            <thead className="bg-slate-50">
              <tr>{["Fila", "Nombre", "RUT", "Fecha pago", "Monto cheque", "Monto afecto", "N° documento", "Concepto", "Descripción original"].map((h) => <th key={h} className="th">{h}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {claim.payments.length === 0 && <tr><td className="td text-slate-500" colSpan={9}>Sin filas de pago.</td></tr>}
              {claim.payments.map((p) => (
                <tr key={p.row}>
                  <td className="td">{p.row}</td>
                  <td className="td">{p.payee ?? "-"}</td>
                  <td className="td whitespace-nowrap">{p.rut ?? "-"}</td>
                  <td className="td whitespace-nowrap">{formatDate(p.paid_on, p.paid_on_raw)}</td>
                  <td className="td whitespace-nowrap">{p.check_amount === null ? <span className="text-red-700">{p.check_amount_raw ?? "ilegible"}</span> : formatCLP(p.check_amount)}</td>
                  <td className="td whitespace-nowrap">{formatCLP(p.taxable_amount)}</td>
                  <td className="td">{p.document_number ?? "-"}</td>
                  <td className="td">{p.concept}</td>
                  <td className="td">{p.description_raw ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export default function ReconciliationPage() {
  const [notifications, setNotifications] = useState<File | null>(null);
  const [payments, setPayments] = useState<File | null>(null);
  const [tolerance, setTolerance] = useState("0");
  const [result, setResult] = useState<ReconciliationResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [exporting, setExporting] = useState<"xlsx" | "csv" | null>(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<MatchStatus | "">("");
  const [flagsOnly, setFlagsOnly] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);

  const visible = useMemo(
    () => (result ? filterClaims(result.claims, { query, status, flagsOnly }) : []),
    [result, query, status, flagsOnly],
  );
  const detail = result?.claims.find((c) => c.claim_id === selected) ?? null;

  const buildForm = (): FormData | null => {
    if (!notifications || !payments) {
      setError("Selecciona los dos archivos: gastos de notificación y pagos / recuperos.");
      return null;
    }
    if (![notifications, payments].every((f) => f.name.toLowerCase().endsWith(".xlsx"))) {
      setError("Los dos archivos deben ser Excel con extensión .xlsx.");
      return null;
    }
    const form = new FormData();
    form.append("notifications", notifications);
    form.append("payments", payments);
    form.append("tolerance", tolerance.trim() === "" ? "0" : tolerance.trim());
    return form;
  };

  const failure = (e: unknown) => setError(e instanceof ApiError ? reconciliationErrorMessage(e.detail) : "Error inesperado");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const form = buildForm();
    if (!form) return;
    setBusy(true);
    try {
      setResult(await api<ReconciliationResult>(ENDPOINT, { method: "POST", body: form }));
      setSelected(null);
    } catch (err) {
      failure(err);
    } finally {
      setBusy(false);
    }
  };

  const download = async (format: "xlsx" | "csv") => {
    setError(null);
    const form = buildForm();
    if (!form) return;
    setExporting(format);
    try {
      const { blob, filename } = await apiDownload(`${ENDPOINT}/export?format=${format}`, form);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      failure(err);
    } finally {
      setExporting(null);
    }
  };

  const s = result?.summary;

  return (
    <>
      <PageTitle>Conciliación de gastos de notificación</PageTitle>
      <form onSubmit={submit} className="card mb-4 space-y-3">
        <div className="grid gap-3 md:grid-cols-3">
          <label className="block text-sm">
            <span className="mb-1 block font-medium">Gastos de notificación</span>
            <input type="file" accept=".xlsx" className="input" onChange={(e) => setNotifications(e.target.files?.[0] ?? null)} />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block font-medium">Pagos / recuperos (HDI)</span>
            <input type="file" accept=".xlsx" className="input" onChange={(e) => setPayments(e.target.files?.[0] ?? null)} />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block font-medium">Tolerancia (CLP)</span>
            <input type="number" min="0" step="any" inputMode="decimal" className="input" value={tolerance} onChange={(e) => setTolerance(e.target.value)} />
          </label>
        </div>
        <p className="text-xs text-slate-500">Los archivos se procesan sin guardarse.</p>
        <ErrorBox message={error} />
        <div className="flex flex-wrap gap-2">
          <button type="submit" className="btn" disabled={busy}>{busy ? "Conciliando..." : "Conciliar"}</button>
          <button type="button" className="btn-ghost" disabled={exporting !== null} onClick={() => download("xlsx")}>
            {exporting === "xlsx" ? "Generando..." : "Descargar Excel"}
          </button>
          <button type="button" className="btn-ghost" disabled={exporting !== null} onClick={() => download("csv")}>
            {exporting === "csv" ? "Generando..." : "Descargar CSV"}
          </button>
        </div>
      </form>

      {result && s && (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Kpi label="Siniestros analizados" value={s.claims_total} />
            <Kpi label="Conciliados" value={s.conciliado} />
            <Kpi label="Con diferencia" value={s.diferencia_monto} />
            <Kpi
              label="Solo notificaciones"
              value={s.solo_notificaciones}
              hint={`${s.solo_notificaciones_marcadas} marcados SI/OK, ${s.solo_notificaciones_sin_marca} sin marca`}
            />
            <Kpi label="Solo pagos" value={s.solo_pagos} />
            <Kpi label="Total notificaciones" value={formatCLP(s.notifications_amount)} />
            <Kpi label="Total pagos" value={formatCLP(s.payments_amount)} />
            <Kpi label="Diferencia neta" value={formatCLP(s.net_difference)} hint="Pagos menos notificaciones" />
            <Kpi label="Monto afecto (informativo)" value={formatCLP(s.taxable_amount)} />
            <Kpi label="Filas omitidas" value={s.skipped_rows} />
            <Kpi label="Siniestros con alertas" value={s.with_flags} />
          </div>

          <div className="mb-3 flex flex-wrap items-center gap-3">
            <input
              type="search"
              aria-label="Buscar"
              placeholder="Buscar siniestro, carpeta, ROL, juzgado, concepto..."
              className="input w-full md:w-96"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <select aria-label="Estado" className="input w-full md:w-56" value={status} onChange={(e) => setStatus(e.target.value as MatchStatus | "")}>
              <option value="">Todos los estados</option>
              {STATUS_ORDER.map((st) => <option key={st} value={st}>{STATUS_LABELS[st]}</option>)}
            </select>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={flagsOnly} onChange={(e) => setFlagsOnly(e.target.checked)} />
              Solo con alertas
            </label>
            <span className="text-sm text-slate-500">{visible.length} de {result.claims.length}</span>
          </div>

          <div className="mb-4 overflow-x-auto rounded border border-slate-200 bg-white">
            <table className="w-full min-w-[960px]">
              <thead className="bg-slate-50">
                <tr>
                  {["Siniestro", "Estado", "Total notificaciones", "Total pagos", "Diferencia", "Carpeta(s)", "ROL", "Juzgado", "Alertas"].map((h) => <th key={h} className="th">{h}</th>)}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {visible.length === 0 && <tr><td className="td text-slate-500" colSpan={9}>Ningún siniestro coincide con los filtros.</td></tr>}
                {visible.map((c) => (
                  <tr key={c.claim_id} className="cursor-pointer hover:bg-slate-50" onClick={() => setSelected(c.claim_id)}>
                    <td className="td">
                      <button type="button" className="font-medium text-brand underline" onClick={(e) => { e.stopPropagation(); setSelected(c.claim_id); }}>
                        {c.claim_id}
                      </button>
                    </td>
                    <td className="td"><StatusBadge status={c.status} /></td>
                    <td className="td whitespace-nowrap text-right">{formatCLP(c.notifications_total)}</td>
                    <td className="td whitespace-nowrap text-right">{formatCLP(c.payments_total)}</td>
                    <td className="td whitespace-nowrap text-right">{formatCLP(c.difference)}</td>
                    <td className="td">{c.folders.join(", ") || "-"}</td>
                    <td className="td">{c.rols.join(", ") || "-"}</td>
                    <td className="td">{c.courts.join(", ") || "-"}</td>
                    <td className="td">
                      {c.flags.length === 0 ? "-" : (
                        <ul className="flex flex-wrap gap-1">
                          {c.flags.map((f) => <li key={f} className="whitespace-nowrap rounded bg-amber-100 px-1.5 py-0.5 text-xs text-amber-800">{FLAG_LABELS[f]}</li>)}
                        </ul>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="card mb-4 text-sm">
            <h2 className="mb-2 font-semibold">Origen de los datos</h2>
            <ul className="space-y-1">
              {([["Gastos de notificación", result.notifications_source], ["Pagos / recuperos", result.payments_source]] as const).map(([label, src]) => (
                <li key={label}>{label}: {src.filename} (hoja {src.sheet}, encabezado en la fila {src.header_row})</li>
              ))}
              <li>Tolerancia aplicada: {formatCLP(result.tolerance)}</li>
            </ul>
            <p className="mt-2 text-xs text-slate-500">Resultado de apoyo a la revisión: no confirma pagos ni modifica expedientes.</p>
          </div>

          <details className="card mb-4 text-sm">
            <summary className="cursor-pointer font-semibold">Filas omitidas ({result.skipped.length})</summary>
            {result.skipped.length === 0 ? (
              <p className="mt-2 text-slate-500">No se omitió ninguna fila.</p>
            ) : (
              <div className="mt-2 overflow-x-auto">
                <table className="w-full min-w-[420px]">
                  <thead><tr>{["Archivo", "Fila", "Motivo"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {result.skipped.map((r) => (
                      <tr key={`${r.source}-${r.row}`}>
                        <td className="td">{r.source === "notifications" ? "Notificaciones" : r.source === "payments" ? "Pagos" : r.source}</td>
                        <td className="td">{r.row}</td>
                        <td className="td">{r.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </details>
        </>
      )}

      {detail && <ClaimDetail claim={detail} onClose={() => setSelected(null)} />}
    </>
  );
}
