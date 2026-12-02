import { spawn } from "node:child_process";
import { resolvePython } from "./run-backend.mjs";

const python = resolvePython();
const port = process.env.PORT || "8080";

const backend = spawn(
  python,
  ["-m", "uvicorn", "backend.app.main:app", "--reload", "--port", port],
  { stdio: "inherit" }
);

const frontend = spawn("npm", ["--prefix", "frontend", "run", "dev"], {
  stdio: "inherit",
});

function shutdown(signal) {
  backend.kill(signal);
  frontend.kill(signal);
}

process.on("SIGINT", () => shutdown("SIGINT"));
process.on("SIGTERM", () => shutdown("SIGTERM"));

backend.on("exit", (code) => {
  frontend.kill("SIGTERM");
  process.exit(code ?? 0);
});

frontend.on("exit", (code) => {
  backend.kill("SIGTERM");
  process.exit(code ?? 0);
});
