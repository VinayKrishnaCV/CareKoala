const { screenRequests, merge, protectPipe } = require("./pipeline");
const { mockMode, endpoint, validateResult, requireModel, localEndpoint } = require("./analysis-mode");
const MOCK_MODE = mockMode(process.argv);
protectPipe(process.stdout);
protectPipe(process.stderr);
const {
  app,
  BrowserWindow,
  desktopCapturer,
  dialog,
  ipcMain,
  Tray,
  Menu,
  nativeImage,
  Notification,
  powerMonitor,
} = require("electron");
const { spawn } = require("node:child_process");
const fs = require("node:fs/promises");
const path = require("node:path");
const { pipeline } = require("node:stream/promises");
const { encodeFrames, parseFrames } = require("./ocr-frames");
const crypto = require("node:crypto");
const { authorize, ManualAlert } = require("./ipc-policy");
const manualAlert = new ManualAlert();
const { AutoMode, screenDigest } = require("./auto-mode");
const { Settings } = require("./settings");
const settings = new Settings();
const { Enrollment } = require("./enrollment");
let enrollment;
const { Lockdown } = require("./lockdown");
const lockdownProtocol = require("./lockdown-protocol");
const { DomainProtection } = require("./domain-protection");
const domainProtection = new DomainProtection();
const triggers = require("./triggers");
let lockdown;
let mainWindow,
  tray,
  quitting = false,
  auto;

app.setPath("userData", path.join(app.getPath("appData"), "carekoala-desktop"));
const singleInstance = app.requestSingleInstanceLock();
if (!singleInstance) app.quit();
app.on("second-instance", openDashboard);

const ENGINE = app.isPackaged
  ? path.join(process.resourcesPath, "engine")
  : null;
const PROJECT_ROOT = ENGINE
  ? path.join(ENGINE, "backend")
  : path.resolve(__dirname, "..");
if (ENGINE) {
  Object.assign(process.env, {
    CAREKOALA_MODEL_ROOT: path.join(ENGINE, "model"),
    CAREKOALA_LLAMA_SERVER: path.join(ENGINE, "llama", "llama-server.exe"),
    CAREKOALA_OCR_MODELS: path.join(ENGINE, "easyocr"),

    PYTHONNOUSERSITE: "1",
    PYTHONDONTWRITEBYTECODE: "1",
    PYTHONUTF8: "1",
  });
  delete process.env.PYTHONHOME;
  delete process.env.PYTHONPATH;
}
let backendUrl;
const apiToken = process.env.CAREKOALA_API_TOKEN || crypto.randomBytes(32).toString("hex");
delete process.env.CAREKOALA_API_TOKEN;
const apiHeaders = { Authorization: "Bearer " + apiToken };
let backendProcess = null;
let heavyQueue = Promise.resolve();
const workers = new Set();
function track(child) {
  workers.add(child);
  child.once("close", () => workers.delete(child));
  return child;
}
function terminate(child) {
  if (!child?.pid) return;
  if (process.platform === "win32")
    spawn("taskkill", ["/PID", String(child.pid), "/T", "/F"], {
      windowsHide: true,
      stdio: "ignore",
    }).on("error", () => {});
  else child.kill("SIGKILL");
}

function handle(channel, callback) {
  ipcMain.handle(channel, async (event, ...args) => {
    try {
      authorize(channel, event, args, mainWindow, lockdown);
      return { ok: true, value: await callback(event, ...args) };
    } catch (error) {
      return {
        ok: false,
        error: error.message || "Local operation failed. Please retry.",
      };
    }
  });
}

function pythonPath() {
  if (ENGINE) return path.join(ENGINE, "python", "python.exe");
  if (process.env.CAREKOALA_PYTHON) return process.env.CAREKOALA_PYTHON;
  const candidate =
    process.platform === "win32"
      ? path.join(PROJECT_ROOT, ".venv", "Scripts", "python.exe")
      : path.join(PROJECT_ROOT, ".venv", "bin", "python");
  return candidate;
}

