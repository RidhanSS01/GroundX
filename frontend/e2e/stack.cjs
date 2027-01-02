// Starts an isolated GroundX stack for the end-to-end tests and tears it down again.
//
//  - a throwaway MongoDB database (gx_e2e_<id>), Qdrant collections (e2e_*) and Redis database (/5)
//  - a copy of the knowledge base, so the dev-only "mark reviewed" toggle never edits repo files
//  - the backend on its own port with LLM_MODE=fake (no network, no keys)
//  - the frontend, built into its own folder against that backend
//
// MongoDB, Redis and Qdrant must be running locally. Everything created here is removed afterwards.
const { spawn, spawnSync } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const HERE = __dirname;
const FRONTEND = path.resolve(HERE, "..");
const ROOT = path.resolve(FRONTEND, "..");
const PY = path.join(ROOT, "env", "bin", "python");
const STATE_FILE = path.join(HERE, ".state.json");

const API_PORT = Number(process.env.E2E_API_PORT ?? 8101);
const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 3101);

function run(cmd, args, opts) {
  const r = spawnSync(cmd, args, { encoding: "utf8", ...opts });
  if (r.status !== 0) throw new Error(`${cmd} ${args.join(" ")} failed (${r.status})\n${r.stdout}\n${r.stderr}`);
  return r.stdout;
}

async function waitFor(url, label, timeoutMs = 120_000) {
  const t0 = Date.now();
  for (;;) {
    try {
      const r = await fetch(url);
      if (r.status < 500) return;
    } catch {
      // not up yet
    }
    if (Date.now() - t0 > timeoutMs) throw new Error(`${label} did not come up at ${url}`);
    await new Promise((r) => setTimeout(r, 500));
  }
}

async function requireService(url, name) {
  try {
    await fetch(url);
  } catch {
    throw new Error(`${name} is not reachable at ${url}. Start MongoDB, Redis and Qdrant first (see docs/PROGRESS.md, Phase 9B: running the e2e tests).`);
  }
}

