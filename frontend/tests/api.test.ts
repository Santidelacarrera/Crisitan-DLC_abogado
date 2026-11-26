import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, errorText } from "@/lib/api";

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn().mockResolvedValue({
    status,
    ok: status >= 200 && status < 300,
    statusText: "x",
    json: async () => body,
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "orbit_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

describe("api", () => {
  it("envia el token CSRF de la cookie y el cuerpo JSON", async () => {
    document.cookie = "orbit_csrf=abc123";
    const fetchMock = mockFetch(200, { ok: true });
    await api("/clients", { method: "POST", json: { name: "Uno" } });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/clients");
    expect(init.headers["x-csrf-token"]).toBe("abc123");
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(init.body).toBe(JSON.stringify({ name: "Uno" }));
    expect(init.credentials).toBe("same-origin");
  });

  it("no fuerza Content-Type cuando se sube un FormData", async () => {
    const fetchMock = mockFetch(201, {});
    const body = new FormData();
    body.append("file", new Blob(["x"]), "a.pdf");
    await api("/documents", { method: "POST", body });
    expect(fetchMock.mock.calls[0][1].headers["Content-Type"]).toBeUndefined();
  });

  it("lanza ApiError con el detalle del servidor", async () => {
    mockFetch(403, { detail: "csrf_failed" });
    const error = (await api("/x", { method: "POST" }).catch((e) => e)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(403);
    expect(errorText(error)).toBe("csrf_failed");
  });

  it("con la sesion vencida vuelve al ingreso, salvo en las paginas publicas", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { pathname: "/cases", assign });
    mockFetch(401, { detail: "not_authenticated" });
    await api("/cases").catch(() => null);
    expect(assign).toHaveBeenCalledWith("/login");

    assign.mockClear();
    vi.stubGlobal("location", { pathname: "/login", assign });
    mockFetch(401, { detail: "not_authenticated" });
    await api("/auth/me").catch(() => null);
    mockFetch(401, { detail: "invalid_credentials" });
    await api("/auth/login", { method: "POST" }).catch(() => null);
    expect(assign).not.toHaveBeenCalled();
  });

  it("sin MFA, cuando el estudio lo exige, lleva al perfil", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { pathname: "/cases", assign });
    mockFetch(403, { detail: "mfa_setup_required" });
    await api("/cases").catch(() => null);
    expect(assign).toHaveBeenCalledWith("/profile?mfa=required");
  });

  it("devuelve undefined en 204", async () => {
    mockFetch(204, null);
    expect(await api("/auth/logout", { method: "POST" })).toBeUndefined();
  });
});

describe("readableError", () => {
  it("traduce codigos genericos y listas de validacion, y deja intacto un mensaje ya traducido", async () => {
    const { readableError } = await import("@/components/ui");
    expect(readableError("forbidden")).toBe("No tienes permiso para esta accion.");
    expect(readableError('[{"loc":["body","name"],"msg":"Field required"}]')).toContain("datos invalidos");
    expect(readableError("RUT invalido.")).toBe("RUT invalido.");
  });
});
