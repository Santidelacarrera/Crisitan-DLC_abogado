import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { LAWYER, SECRETARY, bootstrapOrganization, login, pdfWith, totp } from "./helpers";

test.describe.configure({ mode: "serial" });

test.beforeAll(async ({ request }) => {
  await bootstrapOrganization(request);
});

test("cabeceras: sin enmarcado y solo scripts con el nonce de la peticion", async ({ request, page }) => {
  const first = (await request.get("/login")).headers();
  expect(first["x-frame-options"]).toBe("DENY");
  expect(first["x-content-type-options"]).toBe("nosniff");
  const csp = first["content-security-policy"];
  expect(csp).toContain("frame-ancestors 'none'");
  expect(csp).toMatch(/script-src 'self' 'nonce-[A-Za-z0-9+/=]+' 'strict-dynamic'/);
  expect(csp).not.toContain("unsafe-eval");
  const second = (await request.get("/login")).headers()["content-security-policy"];
  expect(second).not.toBe(csp);

  // Si la CSP bloqueara los scripts de Next, la pagina no se hidrataria y el navegador lo reportaria.
  const violations: string[] = [];
  page.on("console", (m) => { if (m.text().includes("Content Security Policy")) violations.push(m.text()); });
  await page.goto("/login");
  await page.getByLabel("Correo").fill("x@e2e.cl");
  await expect(page.getByLabel("Correo")).toHaveValue("x@e2e.cl");
  expect(violations).toEqual([]);
});

