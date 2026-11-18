import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EditCase } from "@/components/CasePanels";
import type { CaseRow } from "@/lib/api";

vi.mock("@/components/Shell", () => ({
  useMe: () => ({ id: 1, permissions: ["cases:approve", "cases:write", "cases:read"] }),
  can: (me: { permissions: string[] }, p: string) => me.permissions.includes(p),
}));

const base: CaseRow = {
  id: 1, name: "Perez con Gonzalez", client_id: 1, materia: "civil", rol: null, rit: null, ruc: null, caratula: null,
  procedural_state: null, admin_state: "draft", strategic_state: null, description: null, is_restricted: false,
};

afterEach(() => vi.unstubAllGlobals());

function stubPatch(status = 200) {
  const fn = vi.fn().mockResolvedValue({ status, ok: status < 300, statusText: "", json: async () => ({}) });
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("EditCase", () => {
  it("una recarga en segundo plano con los mismos datos no borra lo que el usuario esta editando", () => {
    const { rerender } = render(<EditCase c={base} onSaved={() => {}} />);
    const restricted = screen.getByLabelText(/Expediente restringido/) as HTMLInputElement;
    fireEvent.click(restricted);
    expect(restricted.checked).toBe(true);

    rerender(<EditCase c={{ ...base }} onSaved={() => {}} />); // objeto nuevo, contenido identico
    expect((screen.getByLabelText(/Expediente restringido/) as HTMLInputElement).checked).toBe(true);
  });

  it("cuando el servidor cambia y no hay ediciones, el formulario se actualiza", () => {
    const { rerender } = render(<EditCase c={base} onSaved={() => {}} />);
    rerender(<EditCase c={{ ...base, name: "Nombre corregido por otro usuario" }} onSaved={() => {}} />);
    expect((screen.getByLabelText("Nombre") as HTMLInputElement).value).toBe("Nombre corregido por otro usuario");
  });

  it("si el usuario esta editando, un cambio del servidor no pisa su edicion", () => {
    const { rerender } = render(<EditCase c={base} onSaved={() => {}} />);
    fireEvent.change(screen.getByLabelText("Nombre"), { target: { value: "Mi edicion" } });
    rerender(<EditCase c={{ ...base, caratula: "Otra caratula" }} onSaved={() => {}} />);
    expect((screen.getByLabelText("Nombre") as HTMLInputElement).value).toBe("Mi edicion");
  });

  it("guarda solo lo modificado y el aviso Guardado sobrevive a la recarga posterior", async () => {
    const fetchMock = stubPatch();
    const onSaved = vi.fn();
    const { rerender } = render(<EditCase c={base} onSaved={onSaved} />);
    fireEvent.click(screen.getByLabelText(/Expediente restringido/));
    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());

    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ is_restricted: true });
    rerender(<EditCase c={{ ...base, is_restricted: true }} onSaved={onSaved} />); // llega lo guardado
    expect(screen.getByText("Guardado.")).toBeTruthy();
    expect((screen.getByLabelText(/Expediente restringido/) as HTMLInputElement).checked).toBe(true);
  });
});
