// Starts the real backend for the end-to-end test: fake AI pipeline (no keys, no cost), a fresh data dir per run,
// serving the built frontend (npm run build) on http://127.0.0.1:8800.
import { spawn } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", ".."); // meetingone/
const python = process.platform === "win32" ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
const port = process.env.E2E_PORT || "8800";

const child = spawn(python, ["-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1", "--port", port], {
  cwd: root,
  stdio: "inherit",
  env: {
    ...process.env,
    DATA_DIR: mkdtempSync(path.join(tmpdir(), "meetingone-e2e-")),
    PIPELINE: "fake",
    FAKE_DELAY: "0.05",
    FAKE_FAIL: "",
    ALLOWED_ORIGINS: `http://127.0.0.1:${port},http://localhost:${port}`,
  },
});
for (const sig of ["SIGINT", "SIGTERM"]) process.on(sig, () => child.kill());
child.on("exit", (code) => process.exit(code ?? 0));
