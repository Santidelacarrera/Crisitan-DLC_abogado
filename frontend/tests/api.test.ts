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

  it("devuelve undefined en 204", async () => {
    mockFetch(204, null);
    expect(await api("/auth/logout", { method: "POST" })).toBeUndefined();
  });
});
