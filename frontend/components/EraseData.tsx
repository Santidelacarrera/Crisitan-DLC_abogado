"use client";
import { useState } from "react";
import { api, errorText } from "@/lib/api";
import { ErrorBox } from "@/components/ui";

const ERRORS: Record<string, string> = {
  confirmation_mismatch: "El nombre escrito no coincide.",
  restricted_cases: "Este cliente tiene expedientes restringidos que no puedes ver: pide a quien tiene acceso que los suprima primero.",
};

const normalize = (s: string) => s.trim().split(/\s+/).join(" ").toLowerCase();

// Supresion definitiva (Ley 21.719): exige escribir el nombre para que un clic equivocado no borre datos irrecuperables.
export default function EraseData({ path, name, what, consequences, onErased, onCancel }: {
  path: string; name: string; what: string; consequences: string; onErased: () => void; onCancel?: () => void;
}) {
  const [open, setOpen] = useState(onCancel !== undefined);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) {
    return (
      <button type="button" className="text-sm text-red-700 underline" onClick={() => setOpen(true)}>
        Eliminar {what} definitivamente
      </button>
    );
  }

  const erase = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(path, { method: "POST", json: { confirm: typed } });
      onErased();
    } catch (err) {
      const text = errorText(err);
      setError(ERRORS[text] ?? text);
      setBusy(false);
    }
  };

  return (
    <div className="card border-red-200 text-sm" role="region" aria-label={`Eliminar ${what}`}>
      <p className="mb-2 font-semibold text-red-800">Eliminar {what} definitivamente</p>
      <p className="mb-2 text-slate-700">{consequences} No se puede deshacer. Queda registrado en la auditoria, sin el nombre.</p>
      <p className="mb-2 text-slate-700">Antes de suprimir, verifica que ninguna obligacion de conservacion o el secreto profesional lo impidan.</p>
      <ErrorBox message={error} />
      <label className="mb-2 block">
        <span className="mb-1 block text-xs text-slate-600">Escribe <strong>{name}</strong> para confirmar</span>
        <input className="input" aria-label="Nombre para confirmar la eliminacion" value={typed} onChange={(e) => setTyped(e.target.value)} />
      </label>
      <div className="flex gap-2">
        <button type="button" className="btn bg-red-700 hover:bg-red-800" disabled={busy || normalize(typed) !== normalize(name)} onClick={erase}>
          Eliminar definitivamente
        </button>
        <button type="button" className="btn-ghost" onClick={() => { setOpen(false); setTyped(""); setError(null); onCancel?.(); }}>Cancelar</button>
      </div>
    </div>
  );
}
