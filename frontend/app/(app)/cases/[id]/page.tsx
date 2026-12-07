"use client";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { api, errorText, type CaseRow, type DocumentRow, type Page } from "@/lib/api";
import { can, useMe } from "@/components/Shell";
import { AccessPanel, EditCase, Parties, PrivateNotes } from "@/components/CasePanels";
import EraseData from "@/components/EraseData";
import { Badge, ErrorBox, PageTitle } from "@/components/ui";
import { useLoad } from "@/lib/use-load";
import Link from "next/link";

type Movement = { id: number; occurred_on: string; description: string; source_kind: string };
type Comparison = {
  has_external_data: boolean;
  observed_at?: string;
  state?: { internal: string | null; external: string | null; differs: boolean };
  movements_missing_internally?: { occurred_on: string; description: string }[];
};

export default function CaseDetail() {
  const { id } = useParams<{ id: string }>();
  const me = useMe();
  const router = useRouter();
  const isLawyer = can(me, "cases:approve");
  const caseData = useLoad(() => api<CaseRow>(`/cases/${id}`), [id]);
  const movements = useLoad(() => api<Movement[]>(`/cases/${id}/movements`), [id]);
  const docs = useLoad(() => api<Page<DocumentRow>>(`/documents?case_id=${id}`), [id]);
  const comparison = useLoad(
    () => (can(me, "judicial:query") ? api<Comparison>(`/judicial/cases/${id}/comparison`) : Promise.resolve(null)),
    [id],
  );
  const [text, setText] = useState("");
  const [day, setDay] = useState("");
  const [error, setError] = useState<string | null>(null);

  const addMovement = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api(`/cases/${id}/movements`, { method: "POST", json: { occurred_on: day, description: text } });
      setText("");
      movements.reload();
    } catch (err) {
      setError(errorText(err));
    }
  };

  const setStrategic = async (value: string) => {
    try {
      await api(`/cases/${id}`, { method: "PATCH", json: { strategic_state: value || null } });
      caseData.reload();
    } catch (err) {
      setError(errorText(err));
    }
  };

  const c = caseData.data;
  if (!c) return <ErrorBox message={caseData.error} />;
  const cmp = comparison.data;

  return (
    <>
      <PageTitle>{c.name}</PageTitle>
      <ErrorBox message={error} />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card space-y-2 text-sm">
          <Row label="Estado administrativo"><Badge value={c.admin_state} /></Row>
          <Row label="Estado procesal">{c.procedural_state ?? "-"}</Row>
          <Row label="Estado estrategico (interno)">
            {isLawyer ? (
              <input className="input" defaultValue={c.strategic_state ?? ""} onBlur={(e) => e.target.value !== (c.strategic_state ?? "") && setStrategic(e.target.value)} />
            ) : (
              "Reservado"
            )}
          </Row>
          <Row label="Materia">{c.materia ?? "-"}</Row>
          <Row label="ROL / RIT / RUC">{[c.rol, c.rit, c.ruc].filter(Boolean).join(" / ") || "-"}</Row>
          <Row label="Caratula">{c.caratula ?? "-"}</Row>
        </div>

        <div className="card lg:col-span-2">
          <h2 className="mb-2 text-sm font-semibold">Actuaciones registradas</h2>
          <form onSubmit={addMovement} className="mb-3 flex gap-2">
            <input className="input w-40" type="date" required value={day} onChange={(e) => setDay(e.target.value)} />
            <input className="input" placeholder="Descripcion" required minLength={2} value={text} onChange={(e) => setText(e.target.value)} />
            <button className="btn">Agregar</button>
          </form>
          <ul className="divide-y text-sm">
            {movements.data?.map((m) => (
              <li key={m.id} className="py-2">{m.occurred_on} - {m.description}</li>
            ))}
          </ul>
        </div>

        <div className="lg:col-span-3 grid gap-4 lg:grid-cols-2">
          <EditCase c={c} onSaved={caseData.reload} />
          <Parties caseId={c.id} />
          {can(me, "private_notes:write") && <PrivateNotes caseId={c.id} />}
          {isLawyer && c.is_restricted && <AccessPanel caseId={c.id} />}
        </div>

        {cmp?.has_external_data && (
          <div className="card lg:col-span-3 text-sm">
            <h2 className="mb-2 font-semibold">Comparacion con fuente externa (ingreso manual, no oficial)</h2>
            <p className="text-slate-600">Observado el {new Date(cmp.observed_at!).toLocaleString("es-CL")}</p>
            {cmp.state?.differs && <p className="mt-1 text-amber-800">Estado difiere: interno {cmp.state.internal ?? "-"} / externo {cmp.state.external}</p>}
            {cmp.movements_missing_internally && cmp.movements_missing_internally.length > 0 && (
              <ul className="mt-2 list-disc pl-5">
                {cmp.movements_missing_internally.map((m, i) => <li key={i}>{m.occurred_on} - {m.description}</li>)}
              </ul>
            )}
          </div>
        )}

        <div className="card lg:col-span-3">
          <h2 className="mb-2 text-sm font-semibold">Documentos</h2>
          <ul className="space-y-1 text-sm">
            {docs.data?.items.map((d) => (
              <li key={d.id}><Link className="text-brand underline" href={`/documents/${d.id}`}>{d.filename}</Link> <Badge value={d.status} /></li>
            ))}
            {docs.data?.items.length === 0 && <li className="text-slate-500">Sin documentos aprobados.</li>}
          </ul>
        </div>

        {can(me, "data:erase") && (
          <div className="lg:col-span-3">
            <EraseData path={`/cases/${c.id}/erase`} name={c.name} what="el expediente"
              consequences="Se borran el expediente con sus documentos, notas privadas, partes, actuaciones, eventos y tareas. El cliente se mantiene."
              onErased={() => router.push("/cases")} />
          </div>
        )}
      </div>
    </>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="text-xs uppercase tracking-wide text-slate-500">{label}</div>
      <div>{children}</div>
    </div>
  );
}
