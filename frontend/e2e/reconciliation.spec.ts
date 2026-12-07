import { readFile } from "node:fs/promises";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { LAWYER, bootstrapOrganization, login } from "./helpers";

// Planillas ficticias generadas con backend/scripts/reconciliation_fixtures.py.
const fixtures = path.join(__dirname, "fixtures");
const NOTIFICATIONS = path.join(fixtures, "gastos-notificaciones.xlsx");
const PAYMENTS = path.join(fixtures, "pagos-recuperos.xlsx");

test.beforeAll(async ({ request }) => {
  await bootstrapOrganization(request);
});

test("conciliacion: cruza ambas planillas, filtra, muestra el detalle y exporta", async ({ page }) => {
  await login(page, LAWYER);
  await page.getByRole("link", { name: "Conciliación de gastos" }).click();
  await page.getByLabel("Gastos de notificación").setInputFiles(NOTIFICATIONS);
  await page.getByLabel("Pagos / recuperos (HDI)").setInputFiles(PAYMENTS);
  await page.getByRole("button", { name: "Conciliar" }).click();

  await expect(page.getByText("5 de 5")).toBeVisible();
  const kpi = (label: string) => page.locator(".card").filter({ has: page.getByText(label, { exact: true }) });
  await expect(kpi("Conciliados")).toContainText("1");
  await expect(kpi("Con diferencia")).toContainText("1");
  await expect(kpi("Solo notificaciones")).toContainText("1 marcados SI/OK, 1 sin marca");
  await expect(kpi("Solo pagos")).toContainText("1");
  await expect(kpi("Filas omitidas")).toContainText("1");

  await page.getByLabel("Estado").selectOption("DIFERENCIA_MONTO");
  await expect(page.getByText("1 de 5")).toBeVisible();
  await page.getByRole("button", { name: "91000002" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("REMBOLSO  recupero");
  await expect(dialog).toContainText("REEMBOLSO RECUPERO");
  await expect(dialog).toContainText("HONORARIO RECUPERO");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();

  await page.getByLabel("Estado").selectOption("");
  await page.getByLabel("Buscar").fill("juzgado civil de prueba 4");
  await expect(page.getByText("1 de 5")).toBeVisible();
  await expect(page.getByRole("button", { name: "91000004" })).toBeVisible();

  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Descargar CSV" }).click()]);
  expect(download.suggestedFilename()).toMatch(/^conciliacion-gastos-\d{8}\.csv$/);
  const csv = await readFile(await download.path());
  expect(csv.toString("utf8")).toContain("91000005;SOLO_PAGOS");
});

test("conciliacion: avisa que columna falta sin procesar nada", async ({ page }) => {
  await login(page, LAWYER);
  await page.goto("/reconciliation");
  await page.getByLabel("Gastos de notificación").setInputFiles(PAYMENTS);
  await page.getByLabel("Pagos / recuperos (HDI)").setInputFiles(PAYMENTS);
  await page.getByRole("button", { name: "Conciliar" }).click();
  await expect(page.getByText(/SINIESTRO/)).toBeVisible();
});

test("conciliacion: sin desborde horizontal a 375 px con resultados", async ({ browser }) => {
  const page = await (await browser.newContext({ viewport: { width: 375, height: 812 } })).newPage();
  await login(page, LAWYER);
  await page.goto("/reconciliation");
  await page.getByLabel("Gastos de notificación").setInputFiles(NOTIFICATIONS);
  await page.getByLabel("Pagos / recuperos (HDI)").setInputFiles(PAYMENTS);
  await page.getByRole("button", { name: "Conciliar" }).click();
  await expect(page.getByText("5 de 5")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);
  await page.getByRole("button", { name: "91000002" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)).toBe(false);
});
