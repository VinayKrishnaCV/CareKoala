const { createHash } = require("node:crypto");

function screenDigest(images, triggers = []) {
  const hash = createHash("sha256");
  hash.update(JSON.stringify(triggers));
  for (const image of images) {
    if (typeof image.toBitmap === "function") {
      const { width, height } = image.getSize();
      const bitmap = image.toBitmap();
      if (!bitmap.length) throw new Error("Screen pixels unavailable.");
      hash.update(`|${width}x${height}:${bitmap.length}:`);
      hash.update(bitmap);
    } else {
      hash.update(`|${image.length}:`);
      hash.update(image);
    }
  }
  return hash.digest("hex");
}

class AutoMode {
  constructor(ops) {
    this.ops = ops;
    this.running = false;
    this.pending = null;
    this.status = "Stopped";
    this.lastText = null;
    this.alerted = false;
    this.decision = null;
  }
  snapshot() {
    return {
      running: this.running,
      status: this.status,
      decision: this.decision,
      score: this.score ?? null,
      level: this.level ?? null,
      category: this.category ?? null,
      cycles: this.cycles || 0,
      skippedOcr: this.skippedOcr || 0,
      lastOcrMs: this.lastOcrMs ?? null,
      lastInferenceMs: this.lastInferenceMs ?? null,
      recognizedItems: this.recognizedItems ?? null,
      lastCheck: this.lastCheck ?? null,
      lastPublication: this.lastPublication ?? null,
      triggered: !!this.triggered,
      error: this.error ?? null,
    };
  }
  update(status) {
    this.status = status;
    this.ops.changed?.(this.snapshot());
  }
  clearResult() {
    this.decision = null;
    this.score = null;
    this.level = null;
    this.category = null;
    this.triggered = false;
  }
  start() {
    if (this.pending)
      throw new Error("The previous cycle is still finishing. Please wait.");
    this.stopReason = null;
    this.running = true;
    this.lastText = null;
    this.alerted = false;
    this.clearResult();
    this.cycles = 0;
    this.skippedOcr = 0;
    this.lastOcrMs = null;
    this.lastInferenceMs = null;
    this.recognizedItems = null;
    this.lastCheck = null;
    this.lastPublication = null;
    this.error = null;
    this.pending = this.loop().finally(() => {
      this.pending = null;
    });
  }
  stop(reason) {
    this.running = false;
    this.wake?.();
    this.stopReason = reason || null;
    this.update(
      reason || (this.pending ? "Stopping after the active stage…" : "Stopped"),
    );
  }
  async waitForChange(delay) {
    if (!this.running) return;
    await new Promise((resolve) => {
      const timer = setTimeout(resolve, delay);
      this.wake = () => {
        clearTimeout(timer);
        resolve();
      };
    });
    this.wake = null;
  }
  async loop() {
    let lastFrame = null;
    let idleDelay = 250;
    try {
      while (this.running) {
        this.update("Capturing the entire screen");
        let images = await this.ops.capture();
        if (!this.running) break;
        const frame = this.ops.frameKey?.(images) ?? null;
        if (frame !== null && frame === lastFrame) {
          images = null;
          this.cycles++;
          this.skippedOcr++;
          this.update("Screen unchanged");
          await this.waitForChange(idleDelay);
          idleDelay = Math.min(1000, idleDelay * 2);
          continue;
        }
        idleDelay = 250;
        const count = images.length;
        let complete = count > 0;
        const messages = [];
        this.update("Reading screen locally");
        const ocrStart = performance.now();
        let results;
        if (this.ops.ocrScreens) {
          const pending = this.ops.ocrScreens(images);
          images = null;
          results = await pending;
        }
        for (let index = 0; index < count; index++) {
          if (!this.running) break;
          const ocr = results ? results[index] : await this.ops.ocr(images[index]);
          const before = messages.length;
          for (const line of ocr.lines || []) {
            if (line.text.trim())
              messages.push({
                id: `M${messages.length + 1}`,
                speaker: "other",
                text: line.text.trim(),
              });
          }
          if (before === messages.length) complete = false;
        }
        images = null;
        if (!this.running) break;
        this.lastOcrMs = Math.round(performance.now() - ocrStart);
        this.recognizedItems = messages.length;
        const fingerprint = this.ops.hash(
          messages.map((m) => m.text).join("\n"),
        );
        const triggered = (this.ops.triggers?.(messages) ?? []).length > 0;
        if (!messages.length) {
          this.clearResult();
          this.lastText = fingerprint;
          this.update("No text recognized. Monitoring continues.");
        } else if (fingerprint !== this.lastText || triggered !== this.triggered) {
          this.clearResult();
          this.triggered = triggered;
          this.update("Checking whether a guardian check-in is recommended");
          let decision = null,
            failure = null;
          try {
            const start = performance.now();
            decision = await this.ops.decide(messages);
            if (decision !== null) this.lastInferenceMs = Math.round(performance.now() - start);
          } catch (error) {
            if (!triggered) throw error;
            failure = error;
          }
          if (!this.running) break;
          this.decision = triggered || decision;
          if (!failure && decision !== null) this.lastCheck = new Date().toISOString();
          if (!failure && this.score >= 8 && this.ops.lockdown) {
            this.running = false;
            this.stopReason = "Paused for guardian unlock";
            await this.ops.lockdown();
            this.lastText = fingerprint;
            break;
          }

          if ((decision === true || triggered) && !this.alerted) {
            this.update(
              triggered
                ? "A personal trigger word appeared. Publishing encrypted guardian check-in request"
                : "Publishing encrypted guardian check-in request",
            );
            const publication = await this.ops.alert();
            this.alerted = true;
            this.lastPublication = new Date().toISOString();
            this.update(publication);
          } else if (triggered)
            this.update(
              "Personal trigger word still on screen — guardian already alerted",
            );
          else if (decision === false) {
            this.alerted = false;
            this.update("Guardian check-in recommended: No");
          } else if (decision === null)
            this.update("Decision unavailable — no alert sent");
          else
            this.update("Guardian check-in recommended: Yes — already alerted");
          this.lastText = decision === null ? null : fingerprint;
          if (failure) throw failure;
        } else
          this.update("Screen text unchanged; continuing local monitoring");
        lastFrame = complete && this.lastText !== null ? frame : null;
        this.cycles++;
        this.ops.changed?.(this.snapshot());

        await new Promise((resolve) => setImmediate(resolve));
      }
    } catch (error) {
      this.running = false;
      this.error = error.message;
      this.update(`Paused: ${error.message}`);
    } finally {
      if (!this.status.startsWith("Paused:"))
        this.update(this.stopReason || "Stopped");
    }
  }
}
module.exports = { AutoMode, screenDigest };
