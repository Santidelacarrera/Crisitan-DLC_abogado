"use client";
import { useState } from "react";
import { api, errorText } from "@/lib/api";
import { useMe } from "@/components/Shell";
import { ErrorBox, PageTitle } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

const WA_ERRORS: Record<string, string> = {
  mfa_required: "Primero activa la verificacion en dos pasos.",
  invalid_number: "Numero invalido: escribelo con codigo de pais, por ejemplo +56 9 1234 5678.",
  number_taken: "Ese numero ya esta vinculado a otro usuario.",
};

export default function ProfilePage() {
  const me = useMe();
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [current, setCurrent] = useState("");
  const [disablePassword, setDisablePassword] = useState("");
  const [backupCodes, setBackupCodes] = useState<string[] | null>(null);
  const features = useLoad(() => api<{ email_notifications: boolean; whatsapp: boolean }>("/auth/features"));
  const [waNumber, setWaNumber] = useState("");
  const [waCode, setWaCode] = useState("");
  const [emailOn, setEmailOn] = useState(me.email_notifications);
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
      setError(WA_ERRORS[text] ?? (text === "invalid_code" ? "Codigo incorrecto." : text === "wrong_password" ? "La contrasena actual no coincide." : text));
    }
  };

  return (
    <>
      <PageTitle>Mi cuenta</PageTitle>
      <ErrorBox message={error} />
      {message && <p className="mb-3 rounded bg-emerald-50 p-2 text-sm text-emerald-800">{message}</p>}
      {backupCodes && (
        <div className="card mb-4 text-sm">
          <h2 className="mb-1 font-semibold">Codigos de respaldo</h2>
          <p className="mb-2 text-slate-600">Guardalos en un lugar seguro. Cada uno sirve una sola vez si pierdes tu dispositivo y no se volveran a mostrar.</p>
          <ul className="mb-3 grid grid-cols-2 gap-1 font-mono">
            {backupCodes.map((c) => <li key={c}>{c}</li>)}
          </ul>
          <button className="btn" onClick={() => window.location.reload()}>Ya los guarde</button>
        </div>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="card space-y-3 text-sm">
          <h2 className="font-semibold">Verificacion en dos pasos</h2>
          {!me.mfa_enabled && typeof window !== "undefined" && window.location.search.includes("mfa=required") && (
            <p role="alert" className="rounded bg-amber-50 p-2 text-amber-900">
              Tu estudio exige la verificacion en dos pasos: activala para seguir usando el sistema.
            </p>
          )}
          {me.mfa_enabled ? (
            <>
              <p>Activa. Para desactivarla ingresa tu contrasena y un codigo vigente.</p>
              <input className="input" type="password" autoComplete="current-password" placeholder="Contrasena" value={disablePassword} onChange={(e) => setDisablePassword(e.target.value)} />
              <input className="input" inputMode="numeric" placeholder="Codigo" value={code} onChange={(e) => setCode(e.target.value)} />
              <div className="flex gap-2">
                <button className="btn-ghost" onClick={() => attempt(() => api("/auth/mfa/disable", { method: "POST", json: { code, password: disablePassword } }), "Verificacion desactivada.", true)}>Desactivar</button>
                <button className="btn-ghost" onClick={() => attempt(async () => setBackupCodes((await api<{ backup_codes: string[] }>("/auth/mfa/backup-codes", { method: "POST", json: { code, password: disablePassword } })).backup_codes), "Codigos regenerados: los anteriores ya no sirven.")}>Nuevos codigos de respaldo</button>
              </div>
            </>
          ) : setup ? (
            <>
              <p>Agrega esta clave en tu app autenticadora (Google Authenticator, Authy u otra) y escribe el codigo que genera.</p>
              <code className="block break-all rounded bg-slate-100 p-2">{setup.secret}</code>
              <input className="input" inputMode="numeric" placeholder="Codigo de 6 digitos" value={code} onChange={(e) => setCode(e.target.value)} />
              <button className="btn" onClick={() => attempt(async () => { const r = await api<{ backup_codes: string[] }>("/auth/mfa/enable", { method: "POST", json: { code } }); setBackupCodes(r.backup_codes); setSetup(null); }, "Verificacion activada.")}>Activar</button>
            </>
          ) : (
            <button className="btn" onClick={async () => setSetup(await api("/auth/mfa/setup", { method: "POST" }))}>Configurar</button>
          )}
        </div>

        {features.data?.whatsapp && (
          <div className="card space-y-2 text-sm">
            <h2 className="font-semibold">Asistente por WhatsApp</h2>
            <p className="text-slate-600">
              Consulta tus expedientes escribiendo al numero del estudio. Solo lectura: crear, editar o borrar se hace aqui. Las notas de voz aun no se entienden.
            </p>
            {me.whatsapp_number ? (
              <>
                <p>Vinculado a +{me.whatsapp_number}.</p>
                <button className="btn-ghost" onClick={() => attempt(() => api("/whatsapp/link", { method: "DELETE" }), "Numero desvinculado.", true)}>Desvincular</button>
              </>
            ) : (
              <>
                <input className="input" aria-label="Numero de WhatsApp" placeholder="+56 9 1234 5678" value={waNumber} onChange={(e) => setWaNumber(e.target.value)} />
                <input className="input" aria-label="Codigo de verificacion para WhatsApp" inputMode="numeric" placeholder="Codigo de tu app autenticadora" value={waCode} onChange={(e) => setWaCode(e.target.value)} />
                <button className="btn" disabled={!me.mfa_enabled} onClick={() => attempt(() => api("/whatsapp/link", { method: "POST", json: { number: waNumber, code: waCode } }), "Numero vinculado.", true)}>Vincular</button>
                {!me.mfa_enabled && <p className="text-xs text-slate-500">Requiere la verificacion en dos pasos activa.</p>}
              </>
            )}
          </div>
        )}

        {features.data?.email_notifications && (
          <div className="card space-y-2 text-sm">
            <h2 className="font-semibold">Notificaciones por correo</h2>
            <p className="text-slate-600">Recibiras un correo con la cantidad de notificaciones sin leer. No incluye datos de tus expedientes.</p>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={emailOn}
                onChange={(e) => {
                  const next = e.target.checked;
                  setEmailOn(next);
                  attempt(() => api("/auth/preferences", { method: "PATCH", json: { email_notifications: next } }), "Preferencia guardada.");
                }}
              />
              Enviarme un correo cuando tenga notificaciones nuevas
            </label>
          </div>
        )}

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
