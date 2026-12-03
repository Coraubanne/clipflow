import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import path from "node:path";
import puppeteer from "puppeteer-core";

const executablePath = [process.env.ProgramFiles, process.env["ProgramFiles(x86)"]]
  .filter(Boolean)
  .map((root) => path.join(root, "Google", "Chrome", "Application", "chrome.exe"))
  .find(existsSync);
assert.ok(executablePath, "Chrome is missing on the Windows runner");

const browser = await puppeteer.launch({
  executablePath,
  headless: true,
  pipe: true,
  enableExtensions: true,
  args: ["--enable-unsafe-extension-debugging"],
});
try {
  const extensionPath = path.join(process.env.LOCALAPPDATA, "ClipFlow", "Program", "Chrome");
  const extensionId = await browser.installExtension(extensionPath);
  const popup = await browser.newPage();
  await popup.goto(`chrome-extension://${extensionId}/popup.html`);
  await popup.waitForFunction(() => !document.querySelector('#destination option[value="premiere"]'));
  const response = await popup.evaluate(() => chrome.runtime.sendNativeMessage(
    "fr.tubesave.chrome", { action: "ping" },
  ));
  assert.equal(response.ok, true);
  console.log("The installed ClipFlow extension reached its native host from Chrome.");
} finally {
  await browser.close();
}
