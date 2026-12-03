import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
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
  // Match a manual unpacked install. Chrome disables unpacked extensions
  // on reload when developer mode is off, even if DevTools loaded them.
  const manager = await browser.newPage();
  await manager.goto("chrome://extensions/");
  await manager.evaluate(async () => {
    await chrome.developerPrivate.updateProfileConfiguration({ inDeveloperMode: true });
  });
  await manager.close();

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

  const update = await popup.evaluate(() => chrome.runtime.sendNativeMessage(
    "fr.tubesave.chrome", { action: "check_update" },
  ));
  assert.equal(update.ok, true, JSON.stringify(update));
  const installedVersion = JSON.parse(readFileSync(path.join(extensionPath, "manifest.json"), "utf8")).version;
  assert.equal(update.currentVersion, installedVersion);
  if (update.available && process.env.GITHUB_REF_TYPE !== "tag") {
    await popup.click("#settings-toggle");
    await popup.waitForFunction((version) => {
      const button = document.querySelector("#check-update");
      return !button.disabled && button.textContent.includes(version);
    }, {}, update.latestVersion);
    await popup.select("#language", "en");
    await popup.waitForFunction(async () => {
      const { tubeSaveSettings } = await chrome.storage.local.get("tubeSaveSettings");
      return tubeSaveSettings?.language === "en";
    });
    await popup.click("#check-update");
    await popup.waitForFunction(() => {
      const button = document.querySelector("#check-update");
      return /(?:terminée|complete|réessayer|retry)/i.test(button.textContent);
    }, { timeout: 180000 });
    const result = await popup.$eval("#update-status", (status) => status.textContent);
    assert.match(result, /(?:installée|installed)/i, result);
    const manifestOnDisk = JSON.parse(readFileSync(path.join(extensionPath, "manifest.json"), "utf8"));
    assert.equal(manifestOnDisk.version, update.latestVersion);
    console.log(`Native installer wrote Chrome extension ${manifestOnDisk.version}.`);

    // Leave the popup in the foreground until Chrome restarts the extension.
    const reloadDeadline = Date.now() + 6000;
    while (!popup.isClosed() && Date.now() < reloadDeadline) {
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
    const deadline = Date.now() + 30000;
    let reloaded;
    let observation = "The extension did not reopen.";
    while (Date.now() < deadline) {
      const active = await browser.newPage();
      try {
        await active.goto(`chrome-extension://${extensionId}/popup.html`, { timeout: 5000 });
        const version = await active.evaluate(() => chrome.runtime.getManifest().version);
        observation = `Chrome reported extension version ${version}.`;
        if (version === update.latestVersion) {
          const state = await active.evaluate(async () => ({
            language: (await chrome.storage.local.get("tubeSaveSettings")).tubeSaveSettings?.language,
            update: await chrome.runtime.sendNativeMessage("fr.tubesave.chrome", { action: "check_update" }),
          }));
          assert.equal(state.language, "en", JSON.stringify(state));
          assert.equal(state.update.currentVersion, version, JSON.stringify(state));
          assert.equal(state.update.available, false, JSON.stringify(state));
          reloaded = version;
          break;
        }
      } catch (error) {
        if (error.code === "ERR_ASSERTION") throw error;
        observation = error.message;
      } finally {
        if (!active.isClosed()) {
          await active.close().catch((error) => {
            if (!/No target with given id|Session closed/i.test(error.message)) throw error;
          });
        }
      }
      await new Promise((resolve) => setTimeout(resolve, 750));
    }
    assert.equal(reloaded, update.latestVersion, observation);
    console.log(`In-extension Windows update verified: ${installedVersion} → ${reloaded}`);
  }
} finally {
  await browser.close();
}
