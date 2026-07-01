/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        display: ["Outfit", "sans-serif"],
        mono: ["JetBrains Mono", "monospace"],
      },
      colors: {
        ink: {
          50: "#e2e8f0",
          100: "#94a3b8",
          200: "#64748b",
          300: "#1e293b",
          400: "#162032",
          500: "#101828",
          900: "#0b1120",
        },
        cy: {
          DEFAULT: "#22d3ee",
          dim: "rgba(34,211,238,0.08)",
          border: "rgba(148,163,184,0.15)",
          active: "rgba(56,189,248,0.35)",
        },
      },
      borderRadius: {
        none: "0",
        sm: "2px",
        DEFAULT: "3px",
      },
    },
  },
  plugins: [],
};
