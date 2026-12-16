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
    this.stopReason = reason || null;
    this.update(
      reason || (this.pending ? "Stopping after the active stage…" : "Stopped"),
    );
  }
  async loop() {
    try {
      while (this.running) {
        this.update("Capturing the entire screen");
        const images = await this.ops.capture();
        const messages = [];
        for (const image of images) {
          if (!this.running) break;
          this.update("Reading screen locally");
          const ocr = await this.ops.ocr(image);
          for (const line of ocr.lines || []) {
            if (line.text.trim())
              messages.push({
                id: `M${messages.length + 1}`,
                speaker: "other",
                text: line.text.trim(),
              });
          }
        }
        if (!this.running) break;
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
            decision = await this.ops.decide(messages);
          } catch (error) {
            if (!triggered) throw error;
            failure = error;
          }
          if (!this.running) break;
          this.decision = triggered || decision;
          if (!failure) this.lastCheck = new Date().toISOString();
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
          this.lastText = fingerprint;
          if (failure) throw failure;
        } else
          this.update("Screen text unchanged; continuing local monitoring");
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
module.exports = { AutoMode };
