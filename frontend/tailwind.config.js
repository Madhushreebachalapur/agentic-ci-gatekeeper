/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ide: {
          bg: "#0f1117",
          surface: "#151821",
          panel: "#191d27",
          elevated: "#1f2430",
          border: "#272d3b",
          borderStrong: "#343c4e",
          accent: "#3b82f6",
          accentMuted: "#1d4ed8",
          text: "#e2e8f0",
          muted: "#94a3b8",
          subtle: "#64748b",
        },
      },
      fontFamily: {
        sans: [
          "Inter",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
        mono: [
          "JetBrains Mono",
          "Fira Code",
          "Cascadia Code",
          "Consolas",
          "monospace",
        ],
      },
    },
  },
  plugins: [],
};

