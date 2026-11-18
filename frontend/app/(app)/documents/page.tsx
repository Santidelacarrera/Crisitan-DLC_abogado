"use client";
import Link from "next/link";
import { useRef, useState } from "react";
import { api, ApiError, errorText, type DocumentRow, type Page } from "@/lib/api";
import { can, useMe } from "@/components/Shell";
import { Badge, ErrorBox, PageTitle } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

export default function DocumentsPage() {
  const me = useMe();
  const [status, setStatus] = useState("");
  const docs = useLoad(() => api<Page<DocumentRow>>(`/documents${status ? `?status_filter=${status}` : ""}`), [status]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const upload = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true);
    setError(null);
    for (const file of Array.from(files)) {
      const body = new FormData();
      body.append("file", file);
      try {
        await api("/documents", { method: "POST", body });
      } catch (err) {
        const detail = err instanceof ApiError && typeof err.detail === "object" ? (err.detail as { error?: string }) : null;
        setError(`${file.name}: ${detail?.error === "duplicate" ? "ya fue cargado antes" : errorText(err)}`);
      }
    }
    if (input.current) input.current.value = "";
    setBusy(false);
    docs.reload();
  };

  return (
    <>
      <PageTitle
        action={
          can(me, "documents:upload") && (
            <label className={`btn cursor-pointer ${busy ? "opacity-50" : ""}`}>
              {busy ? "Subiendo..." : "Cargar documentos"}
              <input ref={input} type="file" multiple className="hidden" disabled={busy} accept=".pdf,.png,.jpg,.jpeg,.docx,.txt" onChange={(e) => upload(e.target.files)} />
            </label>
          )
        }
      >
        Documentos
      </PageTitle>
      <ErrorBox message={error ?? docs.error} />
      <select className="input mb-3 w-56" value={status} onChange={(e) => setStatus(e.target.value)}>
        <option value="">Todos</option>
        <option value="needs_review">Por revisar</option>
        <option value="needs_ocr">Requiere OCR</option>
        <option value="approved">Aprobados</option>
        <option value="failed">Con error</option>
      </select>
      <div className="card overflow-x-auto p-0">
        <table className="w-full">
          <thead className="border-b"><tr><th className="th">Archivo</th><th className="th">Estado</th><th className="th">Paginas</th><th className="th">Expediente</th></tr></thead>
          <tbody className="divide-y">
            {docs.data?.items.map((d) => (
              <tr key={d.id} className="hover:bg-slate-50">
                <td className="td"><Link className="font-medium text-brand underline" href={`/documents/${d.id}`}>{d.filename}</Link></td>
                <td className="td"><Badge value={d.status} />{d.status_detail && <span className="ml-2 text-xs text-slate-500">{d.status_detail}</span>}</td>
                <td className="td">{d.page_count ?? "-"}</td>
                <td className="td">{d.case_id ?? (d.suggested_case_id ? `sugerido: ${d.suggested_case_id}` : "-")}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {docs.data?.items.length === 0 && <p className="p-4 text-sm text-slate-500">Sin documentos.</p>}
      </div>
    </>
  );
}
