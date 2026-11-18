"use client";
import { useRef, useState } from "react";
import { api, errorText } from "@/lib/api";
import { ErrorBox } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

type Version = { number: number; filename: string; size: number; created_at: string };

const ERRORS: Record<string, string> = {
  forbidden: "Solo el abogado puede reemplazar un documento ya aprobado.",
  file_too_large: "El archivo supera el tamano maximo.",
};

export default function DocumentVersions({ documentId, approved, onChanged }: { documentId: number; approved: boolean; onChanged: () => void }) {
  const versions = useLoad(() => api<Version[]>(`/documents/${documentId}/versions`), [documentId]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const upload = async (file: File | undefined) => {
    if (!file) return;
    if (approved && !window.confirm("Este documento esta aprobado. Al subir una version nueva se descartaran los datos confirmados, dejara de aparecer en las busquedas y el abogado debera revisarlo y aprobarlo de nuevo. Continuar?")) return;
    setBusy(true);
    setError(null);
    const body = new FormData();
    body.append("file", file);
    try {
      await api(`/documents/${documentId}/versions`, { method: "POST", body });
      versions.reload();
      onChanged();
    } catch (err) {
      const detail = errorText(err);
      setError(detail.includes("duplicate") ? "Ese contenido ya fue cargado antes." : (ERRORS[detail] ?? detail));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };

  return (
    <div className="card mb-4 text-sm">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="font-semibold">Versiones</h2>
        <label className={`btn-ghost cursor-pointer ${busy ? "opacity-50" : ""}`}>
          {busy ? "Subiendo..." : "Subir version nueva"}
          <input ref={input} type="file" className="hidden" disabled={busy} accept=".pdf,.png,.jpg,.jpeg,.docx,.txt" onChange={(e) => upload(e.target.files?.[0])} />
        </label>
      </div>
      <ErrorBox message={error} />
      <ul className="divide-y">
        {versions.data?.map((v, i) => (
          <li key={v.number} className="flex items-center justify-between py-1">
            <span>
              v{v.number}{i === 0 && " (vigente)"} - {v.filename} - {new Date(v.created_at).toLocaleString("es-CL")}
            </span>
            <a className="text-brand underline" href={`/api/v1/documents/${documentId}/file?version=${v.number}`}>Descargar</a>
          </li>
        ))}
      </ul>
    </div>
  );
}
