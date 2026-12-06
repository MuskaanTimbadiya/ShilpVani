import type { Config } from "tailwindcss";
import containerQueries from "@tailwindcss/container-queries";

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        surface: {
          canvas: "var(--surface-canvas)",
          panel: "var(--surface-panel)",
          elevated: "var(--surface-elevated)",
          inset: "var(--surface-inset)",
          overlay: "var(--surface-overlay)",
        },
        border: {
          subtle: "var(--border-subtle)",
          strong: "var(--border-strong)",
          focus: "var(--border-focus)",
        },
        ink: {
          primary: "var(--text-primary)",
          secondary: "var(--text-secondary)",
          muted: "var(--text-muted)",
          inverse: "var(--text-inverse)",
        },
        voice: {
          live: "var(--voice-live)",
          ai: "var(--voice-ai)",
        },
        status: {
          success: "var(--status-success)",
          warning: "var(--status-warning)",
          danger: "var(--status-danger)",
          neutral: "var(--status-neutral)",
        },
        corbel: {
          sky: "var(--cb-sky)",
          mint: "var(--cb-mint)",
          lemon: "var(--cb-lemon)",
          coral: "var(--cb-coral)",
          ocean: "var(--cb-ocean)",
          pill: "var(--cb-pill)",
          onPill: "var(--cb-on-pill)",
        },
      },
      fontFamily: {
        sans: [
          "Urbanist",
          "Inter",
          "Noto Sans Devanagari",
          "-apple-system",
          "BlinkMacSystemFont",
          "sans-serif",
        ],
        mono: [
          "JetBrains Mono",
          "IBM Plex Mono",
          "ui-monospace",
          "monospace",
        ],
      },
      borderRadius: {
        badge: "999px",
        control: "14px",
        card: "22px",
        modal: "28px",
      },
    },
  },
  plugins: [containerQueries],
};

export default config;
