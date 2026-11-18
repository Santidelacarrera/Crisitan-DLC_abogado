"use client";
import { useEffect, useRef, useState } from "react";
import { api, errorText, type CaseRow } from "@/lib/api";
import { can, useMe } from "@/components/Shell";
import { ErrorBox } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

const MATERIAS = ["civil", "familia", "comercial", "laboral", "penal"];
const ADMIN_STATES = ["draft", "active", "suspended", "closed", "archived"];
const FORBIDDEN = "Solo el abogado puede modificar este expediente una vez activo, y los estados son de su exclusividad.";

const formFrom = (c: CaseRow) => ({
  name: c.name, materia: c.materia ?? "", rol: c.rol ?? "", rit: c.rit ?? "", ruc: c.ruc ?? "",
  caratula: c.caratula ?? "", procedural_state: c.procedural_state ?? "", admin_state: c.admin_state,
  is_restricted: c.is_restricted, description: c.description ?? "",
});

export function EditCase({ c, onSaved }: { c: CaseRow; onSaved: () => void }) {
  const me = useMe();
  const isLawyer = can(me, "cases:approve");
  const [form, setForm] = useState(formFrom(c));
  // El formulario sigue al servidor solo cuando cambia su CONTENIDO, y nunca pisa lo que el usuario esta editando:
  // una recarga en segundo plano devuelve un objeto nuevo con los mismos datos y no debe borrar ediciones en curso.
  const serverKey = JSON.stringify(formFrom(c));
  const lastServerKey = useRef(serverKey);
  useEffect(() => {
    if (serverKey === lastServerKey.current) return;
    setForm((current) => (JSON.stringify(current) === lastServerKey.current ? formFrom(c) : current));
    lastServerKey.current = serverKey;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [serverKey]);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [k]: e.target.type === "checkbox" ? (e.target as HTMLInputElement).checked : e.target.value });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSaved(false);
    const body: Record<string, unknown> = {};
    for (const [key, value] of Object.entries(form)) {
      const original = (c as unknown as Record<string, unknown>)[key] ?? "";
      if (value !== original) body[key] = value === "" ? null : value;
    }
    if (!isLawyer) for (const k of ["procedural_state", "admin_state", "is_restricted"]) delete body[k];
    if (Object.keys(body).length === 0) return;
    try {
      await api(`/cases/${c.id}`, { method: "PATCH", json: body });
      setSaved(true);
      onSaved();
    } catch (err) {
      setError(errorText(err) === "forbidden" ? FORBIDDEN : errorText(err));
    }
  };

  return (
    <form onSubmit={submit} className="card grid grid-cols-2 gap-2 text-sm">
      <h2 className="col-span-2 font-semibold">Datos del expediente</h2>
      <input className="input col-span-2" required minLength={2} value={form.name} onChange={set("name")} aria-label="Nombre" />
      <select className="input" value={form.materia} onChange={set("materia")} aria-label="Materia">
        <option value="">Materia</option>
        {MATERIAS.map((m) => <option key={m}>{m}</option>)}
      </select>
      <input className="input" placeholder="Caratula" value={form.caratula} onChange={set("caratula")} />
      <input className="input" placeholder="ROL" value={form.rol} onChange={set("rol")} />
      <input className="input" placeholder="RIT" value={form.rit} onChange={set("rit")} />
      <input className="input" placeholder="RUC" value={form.ruc} onChange={set("ruc")} />
      {isLawyer && (
        <>
          <input className="input" placeholder="Estado procesal" value={form.procedural_state} onChange={set("procedural_state")} />
          <select className="input" value={form.admin_state} onChange={set("admin_state")} aria-label="Estado administrativo">
            {ADMIN_STATES.map((s) => <option key={s}>{s}</option>)}
          </select>
          <label className="col-span-2 flex items-center gap-2">
            <input type="checkbox" checked={form.is_restricted} onChange={set("is_restricted")} /> Expediente restringido (solo usuarios autorizados)
          </label>
        </>
      )}
      <textarea className="input col-span-2 h-20" placeholder="Descripcion" value={form.description} onChange={set("description")} />
      <div className="col-span-2 flex items-center gap-3">
        <button className="btn">Guardar</button>
        {saved && <span className="text-emerald-700">Guardado.</span>}
      </div>
      <div className="col-span-2"><ErrorBox message={error} /></div>
    </form>
  );
}

type Party = { id: number; role: string; name: string; rut: string | null };
type Counterparty = { id: number; name: string; rut: string | null };

