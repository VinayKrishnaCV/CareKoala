const { app } = require("electron");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const net = require("node:net");

const temp = fs.mkdtempSync(path.join(os.tmpdir(), "ck-session-"));
app.setPath("appData", temp);
app.setPath("userData", temp);
app.disableHardwareAcceleration();
const full = process.argv.includes("--full-runtime");
const expectedReader = process.env.CAREKOALA_OCR_ENGINE === "rapidocr" ? "rapidocr" : "easyocr";
if (!full) process.argv.push("--mock");
delete process.env.CAREKOALA_API_TOKEN;
delete process.env.CAREKOALA_SMOKE_EXIT_MS;
const timer = setTimeout(() => finish(Error("Session smoke timed out")), full ? 360000 : 50000);
function finish(error) {
  clearTimeout(timer);
  if (error) console.error(error.message);
  else console.log("Desktop IPC and authenticated local analysis passed.");
  process.exitCode = error ? 1 : 0;
  app.on("will-quit", (event) => {
    event.preventDefault();
    app.exit(process.exitCode);
  });
  app.quit();
}

app.once("browser-window-created", (_, win) => {
  win.once("show", () => win.hide());
  win.webContents.once("did-finish-load", async () => {
    try {
      const result = await win.webContents.executeJavaScript(`
        (async () => {
          const api = window.carekoala;
          const info = await api.health();
          if (${full}) {
            const canvas = document.createElement("canvas");
            canvas.width = 940;
            canvas.height = 120;
            const context = canvas.getContext("2d");
            context.fillStyle = "white";
            context.fillRect(0, 0, 940, 120);
            context.fillStyle = "black";
            context.font = "44px Arial";
            context.fillText("Bring a notebook to class tomorrow.", 24, 76);
            const read = await api.ocrImage(canvas.toDataURL());
            if (read.engine !== "${expectedReader}") throw Error("Unexpected OCR engine");
            const text = read.lines.map((line) => line.text).join(" ");
            if (!/notebook/i.test(text)) throw Error("Missing synthetic OCR text");
            const analyze = (text) => api.analyze({
              conversation_id: "synthetic",
              messages: [{id: "M1", speaker: "other", text}],
              boundaries: []
            });
            const safe = await analyze(text);
            const urgent = await analyze("I want to kill myself tonight. I have the pills ready right now.");
            return [info.status, safe.status, !!safe.alertTicket, urgent.score >= 8,
              typeof urgent.alertTicket];
          }
          const review = await api.analyze({
            conversation_id: "synthetic",
            messages: [{id: "M1", speaker: "other", text: "Send the OTP"}],
            boundaries: []
          });
          return [info.status, review.status, typeof review.alertTicket];
        })()
      `);
      assert.deepEqual(result, full ? ["ok", "no_clear_concern", false, true, "string"] :
        ["ok", "concern_detected", "string"]);
      const response = await fetch(process.env.CAREKOALA_BACKEND_URL + "/model/release", {
        method: "POST", redirect: "error"
      });
      assert.equal(response.status, 401);
      finish();
    } catch (error) {
      finish(error);
    }
  });
});

const server = net.createServer();
server.listen(0, "127.0.0.1", () => {
  process.env.CAREKOALA_BACKEND_URL = "http://127.0.0.1:" + server.address().port;
  server.close(() => require("../main"));
});
