import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";

/** Resolve project Python executable, preferring local .venv if created. */
export function resolvePython() {
  const venvPython = path.resolve("backend/.venv/bin/python");
  if (existsSync(venvPython)) {
    return venvPython;
  }
  const rootVenvPython = path.resolve(".venv/bin/python");
  if (existsSync(rootVenvPython)) {
    return rootVenvPython;
  }
  return "python3";
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const python = resolvePython();
  const child = spawn(python, process.argv.slice(2), { stdio: "inherit" });
  child.on("exit", (code) => process.exit(code ?? 1));
}
