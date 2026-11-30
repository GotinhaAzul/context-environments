#!/usr/bin/env node
"use strict";

const fs = require("node:fs");
const path = require("node:path");

process.env.PLAYWRIGHT_BROWSERS_PATH =
  process.env.PLAYWRIGHT_BROWSERS_PATH || "/opt/ce-browser/browsers";

const { chromium } = require("/opt/ce-browser/node_modules/playwright");

async function main() {
  const [url, output = "/root/screenshots/page.png", width = "1440", height = "900"] =
    process.argv.slice(2);

  if (!url) {
    console.error("uso: screenshot.cjs URL [saida.png] [largura] [altura]");
    process.exit(2);
  }

  const out = path.resolve(output);
  fs.mkdirSync(path.dirname(out), { recursive: true });

  const browser = await chromium.launch({
    headless: true,
    args: ["--no-sandbox"],
  });
  const errors = [];

  try {
    const page = await browser.newPage({
      viewport: { width: Number(width), height: Number(height) },
    });
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(message.text());
    });
    page.on("pageerror", (error) => errors.push(String(error)));

    await page.goto(url, { waitUntil: "domcontentloaded", timeout: 30000 });
    await page.waitForTimeout(1000);
    await page.screenshot({ path: out, fullPage: true });
    console.log(`screenshot: ${out}`);
  } finally {
    await browser.close();
  }

  if (errors.length > 0) {
    console.error("console errors:");
    for (const error of errors) console.error(`- ${error}`);
    process.exitCode = 2;
  }
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