export function Parties({ caseId }: { caseId: number }) {
  const parties = useLoad(() => api<Party[]>(`/cases/${caseId}/parties`), [caseId]);
  const counterparties = useLoad(() => api<Counterparty[]>("/counterparties"));
  const [selected, setSelected] = useState("");
  const [role, setRole] = useState("demandado");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  const attempt = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      parties.reload();
      counterparties.reload();
    } catch (err) {
      setError(errorText(err) === "invalid_rut" ? "RUT invalido." : errorText(err));
    }
  };

  return (
    <div className="card text-sm">
      <h2 className="mb-2 font-semibold">Partes y contrapartes</h2>
      <ul className="mb-3 space-y-1">
        {parties.data?.map((p) => <li key={p.id}>{p.name}{p.rut ? ` (${p.rut})` : ""} - {p.role}</li>)}
        {parties.data?.length === 0 && <li className="text-slate-500">Sin partes registradas.</li>}
      </ul>
      <div className="flex flex-wrap gap-2">
        <select className="input w-52" value={selected} onChange={(e) => setSelected(e.target.value)} aria-label="Contraparte">
          <option value="">Contraparte existente</option>
          {counterparties.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <input className="input w-32" value={role} onChange={(e) => setRole(e.target.value)} aria-label="Rol en la causa" />
        <button className="btn-ghost" disabled={!selected} onClick={() => attempt(() => api(`/cases/${caseId}/parties`, { method: "POST", json: { counterparty_id: Number(selected), role } }))}>Asociar</button>
      </div>
      <form
        className="mt-2 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          attempt(async () => {
            const created = await api<Counterparty>("/counterparties", { method: "POST", json: { name } });
            await api(`/cases/${caseId}/parties`, { method: "POST", json: { counterparty_id: created.id, role } });
            setName("");
          });
        }}
      >
        <input className="input" placeholder="Nueva contraparte" minLength={2} required value={name} onChange={(e) => setName(e.target.value)} />
        <button className="btn-ghost">Crear y asociar</button>
      </form>
      <div className="mt-2"><ErrorBox message={error} /></div>
    </div>
  );
}

type Note = { id: number; body: string; created_at: string };

export function PrivateNotes({ caseId }: { caseId: number }) {
  const notes = useLoad(() => api<Note[]>(`/cases/${caseId}/notes`), [caseId]);
  const [body, setBody] = useState("");
  const [error, setError] = useState<string | null>(null);

  return (
    <div className="card text-sm">
      <h2 className="mb-1 font-semibold">Notas privadas</h2>
      <p className="mb-2 text-xs text-slate-500">Solo tu las ves; no se comparten con la secretaria.</p>
      <form
        className="mb-3 flex gap-2"
        onSubmit={async (e) => {
          e.preventDefault();
          setError(null);
          try {
            await api(`/cases/${caseId}/notes`, { method: "POST", json: { body } });
            setBody("");
            notes.reload();
          } catch (err) {
            setError(errorText(err));
          }
        }}
      >
        <input className="input" required value={body} onChange={(e) => setBody(e.target.value)} placeholder="Nueva nota" />
        <button className="btn">Guardar</button>
      </form>
      <ul className="divide-y">
        {notes.data?.map((n) => (
          <li key={n.id} className="py-2">
            <div>{n.body}</div>
            <div className="text-xs text-slate-500">{new Date(n.created_at).toLocaleString("es-CL")}</div>
          </li>
        ))}
      </ul>
      <ErrorBox message={error} />
    </div>
  );
}

type AccessRow = { user_id: number; full_name: string; email: string };
type UserRow = { id: number; full_name: string; email: string };

export function AccessPanel({ caseId }: { caseId: number }) {
  const access = useLoad(() => api<AccessRow[]>(`/cases/${caseId}/access`), [caseId]);
  const users = useLoad(() => api<UserRow[]>("/users"));
  const [selected, setSelected] = useState("");
  const [error, setError] = useState<string | null>(null);

  const attempt = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      access.reload();
    } catch (err) {
      setError(errorText(err));
    }
  };

  return (
    <div className="card text-sm">
      <h2 className="mb-1 font-semibold">Acceso a este expediente restringido</h2>
      <p className="mb-2 text-xs text-slate-500">Ademas del abogado, solo pueden verlo las personas autorizadas aqui.</p>
      <ul className="mb-3 space-y-1">
        {access.data?.map((a) => (
          <li key={a.user_id} className="flex items-center justify-between">
            <span>{a.full_name} <span className="text-xs text-slate-500">{a.email}</span></span>
            <button className="btn-ghost" onClick={() => attempt(() => api(`/cases/${caseId}/access/${a.user_id}`, { method: "DELETE" }))}>Quitar</button>
          </li>
        ))}
        {access.data?.length === 0 && <li className="text-slate-500">Nadie mas tiene acceso.</li>}
      </ul>
      <div className="flex gap-2">
        <select className="input w-64" value={selected} onChange={(e) => setSelected(e.target.value)} aria-label="Usuario a autorizar">
          <option value="">Autorizar usuario</option>
          {users.data?.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
        </select>
        <button className="btn-ghost" disabled={!selected} onClick={() => attempt(() => api(`/cases/${caseId}/access?user_id=${selected}`, { method: "POST" }))}>Autorizar</button>
      </div>
      <div className="mt-2"><ErrorBox message={error} /></div>
    </div>
  );
}
