import assert from "node:assert/strict";
import { access, readFile } from "node:fs/promises";
import test from "node:test";

const projectRoot = new URL("../", import.meta.url);

async function render() {
  const workerUrl = new URL("../dist/server/index.js", import.meta.url);
  workerUrl.searchParams.set("test", `${process.pid}-${Date.now()}`);
  const { default: worker } = await import(workerUrl.href);

  return worker.fetch(
    new Request("http://localhost/", { headers: { accept: "text/html" } }),
    { ASSETS: { fetch: async () => new Response("Not found", { status: 404 }) } },
    { waitUntil() {}, passThroughOnException() {} },
  );
}

test("server-renders the finished microclimate simulator", async () => {
  const response = await render();
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type") ?? "", /^text\/html\b/i);

  const html = await response.text();
  assert.match(html, /<html lang="zh-CN"/i);
  assert.match(html, /城市微气候动态沙盘/);
  assert.match(html, /URBAN MICROCLIMATE LAB/);
  assert.match(html, /交互代理运行中/);
  assert.match(html, /影响因素/);
  assert.match(html, /实时三维场/);
  assert.match(html, /温度响应/);
  assert.match(html, /SYNTHETIC · 非城市预报/);
  assert.match(html, /导入真实数据/);
  assert.match(html, /真实数据工作台/);
  assert.match(html, /框选模拟区域/);
  assert.match(html, /LOCAL GIS ADAPTER · NO UPLOAD/);
  assert.doesNotMatch(html, /codex-preview|react-loading-skeleton|Your site is taking shape/i);
});

test("keeps the simulator interactive and evidence-bounded", async () => {
  const [page, layout, packageJson] = await Promise.all([
    readFile(new URL("../app/page.tsx", import.meta.url), "utf8"),
    readFile(new URL("../app/layout.tsx", import.meta.url), "utf8"),
    readFile(new URL("../package.json", import.meta.url), "utf8"),
  ]);

  assert.match(page, /^"use client";/);
  assert.match(page, /requestAnimationFrame/);
  assert.match(page, /<canvas ref=\{sceneRef\}/);
  assert.match(page, /<canvas ref=\{chartRef\}/);
  assert.match(page, /type="range"/);
  assert.match(page, /午后街区/);
  assert.match(page, /强降雨脉冲/);
  assert.match(page, /雨后蒸发/);
  assert.match(page, /浏览器内确定性降阶代理/);
  assert.match(page, /非城市预报/);
  assert.match(page, /DataWorkbench/);
  const workbench = await readFile(new URL("../app/data-workbench.tsx", import.meta.url), "utf8");
  const adapter = await readFile(new URL("../app/geo-import.ts", import.meta.url), "utf8");
  assert.match(workbench, /onPointerDown=\{beginSelection\}/);
  assert.match(workbench, /microclimate-import-manifest\.json/);
  assert.match(workbench, /Raw files remain on this device/);
  assert.match(adapter, /import\("geotiff"\)/);
  assert.match(adapter, /crypto\.subtle\.digest\("SHA-256"/);
  assert.match(adapter, /图层 CRS 不一致/);
  assert.match(layout, /title:\s*"城市微气候动态沙盘/);
  assert.doesNotMatch(packageJson, /react-loading-skeleton|site-creator-vinext-starter/);
  assert.match(packageJson, /"geotiff": "3\.0\.5"/);

  await assert.rejects(access(new URL("../app/_sites-preview", import.meta.url)));
  await assert.rejects(access(new URL("public/_sites-preview", projectRoot)));
});