async function startStack() {
  const id = `${Date.now().toString(36)}${crypto.randomBytes(2).toString("hex")}`;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "gx-e2e-"));
  const kbDir = path.join(tmp, "kb");
  fs.cpSync(path.join(ROOT, "data", "kb"), kbDir, { recursive: true });

  const plans = fs.readFileSync(path.join(ROOT, "config", "plans.yaml"), "utf8")
    .replace(/guest_ip_daily_units:\s*\d+/, "guest_ip_daily_units: 100000")   // every test is one IP; the per-guest limits stay real
    .replace(/(login_per_email:\s*\{limit:\s*)\d+/, (_m, head) => `${head}1000`).replace(/(login_per_ip:\s*\{limit:\s*)\d+/, (_m, head) => `${head}1000`)   // tests sign the same users in again and again
    .replace(/(signup_per_ip:\s*\{limit:\s*)\d+/, (_m, head) => `${head}1000`);
  const plansPath = path.join(tmp, "plans.yaml");
  fs.writeFileSync(plansPath, plans);

  const api = `http://localhost:${API_PORT}`;
  const web = `http://localhost:${WEB_PORT}`;
  const env = {
    ...process.env,
    ENV: "dev", LLM_MODE: "fake", VOICE_MODE: "fake",
    MONGODB_DB_NAME: `gx_e2e_${id}`,
    QDRANT_COLLECTION: `e2e_kb_${id}`, ANCHOR_COLLECTION: `e2e_anchors_${id}`,
    REDIS_URL: "redis://localhost:6379/5",
    KB_DIR: kbDir, PLANS_CONFIG_PATH: plansPath,
    JWT_SECRET: crypto.randomBytes(48).toString("base64url"),
    CORS_ORIGINS: web, FRONTEND_URL: web, API_PUBLIC_URL: api, COOKIE_SECURE: "false",
    GITHUB_CLIENT_ID: "", GITHUB_CLIENT_SECRET: "",
    GROUNDX_ADMIN_EMAIL: "", GROUNDX_ADMIN_PASSWORD: "",
  };
  const mongo = (process.env.MONGODB_URI ?? "mongodb://localhost:27017").replace("mongodb://", "http://");
  await requireService("http://localhost:6333/healthz", "Qdrant");
  await requireService(mongo, "MongoDB").catch(() => {});   // Mongo answers HTTP with a 4xx banner; any answer means it is up

  const logs = path.join(tmp, "logs");
  fs.mkdirSync(logs);
  const state = { id, tmp, api, web, kbDir, db: env.MONGODB_DB_NAME, collection: env.QDRANT_COLLECTION, pids: [], logs, env: {
    MONGODB_DB_NAME: env.MONGODB_DB_NAME, QDRANT_COLLECTION: env.QDRANT_COLLECTION, ANCHOR_COLLECTION: env.ANCHOR_COLLECTION,
    REDIS_URL: env.REDIS_URL, KB_DIR: kbDir,
  } };
  fs.writeFileSync(STATE_FILE, JSON.stringify(state));   // so a crashed run can still be cleaned up

  try {
    console.log(`[e2e] ingesting the knowledge base into ${env.QDRANT_COLLECTION}…`);
    run(PY, ["scripts/ingest.py", "--no-notify"], { cwd: ROOT, env });
    run(PY, ["scripts/ingest_anchors.py"], { cwd: ROOT, env });
    state.seed = JSON.parse(run(PY, ["scripts/e2e_support.py", "seed", "--students", "10"], { cwd: ROOT, env }).trim().split("\n").pop());

    console.log(`[e2e] starting the API on :${API_PORT}`);
    const apiProc = spawn(path.join(ROOT, "env", "bin", "uvicorn"), ["app.main:app", "--app-dir", "backend", "--port", String(API_PORT), "--log-level", "warning"], {
      cwd: ROOT, env, stdio: ["ignore", fs.openSync(path.join(logs, "api.log"), "a"), fs.openSync(path.join(logs, "api.log"), "a")], detached: true,
    });
    state.pids.push(apiProc.pid);
    fs.writeFileSync(STATE_FILE, JSON.stringify(state));
    await waitFor(`${api}/health`, "the API");

    console.log("[e2e] building the frontend…");
    const webEnv = { ...process.env, NEXT_DIST_DIR: ".next-e2e", NEXT_PUBLIC_API_URL: api, API_INTERNAL_URL: api, NEXT_PUBLIC_SITE_URL: web };
    run("npx", ["next", "build"], { cwd: FRONTEND, env: webEnv });
    const webProc = spawn("npx", ["next", "start", "-p", String(WEB_PORT)], {
      cwd: FRONTEND, env: webEnv, stdio: ["ignore", fs.openSync(path.join(logs, "web.log"), "a"), fs.openSync(path.join(logs, "web.log"), "a")], detached: true,
    });
    state.pids.push(webProc.pid);
    fs.writeFileSync(STATE_FILE, JSON.stringify(state));
    await waitFor(`${web}/login`, "the web server");
  } catch (err) {
    await stopStack(state);
    throw err;
  }
  fs.writeFileSync(STATE_FILE, JSON.stringify(state));
  console.log(`[e2e] stack ready: ${web} -> ${api} (db ${state.db})`);
  return state;
}

function killTree(pid) {
  try {
    process.kill(-pid, "SIGTERM");   // the process group (npx spawns children)
  } catch {
    try { process.kill(pid, "SIGTERM"); } catch { /* already gone */ }
  }
}

async function stopStack(state = JSON.parse(fs.readFileSync(STATE_FILE, "utf8"))) {
  for (const pid of state.pids ?? []) killTree(pid);
  await new Promise((r) => setTimeout(r, 800));
  try {
    run(PY, ["scripts/e2e_support.py", "cleanup"], { cwd: ROOT, env: { ...process.env, ...state.env } });
  } catch (e) {
    console.warn(`[e2e] cleanup warning: ${String(e.message).split("\n")[0]}`);
  }
  if (process.env.E2E_KEEP_LOGS) console.log(`[e2e] logs kept in ${state.logs}`);
  else fs.rmSync(state.tmp, { recursive: true, force: true });
  fs.rmSync(path.join(FRONTEND, ".next-e2e"), { recursive: true, force: true });
  fs.rmSync(STATE_FILE, { force: true });
}

module.exports = { startStack, stopStack, STATE_FILE };

if (require.main === module && process.argv[2] === "cleanup") {
  // `node e2e/stack.cjs cleanup` removes a stack left behind by a crashed run.
  if (fs.existsSync(STATE_FILE)) stopStack().then(() => console.log("[e2e] cleaned up"));
  else console.log("[e2e] nothing to clean up");
}
