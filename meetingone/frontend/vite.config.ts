/// <reference types="vitest" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

const port = Number(process.env.FRONTEND_PORT || 3000);
const backend = process.env.BACKEND_URL || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  server: {
    port,
    strictPort: true,
    fs: { allow: [path.resolve(__dirname, "..")] }, // mocks import ../data/samples
    // same origin for the browser: cookies and <audio src> work without CORS; localhost is a secure context (mic)
    proxy: { "/api": { target: backend, changeOrigin: false } },
  },
  preview: { port, proxy: { "/api": { target: backend } } },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"], // e2e/ is Playwright's
    globals: true,
    setupFiles: ["src/test/setup.ts"],
    css: false,
  },
});