async function health() {
  const nonce = crypto.randomBytes(32).toString("hex");
  let info;
  try {
    const response = await fetch(`${backendUrl}/health`, {
      headers: { "X-CareKoala-Challenge": nonce },
      signal: AbortSignal.timeout(1500),
      redirect: "error",
    });
    if (!response.ok) return null;
    info = await response.json();
  } catch {
    return null;
  }
  const expected = crypto.createHmac("sha256", apiToken).update("health:" + nonce).digest("hex");
  if (info?.proof !== expected)
    throw Error("Cannot verify the local backend. Stop any older backend and reopen CareKoala.");
  delete info.proof;
  return info;
}

async function waitForBackend(timeoutMs = 30000) {
  const started = Date.now();
  while (Date.now() - started < timeoutMs) {
    const value = await health();
    if (value) return requireModel(value);
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  throw new Error("CareKoala backend did not start within 30 seconds.");
}

async function ensureBackend() {
  backendUrl ??= localEndpoint(process.env.CAREKOALA_BACKEND_URL);
  const existing = await health();
  if (existing) return requireModel(existing);
  if (backendProcess) return waitForBackend();
  const address = new URL(backendUrl);
  if (address.protocol !== "http:" || !address.port)
    throw new Error("Start the configured local backend before opening CareKoala.");

  const env = {
    ...process.env,
    CAREKOALA_MOCK: MOCK_MODE ? "1" : "0",
    CAREKOALA_API_TOKEN: apiToken,
  };
  backendProcess = spawn(
    pythonPath(),
    [
      "-m",
      "uvicorn",
      "boundary_ml.api:app",
      "--host",
      address.hostname === "[::1]" ? "::1" : "127.0.0.1",
      "--port",
      address.port,
      "--no-access-log",
    ],
    {
      cwd: PROJECT_ROOT,
      env,
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  backendProcess.stdout.resume();
  backendProcess.stderr.resume();
  backendProcess.once("error", () => {
    backendProcess = null;
    console.error("Local backend could not start.");
  });
  backendProcess.on("exit", () => {
    backendProcess = null;
  });
  return waitForBackend();
}

function serialHeavyTask(task) {
  const run = heavyQueue.then(task, task);
  heavyQueue = run.catch(() => undefined);
  return run;
}

async function releaseModel() {
  await ensureBackend();
  const response = await fetch(`${backendUrl}/model/release`, {
    headers: apiHeaders,
    method: "POST",
    redirect: "error",
  });
  if (!response.ok)
    throw new Error("Could not release model memory before OCR.");
}

const useRapidOcr = !ENGINE && process.platform === "win32" &&
  process.env.CAREKOALA_OCR_ENGINE === "rapidocr";

function runOcrProcess(images) {
  const worker = useRapidOcr ? path.join(PROJECT_ROOT, "runtime", "rapidocr", "Scripts", "python.exe") :
    pythonPath();
  return new Promise((resolve, reject) => {
    const child = spawn(
      worker,
      [path.join(__dirname, "python", "ocr_easy.py"), "--frames"],
      {
        cwd: PROJECT_ROOT,
        windowsHide: true,
        env: {
          ...process.env,
          CAREKOALA_OCR_ENGINE: useRapidOcr ? "rapidocr" : "easyocr",
          PYTHONIOENCODING: "utf-8",
          OMP_NUM_THREADS: process.env.CAREKOALA_OCR_THREADS || "2",
          MKL_NUM_THREADS: process.env.CAREKOALA_OCR_THREADS || "2",
          VECLIB_MAXIMUM_THREADS: process.env.CAREKOALA_OCR_THREADS || "2",
          TOKENIZERS_PARALLELISM: "false",
        },
        stdio: ["pipe", "pipe", "pipe"],
      },
    );
    track(child);
    let stdout = "";
    const sent = pipeline(encodeFrames(images), child.stdin).then(
      () => true,
      () => false,
    );
    child.stdout.setEncoding("utf8");
    child.stdout.on("data", (data) => {
      stdout += data;
    });
    child.stderr.resume();
    child.on("error", reject);
    child.on("close", async (code) => {
      if (code !== 0 || !(await sent)) {
        reject(new Error(useRapidOcr
          ? "RapidOCR failed. Restart without -Lite to use EasyOCR."
          : "Could not read all captured displays. Check the local OCR installation."));
        return;
      }
      try {
        resolve(parseFrames(stdout, images.length));
      } catch {
        reject(new Error("EasyOCR returned invalid JSON."));
      }
    });
  });
}

function decodeImageDataUrl(dataUrl) {
  const match = /^data:image\/(png|jpeg);base64,([A-Za-z0-9+/=]+)$/.exec(
    dataUrl || "",
  );
  if (!match) throw new Error("Expected a PNG or JPEG image.");
  const data = Buffer.from(match[2], "base64");
  if (data.length > 15 * 1024 * 1024)
    throw new Error("Image exceeds the 15 MB local limit.");
  return data;
}

async function ocrScreens(images) {
  return serialHeavyTask(async () => {
    await releaseModel();
    return runOcrProcess(images);
  });
}

async function ocrDataUrl(dataUrl) {
  const [result] = await ocrScreens([decodeImageDataUrl(dataUrl)]);
  return result;
}

async function analyze(payload, real = false) {
  return serialHeavyTask(async () => {
    const info = await ensureBackend();
    const mock = MOCK_MODE && !real;
    if (
      payload.boundaries.length > 12 ||
      payload.boundaries.some((b) => b.length > 300)
    )
      throw new Error("Use up to 12 boundaries, each under 300 characters.");
    const results = [];
    for (const request of screenRequests(payload, info.screen_batches === true && !mock)) {
      const route = request.requests ? "/analyze/screen" : endpoint(MOCK_MODE, real);
      const response = await fetch(
        `${backendUrl}${route}`,
        {
          method: "POST",
          redirect: "error",
          headers: { ...apiHeaders, "content-type": "application/json" },
          body: JSON.stringify(request),
        },
      );
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        if (response.status === 422)
          throw new Error(
            "Please review the conversation and boundaries. Some values exceed the supported limits.",
          );
        throw new Error(
          "Local analysis failed. Please retry with a smaller capture area.",
        );
      }
      if (request.requests) {
        if (!Array.isArray(body) || body.length !== request.requests.length)
          throw new Error("Incomplete screen analysis.");
        for (const item of body) results.push(validateResult(item, false));
      } else results.push(validateResult(body, mock));
    }
    return { ...merge(results), mock: MOCK_MODE && !real };
  });
}

async function sendGuardianAlert(test = false) {
  if (!settings.public().paired)
    throw new Error(
      "No verified guardian is paired. Open guardian setup first.",
    );
  return new Promise((resolve, reject) => {
    const child = spawn(
      pythonPath(),
      ["-m", "boundary_ml.guardian_worker", ...(test ? ["--test"] : [])],
      {
        cwd: PROJECT_ROOT,
        windowsHide: true,
        env: { ...process.env, PYTHONIOENCODING: "utf-8" },
        stdio: ["pipe", "pipe", "pipe"],
      },
    );
    track(child);
    const deadline = setTimeout(() => terminate(child), 45000);
    child.once("close", () => clearTimeout(deadline));
    let output = "";
    child.stdout.on("data", (d) => (output += d));
    child.stderr.resume();
    child.on("error", reject);
    child.on("close", (code) => {
      if (code !== 0) {
        reject(
          new Error(
            "Encrypted publication failed or timed out. Guardian receipt is unconfirmed.",
          ),
        );
        return;
      }
      try {
        resolve(JSON.parse(output));
      } catch {
        reject(new Error("Invalid guardian transport response."));
      }
    });
    child.stdin.on("error", () => {});
    child.stdin.end(JSON.stringify(settings.pair()));
  });
}

function trayIcon() {
  const pixels = Buffer.alloc(32 * 32 * 4);
  for (let y = 2; y < 30; y++) {
    for (let x = 2; x < 30; x++) {
      const radius = Math.hypot(x - 16, y - 16);
      const mark =
        radius >= 7 && radius <= 10 && !(x > 19 && Math.abs(y - 16) < 6);
      const offset = (y * 32 + x) * 4;
      const color = mark ? [249, 253, 255] : [45, 71, 131];
      pixels.set([...color, 255], offset);
    }
  }
  return nativeImage.createFromBitmap(pixels, { width: 32, height: 32 });
}
let trayRunning;
function refreshTray() {
  if (!tray || !auto) return;
  tray.setToolTip(`CareKoala: ${auto.status}`.slice(0, 120));
  if (mainWindow?.isVisible())
    mainWindow.webContents.send("carekoala:auto-status", auto.snapshot());
  if (trayRunning === auto.running) return;
  trayRunning = auto.running;
  tray.setContextMenu(
    Menu.buildFromTemplate([
      {
        label: "Open CareKoala",
        click: openDashboard,
      },
      {
        label: auto.running ? "Pause real mode" : "Start real mode",
        click: () => {
          (auto.running ? pauseReal() : startReal()).catch((e) =>
            auto.update(`Paused: ${e.message}`),
          );
        },
      },
      {
        label: "Quit CareKoala",
        click: () => {
          quitting = true;
          auto.stop();
          app.quit();
        },
      },
    ]),
  );
}
let startingReal = false,
  screenLocked = false,
  suspended = false;
async function startReal() {
  if (lockdown?.active) throw Error("Enter the guardian unlock key first.");
  if (startingReal || auto.running) return;
  if (screenLocked || suspended)
    throw new Error("Waiting for an unlocked, awake desktop.");
  if (!settings.public().paired)
    throw new Error(
      "Pair and verify a guardian before starting automatic check-in alerts.",
    );
  if (!settings.data.guardianRsa)
    throw Error(
      "Import and verify your Android guardian public key to enable score 8+ protection.",
    );
  if (auto.pending)
    throw new Error("The previous cycle is still finishing. Please wait.");
  startingReal = true;
  try {
    await settings.setResume(true);
    if (!settings.data.resumeReal || quitting || screenLocked || suspended)
      return;
    mainWindow?.hide();
    auto.start();
  } finally {
    startingReal = false;
  }
}
async function pauseReal() {
  auto.stop();
  await settings.setResume(false);
  return auto.snapshot();
}
async function resumeSaved() {
  if (lockdown?.active) return;
  if (auto?.running || screenLocked || suspended) return;
  if (auto?.pending) await auto.pending;
  if (
    !quitting &&
    settings.data.resumeReal &&
    settings.public().paired &&
    !auto.running
  )
    await startReal().catch((e) => auto.update(`Paused: ${e.message}`));
}
function loginArgs() {
  return app.isPackaged
    ? ["--auto-real"]
    : [path.resolve(__dirname), "--auto-real"];
}
async function initializeBackground() {
  enrollment = new Enrollment({
    settings,
    encrypt: encryptLockdown,
    encodeQr: (code) =>
      require("qrcode").toDataURL(code, {
        width: 280,
        margin: 3,
        errorCorrectionLevel: "M",
      }),
    changed: (state) => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.setContentProtection(!!state.code);
        mainWindow.webContents.send("carekoala:pairing-state", state);
      }
    },
  });
  lockdown = new Lockdown(settings, encryptLockdown, () => {
    openDashboard();
    auto?.update(
      "Unlocked by guardian. Review the screen before restarting real mode.",
    );
  });
  auto = new AutoMode({
    capture: async () => {
      if (!auto.cycles)
        await new Promise((resolve) => setTimeout(resolve, 250));
      const sources = await desktopCapturer.getSources({
        types: ["screen"],
        thumbnailSize: { width: 1920, height: 1080 },
      });
      if (!sources.length || sources.some((s) => s.thumbnail.isEmpty()))
        throw new Error("Entire-screen capture unavailable.");
      return sources.map((s) => s.thumbnail);
    },
    ocrScreens: (images) => ocrScreens(images.map((image) => image.toPNG())),
    frameKey: (images) => screenDigest(images, settings.data.triggers),
    hash: (t) => crypto.createHash("sha256").update(t).digest("hex"),
    decide: async (messages) => {
      const r = await analyze(
        { conversation_id: "auto-local", messages, boundaries: [] },
        true,
      );
      auto.score = r.score;
      auto.level = r.level;
      auto.category = r.category;
      return Number.isInteger(r.score) ? r.score >= 6 : null;
    },
    triggers: (messages) =>
      triggers.matches(
        settings.data.triggers,
        messages.map((m) => m.text),
      ),
    lockdown: async () => {
      await settings.setResume(false);
      await lockdown.trigger(false);
    },
    alert: async () => {
      await sendGuardianAlert();
      return "Encrypted check-in request published; guardian receipt unconfirmed";
    },
    changed: (state) => {
      refreshTray();
      if (state.error) openDashboard();
    },
  });
  tray = new Tray(trayIcon());
  tray.on("double-click", openDashboard);
  refreshTray();
  powerMonitor.on("lock-screen", () => {
    screenLocked = true;
    auto.stop("Paused while Windows is locked; resumes after unlock.");
  });
  powerMonitor.on("suspend", () => {
    suspended = true;
    auto.stop("Paused while the computer sleeps; resumes after wake.");
  });
  powerMonitor.on("unlock-screen", () => {
    screenLocked = false;
    resumeSaved();
  });
  powerMonitor.on("resume", () => {
    suspended = false;
    resumeSaved();
  });
  if (lockdown.active) {
    lockdown.show();
    await lockdown.publish();
  } else if (!MOCK_MODE) await resumeSaved();
}

