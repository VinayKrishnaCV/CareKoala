// Run with electron test/review-smoke.cjs. All IPC responses are local fixtures.
const { app, BrowserWindow, ipcMain } = require("electron");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");

app.setPath("userData", fs.mkdtempSync(path.join(os.tmpdir(), "ck-review-")));
app.disableHardwareAcceleration();
const pixel = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==";
const responses = {
  health: {},
  settings: { auto: { running: true, status: "Running" } },
  "domain-status": { message: "" },
  "pairing-status": {},
  "lockdown-demo": null,
  "list-sources": [{ id: "test", name: "Test screen" }],
  "capture-source": pixel,
  "choose-image": pixel,
  "ocr-image": { lines: [{ text: "sample" }] },
  analyze: {
    status: "no_clear_concern", concerns: [], category: "safe", level: "low",
    score: 1, windows: 1, contact_guardian: false, triggerMatches: 1,
  },
};
for (const channel of Object.keys(responses)) {
  ipcMain.handle("carekoala:" + channel, () =>
    channel === "lockdown-demo"
      ? {ok: false, error: "Fixture only"}
      : {ok: true, value: responses[channel] });
}

async function run() {
  const window = new BrowserWindow({
    show: false,
    width: 1160, height: 860,
    webPreferences: { preload: path.resolve(__dirname, "../preload.js") },
  });
  await window.loadFile(path.resolve(__dirname, "../renderer/index.html"));
  const evaluate = (script) => window.webContents.executeJavaScript(script);
  const click = (id) => evaluate(`document.getElementById("${id}").click()`);
  async function waitFor(condition) {
    for (let attempt = 0; attempt < 100; attempt++) {
      if (await evaluate(condition)) return;
      await new Promise((resolve) => setTimeout(resolve, 25));
    }
    assert.fail("Timed out waiting for " + condition);
  }
  const capture = async (name) => {
    if (!process.env.CK_UI_PREVIEW) return;
    await evaluate("Promise.all([...document.images].filter(i => i.src).map(i => i.decode()))");
    await new Promise((resolve) => setTimeout(resolve, 150));
    const image = await window.webContents.capturePage();
    fs.writeFileSync(path.join(process.env.CK_UI_PREVIEW, name + ".png"), image.toPNG());
  };
  const reload = async () => {
    await window.loadFile(path.resolve(__dirname, "../renderer/index.html"));
    await evaluate("Promise.all([initialSettings, initialPairing]).then(() => true)");
  };
  await waitFor('!$("real-stop").hidden');
  assert.ok(await evaluate('!$("guide").open'));
  responses.settings = { paired: true, guardianRsa: "test", auto: {running: false, status: "Stopped"} };
  await reload();
  assert.ok(await evaluate('!$("guide").open && !$("delivery-test").hidden'));
  assert.equal(await evaluate('document.querySelector("#delivery-test [data-go]").textContent'), "Go to overview");
  await click("guide-open");
  for (let i = 0; i < 3; i++) await click("guide-next");
  assert.ok(await evaluate('document.activeElement === $("guardian-test-send")'));
  await evaluate('$("lockdown-test").open = true');
  await click("lockdown-demo");
  await waitFor('document.querySelector("#lockdown-test .action-error").textContent === "Fixture only"');
  await waitFor('localStorage.getItem("carekoala-setup-v1") === "done"');
  await evaluate('localStorage.removeItem("carekoala-setup-v1")');
  responses.settings.paired = false;
  responses["pairing-status"] = { code: "sample" };
  await reload();
  assert.ok(await evaluate('!$("guide").open'));
  responses["pairing-status"] = { phase: "idle" };
  await reload();
  await waitFor('$("guide").open');
  await evaluate('document.documentElement.dataset.theme = "light"');
  await capture("welcome");
  await click("guide-next");
  await click("guide-back");
  assert.ok(await evaluate('$("guide-back").hidden'));
  await click("guide-skip");
  await waitFor('localStorage.getItem("carekoala-setup-v1") === "done"');
  await reload();
  assert.ok(await evaluate('!$("guide").open && !$("page-home").hidden'));
  await evaluate('document.documentElement.dataset.theme = "light"');
  await capture("overview");
  await evaluate('document.documentElement.dataset.theme = "dark"');
  await click("guide-open");
  await click("guide-next");
  await click("guide-next");
  await capture("alerts");
  window.setContentSize(900, 590);
  await waitFor('innerWidth <= 902');
  assert.ok(await evaluate('$("guide").scrollWidth === $("guide").clientWidth'));
  assert.ok(await evaluate('$("guide-next").getBoundingClientRect().bottom <= innerHeight'));
  await click("guide-next");
  assert.ok(await evaluate('!$("guide").open && !$("page-guardian").hidden && document.activeElement === $("pair-user-name")'));
  assert.ok(await evaluate('!state.sources.length && $("delivery-test").hidden'));
  for (const page of ["guardian", "home", "protection"]) {
    await evaluate(`changePage("${page}")`);
    assert.ok(await evaluate("document.documentElement.scrollWidth <= innerWidth"), page);
  }
  await evaluate('renderRealStatus({running:true, status:"Running"})');
  console.log("Setup, skip, replay and existing profile checks passed");
  await evaluate('renderRealStatus({running:true, status:"Screen unchanged", cycles:4, skippedOcr:3, lastOcrMs:2400, lastInferenceMs:800})');
  assert.match(await evaluate('$("real-progress").textContent'), /3 unchanged captures skipped.*2\.4 s.*0\.8 s/);
  assert.equal(await evaluate('state.sources.length'), 0);
  await evaluate('changePage("review")');
  await waitFor('!$("capture-button").disabled && state.sources.length === 1');
  responses["list-sources"].unshift({id: "second", name: "New window"});
  await click("refresh-sources");
  await waitFor('!state.loadingSources && $("source-select").selectedIndex === 1');
  responses["list-sources"].pop();
  await click("refresh-sources");
  await waitFor('!state.loadingSources && $("source-select").selectedIndex === -1');
  assert.ok(await evaluate('$("monitor-start").disabled && $("capture-button").disabled'));
  await evaluate('sourceSelect.selectedIndex = 0; sourceSelect.dispatchEvent(new Event("change"))');
  await click("capture-button");
  await waitFor('!$("ocr-button").disabled');
  await click("ocr-button");
  await waitFor('!$("analyze-button").disabled');
  await click("analyze-button");
  await waitFor('!$("guardian-dialog").hidden && $("busy").hidden');
  assert.match(await evaluate('$("analysis").textContent'), /Guardian check-in: Yes/);
  await click("guardian-dismiss");
  await evaluate(`const field = document.querySelector("#messages textarea");
    field.value = "   ";
    field.dispatchEvent(new Event("input"));`);
  assert.ok(await evaluate('$("analyze-button").disabled && !state.analysis'));
  await evaluate('field.value = "updated"; field.dispatchEvent(new Event("input"))');
  await click("analyze-button");
  await waitFor('!$("guardian-dialog").hidden');
  await click("guardian-dismiss");
  responses["choose-image"] = null;
  await click("upload-button");
  await waitFor('$("busy").hidden');
  assert.ok(await evaluate('state.analysis && !$("analyze-button").disabled'));
  responses["choose-image"] = pixel;
  await click("upload-button");
  await waitFor('$("busy").hidden && !$("messages").childElementCount');
  assert.ok(await evaluate('$("analyze-button").disabled && !state.analysis'));
  assert.ok(await evaluate('$("real-start").disabled'));
  await click("ocr-button");
  await waitFor('!$("analyze-button").disabled');
  await evaluate('document.querySelector("#messages button").click()');
  assert.ok(await evaluate('$("analyze-button").disabled'));
  responses["ocr-image"] = { lines: [] };
  await click("ocr-button");
  await waitFor('$("busy").hidden');
  assert.match(await evaluate('$("analysis").textContent'), /No readable text/);
  responses["ocr-image"] = { lines: [{ text: "periodic sample" }] };
  responses.analyze.triggerMatches = 0;
  await click("monitor-start");
  await waitFor('state.monitoring && !state.busy && !!state.analysis');
  assert.ok(await evaluate('document.querySelector("#messages textarea").disabled'));
  await click("monitor-stop");
  assert.ok(await evaluate('!document.querySelector("#messages textarea").disabled'));
  assert.ok(await evaluate('!$("analyze-button").disabled && $("real-start").disabled'));
  await evaluate('changePage("review"); $("review-details").open = false');
  responses["ocr-image"] = { lines: [{ text: "first" }, { text: "second" }, { text: "third" }] };
  responses.analyze = {
    status: "concern_detected", score: 7, category: "harassment", level: "alert",
    windows: 1, contact_guardian: true, triggerMatches: 0,
    concerns: [{ type: "harassment", explanation: "Check the source", evidence_ids: ["M2.1", "M2.2", "M3"] }],
  };
  await click("ocr-button");
  await waitFor('!state.busy && state.messages.length === 3');
  await click("analyze-button");
  await waitFor('!$("guardian-dialog").hidden && !state.busy');
  await click("guardian-dismiss");
  await evaluate('document.querySelector(".evidence").click()');
  assert.ok(await evaluate('$("review-details").open'));
  assert.equal(await evaluate('document.activeElement.value'), "second");
  assert.equal(await evaluate('document.querySelectorAll(".score-source").length'), 2);
  await evaluate('document.activeElement.dispatchEvent(new Event("input"))');
  assert.ok(await evaluate('!document.querySelector(".score-source, .evidence")'));
  console.log("Manual and periodic review checks passed");
}

app.whenReady().then(run).then(() => app.exit(0)).catch((error) => {
  console.error(error);
  app.exit(1);
});
