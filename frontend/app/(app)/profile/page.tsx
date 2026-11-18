"use client";
import { useState } from "react";
import { api, errorText } from "@/lib/api";
import { useMe } from "@/components/Shell";
import { ErrorBox, PageTitle } from "@/components/ui";

export default function ProfilePage() {
  const me = useMe();
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [current, setCurrent] = useState("");
  const [disablePassword, setDisablePassword] = useState("");
  const [next, setNext] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const attempt = async (fn: () => Promise<unknown>, ok: string, reload = false) => {
    setError(null);
    setMessage(null);
    try {
      await fn();
      setMessage(ok);
      if (reload) window.location.reload();
    } catch (err) {
      const text = errorText(err);
      setError(text === "invalid_code" ? "Codigo incorrecto." : text === "wrong_password" ? "La contrasena actual no coincide." : text);
    }
  };

  return (
    <>
      <PageTitle>Mi cuenta</PageTitle>
      <ErrorBox message={error} />
      {message && <p className="mb-3 rounded bg-emerald-50 p-2 text-sm text-emerald-800">{message}</p>}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card space-y-3 text-sm">
          <h2 className="font-semibold">Verificacion en dos pasos</h2>
          {me.mfa_enabled ? (
            <>
              <p>Activa. Para desactivarla ingresa tu contrasena y un codigo vigente.</p>
              <input className="input" type="password" autoComplete="current-password" placeholder="Contrasena" value={disablePassword} onChange={(e) => setDisablePassword(e.target.value)} />
              <input className="input" inputMode="numeric" placeholder="Codigo" value={code} onChange={(e) => setCode(e.target.value)} />
              <button className="btn-ghost" onClick={() => attempt(() => api("/auth/mfa/disable", { method: "POST", json: { code, password: disablePassword } }), "Verificacion desactivada.", true)}>Desactivar</button>
            </>
          ) : setup ? (
            <>
              <p>Agrega esta clave en tu app autenticadora (Google Authenticator, Authy u otra) y escribe el codigo que genera.</p>
              <code className="block break-all rounded bg-slate-100 p-2">{setup.secret}</code>
              <input className="input" inputMode="numeric" placeholder="Codigo de 6 digitos" value={code} onChange={(e) => setCode(e.target.value)} />
              <button className="btn" onClick={() => attempt(() => api("/auth/mfa/enable", { method: "POST", json: { code } }), "Verificacion activada.", true)}>Activar</button>
            </>
          ) : (
            <button className="btn" onClick={async () => setSetup(await api("/auth/mfa/setup", { method: "POST" }))}>Configurar</button>
          )}
        </div>

        <form
          className="card space-y-3 text-sm"
          onSubmit={(e) => {
            e.preventDefault();
            attempt(() => api("/auth/password", { method: "POST", json: { current_password: current, new_password: next } }), "Contrasena actualizada. Se cerraron tus otras sesiones.");
            setCurrent("");
            setNext("");
          }}
        >
          <h2 className="font-semibold">Cambiar contrasena</h2>
          <input className="input" type="password" autoComplete="current-password" placeholder="Contrasena actual" required value={current} onChange={(e) => setCurrent(e.target.value)} />
          <input className="input" type="password" autoComplete="new-password" placeholder="Nueva contrasena (minimo 12 caracteres)" required minLength={12} value={next} onChange={(e) => setNext(e.target.value)} />
          <button className="btn">Actualizar</button>
        </form>
      </div>
    </>
  );
}