function encryptLockdown(publicKey, payload) {
  return new Promise((resolve, reject) => {
    const child = track(
      spawn(pythonPath(), ["-m", "boundary_ml.lockdown_worker"], {
        cwd: PROJECT_ROOT,
        windowsHide: true,
        stdio: ["pipe", "pipe", "pipe"],
      }),
    );
    let output = "";
    child.stdout.on("data", (d) => (output += d));
    child.stderr.resume();
    const timer = setTimeout(() => terminate(child), 15000);
    child.on("error", reject);
    child.on("close", (code) => {
      clearTimeout(timer);
      try {
        if (code !== 0) throw Error("Guardian encryption failed.");
        resolve(JSON.parse(output).rsa);
      } catch (e) {
        reject(e);
      }
    });
    child.stdin.on("error", () => {});
    child.stdin.end(JSON.stringify({ public: publicKey, payload }));
  });
}

function openDashboard() {
  if (quitting || !tray) return;
  if (lockdown?.active) {
    lockdown.show();
    return;
  }
  if (!mainWindow || mainWindow.isDestroyed()) createWindow();
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1180,
    height: 780,
    minWidth: 900,
    minHeight: 650,
    backgroundColor: "#f4f7f5",
    title: "CareKoala",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  mainWindow = win;
  win.on("show", () => {
    if (auto && !win.webContents.isLoading())
      win.webContents.send("carekoala:auto-status", auto.snapshot());
  });
  win.on("close", (event) => {
    if (tray && !quitting) {
      event.preventDefault();
      win.hide();
    }
  });
  win.removeMenu();
  win.webContents.on("will-navigate", (event) => event.preventDefault());
  win.webContents.on("will-attach-webview", (event) => event.preventDefault());
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("did-finish-load", () => {
    console.log("CareKoala Electron UI loaded");
    const smokeExitMs = Number(process.env.CAREKOALA_SMOKE_EXIT_MS || 0);
    if (smokeExitMs > 0) setTimeout(() => app.quit(), smokeExitMs);
  });
  win.webContents.on("did-fail-load", (_event, code, description) => {
    console.error(`Boundary renderer failed to load (${code}): ${description}`);
  });
  win.loadFile(path.join(__dirname, "renderer", "index.html"));
}

