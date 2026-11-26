"use client";
import { useState } from "react";
import { api, errorText, type ClientRow, type Page } from "@/lib/api";
import { can, useMe } from "@/components/Shell";
import { ErrorBox, PageTitle } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

export default function ClientsPage() {
  const me = useMe();
  const canExport = can(me, "clients:export");
  const [q, setQ] = useState("");
  const clients = useLoad(() => api<Page<ClientRow>>(`/clients?q=${encodeURIComponent(q)}`), [q]);
  const [form, setForm] = useState({ name: "", rut: "", email: "", phone: "" });
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const body: Record<string, string> = { name: form.name };
    for (const k of ["rut", "email", "phone"] as const) if (form[k]) body[k] = form[k];
    try {
      await api("/clients", { method: "POST", json: body });
      setForm({ name: "", rut: "", email: "", phone: "" });
      setError(null);
      clients.reload();
    } catch (err) {
      const text = errorText(err);
      setError(text.includes("rut_taken") ? "Ya existe un cliente con ese RUT." : text.includes("invalid_rut") ? "RUT invalido." : text);
    }
  };

  return (
    <>
      <PageTitle>Clientes</PageTitle>
      {can(me, "clients:write") && (
        <form onSubmit={submit} className="card mb-4 grid grid-cols-4 gap-2">
          <input className="input" placeholder="Nombre o razon social" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <input className="input" placeholder="RUT (opcional)" value={form.rut} onChange={(e) => setForm({ ...form, rut: e.target.value })} />
          <input className="input" type="email" placeholder="Correo" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          <input className="input" placeholder="Telefono" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
          <div className="col-span-4 flex items-center gap-3"><button className="btn">Agregar cliente</button><ErrorBox message={error} /></div>
        </form>
      )}
      <input className="input mb-3 max-w-xs" placeholder="Buscar por nombre o RUT" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="card overflow-x-auto p-0">
        <table className="w-full">
          <thead className="border-b"><tr><th className="th">Nombre</th><th className="th">RUT</th><th className="th">Correo</th><th className="th">Telefono</th>{canExport && <th className="th" />}</tr></thead>
          <tbody className="divide-y">
            {clients.data?.items.map((c) => (
              <tr key={c.id}><td className="td font-medium">{c.name}</td><td className="td">{c.rut ?? "-"}</td><td className="td">{c.email ?? "-"}</td><td className="td">{c.phone ?? "-"}</td>{canExport && (
                <td className="td">
                  {/* Solicitud de acceso o portabilidad del titular (Ley 21.719); queda registrada en la auditoria. */}
                  <a className="text-brand underline" href={`/api/v1/clients/${c.id}/export`} download={`cliente-${c.id}.json`}>Exportar datos</a>
                </td>
              )}</tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
