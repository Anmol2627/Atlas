// Real integration smoke test, using an isolated Git fixture and Redis queue.
import { chromium, expect } from "@playwright/test";
import { spawn, execFileSync } from "node:child_process";
import { randomBytes, createHash } from "node:crypto";
import { mkdtempSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { setTimeout as wait } from "node:timers/promises";
import { createServer } from "node:net";
const cwd = resolve("../..");
const dir = mkdtempSync(resolve(cwd, "data", "browser-"));
const git = (...args) =>
  execFileSync(
    "git",
    [
      "-c",
      "user.name=Atlas fixture",
      "-c",
      "user.email=fixture@example.invalid",
      "-c",
      "commit.gpgSign=false",
      "-c",
      "core.hooksPath=NUL",
      ...args,
    ],
    { cwd: dir },
  );
git("init");
writeFileSync(
  resolve(dir, "core.py"),
  "def cost(price):\n    return price * 2\n",
);
writeFileSync(
  resolve(dir, "ui.py"),
  "from core import cost\ndef total(): return cost(3)\n",
);
git("add", "core.py", "ui.py");
git("commit", "-m", "Add disposable source fixture");
const key = randomBytes(32).toString("hex");
const hash = createHash("sha256").update(key).digest("hex");
const env = {
  ...process.env,
  ATLAS_GRANTS: JSON.stringify({ [hash]: { fixture: "admin" } }),
  ATLAS_REPOS: JSON.stringify({ fixture: dir }),
  ATLAS_DASHBOARD_ADMIN: "",
  ATLAS_ALLOW_GENERATION: "false",
  HF_HUB_OFFLINE: "1",
  ATLAS_CACHE_SECRET: randomBytes(32).toString("hex"),
  ATLAS_QUEUE: "dashboard-" + randomBytes(16).toString("hex"),
};
const server = createServer();
await new Promise((res) => server.listen(0, "127.0.0.1", res));
const { port } = server.address();
await new Promise((res) => server.close(res));
const base = "http://127.0.0.1:" + port;
const python = resolve(
  cwd,
  ".venv",
  process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
);
const proc = spawn(
  python,
  [
    "-m",
    "uvicorn",
    "atlas.api.http:create_app",
    "--factory",
    "--env-file",
    ".env",
    "--port",
    String(port),
    "--host",
    "127.0.0.1",
    "--log-level",
    "warning",
  ],
  { cwd, env, windowsHide: true, stdio: "inherit" },
);
let browser;
try {
  for (let i = 0; i < 120; i++) {
    if (proc.exitCode !== null) throw Error("API failed to start");
    if ((await fetch(base + "/health").catch(() => null))?.ok) break;
    await wait(1000);
  }
  const channel = process.env.ATLAS_TEST_BROWSER || "chrome";
  if (!["chrome", "msedge"].includes(channel)) throw Error("Unknown browser");
  browser = await chromium.launch({ channel, headless: true });
  const page = await browser.newPage({
    viewport: { width: 1440, height: 950 },
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const button = (name) => page.getByRole("button", { name, exact: true });
  const go = async (name) =>
    page.getByRole("link", { name, exact: true }).click();
  const photo = (name) =>
    page.screenshot({
      path: resolve(cwd, "data", name + ".png"),
      fullPage: true,
    });
  await page.goto(base);
  await page.evaluate(() => document.fonts.ready);
  await expect(page.getByText("System online")).toBeVisible({ timeout: 30000 });
  await photo("atlas-wide");
  await page.setViewportSize({ width: 390, height: 844 });
  await photo("atlas-mobile");
  await expect(
    page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).resolves.toBe(true);
  await page.setViewportSize({ width: 1440, height: 950 });
  await button("Connect workspace").click();
  await page.getByLabel("Atlas API key").fill(key);
  await page.getByRole("dialog").getByText("Connect", { exact: true }).click();
  await expect(page.getByText("Connected", { exact: true })).toBeVisible();
  await go("Repositories");
  await button("Start indexing").click();
  await expect(page.getByText(/Waiting for RQ/)).toBeVisible({
    timeout: 15000,
  });
  console.log("Queued disposable job");
  execFileSync(
    python,
    [
      "-c",
      `from dotenv import load_dotenv;load_dotenv('.env');from atlas.sync.jobs import queue;from rq import SimpleWorker;from rq.serializers import JSONSerializer;q=queue();SimpleWorker([q],connection=q.connection,serializer=JSONSerializer).work(burst=True,logging_level='CRITICAL')`,
    ],
    { cwd, env, windowsHide: true, timeout: 180000 },
  );
  await expect(button("Update index")).toBeEnabled({ timeout: 20000 });
  const headers = { "X-API-Key": key };
  const data = { query: "cost", mode: "exact" };
  const search = base + "/v1/repositories/fixture/search";
  const first = await page.request.post(search, { headers, data });
  const repeat = await page.request.post(search, { headers, data });
  expect(first.status()).toBe(200);
  expect(repeat.status()).toBe(200);
  expect(await repeat.json()).toEqual(await first.json());
  expect(first.headers()["x-request-id"]).toMatch(/^[a-f0-9]{32}$/);
  expect(first.headers()["x-request-id"]).not.toBe(
    repeat.headers()["x-request-id"],
  );
  const denied = await page.request.post(search.replace("fixture", "private"), {
    headers,
    data,
  });
  expect(denied.status()).toBe(403);
  const metrics = await (await page.request.get(base + "/metrics")).text();
  expect(metrics).toContain('atlas_cache_total{outcome="hit"}');
  expect(metrics).not.toContain(key);
  await go("Overview");
  await photo("atlas-connected");
  await go("Code Search");
  await page.getByLabel("Search query").fill("cost");
  await button("Search").click();
  await expect(page.locator(".viewer").first()).toBeVisible({ timeout: 60000 });
  await go("AI Assistant");
  await page.getByLabel("Repository question").fill("Who calls cost?");
  await button("Ask question").click();
  await page
    .getByRole("button", { name: /^\[1\]/ })
    .first()
    .click({ timeout: 50000 });
  await expect(page.locator(".viewer")).toBeVisible();
  await go("Knowledge Graph");
  await expect(page.locator(".react-flow__edge").first()).toBeVisible({
    timeout: 20000,
  });
  await page.getByLabel("File, symbol or UID").fill("cost");
  await page
    .getByRole("combobox", { name: "Relationship", exact: true })
    .selectOption("callers");
  await button("Explore").click();
  await expect(page.getByText("total", { exact: true })).toBeVisible();
  await wait(350);
  await page.getByText("total", { exact: true }).click();
  await expect(page.locator(".viewer")).toBeVisible();
  await photo("atlas-graph");
  await go("Benchmarks");
  await expect(
    page.getByText("Atlas v1 \u00b7 File localization"),
  ).toBeVisible();
  await expect(page.getByText("Held-out retrieval")).toBeVisible();
  await go("MCP & API");
  await expect(page.getByText("get_call_graph")).toBeVisible();
  await go("Repositories");
  await button("Delete fixture").click();
  await page.getByLabel("Type fixture to confirm").fill("fixture");
  await button("Delete index permanently").click();
  await expect(button("Start indexing")).toBeVisible({ timeout: 20000 });
  const removed = await page.request.post(search, { headers, data });
  expect(removed.status()).toBe(404);
  expect(errors).toEqual([]);
  console.log(
    "Verified all seven pages, index, search, query, graph, deletion and mobile width",
  );
} finally {
  await browser?.close();
  if (proc.exitCode === null) {
    const h = { "X-API-Key": key };
    const status = await fetch(base + "/v1/repositories/fixture/status", {
      headers: h,
    }).catch(() => null);
    if (status?.ok && (await status.json()).commit)
      await fetch(base + "/v1/repositories/fixture", {
        method: "DELETE",
        headers: { ...h, "X-Confirm-Repository": "fixture" },
      });
    proc.kill();
  }
}
