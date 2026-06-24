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
          50: "#c8d6e5",
          100: "#4a5568",
          200: "#2d3748",
          300: "#1a2332",
          400: "#111827",
          500: "#0c1220",
          900: "#06090f",
        },
        cy: {
          DEFAULT: "#22d3ee",
          dim: "rgba(34,211,238,0.1)",
          border: "rgba(56,189,248,0.08)",
          active: "rgba(56,189,248,0.25)",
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
