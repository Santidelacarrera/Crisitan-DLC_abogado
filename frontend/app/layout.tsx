import { connection } from "next/server";
import "./globals.css";

export const metadata = { title: "ORBIT LEGAL" };

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Render dinamico: el nonce de la CSP (proxy.ts) cambia en cada peticion y una pagina estatica no lo tendria.
  await connection();
  return (
    <html lang="es">
      <body>{children}</body>
    </html>
  );
}
