"use client";
import { api } from "@/lib/api";
import { ErrorBox, PageTitle } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

type Dashboard = {
  total_cases: number;
  cases_by_admin_state: Record<string, number>;
  upcoming_hearings_7d: number;
  upcoming_deadlines_7d: number;
  pending_tasks: number;
  documents_by_status: Record<string, number>;
  recent_activity: { action: string; entity_id: string; created_at: string }[];
};

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="card">
      <div className="text-2xl font-semibold">{value}</div>
      <div className="text-xs uppercase tracking-wide text-slate-500">{label}</div>
    </div>
  );
}

export default function DashboardPage() {
  const { data, error } = useLoad(() => api<Dashboard>("/dashboard"));
  if (!data) return <ErrorBox message={error} />;
  const docs = data.documents_by_status;
  return (
    <>
      <PageTitle>Panel</PageTitle>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Expedientes" value={data.total_cases} />
        <Stat label="Activos" value={data.cases_by_admin_state.active ?? 0} />
        <Stat label="Audiencias 7 dias" value={data.upcoming_hearings_7d} />
        <Stat label="Vencimientos 7 dias" value={data.upcoming_deadlines_7d} />
        <Stat label="Tareas pendientes" value={data.pending_tasks} />
        <Stat label="Documentos por revisar" value={(docs.needs_review ?? 0) + (docs.needs_ocr ?? 0)} />
        <Stat label="Documentos aprobados" value={docs.approved ?? 0} />
      </div>
      <div className="card mt-4">
        <h2 className="mb-2 text-sm font-semibold">Actividad reciente</h2>
        {data.recent_activity.length === 0 && <p className="text-sm text-slate-500">Sin actividad.</p>}
        <ul className="space-y-1 text-sm">
          {data.recent_activity.map((a, i) => (
            <li key={i}>
              {new Date(a.created_at).toLocaleString("es-CL")} - {a.action} (expediente {a.entity_id})
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}
