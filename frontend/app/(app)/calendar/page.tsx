"use client";
import { useState } from "react";
import { api, errorText, type EventRow } from "@/lib/api";
import { can, useMe } from "@/components/Shell";
import { Badge, ErrorBox, PageTitle } from "@/components/ui";
import { useLoad } from "@/lib/use-load";

type Task = { id: number; title: string; due_at: string | null; done: boolean };
const KINDS = ["audiencia", "comparecencia", "reunion", "alegato", "vencimiento", "recordatorio", "interno"];

export default function CalendarPage() {
  const me = useMe();
  const isLawyer = can(me, "cases:approve");
  const [days, setDays] = useState(30);
  const [view, setView] = useState<"list" | "month">("list");
  const [monthOffset, setMonthOffset] = useState(0);
  const monthStart = new Date(new Date().getFullYear(), new Date().getMonth() + monthOffset, 1);
  const events = useLoad(() => {
    const start = view === "month" ? monthStart : new Date();
    const end = view === "month" ? new Date(monthStart.getFullYear(), monthStart.getMonth() + 1, 1) : new Date(Date.now() + days * 86400000);
    return api<EventRow[]>(`/events?start=${start.toISOString()}&end=${end.toISOString()}&include_suggested=true`);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [days, view, monthOffset]);
  const tasks = useLoad(() => api<Task[]>("/tasks"));
  const [form, setForm] = useState({ kind: "reunion", title: "", starts_at: "" });
  const [taskTitle, setTaskTitle] = useState("");
  const [error, setError] = useState<string | null>(null);

  const attempt = async (fn: () => Promise<unknown>, after: () => void) => {
    setError(null);
    try {
      await fn();
      after();
    } catch (err) {
      setError(errorText(err));
    }
  };

  return (
    <>
      <PageTitle>Calendario y tareas</PageTitle>
      <ErrorBox message={error ?? events.error} />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <form
            className="card mb-3 flex flex-wrap gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              attempt(
                () => api("/events", { method: "POST", json: { ...form, starts_at: new Date(form.starts_at).toISOString() } }),
                () => { setForm({ ...form, title: "" }); events.reload(); },
              );
            }}
          >
            <select className="input w-40" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
              {KINDS.map((k) => <option key={k}>{k}</option>)}
            </select>
            <input className="input w-56" placeholder="Titulo" required minLength={2} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
            <input className="input w-52" type="datetime-local" required value={form.starts_at} onChange={(e) => setForm({ ...form, starts_at: e.target.value })} />
            <button className="btn">Agregar</button>
          </form>
          <div className="mb-2 flex flex-wrap gap-2 text-sm">
            <button className={view === "list" ? "btn" : "btn-ghost"} onClick={() => setView("list")}>Lista</button>
            <button className={view === "month" ? "btn" : "btn-ghost"} onClick={() => setView("month")}>Mes</button>
            {view === "list" ? [7, 30, 90].map((d) => (
              <button key={d} className={d === days ? "btn" : "btn-ghost"} onClick={() => setDays(d)}>{d} dias</button>
            )) : (
              <>
                <button className="btn-ghost" onClick={() => setMonthOffset(monthOffset - 1)}>&lt;</button>
                <span className="px-2 py-2 font-medium">{monthStart.toLocaleDateString("es-CL", { month: "long", year: "numeric" })}</span>
                <button className="btn-ghost" onClick={() => setMonthOffset(monthOffset + 1)}>&gt;</button>
              </>
            )}
          </div>
          {view === "month" && <MonthGrid month={monthStart} events={events.data ?? []} />}
          {view === "list" && <div className="card divide-y p-0">
            {events.data?.map((e) => (
              <div key={e.id} className="flex items-center justify-between px-3 py-2 text-sm">
                <div>
                  <div className="font-medium">{e.title}</div>
                  <div className="text-xs text-slate-500">
                    {e.kind} - {new Date(e.starts_at).toLocaleString("es-CL", { dateStyle: "medium", timeStyle: e.all_day ? undefined : "short" })}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Badge value={e.status} />
                  {e.status === "suggested" && isLawyer && (
                    <button className="btn-ghost" onClick={() => attempt(() => api(`/events/${e.id}/confirm`, { method: "POST" }), events.reload)}>
                      Confirmar
                    </button>
                  )}
                </div>
              </div>
            ))}
            {events.data?.length === 0 && <p className="p-4 text-sm text-slate-500">Sin eventos en el periodo.</p>}
          </div>}
          <p className="mt-2 text-xs text-slate-500">Los plazos y vencimientos deben ser verificados por el abogado; el sistema no los calcula.</p>
        </div>

        <div>
          <form
            className="card mb-3 flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              attempt(() => api("/tasks", { method: "POST", json: { title: taskTitle } }), () => { setTaskTitle(""); tasks.reload(); });
            }}
          >
            <input className="input" placeholder="Nueva tarea" required minLength={2} value={taskTitle} onChange={(e) => setTaskTitle(e.target.value)} />
            <button className="btn">+</button>
          </form>
          <ul className="card divide-y p-0">
            {tasks.data?.map((t) => (
              <li key={t.id} className="flex items-center justify-between px-3 py-2 text-sm">
                <span>{t.title}</span>
                <button className="btn-ghost" onClick={() => attempt(() => api(`/tasks/${t.id}/complete`, { method: "POST" }), tasks.reload)}>Hecha</button>
              </li>
            ))}
            {tasks.data?.length === 0 && <li className="p-4 text-sm text-slate-500">Sin tareas pendientes.</li>}
          </ul>
        </div>
      </div>
    </>
  );
}

function MonthGrid({ month, events }: { month: Date; events: EventRow[] }) {
  const offset = (month.getDay() + 6) % 7;
  const daysInMonth = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const cells = Array.from({ length: Math.ceil((offset + daysInMonth) / 7) * 7 }, (_, i) => i - offset + 1);
  const byDay = new Map<number, EventRow[]>();
  for (const e of events) {
    const day = new Date(e.starts_at).getDate();
    byDay.set(day, [...(byDay.get(day) ?? []), e]);
  }
  return (
    <div className="card p-0">
      <div className="grid grid-cols-7 border-b text-center text-xs font-semibold uppercase text-slate-500">
        {["Lun", "Mar", "Mie", "Jue", "Vie", "Sab", "Dom"].map((d) => <div key={d} className="py-1">{d}</div>)}
      </div>
      <div className="grid grid-cols-7">
        {cells.map((day, i) => (
          <div key={i} className="min-h-20 border-b border-r p-1 text-xs">
            {day >= 1 && day <= daysInMonth && (
              <>
                <div className="text-slate-500">{day}</div>
                {byDay.get(day)?.map((e) => (
                  <div key={e.id} title={e.title} className={`mt-0.5 truncate rounded px-1 ${e.status === "suggested" ? "bg-amber-100 text-amber-900" : "bg-sky-100 text-sky-900"}`}>{e.title}</div>
                ))}
              </>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
