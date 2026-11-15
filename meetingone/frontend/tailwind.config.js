/** Tokens come from prototype/meetingone-v2.html :root (src/styles/tokens.css). */
/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  corePlugins: { preflight: false }, // the prototype's own reset is in prototype.css
  theme: {
    extend: {
      colors: {
        canvas: "var(--bg-canvas)",
        surface: "var(--bg-surface)",
        sunken: "var(--bg-sunken)",
        subtle: "var(--bg-subtle)",
        line: { DEFAULT: "var(--border-default)", subtle: "var(--border-subtle)" },
        ink: { 900: "var(--ink-900)", 700: "var(--ink-700)", 600: "var(--ink-600)", 400: "var(--ink-400)" },
        rec: { DEFAULT: "var(--rec)", strong: "var(--rec-strong)", tint: "var(--rec-tint)" },
        highlight: { DEFAULT: "var(--highlight)", soft: "var(--highlight-soft)" },
        info: { DEFAULT: "var(--info)", tint: "var(--info-tint)" },
        warning: { DEFAULT: "var(--warning)", tint: "var(--warning-tint)", line: "var(--warning-line)" },
        danger: { DEFAULT: "var(--danger)", tint: "var(--danger-tint)" },
        success: { DEFAULT: "var(--success)", tint: "var(--success-tint)" },
      },
      fontFamily: {
        ui: "var(--font-ui)",
        display: "var(--font-display)",
        mono: "var(--font-mono)",
      },
    },
  },
  plugins: [],
};