handle("carekoala:health", async () => ({
  ...(await ensureBackend()),
  mode: MOCK_MODE ? "mock — trained model OFF" : "CareKoala V5 Protect",
}));
handle("carekoala:list-sources", async () => {
  const sources = await desktopCapturer.getSources({
    types: ["screen", "window"],
    thumbnailSize: { width: 0, height: 0 },
    fetchWindowIcons: false,
  });
  return sources.map((source) => ({
    id: source.id,
    name: source.name,
  }));
});
handle("carekoala:capture-source", async (_event, sourceId) => {
  const type = String(sourceId).split(":")[0];
  if (type !== "screen" && type !== "window")
    throw new Error("Select a screen or window first.");
  const sources = await desktopCapturer.getSources({
    types: [type],
    thumbnailSize: { width: 1920, height: 1080 },
  });
  const source = sources.find((s) => s.id === sourceId);
  if (!source || source.thumbnail.isEmpty())
    throw new Error(
      "Selected window is unavailable. Select it again or restore the window.",
    );
  return source.thumbnail.toDataURL();
});
handle("carekoala:ocr-image", (_event, dataUrl) => {
  if (auto?.pending) throw new Error("Pause real mode before manual OCR.");
  return ocrDataUrl(dataUrl);
});
handle("carekoala:choose-image", async () => {
  const selection = await dialog.showOpenDialog({
    properties: ["openFile"],
    filters: [{ name: "Images", extensions: ["png", "jpg", "jpeg"] }],
  });
  if (selection.canceled || !selection.filePaths[0]) return null;
  const file = selection.filePaths[0];
  const extension =
    path.extname(file).toLowerCase() === ".png" ? "png" : "jpeg";
  const info = await fs.stat(file);
  if (!info.isFile() || info.size > 15 * 1024 * 1024)
    throw new Error("Choose a PNG or JPEG file up to 15 MB.");
  const bytes = await fs.readFile(file);
  if (bytes.length > 15 * 1024 * 1024)
    throw new Error("Image exceeds the 15 MB local limit.");
  return `data:image/${extension};base64,${bytes.toString("base64")}`;
});
handle("carekoala:analyze", async (_event, payload) => {
  if (auto?.pending) throw new Error("Pause real mode before manual analysis.");
  const result = await analyze(payload);

  const review = {
    ...result,
    triggerMatches: triggers.matches(
      settings.data.triggers,
      payload.messages.map((m) => String(m.text)),
    ).length,
  };
  review.alertTicket = manualAlert.issue(review, settings.public().fingerprint);
  return review;
});
handle("carekoala:send-guardian-alert", (_event, ticket) => {
  return manualAlert.send(ticket, settings.public().fingerprint, () => sendGuardianAlert());
});

