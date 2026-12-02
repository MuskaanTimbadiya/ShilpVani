import { spawn } from "node:child_process";
import { resolvePython } from "./run-backend.mjs";

const python = resolvePython();
const port = process.env.PORT || "8080";

const server = spawn(
  python,
  [
    "-m",
    "uvicorn",
    "backend.app.main:app",
    "--host",
    "0.0.0.0",
    "--port",
    port,
    "--proxy-headers",
  ],
  { stdio: "inherit" }
);

server.on("exit", (code) => process.exit(code ?? 0));
