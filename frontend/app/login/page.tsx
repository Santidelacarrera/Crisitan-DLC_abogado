"use client";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, errorText } from "@/lib/api";
import { readableError } from "@/components/ui";

export default function Login() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [needsCode, setNeedsCode] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [canReset, setCanReset] = useState(false);

  useEffect(() => {
    api<{ password_reset: boolean }>("/auth/features").then((f) => setCanReset(f.password_reset)).catch(() => setCanReset(false));
  }, []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/login", { method: "POST", json: { email, password, code: code || undefined } });
      router.replace("/");
    } catch (err) {
      const text = errorText(err);
      if (text === "mfa_required") {
        setNeedsCode(true);
      } else if (text === "rate_limited") {
        setError("Demasiados intentos. Espera un minuto.");
      } else {
        setError(text === "invalid_credentials" ? "Credenciales invalidas o cuenta bloqueada temporalmente." : text);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4">
        <h1 className="text-xl font-semibold text-brand">ORBIT LEGAL</h1>
        <label className="block text-sm">
          Correo
          <input className="input mt-1" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="block text-sm">
          Contrasena
          <input className="input mt-1" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {needsCode && (
          <label className="block text-sm">
            Codigo de verificacion o codigo de respaldo
            <input className="input mt-1" inputMode="numeric" autoComplete="one-time-code" required autoFocus value={code} onChange={(e) => setCode(e.target.value)} />
          </label>
        )}
        {error && <p role="alert" className="text-sm text-red-700">{readableError(error)}</p>}
        <button className="btn w-full" disabled={busy}>Ingresar</button>
        {canReset && <Link href="/forgot-password" className="block text-sm text-brand underline">Olvide mi contrasena</Link>}
      </form>
    </div>
  );
}
