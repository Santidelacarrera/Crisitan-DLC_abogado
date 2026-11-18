"use client";
import { api } from "@/lib/api";
import { ErrorBox, PageTitle } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

type Notification = { id: number; kind: string; message: string; created_at: string };

export default function NotificationsPage() {
  const list = useLoad(() => api<Notification[]>("/notifications"));
  const markRead = async (id: number) => {
    await api(`/notifications/${id}/read`, { method: "POST" });
    list.reload();
  };
  return (
    <>
      <PageTitle>Notificaciones</PageTitle>
      <ErrorBox message={list.error} />
      <ul className="card divide-y p-0">
        {list.data?.map((n) => (
          <li key={n.id} className="flex items-center justify-between px-3 py-2 text-sm">
            <div>
              <div>{n.message}</div>
              <div className="text-xs text-slate-500">{new Date(n.created_at).toLocaleString("es-CL")}</div>
            </div>
            <button className="btn-ghost" onClick={() => markRead(n.id)}>Marcar leida</button>
          </li>
        ))}
        {list.data?.length === 0 && <li className="p-4 text-sm text-slate-500">Sin notificaciones nuevas.</li>}
      </ul>
    </>
  );
}
