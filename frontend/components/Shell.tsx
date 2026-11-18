"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState } from "react";
import { api, type Me } from "@/lib/api";

const MeContext = createContext<Me | null>(null);
export const useMe = () => useContext(MeContext)!;
export const can = (me: Me, permission: string) => me.permissions.includes(permission);

const NAV = [
  { href: "/", label: "Panel" },
  { href: "/cases", label: "Expedientes" },
  { href: "/clients", label: "Clientes" },
  { href: "/documents", label: "Documentos" },
  { href: "/calendar", label: "Calendario" },
  { href: "/assistant", label: "ORBIT AI" },
];

export default function Shell({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const router = useRouter();
  const path = usePathname();

  useEffect(() => {
    api<Me>("/auth/me").then(setMe).catch(() => router.replace("/login"));
  }, [router]);

  if (!me) return <div className="p-8 text-sm text-slate-500">Cargando...</div>;

  const logout = async () => {
    await api("/auth/logout", { method: "POST" });
    router.replace("/login");
  };

  return (
    <MeContext.Provider value={me}>
      <div className="flex min-h-screen">
        <aside className="w-56 shrink-0 bg-brand p-4 text-white">
          <div className="mb-6 text-lg font-semibold tracking-wide">ORBIT LEGAL</div>
          <nav className="space-y-1">
            {NAV.map((n) => {
              const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
              return (
                <Link
                  key={n.href}
                  href={n.href}
                  className={`block rounded px-3 py-2 text-sm ${active ? "bg-white/20" : "hover:bg-white/10"}`}
                >
                  {n.label}
                </Link>
              );
            })}
          </nav>
          <div className="mt-8 border-t border-white/20 pt-4 text-xs">
            <div className="font-medium">{me.full_name}</div>
            <div className="opacity-70">{me.roles.join(", ")}</div>
            <button onClick={logout} className="mt-2 underline opacity-80 hover:opacity-100">
              Salir
            </button>
          </div>
        </aside>
        <main className="min-w-0 flex-1 p-6">{children}</main>
      </div>
    </MeContext.Provider>
  );
}
