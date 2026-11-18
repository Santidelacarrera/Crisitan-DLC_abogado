import { describe, expect, it } from "vitest";
import { rangeFor } from "@/lib/calendar";

// 18 de noviembre de 2026 es miercoles.
const wednesday = new Date(2026, 10, 18, 15, 30);

describe("rangeFor", () => {
  it("la semana empieza el lunes y dura siete dias", () => {
    const { start, end } = rangeFor("week", 0, 30, wednesday);
    expect(start).toEqual(new Date(2026, 10, 16));
    expect(end).toEqual(new Date(2026, 10, 23));
  });

  it("el domingo pertenece a la semana que empezo el lunes anterior", () => {
    const sunday = new Date(2026, 10, 22, 9, 0);
    expect(rangeFor("week", 0, 30, sunday).start).toEqual(new Date(2026, 10, 16));
  });

  it("navega entre semanas y cruza el cambio de mes", () => {
    expect(rangeFor("week", 2, 30, wednesday).start).toEqual(new Date(2026, 10, 30));
    expect(rangeFor("week", -3, 30, wednesday).start).toEqual(new Date(2026, 9, 26));
  });

  it("el dia cubre desde la medianoche hasta la siguiente", () => {
    const { start, end } = rangeFor("day", 1, 30, wednesday);
    expect(start).toEqual(new Date(2026, 10, 19));
    expect(end).toEqual(new Date(2026, 10, 20));
  });

  it("el mes cruza el cambio de ano", () => {
    const { start, end } = rangeFor("month", 1, 30, wednesday);
    expect(start).toEqual(new Date(2026, 11, 1));
    expect(end).toEqual(new Date(2027, 0, 1));
    expect(rangeFor("month", 2, 30, wednesday).start).toEqual(new Date(2027, 0, 1));
  });

  it("la lista parte de ahora y se extiende los dias pedidos", () => {
    const { start, end } = rangeFor("list", 0, 7, wednesday);
    expect(start).toEqual(wednesday);
    expect(end.getTime() - start.getTime()).toBe(7 * 86400000);
  });
});
