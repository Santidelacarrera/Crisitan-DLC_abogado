"use client";
import { api } from "@/lib/api";
import { ErrorBox, PageTitle } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

type Entry = { id: number; action: string; actor_id: number | null; entity: string | null; entity_id: string | null; detail: unknown; created_at: string };

export default function AuditPage() {
  const log = useLoad(() => api<Entry[]>("/audit?limit=200"));
  return (
    <>
      <PageTitle>Auditoria</PageTitle>
      <ErrorBox message={log.error} />
      <div className="card overflow-x-auto p-0">
        <table className="w-full">
          <thead className="border-b"><tr><th className="th">Fecha</th><th className="th">Accion</th><th className="th">Usuario</th><th className="th">Entidad</th><th className="th">Detalle</th></tr></thead>
          <tbody className="divide-y">
            {log.data?.map((e) => (
              <tr key={e.id}>
                <td className="td whitespace-nowrap">{new Date(e.created_at).toLocaleString("es-CL")}</td>
                <td className="td font-medium">{e.action}</td>
                <td className="td">{e.actor_id ?? "-"}</td>
                <td className="td">{e.entity ? `${e.entity} ${e.entity_id ?? ""}` : "-"}</td>
                <td className="td max-w-xs truncate text-xs text-slate-600" title={JSON.stringify(e.detail)}>{e.detail ? JSON.stringify(e.detail) : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
