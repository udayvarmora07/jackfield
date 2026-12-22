/* Paired browser navigation timing: page load to first Skills table row. */
"use strict";
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawn } = require("node:child_process");
const { chromium } = require(path.resolve(__dirname, "../tools/e2e_deps/node_modules/playwright"));

function args() {
  const out = { rounds: 7, roots: [] };
  const argv = process.argv.slice(2);
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === "--old") out.old = path.resolve(argv[++i]);
    else if (argv[i] === "--new") out.new = path.resolve(argv[++i]);
    else if (argv[i] === "--root") out.roots.push(path.resolve(argv[++i]));
    else if (argv[i] === "--rounds") out.rounds = Number(argv[++i]);
  }
  if (!out.old || !out.new || !out.roots.length) throw Error("usage: browser_bench.cjs --old T --new T --root R [--root R...] [--rounds N]");
  return out;
}

const SERVER = `
import os, sys, threading, time
from pathlib import Path
tree, root = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(tree))
os.environ["HOME"] = str(root / "home")
os.environ["SNECK_DATA"] = os.environ["JACKFIELD_DATA"] = os.environ["SKILLS_MANAGER_DATA"] = str(root / "data")
os.environ["XDG_DATA_HOME"] = str(root / "xdg")
os.environ["XDG_CONFIG_HOME"] = str(root / "xdg-config")
os.environ["CODEX_HOME"] = str(root / "home" / ".codex")
os.chdir(root / "cwd")
import skillsmgr
assert Path(skillsmgr.__file__).resolve().is_relative_to(tree.resolve()), (skillsmgr.__file__, tree)
from skillsmgr.store import Store
from skillsmgr.webapp import WebAppServer
store = Store(data_dir=str(root / "data"))
store.init_db()
store.resync()
server = WebAppServer(store, "127.0.0.1", 0)
threading.Thread(target=server.serve_forever, daemon=True).start()
print("PORT", server.port, flush=True)
while True:
    time.sleep(3600)
`;

function startServer(tree, root) {
  return new Promise((resolve, reject) => {
    const child = spawn("python3", ["-B", "-c", SERVER, tree, root], { stdio: ["ignore", "pipe", "pipe"] });
    let stdout = "";
    let stderr = "";
    const timer = setTimeout(() => reject(new Error("server start timeout: " + stderr)), 30000);
    child.stdout.on("data", (chunk) => {
      stdout += chunk.toString();
      const line = stdout.split("\n").find((entry) => entry.startsWith("PORT "));
      if (line) {
        clearTimeout(timer);
        resolve({ child, port: Number(line.slice(5).trim()) });
      }
    });
    child.stderr.on("data", (chunk) => { stderr += chunk.toString(); });
    child.on("exit", (code) => {
      clearTimeout(timer);
      reject(new Error(`server exited ${code}: ${stderr}`));
    });
  });
}

function cpuMs(pid) {
  try {
    const stat = fs.readFileSync(`/proc/${pid}/stat`, "utf8");
    const rest = stat.slice(stat.lastIndexOf(")") + 1).trim().split(/\s+/);
    return (Number(rest[11]) + Number(rest[12])) * 10;
  } catch {
    return null;
  }
}

async function main() {
  const opts = args();
  const executablePath = fs.existsSync("/usr/bin/google-chrome") ? "/usr/bin/google-chrome" : undefined;
  const browser = await chromium.launch({ headless: true, executablePath, args: ["--disable-gpu"] });
  let nonce = 0;
  try {
    const output = { old: opts.old, new: opts.new, rounds: opts.rounds, roots: {} };
    for (const root of opts.roots) {
      const rounds = [];
      for (let round = 0; round < opts.rounds; round += 1) {
        const order = round % 2 === 0 ? [["old", opts.old], ["new", opts.new]] : [["new", opts.new], ["old", opts.old]];
        const pair = {};
        for (const [side, tree] of order) {
          const { child, port } = await startServer(tree, root);
          const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
          await context.addInitScript(() => {
            try { localStorage.setItem("jackfield-first-table", "yes"); } catch { /* storage unavailable */ }
          });
          const page = await context.newPage();
          try {
            page.on("pageerror", (error) => console.error("pageerror", error.message));
            page.on("console", (message) => { if (message.type() === "error") console.error("console", message.text()); });
            const load = os.loadavg()[0];
            const before = cpuMs(child.pid);
            await page.goto(`http://127.0.0.1:${port}/?browserbench=${++nonce}#/skills`, { waitUntil: "commit", timeout: 60000 });
            const handle = await page.waitForFunction(() => {
              const row = document.querySelector(".jf-grid tbody tr");
              return row ? performance.now() : false;
            }, null, { timeout: 60000, polling: "raf" });
            const navMs = await handle.jsonValue();
            const after = cpuMs(child.pid);
            const rows = await page.locator(".jf-grid tbody tr").count();
            const first = (await page.locator(".jf-grid tbody tr").first().innerText()).trim().slice(0, 80);
            pair[side] = { nav_ms: Math.round(navMs * 100) / 100, server_cpu_ms: before === null || after === null ? null : after - before, rows, first, load: Math.round(load * 100) / 100 };
          } catch (error) {
            console.error("page URL", page.url(), "title", await page.title().catch(() => "?"));
            console.error((await page.locator("body").innerText().catch(() => "no body")).slice(0, 500));
            throw error;
          } finally {
            await context.close();
            child.kill("SIGKILL");
          }
        }
        rounds.push(pair);
      }
      let summaryForRoot = {};
      for (const key of ["nav_ms", "server_cpu_ms"]) {
        const oldValues = rounds.map((r) => r.old[key]).filter((v) => typeof v === "number");
        const newValues = rounds.map((r) => r.new[key]).filter((v) => typeof v === "number");
        const paired = rounds.filter((r) => typeof r.old[key] === "number" && typeof r.new[key] === "number")
          .map((r) => (r.new[key] - r.old[key]) / r.old[key] * 100);
        const sorted = [...paired].sort((a, b) => a - b);
        const pairedMedian = sorted.length ? (sorted.length % 2 ? sorted[(sorted.length - 1) / 2] : (sorted[sorted.length / 2 - 1] + sorted[sorted.length / 2]) / 2) : 0;
        summaryForRoot[key] = {
          old: summary(oldValues), new: summary(newValues),
          paired_change_pct: Math.round(pairedMedian * 10) / 10,
          changes_pct: paired.map((v) => Math.round(v * 10) / 10),
        };
      }
      const loads = rounds.flatMap((r) => [r.old.load, r.new.load]);
      summaryForRoot.load = Math.round(Math.max(...loads) * 100) / 100;
      summaryForRoot.load_min = Math.round(Math.min(...loads) * 100) / 100;
      summaryForRoot.consistent_rows = rounds.every((r) => r.old.rows === r.new.rows && r.old.first === r.new.first);
      output.roots[root] = { rounds, summary: summaryForRoot };
    }
    console.log(JSON.stringify(output, null, 2));
  } finally {
    await browser.close();
  }
}

main().catch((error) => { console.error(error); process.exit(1); });
