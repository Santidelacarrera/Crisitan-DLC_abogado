import { createHmac } from "node:crypto";
import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const LAWYER = { email: "abogado@e2e.cl", password: "Clave-E2E-Segura-2026", name: "Abogado E2E" };
export const SECRETARY = { email: "secretaria@e2e.cl", password: "Clave-Secretaria-2026", name: "Secretaria E2E" };

export async function bootstrapOrganization(request: APIRequestContext) {
  const res = await request.post("/api/v1/auth/bootstrap", {
    data: { organization_name: "Estudio E2E", email: LAWYER.email, full_name: LAWYER.name, password: LAWYER.password },
  });
  // 403 = la organizacion ya existe (varias ejecuciones sobre la misma base).
  expect([201, 403]).toContain(res.status());
}

// Por defecto espera a llegar al panel: sin eso, una navegacion posterior cancelaria el ingreso en curso.
// Con { success: false } se usa para casos donde se espera un error o que pida el segundo factor.
export async function login(page: Page, user: { email: string; password: string }, code?: string, options: { success?: boolean } = {}) {
  await page.goto("/login");
  await page.getByLabel("Correo").fill(user.email);
  await page.getByLabel("Contrasena").fill(user.password);
  await page.getByRole("button", { name: "Ingresar" }).click();
  if (code) {
    await page.getByLabel(/Codigo de verificacion/).fill(code);
    await page.getByRole("button", { name: "Ingresar" }).click();
  }
  if (options.success ?? true) await expect(page.getByRole("heading", { name: "Panel" })).toBeVisible();
}

// TOTP (RFC 6238, SHA-1, 6 digitos, 30 s) para completar el segundo factor sin una app autenticadora.
export function totp(base32Secret: string, offsetSteps = 0): string {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const bits = [...base32Secret.replace(/=+$/, "")].map((c) => alphabet.indexOf(c).toString(2).padStart(5, "0")).join("");
  const key = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000) + offsetSteps));
  const hmac = createHmac("sha1", key).update(counter).digest();
  const offset = hmac[hmac.length - 1] & 0xf;
  const value = ((hmac[offset] & 0x7f) << 24) | (hmac[offset + 1] << 16) | (hmac[offset + 2] << 8) | hmac[offset + 3];
  return String(value % 1_000_000).padStart(6, "0");
}

// PDF minimo con texto (ficticio) para probar la carga y la extraccion sin depender de archivos externos.
export function pdfWith(lines: string[]): Buffer {
  const content = ["BT", "/F1 12 Tf", "72 720 Td", ...lines.map((l, i) => `${i ? "0 -20 Td " : ""}(${l.replace(/[()\\]/g, "")}) Tj`), "ET"].join("\n");
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    `<< /Length ${Buffer.byteLength(content)} >>\nstream\n${content}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
  ];
  let pdf = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((body, i) => {
    offsets.push(Buffer.byteLength(pdf));
    pdf += `${i + 1} 0 obj\n${body}\nendobj\n`;
  });
  const xref = Buffer.byteLength(pdf);
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n` + offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("");
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`;
  return Buffer.from(pdf);
}
