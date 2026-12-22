const state = {
  lite: false,
  sources: [],
  loadingSources: false,
  imageDataUrl: null,
  messages: [],
  analysis: null,
  busy: false,
  monitoring: false,
  timer: null,
  sourceId: null,
  guardianReady: false,
  pairFingerprint: null,
  testWarningPending: false,
  triggerList: [],
  shownInvitation: "",
  shownPairingPhase: "",
};

const $ = (id) => document.getElementById(id);
const operationStatus = $("operation-status");
const sourceSelect = $("source-select");
const preview = $("preview");

function changePage(name) {
  if (name === "review" && !state.sources.length && !state.busy) loadSources();
  const navigation = document.querySelector(`[data-page="${name}"]`);
  $("page-label").textContent = navigation
    ? navigation.textContent.trim()
    : name;
  for (const page of document.querySelectorAll(".page"))
    page.hidden = page.id !== `page-${name}`;
  for (const item of document.querySelectorAll("[data-page]")) {
    const selected = item.dataset.page === name;
    item.classList.toggle("selected", selected);
    if (selected) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
  $("page-label").focus({preventScroll: true});
  window.scrollTo({ top: 0, behavior: "instant" });
}
for (const item of document.querySelectorAll("[data-page]"))
  item.addEventListener("click", () => changePage(item.dataset.page));
for (const item of document.querySelectorAll("[data-go]"))
  item.addEventListener("click", () => changePage(item.dataset.go));
const messagesContainer = $("messages");
const analysisContainer = $("analysis");

function updateReviewControls() {
  const locked = state.busy || state.monitoring;
  $("analyze-button").disabled =
    locked || !state.messages.some((message) => message.text.trim());
  for (const field of messagesContainer.querySelectorAll("textarea, button"))
    field.disabled = locked;
}

function clearSourceMarkers() {
  for (const row of messagesContainer.querySelectorAll(".score-source")) {
    row.classList.remove("score-source");
    row.querySelector("textarea").removeAttribute("aria-description");
  }
}

function reviewSources(ids) {
  const lines = new Set();
  for (const id of ids) {
    const match = /^M([1-9]\d*)(?:\.\d+)?$/.exec(id);
    if (match && Number(match[1]) <= state.messages.length)
      lines.add(Number(match[1]));
  }
  if (!lines.size) return null;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "evidence";
  button.setAttribute("aria-controls", "review-details");
  button.textContent = lines.size === 1
    ? `Review line ${[...lines][0]}`
    : `Review ${lines.size} lines from this result`;
  button.addEventListener("click", () => {
    clearSourceMarkers();
    $("review-details").open = true;
    let first;
    for (const number of lines) {
      const row = messagesContainer.children[number - 1];
      row.classList.add("score-source");
      const field = row.querySelector("textarea");
      field.setAttribute("aria-description", "Included in this result");
      first ??= field;
    }
    first.focus({ preventScroll: true });
    first.scrollIntoView({ block: "center" });
  });
  return button;
}

function clearAnalysis(prompt) {
  clearSourceMarkers();
  state.analysis = null;
  hideGuardianRecommendation();
  operationStatus.hidden = true;
  analysisContainer.className = "analysis empty";
  analysisContainer.textContent = prompt;
}

function setBusy(active, text = "Working locally…") {
  state.busy = active;
  $("busy").hidden = !active || state.monitoring;
  $("busy-text").textContent = text;
  for (const button of document.querySelectorAll("#page-review button"))
    button.disabled = active;
  $("ocr-button").disabled = active || !state.imageDataUrl;
  updateReviewControls();
  $("monitor-stop").disabled = !state.monitoring;
  updateSourceControls();
  if (state.monitoring) {
    for (const id of [
      "capture-button",
      "refresh-sources",
      "upload-button",
      "ocr-button",
      "analyze-button",
    ])
      $(id).disabled = true;
    $("monitor-status").textContent = text;
  }
}

function showError(error) {
  clearSourceMarkers();
  state.analysis = null;
  hideGuardianRecommendation();
  analysisContainer.className = "analysis";
  analysisContainer.textContent = error?.message || String(error);
  operationStatus.textContent = error?.message || String(error);
  operationStatus.hidden = false;
}

function updateSourceControls() {
  const pending = state.busy || state.monitoring || state.loadingSources;
  $("refresh-sources").disabled = pending;
  sourceSelect.disabled = pending || !state.sources.length;
  const disabled = sourceSelect.disabled || sourceSelect.selectedIndex < 0;
  $("monitor-start").disabled = disabled;
  $("capture-button").disabled = disabled;
}
sourceSelect.addEventListener("change", updateSourceControls);

async function loadSources() {
  if (state.loadingSources || state.monitoring) return;
  const selected = state.sources[sourceSelect.selectedIndex]?.id;
  state.loadingSources = true;
  updateSourceControls();
  try {
    const sources = await window.carekoala.listSources();
    state.sources = sources;
    sourceSelect.replaceChildren(
      ...sources.map((source, index) => {
        const option = document.createElement("option");
        option.value = String(index);
        option.textContent = source.name;
        return option;
      }),
    );
    if (selected) {
      sourceSelect.selectedIndex = sources.findIndex(source => source.id === selected);
      if (sourceSelect.selectedIndex < 0)
        showError(new Error("That window closed. Select a screen or window again."));
    }
    if (!sources.length) sourceSelect.replaceChildren(new Option("No screens or windows available"));
  } catch (error) {
    state.sources = [];
    sourceSelect.innerHTML = "<option>Screen permission required</option>";
    showError(error);
  } finally {
    state.loadingSources = false;
    updateSourceControls();
  }
}

function setImage(dataUrl) {
  state.imageDataUrl = dataUrl;
  preview.src = dataUrl;
  preview.hidden = false;
  $("ocr-button").disabled = state.busy || state.monitoring;
  state.messages = [];
  renderMessages();
  $("ocr-status").textContent = "Screenshot ready for OCR.";
  clearAnalysis("Read the screenshot to review its text.");
}

function reviewChanged() {
  updateReviewControls();
  const count = state.messages.filter((message) => message.text.trim()).length;
  $("ocr-status").textContent =
    count === 1 ? "1 line to review" : `${count} lines to review`;
  clearAnalysis(
    count
      ? "Ready to analyze the reviewed text."
      : "No readable text. Check the screenshot or run OCR again.",
  );
}

function renderMessages() {
  messagesContainer.replaceChildren();
  messagesContainer.className = "messages";
  state.messages.forEach((message, index) => {
    const row = document.createElement("div");
    row.className = "message-row";
    const text = document.createElement("textarea");
    text.value = message.text;
    text.setAttribute("aria-label", `Line ${index + 1}`);
    text.addEventListener("input", () => {
      state.messages[index].text = text.value;
      reviewChanged();
    });
    const remove = document.createElement("button");
    remove.textContent = "×";
    remove.setAttribute("aria-label", `Remove line ${index + 1}`);
    remove.addEventListener("click", () => {
      state.messages.splice(index, 1);
      renderMessages();
      reviewChanged();
    });
    row.append(text, remove);
    messagesContainer.append(row);
  });
  updateReviewControls();
}

function applyOcrResult(result) {
  state.messages = (result.lines || []).map((line, index) => ({
    id: `M${index + 1}`,
    text: line.text,
    confidence: line.confidence,
  }));
  renderMessages();
  reviewChanged();
}

function toApiMessages(messages) {
  return messages
    .map((message, index) => ({
      id: `M${index + 1}`,
      speaker: "other",
      text: message.text.trim(),
    }))
    .filter((message) => message.text);
}

async function runOcr() {
  if (!state.imageDataUrl) return;
  setBusy(true, "Releasing model memory, then reading the screenshot locally…");
  try {
    const result = await window.carekoala.ocrImage(state.imageDataUrl);
    applyOcrResult(result);
  } catch (error) {
    showError(error);
  } finally {
    setBusy(false);
  }
}

function renderAnalysis(result) {
  clearSourceMarkers();
  operationStatus.hidden = true;
  state.analysis = result;
  analysisContainer.replaceChildren();
  analysisContainer.className = "analysis";
  const heading = document.createElement("h3");
  heading.textContent = result.status.replaceAll("_", " ");
  if (result.mock)
    heading.textContent = "MOCK TEST — trained model was not run";
  analysisContainer.append(heading);
  if (Number.isInteger(result.score)) {
    heading.textContent = `Danger score: ${result.score}/10 · ${result.level}`;
    const summary = document.createElement("p");
    const checkIn = result.contact_guardian || result.triggerMatches > 0;
    summary.textContent = `Category: ${result.category.replaceAll("_", " ")} · Guardian check-in: ${checkIn ? "Yes" : "No"} · ${result.windows} text windows. Scores describe screen content, not a diagnosis.`;
    analysisContainer.append(summary);
  }
  if (!result.concerns.length && !result.triggerMatches) {
    const text = document.createElement("p");
    text.textContent = result.mock
      ? "This is a keyword demo, not a safety assessment. Quit and start CareKoala without -Mock to analyze with the trained model."
      : Number.isInteger(result.score)
        ? "This score is below the guardian-alert threshold of 6. It is not a guarantee that a person is safe."
        : result.status === "no_clear_concern"
          ? "No listed concern is supported by the supplied text. This is not a guarantee that a person is safe."
          : "More context is needed before interpreting this interaction.";
    analysisContainer.append(text);
  }
  if (result.triggerMatches > 0) {
    const card = document.createElement("div");
    card.className = "analysis-card";
    const title = document.createElement("strong");
    title.textContent = "Personal trigger list";
    const explanation = document.createElement("span");
    explanation.textContent =
      result.triggerMatches === 1
        ? "This text includes 1 word or phrase from your trigger list."
        : `This text includes ${result.triggerMatches} words or phrases from your trigger list.`;
    card.append(title, explanation);
    analysisContainer.append(card);
  }
  for (const concern of result.concerns) {
    const card = document.createElement("div");
    card.className = "analysis-card";
    const title = document.createElement("strong");
    title.textContent = concern.type.replaceAll("_", " ");
    const explanation = document.createElement("span");
    explanation.textContent = concern.explanation;
    card.append(title, explanation);
    const review = reviewSources(concern.evidence_ids);
    if (review) card.append(review);
    analysisContainer.append(card);
  }
  if (result.clarifying_question) {
    const question = document.createElement("p");
    question.className = "question";
    question.textContent = result.clarifying_question;
    analysisContainer.append(question);
  }
  if (result.status === "concern_detected" || result.triggerMatches > 0) {
    stopMonitoring("Paused for guardian recommendation. Restart when ready.");
    showGuardianRecommendation(result);
  }
}

function showGuardianRecommendation(result) {
  $("guardian-reason").textContent =
    result.status === "concern_detected"
      ? "CareKoala found a concern in the text you reviewed. You can ask your paired guardian for help."
      : "This text includes something from your personal trigger list. You can ask your paired guardian for help.";
  $("guardian-status").textContent = "";
  $("guardian-send").disabled = false;
  $("guardian-dismiss").textContent = "Cancel";
  $("guardian-dialog").hidden = false;
  $("guardian-send").focus();
}

function hideGuardianRecommendation() {
  $("guardian-dialog").hidden = true;
}

async function sendGuardianAlert() {
  if (!state.analysis) return;
  $("guardian-send").disabled = true;
  $("guardian-status").textContent = "Sending your short help request…";
  try {
    await window.carekoala.sendGuardianAlert(state.analysis.alertTicket);
    $("guardian-status").textContent =
      "Encrypted check-in request published. Guardian receipt is not yet confirmed.";
    $("guardian-dismiss").textContent = "Close";
  } catch (error) {
    $("guardian-status").textContent =
      error?.message || "The help alert could not be sent.";
    $("guardian-send").disabled = false;
  }
}

async function analyze() {
  const cleaned = toApiMessages(state.messages);
  if (!cleaned.length) return;
  const boundaries = $("boundaries")
    .value.split("\n")
    .map((item) => item.trim())
    .filter(Boolean);
  setBusy(true, "Analyzing locally...");
  try {
    const result = await window.carekoala.analyze({
      conversation_id: `local-${Date.now()}`,
      messages: cleaned,
      boundaries,
    });
    renderAnalysis(result);
  } catch (error) {
    showError(error);
  } finally {
    setBusy(false);
  }
}

$("refresh-sources").addEventListener("click", loadSources);
async function captureFresh(sourceId) {
  const image = await window.carekoala.captureSource(sourceId);
  setImage(image);
}
$("capture-button").addEventListener("click", async () => {
  const source = state.sources[sourceSelect.selectedIndex];
  if (!source) return;
  setBusy(true, "Taking a fresh screenshot…");
  try {
    await captureFresh(source.id);
  } catch (error) {
    showError(error);
  } finally {
    setBusy(false);
  }
});
function stopMonitoring(
  message = "Periodic capture stopped. Any active stage will finish safely.",
) {
  state.monitoring = false;
  clearTimeout(state.timer);
  state.timer = null;
  $("monitor-status").textContent = message;
  setBusy(state.busy);
}
async function captureCycle() {
  if (!state.monitoring) return;
  setBusy(true, "Capturing selected window…");
  try {
    await captureFresh(state.sourceId);
    if (!state.monitoring) return;
    $("monitor-status").textContent = "Reading locally with OCR…";
    const result = await window.carekoala.ocrImage(state.imageDataUrl);
    if (!state.monitoring) return;
    applyOcrResult(result);
    setBusy(true, "OCR finished. Preparing local analysis…");
    const lines = toApiMessages(state.messages);
    if (lines.length) {
      $("monitor-status").textContent = "OCR finished. Analyzing locally…";
      const result = await window.carekoala.analyze({
        conversation_id: `local-${Date.now()}`,
        messages: lines,
        boundaries: $("boundaries")
          .value.split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      if (!state.monitoring) return;
      renderAnalysis(result);
    }
  } catch (error) {
    stopMonitoring(
      "Periodic capture paused after an error. Review the message and restart.",
    );
    showError(error);
  } finally {
    setBusy(false);
    if (state.monitoring) {
      const delay = Number($("capture-interval").value) * 1000;
      $("monitor-status").textContent =
        `Cycle complete. Next capture in ${delay / 1000} seconds.`;
      state.timer = setTimeout(captureCycle, delay);
    }
  }
}
$("monitor-start").addEventListener("click", () => {
  if (state.busy || state.monitoring) return;
  const source = state.sources[sourceSelect.selectedIndex];
  if (!source) {
    showError(new Error("Select a screen or window first."));
    return;
  }
  state.sourceId = source.id;
  state.monitoring = true;
  captureCycle();
});
$("monitor-stop").addEventListener("click", () => stopMonitoring());
window.addEventListener("beforeunload", () => stopMonitoring());
$("upload-button").addEventListener("click", async () => {
  setBusy(true, "Choosing a screenshot…");
  try {
    const value = await window.carekoala.chooseImage();
    if (value) setImage(value);
  } catch (error) {
    showError(error);
  } finally {
    setBusy(false);
  }
});
$("ocr-button").addEventListener("click", runOcr);
$("analyze-button").addEventListener("click", analyze);
$("guardian-send").addEventListener("click", sendGuardianAlert);
$("guardian-dismiss").addEventListener("click", hideGuardianRecommendation);

(async () => {
  try {
    await window.carekoala.health();
  } catch (error) {
    showError(error);
  }
  updateSourceControls();
})();

$("guardian-test-send").addEventListener("click", async () => {
  if (state.testWarningPending) return;
  state.testWarningPending = true;
  $("guardian-test-send").disabled = true;
  $("guardian-test-status").textContent = "Sending encrypted test warning…";
  try {
    await window.carekoala.sendTestWarning();
    $("guardian-test-status").textContent =
      "Test published to ntfy.sh. Ask your guardian to confirm it arrived on their phone.";
  } catch (error) {
    $("guardian-test-status").textContent =
      error.message || "Test warning could not be sent.";
  } finally {
    state.testWarningPending = false;
    $("guardian-test-send").disabled = false;
  }
});
function renderRealStatus(value) {
  if (!value) return;
  $("monitor-heading").textContent = value.running
    ? "Monitoring all screens"
    : state.guardianReady ? "Monitoring is off" : "Set up screen monitoring";
  $("monitor-caption").textContent = value.running
    ? "Real mode checks text on this PC and alerts your guardian when needed."
    : state.guardianReady
      ? "Real mode checks all screens in the background. Test alerts with your guardian before starting."
      : "Pair an Android phone for guardian alerts, or check a screenshot without pairing.";
  $("real-stop").hidden = !value.running;
  $("real-start").hidden = !!value.running;
  $("real-status").textContent =
    (value.status === "Stopped" ? "" : value.status || "") +
    (Number.isInteger(value.score)
      ? ` · Score: ${value.score}/10 (${value.level}, ${value.category.replaceAll("_", " ")})`
      : "") +
    (value.decision === true
      ? " · Check-in: Yes"
      : value.decision === false
        ? " · Check-in: No"
        : "") +
    (value.triggered ? " · Personal trigger word found" : "");
  $("real-start").disabled = value.running;

  const details = $("real-progress");
  if (details) {
    const seconds = ms => Number.isFinite(ms) ? (ms / 1000).toFixed(1) + " s" : "pending";
    details.textContent = [
      `${value.cycles || 0} cycles completed`,
      `${value.skippedOcr || 0} unchanged captures skipped`,
      `Last OCR run ${seconds(value.lastOcrMs)} (${value.recognizedItems ?? "—"} lines)` +
        (state.lite ? " · RapidOCR preview" : ""),
      `Last model run ${seconds(value.lastInferenceMs)}`,
      value.lastCheck ? "Last checked at " + new Date(value.lastCheck).toLocaleTimeString() : "No completed check",
      value.lastPublication
        ? "Alert published at " + new Date(value.lastPublication).toLocaleTimeString() + ". Phone receipt unconfirmed."
        : "No alert published this session",
    ].join(" · ");
  }
}
async function refreshSettings() {
  const value = await window.carekoala.settings();
  $("startup-enabled").checked = value.startAtLogin;
  state.guardianReady = !!value.paired && !!value.guardianRsa;
  $("pair-status").textContent = state.guardianReady
    ? "Keys configured. Your guardian phone receives encrypted check-ins while its receiver is enabled."
    : value.paired
      ? "Alert pairing is saved. Complete guardian unlock setup using the single-code flow."
      : "Pair a phone to enable alerts and guardian unlock.";
  $("pair-badge").textContent = state.guardianReady
    ? "Connected"
    : value.paired
      ? "Finish setup"
      : "Not connected";
  $("pair-badge").className =
    "status " + (state.guardianReady ? "good" : "neutral");
  $("guardian-name").textContent = value.guardianName || "Your guardian";
  $("guardian-summary").textContent = state.guardianReady
    ? `${value.guardianName || "Your guardian"} is paired for private alerts and guardian unlock.`
    : value.paired ? "Finish setting up guardian unlock." : "No guardian paired.";
  $("pair-title").textContent = state.guardianReady ? "Replace guardian" : "Connect a guardian";
  $("delivery-test").hidden = !value.paired;
  $("lockdown-test").hidden = !state.guardianReady;
  $("real-start").textContent = state.guardianReady
    ? "Start real mode"
    : "Pair guardian";
  if (!$("pair-user-name").value)
    $("pair-user-name").value = value.userName || "";
  $("pair-fingerprint").textContent = value.fingerprint
    ? `Fingerprint: ${value.fingerprint}`
    : "";
  state.lite = value.lite === true;
  renderRealStatus(value.auto ?? { running: false, status: "Stopped" });
  $("rsa-status").textContent = value.guardianRsa
    ? "Guardian public key saved · " + value.guardianRsa
    : "Guardian public key required for lockdown protection.";
  renderTriggers(value.triggers);
  return value;
}

function renderTriggers(list) {
  state.triggerList = list || [];
  $("trigger-summary").textContent =
    `Personal trigger words · ${state.triggerList.length} saved`;
  $("trigger-list").replaceChildren(
    ...state.triggerList.map((item) => {
      const row = document.createElement("li");
      const text = document.createElement("span");
      text.textContent = item;
      const remove = document.createElement("button");
      remove.className = "secondary";
      remove.textContent = "Remove";
      remove.setAttribute("aria-label", `Remove ${item}`);
      remove.addEventListener("click", () =>
        saveTriggers(
          state.triggerList.filter((other) => other !== item),
          "Removed.",
        ),
      );
      row.append(text, remove);
      return row;
    }),
  );
}
async function saveTriggers(list, done) {
  const before = state.triggerList.length;
  try {
    renderTriggers(await window.carekoala.saveTriggers(list));
  } catch (error) {
    $("trigger-status").textContent = error.message;
    return false;
  }

  $("trigger-status").textContent =
    list.length > before && state.triggerList.length === before
      ? "That word or phrase is already on your list."
      : done;
  return true;
}
async function addTrigger() {
  const value = $("trigger-input").value.trim();
  if (!value) {
    $("trigger-status").textContent = "Type a word or phrase first.";
    return;
  }
  if (
    await saveTriggers(
      [...state.triggerList, value],
      "Saved. Real mode will watch for it.",
    )
  )
    $("trigger-input").value = "";
}
$("trigger-add").addEventListener("click", addTrigger);
$("trigger-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    addTrigger();
  }
});
const realAction = (fn) => async (event) => {
  const feedback = event.currentTarget.closest("details, .panel")?.querySelector(".action-error");
  if (feedback) feedback.textContent = "";
  try {
    await fn();
  } catch (error) {
    (feedback || $("real-status")).textContent = error.message;
  }
};
$("real-start").addEventListener(
  "click",
  realAction(async () => {
    if (!state.guardianReady) {
      changePage("guardian");
      $("pair-user-name").focus();
      return;
    }
    stopMonitoring();
    renderRealStatus(await window.carekoala.startReal());
  }),
);
$("real-stop").addEventListener(
  "click",
  realAction(async () => renderRealStatus(await window.carekoala.stopReal())),
);
$("startup-enabled").addEventListener(
  "change",
  realAction(async () => {
    try {
      await window.carekoala.setStartup($("startup-enabled").checked);
    } finally {
      await refreshSettings();
    }
  }),
);
$("pair-create").addEventListener(
  "click",
  realAction(async () => {
    const pair = await window.carekoala.createPairing();
    state.pairFingerprint = pair.fingerprint;
    $("pair-code").value = pair.code;
    $("pair-code").hidden = false;
    $("pair-verify").disabled = false;
    await refreshSettings();
  }),
);
$("pair-verify").addEventListener(
  "click",
  realAction(async () => {
    await window.carekoala.verifyPairing(state.pairFingerprint);
    $("pair-code").value = "";
    $("pair-code").hidden = true;
    $("pair-verify").disabled = true;
    await refreshSettings();
  }),
);
$("pair-forget").addEventListener(
  "click",
  realAction(async () => {
    await window.carekoala.forgetPairing();
    $("pair-code").value = "";
    $("pair-code").hidden = true;
    $("pair-verify").disabled = true;
    await refreshSettings();
  }),
);
const offerGuide = setupGuide(() => {
  changePage("guardian");
  if (state.guardianReady) $("guardian-test-send").focus();
  else $("pair-user-name").focus();
});
window.carekoala.onAutoStatus(renderRealStatus);
const initialSettings = refreshSettings().catch((error) => {
  $("monitor-caption").textContent = "Could not load saved settings.";
  $("real-status").textContent = error.message;
  $("pair-status").textContent = error.message;
  $("pair-badge").textContent = "Unavailable";
});

$("rsa-import").addEventListener("click", async () => {
  $("rsa-import").disabled = true;
  try {
    await window.carekoala.importGuardianKey(
      $("rsa-code").value.trim(),
      $("rsa-fingerprint").value.trim(),
    );
    $("rsa-code").value = "";
    $("rsa-fingerprint").value = "";
    await refreshSettings();
  } catch (error) {
    $("rsa-status").textContent = error.message;
  } finally {
    $("rsa-import").disabled = false;
  }
});
$("lockdown-demo").addEventListener(
  "click",
  realAction(async () => {
    stopMonitoring();
    await window.carekoala.lockdownDemo();
  }),
);
function renderDomain(s) {
  $("domain-status").textContent =
    s.message + (s.count ? ` (${s.count.toLocaleString()} domains)` : "");
}
for (const [id, mode] of [
  ["domain-enable", "Enable"],
  ["domain-update", "Update"],
  ["domain-disable", "Disable"],
]) {
  $(id).addEventListener("click", async () => {
    for (const button of ["domain-enable", "domain-update", "domain-disable"])
      $(button).disabled = true;
    $("domain-status").textContent =
      "Waiting for Windows administrator approval and blocklist update…";
    try {
      renderDomain(await window.carekoala.domainChange(mode));
    } catch (e) {
      $("domain-status").textContent = e.message;
    } finally {
      for (const button of ["domain-enable", "domain-update", "domain-disable"])
        $(button).disabled = false;
    }
  });
}
window.carekoala
  .domainStatus()
  .then(renderDomain)
  .catch((e) => {
    $("domain-status").textContent = e.message;
  });

function renderPairing(value) {
  if (!value) return;
  const active = !!value.code;
  $("pairing-invite").hidden = !active;
  $("pairing-cancel").hidden = !active;
  $("pairing-code").value = value.code || "";
  if (value.qr) $("pairing-qr").src = value.qr;
  else $("pairing-qr").removeAttribute("src");
  $("pairing-expiry").textContent = value.expires
    ? `Expires at ${new Date(value.expires * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}. Keep this PC online until pairing finishes.`
    : "";
  $("pairing-message").textContent = value.message || "";
  $("pairing-confirm").hidden = value.phase !== "confirm";
  $("pairing-candidate").textContent =
    `${value.candidate || "Your guardian"} is ready to connect`;
  if (active && value.code !== state.shownInvitation) {
    requestAnimationFrame(() =>
      $("pairing-invite").scrollIntoView({
        block: "center",
        behavior: "smooth",
      }),
    );
    state.shownInvitation = value.code;
  }
  if (value.phase === "confirm" && state.shownPairingPhase !== "confirm")
    requestAnimationFrame(() =>
      $("pairing-confirm").scrollIntoView({
        block: "center",
        behavior: "smooth",
      }),
    );
  state.shownPairingPhase = value.phase;
  if (value.phase === "complete")
    refreshSettings().then(() => {
      if (!$("page-guardian").hidden && !$("guide").open && state.guardianReady)
        $("guardian-test-send").focus();
    }).catch((e) => {
      $("pairing-message").textContent = e.message;
    });
}
async function pairingAction(action) {
  for (const id of ["pairing-start", "pairing-approve", "pairing-cancel"])
    $(id).disabled = true;
  try {
    renderPairing(await action());
  } catch (e) {
    $("pairing-message").textContent = e.message;
    $("pairing-message").scrollIntoView({block: "nearest"});
  } finally {
    for (const id of ["pairing-start", "pairing-approve", "pairing-cancel"])
      $(id).disabled = false;
  }
}
$("pairing-start").addEventListener("click", () =>
  pairingAction(async () => {
    if (
      state.guardianReady &&
      !confirm(
        "Replace the current guardian connection? It stays connected until the new guardian is approved.",
      )
    )
      return window.carekoala.pairingStatus();
    stopMonitoring();
    return window.carekoala.beginPairing($("pair-user-name").value);
  }),
);
$("pairing-approve").addEventListener("click", () =>
  pairingAction(() => window.carekoala.approvePairing()),
);
$("pairing-cancel").addEventListener("click", () =>
  pairingAction(() => window.carekoala.cancelPairing()),
);
$("pairing-copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("pairing-code").value);
    $("pairing-message").textContent =
      "Single code copied. Share it privately with your guardian.";
  } catch {
    $("pairing-code").select();
    $("pairing-message").textContent =
      "Select and copy the code, then share it privately.";
  }
});
window.carekoala.onPairingState(renderPairing);
const initialPairing = window.carekoala
  .pairingStatus()
  .then((pairing) => {
    renderPairing(pairing);
    return pairing;
  })
  .catch((e) => {
    $("pairing-message").textContent = e.message;
  });
Promise.all([initialSettings, initialPairing]).then(([settings, pairing]) => {
  if (!state.guardianReady && !state.busy && !state.shownInvitation && $("real-stop").hidden)
    offerGuide(settings, pairing);
});
