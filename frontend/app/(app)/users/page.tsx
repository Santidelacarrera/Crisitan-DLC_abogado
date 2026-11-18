"use client";
import { useState } from "react";
import { api, errorText, type Me } from "@/lib/api";
import { useMe } from "@/components/Shell";
import { ErrorBox, PageTitle } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

type UserRow = Me & { is_active: boolean };
const ROLES = ["abogado_principal", "secretaria"];

export default function UsersPage() {
  const me = useMe();
  const users = useLoad(() => api<UserRow[]>("/users"));
  const [form, setForm] = useState({ email: "", full_name: "", password: "", role: "secretaria" });
  const [error, setError] = useState<string | null>(null);

  const attempt = async (fn: () => Promise<unknown>, after?: () => void) => {
    setError(null);
    try {
      await fn();
      after?.();
      users.reload();
    } catch (err) {
      const text = errorText(err);
      setError(text === "email_taken" ? "Ese correo ya esta registrado." : text.includes("string_too_short") ? "La contrasena debe tener al menos 12 caracteres." : text);
    }
  };

  const resetPassword = (u: UserRow) => {
    const password = window.prompt(`Nueva contrasena para ${u.email} (minimo 12 caracteres). Se cerraran sus sesiones activas.`);
    if (password) attempt(() => api(`/users/${u.id}/password`, { method: "PATCH", json: { new_password: password } }));
  };

  return (
    <>
      <PageTitle>Usuarios y permisos</PageTitle>
      <ErrorBox message={error ?? users.error} />
      <form
        className="card mb-4 grid grid-cols-5 gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          attempt(() => api("/users", { method: "POST", json: form }), () => setForm({ ...form, email: "", full_name: "", password: "" }));
        }}
      >
        <input className="input" type="email" placeholder="Correo" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        <input className="input" placeholder="Nombre" required minLength={2} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
        <input className="input" type="password" placeholder="Contrasena inicial" required minLength={12} autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        <select className="input" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
          {ROLES.map((r) => <option key={r}>{r}</option>)}
        </select>
        <button className="btn">Crear usuario</button>
      </form>
      <div className="card overflow-x-auto p-0">
        <table className="w-full">
          <thead className="border-b"><tr><th className="th">Usuario</th><th className="th">Rol</th><th className="th">MFA</th><th className="th">Estado</th><th className="th" /></tr></thead>
          <tbody className="divide-y">
            {users.data?.map((u) => (
              <tr key={u.id}>
                <td className="td"><div className="font-medium">{u.full_name}</div><div className="text-xs text-slate-500">{u.email}</div></td>
                <td className="td">
                  <select className="input w-44" value={u.roles[0]} disabled={u.id === me.id} onChange={(e) => attempt(() => api(`/users/${u.id}/role`, { method: "PATCH", json: { role: e.target.value } }))}>
                    {ROLES.map((r) => <option key={r}>{r}</option>)}
                  </select>
                </td>
                <td className="td">{u.mfa_enabled ? "Activo" : "No"}</td>
                <td className="td">{u.is_active ? "Activo" : "Desactivado"}</td>
                <td className="td whitespace-nowrap">
                  <button className="btn-ghost mr-1" onClick={() => resetPassword(u)}>Restablecer clave</button>
                  {u.mfa_enabled && u.id !== me.id && (
                    <button className="btn-ghost mr-1" onClick={() => window.confirm(`Quitar la verificacion en dos pasos de ${u.email}? Debera configurarla de nuevo.`) && attempt(() => api(`/users/${u.id}/mfa/reset`, { method: "POST" }))}>Restablecer MFA</button>
                  )}
                  {u.is_active && u.id !== me.id && (
                    <button className="btn-ghost" onClick={() => window.confirm(`Desactivar a ${u.email}?`) && attempt(() => api(`/users/${u.id}/deactivate`, { method: "PATCH" }))}>Desactivar</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
