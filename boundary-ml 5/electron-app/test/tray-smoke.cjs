const { app, BrowserWindow, desktopCapturer, nativeImage, ipcMain } = require("electron");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { once } = require("node:events");
const { Settings } = require("../settings");
const { AutoMode, screenDigest } = require("../auto-mode");

const temp = fs.mkdtempSync(path.join(os.tmpdir(), "ck-tray-"));
app.setPath("appData", temp);
app.setPath("userData", temp);
app.disableHardwareAcceleration();
delete process.env.CAREKOALA_SMOKE_EXIT_MS;
const deadline = setTimeout(() => finish(Error("Tray startup timed out")), 30000);
function finish(error) {
  clearTimeout(deadline);
  if (error) console.error(error.stack);
  app.exit(error ? 1 : 0);
}

function sample(width, height) {
  const pixels = Buffer.alloc(width * height * 4, 255);
  for (let row = 16; row + 12 <= height; row += 32) {
    for (let x = 20; x < width - 40; x += 11) {
      for (let i = 0; i < 12; i++) {
        const offset = ((row + i) * width + x) * 4;
        pixels.writeUInt32LE(0xff253441, offset);
        pixels.writeUInt32LE(0xff253441, offset + 4);
      }
    }
  }
  const make = () => nativeImage.createFromBitmap(Buffer.from(pixels), { width, height });
  const first = make();
  pixels.writeUInt32LE(0xff000000, pixels.length - 4);
  return [first, make()];
}

function measure(first) {
  const pixels = first.toBitmap();
  const size = first.getSize();
  const png = [], raw = [];
  for (let i = 0; i < 25; i++) {
    for (const encode of [i % 2 === 0, i % 2 !== 0]) {
      const next = nativeImage.createFromBitmap(pixels, size);
      const t = performance.now();
      screenDigest([encode ? next.toPNG() : next]);
      if (i > 4) (encode ? png : raw).push(performance.now() - t);
    }
  }
  const median = (a) => {
    a.sort((x, y) => x - y);
    return Number(((a[9] + a[10]) / 2).toFixed(2));
  };
  return { pngMs: median(png), bitmapMs: median(raw) };
}

function memory() {
  const metrics = app.getAppMetrics();
  return {
    renderers: metrics.filter((p) => p.type === "Tab").length,
    workingSetMiB: Math.round(metrics.reduce((sum, p) => sum + p.memory.workingSetSize, 0) / 1024),
  };
}

let calls = 0, reads = 0, checks = 0;
let screens;
Settings.prototype.load = async function () {
  this.data = { verified: true, resumeReal: true, guardianRsa: {}, triggers: [] };
};
Settings.prototype.public = () => ({ paired: true, resumeReal: true });
Settings.prototype.setResume = async function (enabled) { this.data.resumeReal = enabled; };
desktopCapturer.getSources = async () => {
  const index = ++calls >= 3 ? 1 : 0;
  return [{ thumbnail: screens[index] }];
};
const start = AutoMode.prototype.start;
AutoMode.prototype.start = function () {
  const mode = this;
  const forbidden = () => { throw Error("Unexpected external action"); };
  Object.assign(mode.ops, {
    ocrScreens: async () => [{ lines: [{ text: "sample " + ++reads }] }],
    decide: async () => { checks++; return false; },
    alert: forbidden,
    lockdown: forbidden,
  });
  mode.waitForChange = async () => {
    if (calls >= 4) mode.stop();
  };
  start.call(mode);
  mode.pending.then(async () => {
    assert.equal(mode.error, null);
    assert.deepEqual([calls, reads, checks], [4, 2, 2]);
    assert.equal(BrowserWindow.getAllWindows().length, 0);
    const tray = memory();
    assert.equal(tray.renderers, 0);
    const created = once(app, "browser-window-created");
    app.emit("second-instance");
    const [, win] = await created;
    win.hide();
    await once(win.webContents, "did-finish-load");
    const cycles = await win.webContents.executeJavaScript("window.carekoala.settings().then(s => s.auto.cycles)");
    assert.equal(cycles, 4);
    const dashboard = memory();
    assert.ok(dashboard.renderers > 0);
    console.log(JSON.stringify({ tray, dashboard, synthetic1080p: measure(screens[0]) }));
    finish();
  }).catch(finish);
};

app.whenReady().then(() => {
  screens = sample(1920, 1080);
  assert.notEqual(screenDigest([screens[0]]), screenDigest([screens[1]]));
  require("../main");
  ipcMain.removeHandler("carekoala:health");
  ipcMain.handle("carekoala:health", () => ({ ok: true, value: {} }));
}).catch(finish);
