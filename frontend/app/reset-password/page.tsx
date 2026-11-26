"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, errorText } from "@/lib/api";
import { readableError } from "@/components/ui";

export default function ResetPassword() {
  const [token, setToken] = useState("");
  const [password, setPassword] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setToken(new URLSearchParams(window.location.search).get("token") ?? "");
  }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api("/auth/password-reset/confirm", { method: "POST", json: { token, new_password: password } });
      setDone(true);
    } catch (err) {
      const text = errorText(err);
      setError(text === "invalid_token" ? "El enlace no es valido o ya vencio. Solicita uno nuevo." : text);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4">
        <h1 className="text-xl font-semibold text-brand">Nueva contrasena</h1>
        {done ? (
          <p className="text-sm">Contrasena actualizada. Ya puedes ingresar.</p>
        ) : (
          <>
            <label className="block text-sm">
              Nueva contrasena (minimo 12 caracteres)
              <input className="input mt-1" type="password" autoComplete="new-password" required minLength={12} value={password} onChange={(e) => setPassword(e.target.value)} />
            </label>
            {error && <p role="alert" className="text-sm text-red-700">{readableError(error)}</p>}
            <button className="btn w-full" disabled={!token}>Guardar</button>
          </>
        )}
        <Link href="/login" className="block text-sm text-brand underline">Ir al ingreso</Link>
      </form>
    </div>
  );
}