test("ingreso: rechaza credenciales invalidas y entra con las correctas", async ({ page }) => {
  await login(page, { email: LAWYER.email, password: "clave-equivocada-123" }, undefined, { success: false });
  await expect(page.locator('p[role="alert"]')).toContainText("Credenciales invalidas");
  await login(page, LAWYER);
  await expect(page.getByRole("heading", { name: "Panel" })).toBeVisible();
  await expect(page.getByText("Usuarios y permisos")).toBeVisible();
  await page.getByRole("button", { name: "Salir" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto("/cases");
  await expect(page).toHaveURL(/\/login/);
});

test("flujo del abogado: cliente, expediente, documento, revision, aprobacion y busqueda", async ({ page }) => {
  await login(page, LAWYER);

  await page.goto("/clients");
  await page.getByPlaceholder("Nombre o razon social").fill("Cliente E2E SpA");
  await page.getByPlaceholder("RUT (opcional)").fill("11.111.111-1");
  await page.getByRole("button", { name: "Agregar cliente" }).click();
  await expect(page.getByRole("cell", { name: "Cliente E2E SpA" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "11111111-1" })).toBeVisible();

  await page.goto("/cases");
  await page.getByRole("button", { name: "Nuevo expediente" }).click();
  await page.getByPlaceholder("Nombre del expediente").fill("Perez con Gonzalez E2E");
  await page.getByLabel("Cliente", { exact: true }).selectOption({ label: "Cliente E2E SpA" });
  await page.getByPlaceholder("ROL (C-1234-2025)").fill("C-4455-2025");
  await page.getByRole("button", { name: "Crear" }).click();
  await expect(page.getByRole("link", { name: "Perez con Gonzalez E2E" })).toBeVisible();

  await page.goto("/documents");
  await page.locator('input[type="file"]').setInputFiles({
    name: "resolucion.pdf", mimeType: "application/pdf",
    buffer: pdfWith(["Santiago, 12 de marzo de 2025", "ROL: C-4455-2025", "Se cita a audiencia de conciliacion para el 20 de mayo de 2025"]),
  });
  await page.getByRole("link", { name: "resolucion.pdf" }).click();

  const rolRow = page.getByRole("row").filter({ hasText: "C-4455-2025" }).first();
  await expect(rolRow).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("Por revisar").first()).toBeVisible();
  await expect(rolRow.getByText(/p\. 1 \(rule, confianza/)).toBeVisible();
  await expect(rolRow.getByText("Propuesto")).toBeVisible();

  await rolRow.getByRole("button", { name: "Confirmar" }).click();
  await expect(rolRow.getByText("Confirmado")).toBeVisible();

  // El documento sugiere el expediente por coincidencia exacta del ROL.
  await expect(page.locator("select").last()).toHaveValue(/\d+/);
  await page.getByRole("button", { name: "Aprobar e indexar" }).click();
  await expect(page.getByText("Aprobado").first()).toBeVisible();

  await page.goto("/assistant");
  await page.getByPlaceholder("Pregunta sobre tus expedientes").fill("busca audiencia de conciliacion");
  await page.getByRole("button", { name: "Enviar" }).click();
  await expect(page.getByText(/documento \d+, expediente: .*pagina 1/)).toBeVisible();
  await expect(page.getByRole("link", { name: /Documento \d+, p\.1/ })).toBeVisible();
  await page.getByRole("button", { name: "Util" }).click();
  await expect(page.getByText("valoracion registrada (util)")).toBeVisible();
});

test("exportacion de datos de un cliente (Ley 21.719)", async ({ page }) => {
  await login(page, LAWYER);
  await page.goto("/clients");
  const row = page.getByRole("row").filter({ hasText: "Cliente E2E SpA" });
  const [download] = await Promise.all([page.waitForEvent("download"), row.getByRole("link", { name: "Exportar datos" }).click()]);
  expect(download.suggestedFilename()).toMatch(/^cliente-\d+\.json$/);
  const data = JSON.parse(await readFile((await download.path())!, "utf8"));
  expect(data.client.name).toBe("Cliente E2E SpA");
  expect(data.client).not.toHaveProperty("organization_id");
  const exported = data.cases.find((c: { name: string }) => c.name === "Perez con Gonzalez E2E");
  expect(exported.documents.map((d: { filename: string }) => d.filename)).toContain("resolucion.pdf");
  expect(exported.documents[0]).not.toHaveProperty("storage_key");
  expect(data.excluded.length).toBeGreaterThan(0);
});

test("supresion definitiva de un cliente exige escribir su nombre (Ley 21.719)", async ({ page }) => {
  await login(page, LAWYER);
  await page.goto("/clients");
  await page.getByPlaceholder("Nombre o razon social").fill("Cliente Para Suprimir");
  await page.getByRole("button", { name: "Agregar cliente" }).click();
  const row = page.getByRole("row").filter({ hasText: "Cliente Para Suprimir" });
  await row.getByRole("button", { name: "Eliminar" }).click();

  const panel = page.getByRole("region", { name: /Eliminar al cliente Cliente Para Suprimir/ });
  const confirm = panel.getByRole("button", { name: "Eliminar definitivamente" });
  await panel.getByLabel("Nombre para confirmar la eliminacion").fill("Cliente Para");
  await expect(confirm).toBeDisabled();
  await panel.getByLabel("Nombre para confirmar la eliminacion").fill("cliente para suprimir");
  await confirm.click();
  await expect(row).toHaveCount(0);
  await expect(page.getByRole("row").filter({ hasText: "Cliente E2E SpA" })).toBeVisible();
});

test("MFA exigido: una respuesta mfa_setup_required lleva al perfil con el aviso", async ({ page }) => {
  await login(page, LAWYER);
  // El backend de esta serie corre sin MFA_REQUIRED (lo cubre pytest); aqui se simula su respuesta para probar la interfaz.
  await page.route(/\/api\/v1\/cases/, (route) => route.fulfill({ status: 403, contentType: "application/json", body: '{"detail":"mfa_setup_required"}' }));
  await page.goto("/cases");
  await expect(page).toHaveURL(/\/profile\?mfa=required/);
  await expect(page.getByText("Tu estudio exige la verificacion en dos pasos")).toBeVisible();
  await expect(page.getByRole("button", { name: "Configurar" })).toBeVisible();
});

test("calendario: un evento nuevo aparece en la vista semanal", async ({ page }) => {
  await login(page, LAWYER);
  await page.goto("/calendar");
  // Hoy a mediodia: siempre cae en la semana y el mes visibles (sumar horas fallaba un sabado al pasar al lunes).
  const now = new Date();
  const local = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}T12:00`;
  await page.getByPlaceholder("Titulo").fill("Reunion con cliente E2E");
  await page.locator('input[type="datetime-local"]').fill(local);
  await page.getByRole("button", { name: "Agregar" }).first().click();
  await page.getByRole("button", { name: "Semana" }).click();
  await expect(page.getByText("Reunion con cliente E2E").first()).toBeVisible();
  await page.getByRole("button", { name: "Mes" }).click();
  await expect(page.getByText("Reunion con cliente E2E").first()).toBeVisible();
});

test("MFA: se activa, entrega codigos de respaldo y el ingreso pide el codigo", async ({ page, browser }) => {
  await login(page, LAWYER);
  await page.goto("/profile");
  await page.getByRole("button", { name: "Configurar" }).click();
  const secret = (await page.locator("code").first().innerText()).trim();
  await page.getByPlaceholder("Codigo de 6 digitos").fill(totp(secret));
  await page.getByRole("button", { name: "Activar" }).click();
  await expect(page.getByText("Codigos de respaldo")).toBeVisible();
  const backup = (await page.locator("ul.font-mono li").first().innerText()).trim();
  expect(backup).toMatch(/^[A-Z2-9]{5}-[A-Z2-9]{5}$/);
  await page.getByRole("button", { name: "Ya los guarde" }).click();

  const other = await browser.newContext();
  const second = await other.newPage();
  await login(second, LAWYER, undefined, { success: false });
  await expect(second.getByLabel(/Codigo de verificacion/)).toBeVisible();
  await second.getByLabel(/Codigo de verificacion/).fill(backup);
  await second.getByRole("button", { name: "Ingresar" }).click();
  await expect(second.getByRole("heading", { name: "Panel" })).toBeVisible();

  // El codigo de respaldo es de un solo uso.
  const third = await (await browser.newContext()).newPage();
  await login(third, LAWYER, backup, { success: false });
  await expect(third.locator('p[role="alert"]')).toContainText("Credenciales invalidas");

  // Se desactiva para no afectar al resto de la serie.
  await page.goto("/profile");
  await page.getByPlaceholder("Contrasena", { exact: true }).fill(LAWYER.password);
  await page.getByPlaceholder("Codigo", { exact: true }).fill(totp(secret, 1));
  await page.getByRole("button", { name: "Desactivar" }).click();
  await expect(page.getByRole("button", { name: "Configurar" })).toBeVisible();
});

test("la secretaria tiene los mismos permisos que el abogado", async ({ page, browser }) => {
  await login(page, LAWYER);
  await page.goto("/users");
  await page.getByPlaceholder("Correo").fill(SECRETARY.email);
  await page.getByPlaceholder("Nombre", { exact: true }).fill(SECRETARY.name);
  await page.getByPlaceholder("Contrasena inicial").fill(SECRETARY.password);
  await page.getByRole("button", { name: "Crear usuario" }).click();
  await expect(page.getByText(SECRETARY.email)).toBeVisible();

  // Expediente restringido: invisible para la secretaria.
  await page.goto("/cases");
  await page.getByRole("button", { name: "Nuevo expediente" }).click();
  await page.getByPlaceholder("Nombre del expediente").fill("Reservado E2E");
  await page.getByLabel("Cliente", { exact: true }).selectOption({ label: "Cliente E2E SpA" });
  await page.getByRole("button", { name: "Crear" }).click();
  await page.getByRole("link", { name: "Reservado E2E" }).click();
  await page.getByLabel("Expediente restringido", { exact: false }).check();
  await page.getByRole("button", { name: "Guardar" }).first().click();
  await expect(page.getByText("Guardado.")).toBeVisible();

  // Mismos permisos que el abogado: la secretaria ve las mismas secciones y acciones.
  const secretaryPage = await (await browser.newContext()).newPage();
  await login(secretaryPage, SECRETARY);
  await expect(secretaryPage.getByRole("heading", { name: "Panel" })).toBeVisible();
  await expect(secretaryPage.getByRole("link", { name: "Usuarios y permisos" })).toBeVisible();
  await expect(secretaryPage.getByRole("link", { name: "Auditoria" })).toBeVisible();

  await secretaryPage.goto("/clients");
  await expect(secretaryPage.getByRole("cell", { name: "Cliente E2E SpA" })).toBeVisible();
  await expect(secretaryPage.getByRole("link", { name: "Exportar datos" })).toBeVisible();

  // Con los mismos permisos, la secretaria ve tambien los expedientes restringidos.
  await secretaryPage.goto("/cases");
  await expect(secretaryPage.getByRole("link", { name: "Perez con Gonzalez E2E" })).toBeVisible();
  await expect(secretaryPage.getByRole("link", { name: "Reservado E2E" })).toBeVisible();

  await secretaryPage.goto("/documents");
  await secretaryPage.locator('input[type="file"]').setInputFiles({
    name: "escrito.pdf", mimeType: "application/pdf", buffer: pdfWith(["Escrito de prueba de la secretaria", "ROL: C-9988-2025"]),
  });
  await secretaryPage.getByRole("link", { name: "escrito.pdf" }).click();
  await expect(secretaryPage.getByText("C-9988-2025").first()).toBeVisible({ timeout: 20_000 });
  await expect(secretaryPage.getByRole("button", { name: "Confirmar" })).toBeVisible();
  await expect(secretaryPage.getByRole("button", { name: "Aprobar e indexar" })).toBeVisible();
});

test("tablet: los controles de revision quedan dentro de la pantalla", async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 768, height: 1024 } });
  const page = await context.newPage();
  await login(page, LAWYER);
  await page.goto("/documents");
  await page.getByRole("link", { name: "resolucion.pdf" }).click();
  const confirm = page.getByRole("button", { name: "Confirmar" }).first();
  await expect(confirm).toBeVisible();
  const box = await confirm.boundingBox();
  expect(box!.x + box!.width).toBeLessThanOrEqual(768);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(overflow).toBe(false);
});

test("movil: ninguna pantalla se desborda horizontalmente a 375 px", async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 375, height: 812 } });
  const page = await context.newPage();
  await login(page, LAWYER);
  const rutas = ["/", "/cases", "/clients", "/documents", "/calendar", "/judicial", "/reconciliation", "/assistant", "/users", "/audit", "/notifications", "/profile"];
  const desbordadas: string[] = [];
  for (const ruta of rutas) {
    await page.goto(ruta);
    await page.waitForLoadState("networkidle");
    if (await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)) desbordadas.push(ruta);
  }
  await page.goto("/cases");
  await page.getByRole("link", { name: "Perez con Gonzalez E2E" }).click();
  await page.waitForLoadState("networkidle");
  if (await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)) desbordadas.push("/cases/[id]");
  expect(desbordadas).toEqual([]);
});
