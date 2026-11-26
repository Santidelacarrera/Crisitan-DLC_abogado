"use client";
import Link from "next/link";
import { useState } from "react";
import { api, errorText } from "@/lib/api";
import { readableError } from "@/components/ui";

export default function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api("/auth/password-reset/request", { method: "POST", json: { email } });
      setSent(true);
    } catch (err) {
      const text = errorText(err);
      setError(text === "email_not_configured" ? "La recuperacion por correo no esta habilitada. Pide al administrador que restablezca tu clave." : text === "rate_limited" ? "Demasiados intentos. Espera un minuto." : text);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4">
        <h1 className="text-xl font-semibold text-brand">Recuperar contrasena</h1>
        {sent ? (
          <p className="text-sm">Si el correo corresponde a una cuenta activa, recibiras un enlace para elegir una nueva contrasena. El enlace vence en pocos minutos.</p>
        ) : (
          <>
            <label className="block text-sm">
              Correo
              <input className="input mt-1" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            {error && <p role="alert" className="text-sm text-red-700">{readableError(error)}</p>}
            <button className="btn w-full">Enviar enlace</button>
          </>
        )}
        <Link href="/login" className="block text-sm text-brand underline">Volver al ingreso</Link>
      </form>
    </div>
  );
}
