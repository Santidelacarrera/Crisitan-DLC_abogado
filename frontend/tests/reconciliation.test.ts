import { describe, expect, it } from "vitest";
import { filterClaims, formatCLP, reconciliationErrorMessage, type ClaimResult } from "@/lib/reconciliation";

function claim(over: Partial<ClaimResult>): ClaimResult {
  return {
    claim_id: "1", status: "CONCILIADO", notifications_total: "0", payments_total: "0", difference: "0",
    notification_count: 0, payment_count: 0, paid_marks: [], concepts: [], folders: [], rols: [], courts: [], flags: [],
    notifications: [], payments: [], ...over,
  };
}

const claims = [
  claim({ claim_id: "100", status: "DIFERENCIA_MONTO", courts: ["Juzgado de Concepción"], flags: ["POSIBLE_DUPLICADO"] }),
  claim({ claim_id: "200", status: "SOLO_PAGOS", concepts: ["HONORARIO DEFENSA"], folders: ["C-55"] }),
  claim({
    claim_id: "300",
    payments: [{
      row: 2, claim_id: "300", payee: "Notaría Pérez", rut: null, paid_on: null, paid_on_raw: null, check_amount: "10",
      check_amount_raw: null, taxable_amount: null, document_number: null, concept: "REEMBOLSO", description_raw: "Reembolso Gastos",
    }],
  }),
];

describe("filterClaims", () => {
  it("busca sin distinguir tildes ni mayusculas", () => {
    expect(filterClaims(claims, { query: "CONCEPCION", status: "" }).map((c) => c.claim_id)).toEqual(["100"]);
    expect(filterClaims(claims, { query: "notaria perez", status: "" }).map((c) => c.claim_id)).toEqual(["300"]);
    expect(filterClaims(claims, { query: "honorario", status: "" }).map((c) => c.claim_id)).toEqual(["200"]);
    expect(filterClaims(claims, { query: "c-55", status: "" }).map((c) => c.claim_id)).toEqual(["200"]);
    expect(filterClaims(claims, { query: "perez notaria", status: "" }).map((c) => c.claim_id)).toEqual(["300"]);
  });

  it("filtra por estado y por alertas", () => {
    expect(filterClaims(claims, { query: "", status: "SOLO_PAGOS" }).map((c) => c.claim_id)).toEqual(["200"]);
    expect(filterClaims(claims, { query: "", status: "", flagsOnly: true }).map((c) => c.claim_id)).toEqual(["100"]);
    expect(filterClaims(claims, { query: "", status: "" })).toHaveLength(3);
  });
});

describe("formatCLP", () => {
  it("formatea enteros sin decimales y conserva decimales no enteros", () => {
    expect(formatCLP("125000").replace(/\s/g, " ")).toBe("$125.000");
    expect(formatCLP("1234.50")).toContain("1.234,50");
    expect(formatCLP(null)).toBe("-");
    expect(formatCLP("-10000").replace(/\s/g, " ")).toBe("-$10.000");
  });
});

describe("reconciliationErrorMessage", () => {
  it("indica las columnas faltantes del archivo de pagos", () => {
    expect(reconciliationErrorMessage({ code: "header_not_found", source: "payments", missing: ["NUMERO SINIESTRO"] }))
      .toBe("Al archivo de pagos le faltan las columnas: NUMERO SINIESTRO");
  });

  it("traduce los demas codigos", () => {
    expect(reconciliationErrorMessage({ code: "invalid_file", source: "notifications" })).toContain("gastos de notificación");
    expect(reconciliationErrorMessage({ code: "file_too_large", source: "payments" })).toContain("10 MB");
    expect(reconciliationErrorMessage({ code: "too_many_rows", source: "payments" })).toContain("20.000");
    expect(reconciliationErrorMessage({ code: "invalid_tolerance" })).toContain("tolerancia");
    expect(reconciliationErrorMessage("forbidden")).toBe("forbidden");
  });
});
