export type View = "list" | "day" | "week" | "month";

export const DAY_MS = 86400000;

export function startOfDay(d: Date): Date {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
}

// Las semanas comienzan el lunes, como en la agenda de un tribunal chileno.
export function rangeFor(view: View, offset: number, days: number, now: Date = new Date()): { start: Date; end: Date } {
  const today = startOfDay(now);
  if (view === "day") {
    const start = new Date(today.getFullYear(), today.getMonth(), today.getDate() + offset);
    return { start, end: new Date(start.getFullYear(), start.getMonth(), start.getDate() + 1) };
  }
  if (view === "week") {
    const monday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - ((today.getDay() + 6) % 7) + 7 * offset);
    return { start: monday, end: new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 7) };
  }
  if (view === "month") {
    const start = new Date(today.getFullYear(), today.getMonth() + offset, 1);
    return { start, end: new Date(start.getFullYear(), start.getMonth() + 1, 1) };
  }
  return { start: now, end: new Date(now.getTime() + days * DAY_MS) };
}
