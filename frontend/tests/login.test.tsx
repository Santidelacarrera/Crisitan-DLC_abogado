import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Login from "@/app/login/page";

const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));
vi.mock("next/link", () => ({ default: ({ children, href }: { children: React.ReactNode; href: string }) => <a href={href}>{children}</a> }));

type Call = { url: string; body?: { email: string; password: string; code?: string } };

function backend(responses: Record<string, (call: Call) => { status: number; body: unknown }>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const call: Call = { url, body: init?.body ? JSON.parse(String(init.body)) : undefined };
      calls.push(call);
      const { status, body } = responses[url](call);
      return { status, ok: status < 300, statusText: "", json: async () => body };
    }),
  );
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
  replace.mockReset();
});

function fill(email: string, password: string) {
  fireEvent.change(screen.getByLabelText(/Correo/), { target: { value: email } });
  fireEvent.change(screen.getByLabelText(/Contrasena/), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Ingresar" }));
}

describe("Login", () => {
  it("pide el codigo MFA solo cuando el servidor lo exige y lo reenvia", async () => {
    let attempt = 0;
    const calls = backend({
      "/api/v1/auth/features": () => ({ status: 200, body: { password_reset: false } }),
      "/api/v1/auth/login": () => (++attempt === 1 ? { status: 401, body: { detail: "mfa_required" } } : { status: 200, body: {} }),
    });
    render(<Login />);
    expect(screen.queryByLabelText(/Codigo de verificacion/)).toBeNull();

    fill("a@a.cl", "una-clave-larga-1");
    const codeField = await screen.findByLabelText(/Codigo de verificacion/);
    fireEvent.change(codeField, { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Ingresar" }));

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/"));
    const logins = calls.filter((c) => c.url.endsWith("/auth/login"));
    expect(logins[0].body?.code).toBeUndefined();
    expect(logins[1].body?.code).toBe("123456");
  });

  it("muestra un mensaje generico ante credenciales invalidas", async () => {
    backend({
      "/api/v1/auth/features": () => ({ status: 200, body: { password_reset: false } }),
      "/api/v1/auth/login": () => ({ status: 401, body: { detail: "invalid_credentials" } }),
    });
    render(<Login />);
    fill("a@a.cl", "equivocada-123456");
    expect((await screen.findByRole("alert")).textContent).toMatch(/Credenciales invalidas/);
    expect(replace).not.toHaveBeenCalled();
  });

  it("solo ofrece recuperar la contrasena si el servidor tiene correo configurado", async () => {
    backend({
      "/api/v1/auth/features": () => ({ status: 200, body: { password_reset: true } }),
    });
    render(<Login />);
    expect(await screen.findByText(/Olvide mi contrasena/)).toBeTruthy();
  });
});
