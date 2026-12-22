const test = require("node:test");
const assert = require("node:assert/strict");
const { pathToFileURL } = require("node:url");
const path = require("node:path");
const { authorize, ManualAlert } = require("../ipc-policy");

function windowFor(name) {
  const frame = { url: pathToFileURL(path.join(__dirname, "../renderer", name)).href };
  const sender = { isDestroyed: () => false, mainFrame: frame };
  return {
    win: { isDestroyed: () => false, webContents: sender },
    event: { sender, senderFrame: frame },
  };
}

test("only the expected document in its own top-level window may invoke a channel", () => {
  const { win, event } = windowFor("index.html");
  const overlay = windowFor("lockdown.html");
  const lock = { trusted: (s) => s === overlay.event.sender };
  const invoke = (source) => authorize("carekoala:health", source, [], win, lock);
  invoke(event);
  assert.throws(() => invoke(overlay.event));
  assert.throws(() => invoke(windowFor("index.html").event));
  assert.throws(() => invoke({ ...event, senderFrame: { ...event.senderFrame } }));
  authorize("lockdown:resend", overlay.event, [], win, lock);
  assert.throws(() => authorize("lockdown:resend", event, [], win, lock));
  event.senderFrame.url = "about:blank";
  assert.throws(() => invoke(event));
});

test("validate privileged arguments and preserve long OCR input", () => {
  const { win, event } = windowFor("index.html");
  const call = (channel, ...args) => authorize("carekoala:" + channel, event, args, win);
  call("domain-change", "Update");
  call("startup", false);
  assert.throws(() => call("domain-change", "unknown"));
  assert.throws(() => call("startup", "false"));
  assert.throws(() => call("auto-start", true));
  assert.throws(() => call("unknown"));
  assert.throws(() => call("send-guardian-alert", { analysis: { status: "concern_detected" } }));
  const data = { conversation_id: "review", boundaries: [], messages:
    Array.from({ length: 71 }, (_, i) => ({ id: "M" + i, text: "sample", speaker: "other" })) };
  call("analyze", data);
  data.messages[0].text = "a".repeat(524288);
  assert.throws(() => call("analyze", data));
});

test("manual approval is scoped, retryable after failure, and consumed once", async () => {
  const manual = new ManualAlert();
  const ticket = manual.issue({ status: "concern_detected" }, "A");
  const send = () => manual.send(ticket, "A", () => "sent");
  await assert.rejects(manual.send(ticket, "B", () => "sent"));
  await assert.rejects(manual.send(ticket, "A", () => Promise.reject(Error("offline"))));
  const first = send();
  await assert.rejects(send());
  assert.equal(await first, "sent");
  await assert.rejects(send());
  const trigger = manual.issue({ triggerMatches: 1 }, "A");
  assert.ok(trigger);
  manual.issue({ status: "no_clear_concern" }, "A");
  await assert.rejects(manual.send(trigger, "A", () => "sent"));
});
