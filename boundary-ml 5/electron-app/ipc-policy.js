const { pathToFileURL } = require("node:url");
const path = require("node:path");
const { randomUUID } = require("node:crypto");

const string = (value, max) => typeof value === "string" && value.length <= max;
const fields = (value, keys) =>
  value && typeof value === "object" && !Array.isArray(value) &&
  Object.keys(value).length === keys.length && keys.every((key) => Object.hasOwn(value, key));

function validConversation(input) {
  if (!fields(input, ["conversation_id", "messages", "boundaries"])) return false;
  const { conversation_id, messages, boundaries } = input;
  if (!string(conversation_id, 128) || !Array.isArray(messages) || !messages.length ||
      messages.length > 4096 || !Array.isArray(boundaries) || boundaries.length > 12 ||
      !boundaries.every((line) => string(line, 300))) return false;
  let size = 0;
  return messages.every((item) => {
    if (!fields(item, ["id", "speaker", "text"]) || !string(item.id, 64) ||
        !["user", "other"].includes(item.speaker) || !string(item.text, 524288)) return false;
    size += item.text.length;
    return size <= 524288;
  });
}

const noArgs = new Set([
  "pairing-status", "pairing-approve", "pairing-cancel", "lockdown-demo", "domain-status",
  "settings", "send-test-warning", "create-pairing", "forget-pairing", "auto-start",
  "auto-stop", "health", "list-sources", "choose-image",
].map((name) => "carekoala:" + name));
noArgs.add("lockdown:resend");

const rules = new Map([
  ["lockdown:unlock", [(key) => string(key, 256)]],
  ["carekoala:pairing-start", [(name) => string(name, 128)]],
  ["carekoala:rsa-import", [(code) => string(code, 16384), (fp) => string(fp, 256)]],
  ["carekoala:verify-pairing", [(fp) => string(fp, 256)]],
  ["carekoala:triggers-save", [(list) => Array.isArray(list) && list.length <= 51 &&
    list.every((entry) => string(entry, 512))]],
  ["carekoala:domain-change", [(mode) => ["Enable", "Update", "Disable"].includes(mode)]],
  ["carekoala:startup", [(enabled) => typeof enabled === "boolean"]],
  ["carekoala:capture-source", [(id) => string(id, 128) && /^(screen|window):/.test(id)]],
  ["carekoala:ocr-image", [(url) => string(url, 20 * 1024 * 1024 + 32)]],
  ["carekoala:analyze", [validConversation]],
  ["carekoala:send-guardian-alert", [(ticket) => string(ticket, 36)]],
]);

function authorize(channel, event, args, mainWindow, lockdown) {
  const overlay = channel.startsWith("lockdown:");
  const sender = event.sender;
  const trusted = overlay ? lockdown?.trusted(sender) :
    mainWindow && !mainWindow.isDestroyed() && mainWindow.webContents === sender;
  const frame = event.senderFrame;
  const page = pathToFileURL(path.join(__dirname, "renderer", overlay ? "lockdown.html" : "index.html"));
  if (!trusted || !frame || sender.isDestroyed() || frame !== sender.mainFrame ||
      frame.url !== page.href) throw Error("This window cannot perform that action.");
  const validators = noArgs.has(channel) ? [] : rules.get(channel);
  if (!validators || args.length !== validators.length ||
      !validators.every((validate, i) => validate(args[i]))) {
    throw Error("Check the input and size limits, then retry.");
  }
}

class ManualAlert {
  issue(result, fingerprint) {
    this.current = null;
    if (result.status !== "concern_detected" && !(result.triggerMatches > 0)) return;
    this.current = { ticket: randomUUID(), fingerprint, expires: performance.now() + 900000 };
    return this.current.ticket;
  }

  async send(ticket, fingerprint, publish) {
    const grant = this.current;
    if (!grant || grant.ticket !== ticket || grant.busy || grant.expires <= performance.now() ||
        (grant.fingerprint && grant.fingerprint !== fingerprint))
      throw Error("Review and analyze the current conversation before sending a request.");
    grant.busy = true;
    try {
      const result = await publish();
      if (this.current === grant) this.current = null;
      return result;
    } finally {
      grant.busy = false;
    }
  }
}

module.exports = { authorize, ManualAlert };
