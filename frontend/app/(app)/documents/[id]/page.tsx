"use client";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, errorText, type CaseRow, type DocumentRow, type Extraction, type Page } from "@/lib/api";
import { can, useMe } from "@/components/Shell";
import DocumentVersions from "@/components/DocumentVersions";
import EraseData from "@/components/EraseData";
import { Badge, ErrorBox, PageTitle } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

const ERRORS: Record<string, string> = {
  unresolved_ambiguity: "Hay datos ambiguos sin resolver: confirma uno y rechaza los demas.",
  not_reviewable: "El documento no esta en un estado revisable.",
};

export default function DocumentReview() {
  const { id } = useParams<{ id: string }>();
  const me = useMe();
  const router = useRouter();
  const isLawyer = can(me, "documents:approve");
  const doc = useLoad(() => api<DocumentRow>(`/documents/${id}`), [id]);
  const cases = useLoad(() => api<Page<CaseRow>>("/cases?limit=200"));
  const [caseId, setCaseId] = useState("");
  const [error, setError] = useState<string | null>(null);

  const run = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      doc.reload();
    } catch (err) {
      const text = errorText(err);
      setError(ERRORS[text] ?? text);
    }
  };

  const d = doc.data;
  const inProgress = d?.status === "uploaded" || d?.status === "processing";
  const reloadDoc = doc.reload;
  // El procesamiento corre despues de la subida: sin esto la ficha queda en "uploaded" hasta recargar.
  useEffect(() => {
    if (!inProgress) return;
    const timer = setInterval(reloadDoc, 2000);
    return () => clearInterval(timer);
  }, [inProgress, reloadDoc]);

  if (!d) return <ErrorBox message={doc.error} />;
  const target = Number(caseId || d.case_id || d.suggested_case_id || 0);

  return (
    <>
      <PageTitle>{d.filename}</PageTitle>
      <ErrorBox message={error} />
      <div className="mb-4 flex flex-wrap items-center gap-3 text-sm">
        <Badge value={d.status} />
        {d.status_detail && d.status !== "approved" && !d.status_detail.startsWith("ocr_applied") && (
          <span className={d.status === "failed" || d.status === "needs_ocr" ? "text-red-700" : "text-slate-600"}>{d.status_detail}</span>
        )}
        {d.status === "failed" && (
          <button className="btn-ghost" onClick={() => run(() => api(`/documents/${d.id}/retry`, { method: "POST" }))}>Reintentar procesamiento</button>
        )}
        {d.status_detail?.startsWith("ocr_applied") && <span className="text-amber-800">{d.status_detail.replace("ocr_applied: ", "")}</span>}
        {d.status_detail === "ocr_not_implemented" && (
          <span className="text-red-700">Este documento no tiene texto legible y el OCR aun no esta disponible: no se extrajo ningun dato.</span>
        )}
        <a className="text-brand underline" href={`/api/v1/documents/${d.id}/file`}>Descargar original</a>
      </div>

      <DocumentVersions documentId={d.id} approved={d.status === "approved"} onChanged={doc.reload} />

      <div className="card mb-4 overflow-x-auto p-0">
        <table className="w-full">
          <thead className="border-b"><tr><th className="th">Campo</th><th className="th">Valor y origen</th><th className="th">Estado</th><th className="th" /></tr></thead>
          <tbody className="divide-y">
            {d.extractions?.map((e) => (
              <ExtractionRow key={e.id} e={e} docId={d.id} isLawyer={isLawyer} run={run} />
            ))}
          </tbody>
        </table>
        {d.extractions?.length === 0 && <p className="p-4 text-sm text-slate-500">Sin datos extraidos.</p>}
      </div>

      {d.status !== "approved" && (
        <div className="card flex flex-wrap items-center gap-2">
          <select className="input w-72" value={caseId || String(d.suggested_case_id ?? "")} onChange={(e) => setCaseId(e.target.value)}>
            <option value="">Expediente</option>
            {cases.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
          <button className="btn-ghost" disabled={!target} onClick={() => run(() => api(`/documents/${d.id}/suggest-case`, { method: "POST", json: { case_id: target } }))}>
            Proponer asociacion
          </button>
          {isLawyer && (
            <button className="btn" disabled={!target} onClick={() => run(() => api(`/documents/${d.id}/approve`, { method: "POST", json: { case_id: target } }))}>
              Aprobar e indexar
            </button>
          )}
          {!isLawyer && <span className="text-xs text-slate-500">La aprobacion final la realiza el abogado.</span>}
        </div>
      )}

      {can(me, "data:erase") && (
        <div className="mt-6">
          <EraseData path={`/documents/${d.id}/erase`} name={d.filename} what="el documento"
            consequences="Se borran el archivo, todas sus versiones, el texto y los datos extraidos."
            onErased={() => router.push(d.case_id ? `/cases/${d.case_id}` : "/documents")} />
        </div>
      )}
    </>
  );
}

function ExtractionRow({ e, docId, isLawyer, run }: { e: Extraction; docId: number; isLawyer: boolean; run: (fn: () => Promise<unknown>) => void }) {
  const [value, setValue] = useState(e.value);
  const base = `/documents/${docId}/extractions/${e.id}`;
  return (
    <tr className={e.status === "ambiguous" ? "bg-red-50" : ""}>
      <td className="td font-medium">{e.field}</td>
      <td className="td min-w-[12rem]">
        <input className="input" value={value} onChange={(ev) => setValue(ev.target.value)} onBlur={() => value !== e.value && run(() => api(base, { method: "PATCH", json: { value } }))} />
        {e.method === "llm" && (
          <div className="mt-1 text-xs font-medium text-violet-800">Propuesta de IA: confirma solo si la cita lo respalda</div>
        )}
        <div className="mt-1 max-w-xs text-xs text-slate-600">p. {e.page ?? "?"} ({e.method}, confianza {Math.round(e.confidence * 100)}%): {e.snippet}</div>
      </td>
      <td className="td"><Badge value={e.status} /></td>
      <td className="td">
        {isLawyer && (
          <div className="flex flex-col gap-1 xl:flex-row">
            <button className="btn-ghost mr-1" onClick={() => run(() => api(`${base}/confirm`, { method: "POST" }))}>Confirmar</button>
            <button className="btn-ghost" onClick={() => run(() => api(`${base}/reject`, { method: "POST" }))}>Rechazar</button>
          </div>
        )}
      </td>
    </tr>
  );
}
