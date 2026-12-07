"use client";
import Link from "next/link";
import { useState } from "react";
import { api, errorText, type CaseRow, type ClientRow, type Page } from "@/lib/api";
import { ADMIN_STATES, Badge, ErrorBox, PageTitle, statusLabel } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

const MATERIAS = ["civil", "familia", "comercial", "laboral", "penal"];

export default function CasesPage() {
  const [q, setQ] = useState("");
  const [materia, setMateria] = useState("");
  const [state, setState] = useState("");
  const [creating, setCreating] = useState(false);
  const cases = useLoad(
    () => {
      const params = new URLSearchParams({ sort: "-id" });
      if (q) params.set("q", q);
      if (materia) params.set("materia", materia);
      if (state) params.set("admin_state", state);
      return api<Page<CaseRow>>(`/cases?${params}`);
    },
    [q, materia, state],
  );

  return (
    <>
      <PageTitle action={<button className="btn" onClick={() => setCreating(true)}>Nuevo expediente</button>}>
        Expedientes
      </PageTitle>
      {creating && <NewCase onClose={() => { setCreating(false); cases.reload(); }} />}
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input max-w-xs" placeholder="Buscar nombre, caratula, ROL, RIT, RUC" value={q} onChange={(e) => setQ(e.target.value)} />
        <select className="input w-40" aria-label="Filtrar por materia" value={materia} onChange={(e) => setMateria(e.target.value)}>
          <option value="">Todas las materias</option>
          {MATERIAS.map((m) => <option key={m}>{m}</option>)}
        </select>
        <select className="input w-40" aria-label="Filtrar por estado" value={state} onChange={(e) => setState(e.target.value)}>
          <option value="">Todos los estados</option>
          {ADMIN_STATES.map((s) => <option key={s} value={s}>{statusLabel(s)}</option>)}
        </select>
      </div>
      <ErrorBox message={cases.error} />
      <div className="card overflow-x-auto p-0">
        <table className="w-full">
          <thead className="border-b"><tr><th className="th">Nombre</th><th className="th">Materia</th><th className="th">Identificador</th><th className="th">Estado</th></tr></thead>
          <tbody className="divide-y">
            {cases.data?.items.map((c) => (
              <tr key={c.id} className="hover:bg-slate-50">
                <td className="td"><Link className="font-medium text-brand underline" href={`/cases/${c.id}`}>{c.name}</Link>{c.is_restricted && " (restringido)"}</td>
                <td className="td">{c.materia ?? "-"}</td>
                <td className="td">{c.rol ?? c.rit ?? c.ruc ?? "-"}</td>
                <td className="td"><Badge value={c.admin_state} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        {cases.data && cases.data.items.length === 0 && <p className="p-4 text-sm text-slate-500">Sin resultados.</p>}
      </div>
      {cases.data && <p className="mt-2 text-xs text-slate-500">{cases.data.total} expedientes</p>}
    </>
  );
}

function NewCase({ onClose }: { onClose: () => void }) {
  const clients = useLoad(() => api<Page<ClientRow>>("/clients?limit=200"));
  const [form, setForm] = useState({ name: "", client_id: "", materia: "", rol: "", rit: "", ruc: "" });
  const [error, setError] = useState<string | null>(null);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const body: Record<string, unknown> = { name: form.name, client_id: Number(form.client_id) };
    for (const k of ["materia", "rol", "rit", "ruc"] as const) if (form[k]) body[k] = form[k];
    try {
      await api("/cases", { method: "POST", json: body });
      onClose();
    } catch (err) {
      setError(errorText(err));
    }
  };

  return (
    <form onSubmit={submit} className="card mb-4 grid grid-cols-2 gap-3">
      <input className="input col-span-2" aria-label="Nombre del expediente" placeholder="Nombre del expediente" required minLength={2} value={form.name} onChange={set("name")} />
      <select className="input" aria-label="Cliente" required value={form.client_id} onChange={set("client_id")}>
        <option value="">Cliente</option>
        {clients.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </select>
      <select className="input" aria-label="Materia" value={form.materia} onChange={set("materia")}>
        <option value="">Materia</option>
        {MATERIAS.map((m) => <option key={m}>{m}</option>)}
      </select>
      <input className="input" placeholder="ROL (C-1234-2025)" value={form.rol} onChange={set("rol")} />
      <input className="input" placeholder="RIT" value={form.rit} onChange={set("rit")} />
      <input className="input" placeholder="RUC" value={form.ruc} onChange={set("ruc")} />
      <ErrorBox message={error} />
      <div className="col-span-2 flex gap-2">
        <button className="btn">Crear</button>
        <button type="button" className="btn-ghost" onClick={onClose}>Cancelar</button>
      </div>
    </form>
  );
}
