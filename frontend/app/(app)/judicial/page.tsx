"use client";
import { useState } from "react";
import { api, errorText, type CaseRow, type Page } from "@/lib/api";
import { ErrorBox, PageTitle } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

type Provider = { source_kind: string; available: boolean; detail: string };
type QueryRow = { id: number; case_id: number; provider: string; identifier: string | null; status: string; created_at: string };
type ImportResult = { new_movements: { occurred_on: string; description: string }[]; state_changed: boolean; previous_state: string | null; first_observation: boolean };

export default function JudicialPage() {
  const providers = useLoad(() => api<Record<string, Provider>>("/judicial/providers"));
  const cases = useLoad(() => api<Page<CaseRow>>("/cases?limit=200"));
  const history = useLoad(() => api<QueryRow[]>("/judicial/queries"));
  const [caseId, setCaseId] = useState("");
  const [state, setState] = useState("");
  const [movements, setMovements] = useState("");
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const parse = (): { occurred_on: string; description: string }[] =>
    movements
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean)
      .map((line) => {
        const [date, ...rest] = line.split(/\s*[|;]\s*/);
        return { occurred_on: date, description: rest.join(" | ") };
      });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const items = parse();
    if (items.some((m) => !/^\d{4}-\d{2}-\d{2}$/.test(m.occurred_on) || m.description.length < 2)) {
      setError("Cada linea debe tener el formato AAAA-MM-DD | descripcion.");
      return;
    }
    try {
      setResult(await api<ImportResult>(`/judicial/cases/${caseId}/imports`, {
        method: "POST",
        json: { observed_at: new Date().toISOString(), state: state || null, source_ref: "Ingreso manual desde Oficina Judicial Virtual", movements: items },
      }));
      history.reload();
    } catch (err) {
      setError(errorText(err));
    }
  };

  return (
    <>
      <PageTitle>Judicial Intelligence</PageTitle>
      <div className="card mb-4 text-sm">
        <h2 className="mb-2 font-semibold">Fuentes</h2>
        <ul className="space-y-1">
          {providers.data && Object.entries(providers.data).map(([name, p]) => (
            <li key={name}><span className="font-medium">{name}</span>: {p.available ? "disponible" : "no disponible"} - {p.detail}</li>
          ))}
        </ul>
        <p className="mt-2 text-slate-600">Hoy el flujo es asistido: consulta la causa en la Oficina Judicial Virtual con tu propia sesion y registra aqui lo observado. Lo registrado se marca como ingreso manual, no como informacion oficial verificada.</p>
      </div>

      <form onSubmit={submit} className="card mb-4 space-y-2">
        <h2 className="text-sm font-semibold">Registrar observacion</h2>
        <select className="input max-w-sm" required value={caseId} onChange={(e) => setCaseId(e.target.value)}>
          <option value="">Expediente</option>
          {cases.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <input className="input max-w-sm" placeholder="Estado observado (ej. En tramitacion)" value={state} onChange={(e) => setState(e.target.value)} />
        <textarea className="input h-32 font-mono" placeholder={"2026-11-10 | Resolucion: se tiene por contestada la demanda\n2026-11-17 | Se cita a audiencia"} value={movements} onChange={(e) => setMovements(e.target.value)} />
        <ErrorBox message={error} />
        <button className="btn" disabled={!caseId}>Registrar y comparar</button>
      </form>

      {result && (
        <div className="card mb-4 text-sm">
          <h2 className="mb-1 font-semibold">Resultado</h2>
          <p>{result.first_observation ? "Primera observacion de esta causa." : `${result.new_movements.length} movimientos nuevos.`}{result.state_changed && ` El estado cambio (antes: ${result.previous_state ?? "sin dato"}).`}</p>
          <ul className="list-disc pl-5">{result.new_movements.map((m, i) => <li key={i}>{m.occurred_on} - {m.description}</li>)}</ul>
        </div>
      )}

      <div className="card overflow-x-auto p-0">
        <table className="w-full">
          <thead className="border-b"><tr><th className="th">Fecha</th><th className="th">Expediente</th><th className="th">Identificador</th><th className="th">Fuente</th><th className="th">Estado</th></tr></thead>
          <tbody className="divide-y">
            {history.data?.map((q) => (
              <tr key={q.id}><td className="td">{new Date(q.created_at).toLocaleString("es-CL")}</td><td className="td">{q.case_id}</td><td className="td">{q.identifier ?? "-"}</td><td className="td">{q.provider}</td><td className="td">{q.status}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