let testWarningPending = false;
handle("carekoala:send-test-warning", async () => {
  if (testWarningPending)
    throw new Error("A test warning is already being sent.");
  testWarningPending = true;
  try {
    return await sendGuardianAlert(true);
  } finally {
    testWarningPending = false;
  }
});
handle("carekoala:settings", () => ({
  ...settings.public(),
  lite: useRapidOcr,
  guardianRsa: settings.data.guardianRsa?.fingerprint,
  triggers: settings.data.triggers || [],
  auto: auto?.snapshot(),
}));
handle("carekoala:pairing-start", async (_event, name) => {
  requireUnlocked();
  if (auto?.pending)
    throw Error(
      "Pause monitoring and wait for the current stage before pairing.",
    );
  await settings.setResume(false);
  return enrollment.start(name);
});
handle(
  "carekoala:pairing-status",
  () => enrollment?.snapshot() || { phase: "idle" },
);
handle("carekoala:pairing-approve", async () => {
  requireUnlocked();
  if (auto?.pending)
    throw Error("Pause monitoring before changing the guardian.");
  return enrollment.approve();
});
handle("carekoala:pairing-cancel", () => {
  if (enrollment?.approving) throw Error("Wait for pairing to finish saving.");
  enrollment?.cancel();
  return enrollment?.snapshot();
});
function requireUnlocked() {
  if (lockdown?.active || lockdown?.creating)
    throw Error("Unlock CareKoala before changing protection settings.");
}
handle("carekoala:triggers-save", async (_event, list) => {
  requireUnlocked();
  settings.data.triggers = triggers.clean(list);
  await settings.save();
  return settings.data.triggers;
});
handle("carekoala:rsa-import", async (_event, code, expected) => {
  requireUnlocked();
  if (auto?.running || auto?.pending)
    throw Error(
      "Pause real mode and wait for the current cycle to finish first.",
    );
  if (!settings.public().paired)
    throw Error("Verify your guardian pairing first.");
  const key = lockdownProtocol.publicKey(code, settings.public().fingerprint);
  if (key.fingerprint !== lockdownProtocol.normalizeFingerprint(expected))
    throw Error(
      "The public-key fingerprints do not match. Copy both fields from the same paired Android phone. Your saved guardian key has not been changed.",
    );
  settings.data.guardianRsa = key;
  await settings.save();
  return key.fingerprint;
});
handle("carekoala:lockdown-demo", async () => {
  requireUnlocked();
  if (auto?.pending)
    throw Error(
      "Pause real mode and wait for the current stage to finish before the demo.",
    );
  await settings.setResume(false);
  return lockdown.trigger(true);
});
handle("lockdown:unlock", async (event, key) => {
  if (!lockdown?.trusted(event.sender)) throw Error("Invalid unlock window.");
  return lockdown.unlock(key);
});
handle("lockdown:resend", async (event) => {
  if (!lockdown?.trusted(event.sender)) throw Error("Invalid unlock window.");
  return lockdown.publish();
});
handle("carekoala:domain-status", () => domainProtection.status());
handle("carekoala:domain-change", async (_event, mode) => {
  requireUnlocked();
  return domainProtection.change(mode);
});
handle("carekoala:create-pairing", async () => {
  requireUnlocked();
  if (enrollment?.approving) throw Error("Wait for pairing to finish.");
  enrollment?.cancel();
  auto.stop();
  settings.data.guardianRsa = null;
  return settings.createPair();
});
handle("carekoala:verify-pairing", (_event, fingerprint) => {
  requireUnlocked();
  return settings.verify(fingerprint);
});
handle("carekoala:forget-pairing", async () => {
  requireUnlocked();
  if (enrollment?.approving) throw Error("Wait for pairing to finish.");
  enrollment?.cancel();
  auto.stop();
  settings.data.guardianRsa = null;
  return settings.forget();
});
handle("carekoala:auto-start", async () => {
  await startReal();
  return auto.snapshot();
});
handle("carekoala:auto-stop", () => pauseReal());
handle("carekoala:startup", async (_event, enabled) => {
  requireUnlocked();
  if (typeof enabled !== "boolean") throw new Error("Invalid startup setting.");
  if (enabled && !settings.public().paired)
    throw new Error(
      "Pair a guardian before enabling automatic real mode at sign-in.",
    );
  app.setLoginItemSettings({
    openAtLogin: enabled,
    path: process.execPath,
    args: loginArgs(),
  });
  settings.data.startAtLogin = enabled;
  await settings.save();
  return settings.public();
});
app
  .whenReady()
  .then(async () => {
    if (!singleInstance) return;
      try {
        await settings.load();
      } catch (error) {
        dialog.showErrorBox("CareKoala could not open settings", error.message);
        app.quit();
        return;
      }
    const resumeInTray = !MOCK_MODE && settings.data.resumeReal && settings.data.verified;
    if (!resumeInTray && !settings.data.lockdown) createWindow();
    await initializeBackground();
    if (!mainWindow && !auto.running && !lockdown.active) openDashboard();
  })
  .catch((error) => {
    console.error("CareKoala could not initialize the desktop session.");
    if (!mainWindow && !lockdown?.active && !quitting) createWindow();
  });
app.on("window-all-closed", () => {
  if (!tray && process.platform !== "darwin") app.quit();
});
app.on("activate", openDashboard);
app.on("before-quit", (event) => {
  if (lockdown?.active) {
    event.preventDefault();
    quitting = false;
    lockdown.show();
    return;
  }
  quitting = true;
  auto?.stop();
  tray?.destroy();
  tray = null;
  enrollment?.cancel();
  for (const child of workers) terminate(child);
  if (backendProcess) terminate(backendProcess);
});
