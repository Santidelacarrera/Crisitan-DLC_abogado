const backend = process.env.BACKEND_URL ?? "http://localhost:8000";

// La API ya envia estas cabeceras; las paginas las necesitan igual para que nadie pueda enmarcar la aplicacion (clickjacking).
// La CSP la pone proxy.ts, porque lleva un nonce distinto en cada peticion.
const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "no-referrer" },
];

export default {
  poweredByHeader: false,
  async headers() {
    // /api queda fuera: la API pone las suyas y un X-Frame-Options duplicado algunos navegadores lo ignoran.
    return [{ source: "/((?!api/).*)", headers: securityHeaders }];
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
};
