"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, errorText } from "@/lib/api";
import { ErrorBox, PageTitle } from "@/components/ui";

type Source = { type: string; id?: number; page?: number; url?: string };
type Episode = { id: number; summary: string; method: string; notice: string; updated_at: string };
type Reply = { answer: string; tool: string | null; mode: "rules" | "llm"; grounded?: boolean; notice?: string | null; sources: Source[]; trace?: { tool: string; args: Record<string, unknown> }[]; unverified?: { kind: "figure" | "quote"; text: string }[]; injection_suspected?: boolean; focus?: { case_ids: number[]; document_ids: number[] } };
type Turn = { question: string; reply: Reply; rated?: 1 | -1 };

const SOURCE_LABEL: Record<string, string> = { document: "Documento", case: "Expediente", event: "Evento", task: "Tarea", case_movement: "Actuacion", judicial_movement: "Actuacion externa", web: "Fuente publica", assistant_episode: "Memoria" };

function Bold({ text }: { text: string }) {
  return <>{text.split("**").map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part))}</>;
}

function SourceLink({ s }: { s: Source }) {
  if (s.type === "web" && s.url) {
    return <a href={s.url} target="_blank" rel="noopener noreferrer" className="underline">Fuente publica ({new URL(s.url).hostname})</a>;
  }
  const label = `${SOURCE_LABEL[s.type] ?? s.type} ${s.id ?? ""}${s.page ? `, p.${s.page}` : ""}`;
  const href = s.type === "document" ? `/documents/${s.id}` : s.type === "case" ? `/cases/${s.id}` : null;
  return href ? <Link href={href} className="underline">{label}</Link> : <>{label}</>;
}

