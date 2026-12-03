import { connection } from "next/server";
import { Newsreader, Public_Sans } from "next/font/google";
import "./globals.css";

export const metadata = { title: "ORBIT LEGAL" };

const serif = Newsreader({ subsets: ["latin"], variable: "--font-serif", display: "swap" });
const sans = Public_Sans({ subsets: ["latin"], variable: "--font-sans", display: "swap" });

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Render dinamico: el nonce de la CSP (proxy.ts) cambia en cada peticion y una pagina estatica no lo tendria.
  await connection();
  return (
    <html lang="es" className={`${serif.variable} ${sans.variable}`}>
      <body>{children}</body>
    </html>
  );
}
