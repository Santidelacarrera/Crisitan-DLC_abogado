"use client";
import { useState } from "react";
import { api, errorText } from "@/lib/api";
import { ErrorBox, PageTitle } from "@/components/ui";

type Reply = { answer: string; tool: string | null; mode: "rules" | "llm"; grounded?: boolean; notice?: string | null; sources: { type: string; id?: number; page?: number }[] };
type Turn = { question: string; reply: Reply };

export default function AssistantPage() {
  const [message, setMessage] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const reply = await api<Reply>("/assistant/chat", { method: "POST", json: { message } });
      setTurns([...turns, { question: message, reply }]);
      setMessage("");
    } catch (err) {
      setError(errorText(err) === "not_found" ? "No tienes acceso a ese expediente o no existe." : errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageTitle>ORBIT AI</PageTitle>
      {turns.at(-1)?.reply.mode !== "llm" && <p className="mb-3 rounded bg-amber-50 p-2 text-sm text-amber-900">
        Modo por reglas: entiende consultas sobre cantidad de causas, agenda, tareas, busqueda en documentos y cronologia (ejemplo: &quot;cronologia de la causa 3&quot;). Hasta que se active un modelo de lenguaje, solo entiende esas consultas.
      </p>}
      <div className="space-y-3">
        {turns.map((t, i) => (
          <div key={i} className="card">
            <div className="text-sm font-medium">{t.question}</div>
            <pre className="mt-2 whitespace-pre-wrap font-sans text-sm">{t.reply.answer}</pre>
            {t.reply.mode === "llm" && !t.reply.grounded && (
              <p className="mt-2 rounded bg-amber-50 p-2 text-xs text-amber-900">Esta respuesta no se apoyo en datos del sistema: verificala antes de usarla.</p>
            )}
            {t.reply.notice && <p className="mt-2 text-xs text-slate-500">El modelo de lenguaje no respondio; se uso el modo por reglas.</p>}
            {t.reply.sources.length > 0 && (
              <div className="mt-2 text-xs text-slate-500">
                Fuentes: {t.reply.sources.map((s) => `${s.type} ${s.id ?? ""}${s.page ? ` p.${s.page}` : ""}`).join("; ")}
              </div>
            )}
          </div>
        ))}
      </div>
      <ErrorBox message={error} />
      <form onSubmit={send} className="mt-4 flex gap-2">
        <input className="input" placeholder="Pregunta sobre tus expedientes" required minLength={2} value={message} onChange={(e) => setMessage(e.target.value)} />
        <button className="btn" disabled={busy}>Enviar</button>
      </form>
    </>
  );
}