function MemoryPanel({ caseId, turns }: { caseId: number; turns: Turn[] }) {
  const [episodes, setEpisodes] = useState<Episode[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => {
    api<Episode[]>(`/assistant/episodes?case_id=${caseId}`).then(setEpisodes).catch((err) => setError(errorText(err)));
  }, [caseId]);
  useEffect(load, [load]);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const history = turns.slice(-8).flatMap((t) => [
        { role: "user", content: t.question.slice(0, 4000) },
        { role: "assistant", content: t.reply.answer.slice(0, 4000) },
      ]);
      await api("/assistant/episodes", { method: "POST", json: { case_id: caseId, history } });
      load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (id: number) => {
    await api(`/assistant/episodes/${id}`, { method: "DELETE" }).catch((err) => setError(errorText(err)));
    load();
  };

  return (
    <div className="card mt-4 text-sm">
      <div className="flex items-center justify-between gap-2">
        <span className="font-medium">Memoria de este expediente (privada, generada por IA)</span>
        <button type="button" className="btn" disabled={busy} onClick={save}>Guardar esta conversacion</button>
      </div>
      <ErrorBox message={error} />
      {episodes.length === 0 ? <p className="mt-2 text-xs text-slate-500">Sin resumenes guardados.</p> : (
        <ul className="mt-2 space-y-2">
          {episodes.map((e) => (
            <li key={e.id} className="rounded bg-slate-50 p-2">
              <div className="flex justify-between text-xs text-slate-500">
                <span>{new Date(e.updated_at).toLocaleString("es-CL")} ({e.method})</span>
                <button type="button" className="underline" onClick={() => remove(e.id)}>Eliminar</button>
              </div>
              <pre className="mt-1 whitespace-pre-wrap font-sans text-xs">{e.summary}</pre>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs text-slate-500">{episodes[0]?.notice ?? "Los resumenes no son informacion confirmada por el abogado."}</p>
    </div>
  );
}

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
      const history = turns.slice(-4).flatMap((t) => [
        { role: "user", content: t.question },
        { role: "assistant", content: t.reply.answer.slice(0, 4000) },
      ]);
      const focus = turns.at(-1)?.reply.focus;
      const reply = await api<Reply>("/assistant/chat", { method: "POST", json: { message, history, focus } });
      setTurns([...turns, { question: message, reply }]);
      setMessage("");
    } catch (err) {
      setError(errorText(err) === "not_found" ? "No tienes acceso a ese expediente o no existe." : errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const rate = async (i: number, rating: 1 | -1) => {
    const t = turns[i];
    const comment = rating === -1 ? window.prompt("Que estuvo mal? (opcional)") ?? undefined : undefined;
    try {
      await api("/assistant/feedback", { method: "POST", json: {
        rating, comment: comment || undefined, question: t.question, answer: t.reply.answer, mode: t.reply.mode, sources: t.reply.sources } });
      setTurns(turns.map((x, j) => (j === i ? { ...x, rated: rating } : x)));
    } catch (err) {
      setError(errorText(err));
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
            <pre className="mt-2 whitespace-pre-wrap font-sans text-sm"><Bold text={t.reply.answer} /></pre>
            {t.reply.mode === "llm" && !t.reply.grounded && (
              <p className="mt-2 rounded bg-amber-50 p-2 text-xs text-amber-900">Esta respuesta no se apoyo en datos del sistema: verificala antes de usarla.</p>
            )}
            {t.reply.unverified && t.reply.unverified.length > 0 && (
              <p className="mt-2 rounded bg-amber-50 p-2 text-xs text-amber-900">
                No pude comprobar en los documentos leidos: {t.reply.unverified.map((u) => u.text).join("; ")}. Revisalo en el documento antes de usarlo.
              </p>
            )}
            {t.reply.injection_suspected && (
              <p className="mt-2 rounded bg-red-50 p-2 text-xs text-red-900">
                Un documento consultado contiene texto que intenta dar ordenes al asistente. No se siguio, pero revisa ese documento.
              </p>
            )}
            {t.reply.notice && <p className="mt-2 text-xs text-slate-500">El modelo de lenguaje no respondio; se uso el modo por reglas.</p>}
            {t.reply.sources.length > 0 && (
              <div className="mt-2 text-xs text-slate-500">
                Fuentes:{" "}
                {t.reply.sources.map((s, j) => (
                  <span key={j}>{j > 0 && "; "}<SourceLink s={s} /></span>
                ))}
              </div>
            )}
            {t.reply.trace && t.reply.trace.length > 0 && (
              <details className="mt-2 text-xs text-slate-500">
                <summary className="cursor-pointer">Como lo respondi ({t.reply.trace.length} pasos)</summary>
                <ol className="mt-1 list-decimal pl-5">
                  {t.reply.trace.map((step, j) => (
                    <li key={j}>{step.tool}({Object.entries(step.args).filter(([, v]) => v !== null && v !== undefined).map(([k, v]) => `${k}: ${String(v)}`).join(", ")})</li>
                  ))}
                </ol>
              </details>
            )}
            <div className="mt-2 flex items-center gap-2 text-xs text-slate-500">
              {t.rated ? <span>Gracias: valoracion registrada ({t.rated === 1 ? "util" : "incorrecta"}).</span> : <>
                <span>Esta respuesta fue:</span>
                <button type="button" className="underline" onClick={() => rate(i, 1)}>Util</button>
                <button type="button" className="underline" onClick={() => rate(i, -1)}>Incorrecta</button>
              </>}
            </div>
          </div>
        ))}
      </div>
      {turns.at(-1)?.reply.focus?.case_ids.length === 1 && (
        <MemoryPanel key={turns.at(-1)!.reply.focus!.case_ids[0]} caseId={turns.at(-1)!.reply.focus!.case_ids[0]} turns={turns} />
      )}
      <ErrorBox message={error} />
      <form onSubmit={send} className="mt-4 flex gap-2">
        <input className="input" placeholder="Pregunta sobre tus expedientes" required minLength={2} value={message} onChange={(e) => setMessage(e.target.value)} />
        <button className="btn" disabled={busy}>Enviar</button>
      </form>
    </>
  );
}
