import type { Config } from "tailwindcss";

// Paleta de libro de causas: papel gris-verde, tinta casi negra y un solo color de sello.
// Se sobreescribe slate para que las pantallas existentes tomen el papel sin reescribirlas una a una.
export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#1c2421",
        brand: "#2c5a5f",
        oxblood: "#7b2d2a",
        slate: {
          50: "#eef1ec",
          100: "#e3e7e0",
          200: "#d2d8cf",
          300: "#bcc4ba",
          400: "#97a196",
          500: "#6f7b72",
          600: "#55605a",
          700: "#3f4a44",
          800: "#2c3530",
          900: "#1c2421",
        },
      },
      fontFamily: {
        serif: ["var(--font-serif)", "Georgia", "serif"],
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
      },
    },
  },
} satisfies Config;
