#!/usr/bin/env node
"use strict";

const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const pkgRoot = path.resolve(__dirname, "..");
const args = process.argv.slice(2);

function hasCmd(cmd) {
  const probe = process.platform === "win32" ? "where" : "which";
  const res = spawnSync(probe, [cmd], { stdio: "ignore", shell: false });
  return res.status === 0;
}

function run(cmd, cmdArgs, extraEnv = {}) {
  const res = spawnSync(cmd, cmdArgs, {
    stdio: "inherit",
    shell: false,
    env: { ...process.env, ...extraEnv },
  });
  if (res.error) {
    console.error(`[monoshell] Failed to launch ${cmd}: ${res.error.message}`);
    process.exit(1);
  }
  process.exit(res.status === null ? 1 : res.status);
}

// 1. Prefer uvx (fast isolated execution directly from the npx-fetched package root)
if (hasCmd("uvx")) {
  run("uvx", ["--from", pkgRoot, "monoshell", ...args]);
}

// 2. Fallback to uv run
if (hasCmd("uv")) {
  run("uv", ["run", "--project", pkgRoot, "monoshell", ...args]);
}

// 3. Fallback to Python venv under ~/.monoshell/npx-venv
const pythonCmd = hasCmd("python") ? "python" : hasCmd("python3") ? "python3" : null;
if (!pythonCmd) {
  console.error(
    "[monoshell] Requires Python 3.10+ (or uv). Install uv: https://docs.astral.sh/uv/"
  );
  process.exit(1);
}

const venvDir = path.join(os.homedir(), ".monoshell", "npx-venv");
const venvBin =
  process.platform === "win32"
    ? path.join(venvDir, "Scripts", "monoshell.exe")
    : path.join(venvDir, "bin", "monoshell");

if (!fs.existsSync(venvBin)) {
  console.error("[monoshell] Preparing isolated Python environment (first run only)...");
  fs.mkdirSync(path.dirname(venvDir), { recursive: true });
  const venvCreate = spawnSync(pythonCmd, ["-m", "venv", venvDir], {
    stdio: "inherit",
    shell: false,
  });
  if (venvCreate.status !== 0) {
    process.exit(venvCreate.status || 1);
  }
  const pipBin =
    process.platform === "win32"
      ? path.join(venvDir, "Scripts", "pip.exe")
      : path.join(venvDir, "bin", "pip");
  const pipInstall = spawnSync(pipBin, ["install", "-q", pkgRoot], {
    stdio: "inherit",
    shell: false,
  });
  if (pipInstall.status !== 0) {
    process.exit(pipInstall.status || 1);
  }
}

run(venvBin, args);
