"use client";
import { useState } from "react";
import { api, errorText, type EventRow } from "@/lib/api";
import { can, useMe } from "@/components/Shell";
import { Badge, ErrorBox, PageTitle } from "@/components/ui";
import { DAY_MS, rangeFor, type View } from "@/lib/calendar";
import { useLoad } from "@/lib/use-load";

type Task = { id: number; title: string; due_at: string | null; done: boolean };
const KINDS = ["audiencia", "comparecencia", "reunion", "alegato", "vencimiento", "recordatorio", "interno"];

export default function CalendarPage() {
  const me = useMe();
  const isLawyer = can(me, "cases:approve");
  const [days, setDays] = useState(30);
  const [view, setView] = useState<View>("list");
  const [offset, setOffset] = useState(0);
  const { start: rangeStart, end: rangeEnd } = rangeFor(view, offset, days);
  const events = useLoad(() => {
    return api<EventRow[]>(`/events?start=${rangeStart.toISOString()}&end=${rangeEnd.toISOString()}&include_suggested=true`);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [days, view, offset]);
  const changeView = (next: View) => {
    setView(next);
    setOffset(0);
  };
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
            {(["list", "day", "week", "month"] as const).map((v) => (
              <button key={v} className={view === v ? "btn" : "btn-ghost"} onClick={() => changeView(v)}>
                {{ list: "Lista", day: "Dia", week: "Semana", month: "Mes" }[v]}
              </button>
            ))}
            {view === "list" ? [7, 30, 90].map((d) => (
              <button key={d} className={d === days ? "btn" : "btn-ghost"} onClick={() => setDays(d)}>{d} dias</button>
            )) : (
              <>
                <button className="btn-ghost" aria-label="Anterior" onClick={() => setOffset(offset - 1)}>&lt;</button>
                <span className="px-2 py-2 font-medium">{rangeLabel(view, rangeStart, rangeEnd)}</span>
                <button className="btn-ghost" aria-label="Siguiente" onClick={() => setOffset(offset + 1)}>&gt;</button>
              </>
            )}
          </div>
          {view === "month" && <MonthGrid month={rangeStart} events={events.data ?? []} />}
          {(view === "day" || view === "week") && <Agenda start={rangeStart} days={view === "day" ? 1 : 7} events={events.data ?? []} />}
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

function rangeLabel(view: View, start: Date, end: Date): string {
  if (view === "month") return start.toLocaleDateString("es-CL", { month: "long", year: "numeric" });
  if (view === "day") return start.toLocaleDateString("es-CL", { weekday: "long", day: "numeric", month: "long" });
  const last = new Date(end.getTime() - DAY_MS);
  return `${start.toLocaleDateString("es-CL", { day: "numeric", month: "short" })} - ${last.toLocaleDateString("es-CL", { day: "numeric", month: "short" })}`;
}

function Agenda({ start, days, events }: { start: Date; days: number; events: EventRow[] }) {
  const columns = Array.from({ length: days }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i));
  const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString();
  return (
    <div className={`card grid gap-px bg-slate-200 p-0 ${days === 1 ? "" : "md:grid-cols-7"}`}>
      {columns.map((day) => (
        <div key={day.toISOString()} className="min-h-32 bg-white p-2 text-xs">
          <div className="mb-1 font-semibold capitalize text-slate-600">{day.toLocaleDateString("es-CL", { weekday: "short", day: "numeric" })}</div>
          {events.filter((e) => sameDay(new Date(e.starts_at), day)).map((e) => (
            <div key={e.id} className={`mb-1 rounded px-1 py-0.5 ${e.status === "suggested" ? "bg-amber-100 text-amber-900" : "bg-sky-100 text-sky-900"}`}>
              {!e.all_day && <span className="font-medium">{new Date(e.starts_at).toLocaleTimeString("es-CL", { hour: "2-digit", minute: "2-digit" })} </span>}
              {e.title}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
