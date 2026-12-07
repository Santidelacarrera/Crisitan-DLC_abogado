"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { api, type Me } from "@/lib/api";

const MeContext = createContext<Me | null>(null);
export const useMe = () => useContext(MeContext)!;
export const can = (me: Me, permission: string) => me.permissions.includes(permission);

const NAV: { href: string; label: string; permission?: string }[] = [
  { href: "/", label: "Panel" },
  { href: "/cases", label: "Expedientes" },
  { href: "/clients", label: "Clientes" },
  { href: "/documents", label: "Documentos" },
  { href: "/calendar", label: "Calendario" },
  { href: "/judicial", label: "Judicial Intelligence", permission: "judicial:query" },
  { href: "/reconciliation", label: "Conciliación de gastos", permission: "cases:read" },
  { href: "/assistant", label: "ORBIT AI" },
  { href: "/users", label: "Usuarios y permisos", permission: "users:manage" },
  { href: "/audit", label: "Auditoria", permission: "audit:read" },
];

export default function Shell({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [unread, setUnread] = useState(0);
  const router = useRouter();
  const path = usePathname();
  const nav = useRef<HTMLElement>(null);

  useEffect(() => {
    api<Me>("/auth/me").then(setMe).catch(() => router.replace("/login"));
  }, [router]);

  useEffect(() => {
    if (!me) return;
    api<unknown[]>("/notifications").then((n) => setUnread(n.length)).catch(() => setUnread(0));
  }, [me, path]);

  // En pantallas angostas el menu es una fila con desplazamiento horizontal: la seccion activa puede quedar fuera de vista.
  useEffect(() => {
    const bar = nav.current;
    const current = bar?.querySelector<HTMLElement>('[aria-current="page"]');
    if (bar && current) bar.scrollLeft = current.offsetLeft - (bar.clientWidth - current.clientWidth) / 2;
  }, [path, me]);

  if (!me) return <div className="p-8 text-sm text-slate-500">Cargando...</div>;

  const logout = async () => {
    await api("/auth/logout", { method: "POST" });
    router.replace("/login");
  };

  return (
    <MeContext.Provider value={me}>
      <div className="flex min-h-screen flex-col md:flex-row">
        <aside className="w-full shrink-0 bg-brand p-3 text-white md:w-44 lg:w-56 lg:p-4">
          <div className="mb-3 text-lg md:mb-6 font-semibold tracking-wide">ORBIT LEGAL</div>
          <nav ref={nav} className="relative flex gap-1 overflow-x-auto md:block md:space-y-1">
            {NAV.filter((n) => !n.permission || can(me, n.permission)).map((n) => {
              const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
              return (
                <Link
                  key={n.href}
                  href={n.href}
                  aria-current={active ? "page" : undefined}
                  className={`block shrink-0 whitespace-nowrap px-3 py-2 text-sm md:border-l-2 ${active ? "border-brand font-medium text-brand" : "border-transparent text-slate-700 hover:text-ink"}`}
                >
                  {n.label}
                </Link>
              );
            })}
          </nav>
          <div className="mt-3 border-t border-slate-300 pt-3 text-xs md:mt-8 md:pt-4">
            <div className="font-medium">{me.full_name}</div>
            <div className="text-slate-600">{me.roles.join(", ")}</div>
            <Link href="/notifications" className="mt-2 block text-slate-700 underline underline-offset-2 hover:text-ink">
              Notificaciones{unread > 0 && ` (${unread})`}
            </Link>
            <Link href="/profile" className="block text-slate-700 underline underline-offset-2 hover:text-ink">Mi cuenta</Link>
            <button onClick={logout} className="mt-2 text-slate-700 underline underline-offset-2 hover:text-ink">
              Salir
            </button>
          </div>
        </aside>
        <main className="min-w-0 flex-1 p-4 lg:p-6">{children}</main>
      </div>
    </MeContext.Provider>
  );
}
