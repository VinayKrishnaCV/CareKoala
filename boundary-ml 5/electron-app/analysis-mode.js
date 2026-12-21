const EXPECTED_MODEL = "CareKoala Llama-3.2-1B Q4_K_M + LoRA V5 Protect";

function mockMode(argv) {
  return argv.includes("--mock");
}
function endpoint(mock, real) {
  return mock && !real ? "/analyze/mock" : "/analyze/real";
}
function validateResult(result, mock) {
  if (mock) return { ...result, mock: true };
  if (
    !Number.isInteger(result.score) ||
    result.score < 0 ||
    result.score > 10 ||
    typeof result.category !== "string" ||
    result.contact_guardian !== result.score >= 6 ||
    result.status !==
      (result.score >= 6 ? "concern_detected" : "no_clear_concern")
  )
    throw new Error(
      "The backend did not return a trained-model score. Quit and restart CareKoala; a mock or outdated response was rejected.",
    );
  return requireModel(result);
}

function localEndpoint(configured) {
  const url = new URL(configured || "http://127.0.0.1:8765");
  if (
    !["http:", "https:"].includes(url.protocol) ||
    !["127.0.0.1", "[::1]", "localhost"].includes(url.hostname) ||
    url.username || url.password || url.pathname !== "/" || url.search || url.hash
  ) throw new Error("CareKoala requires a local backend on this PC.");
  return url.origin;
}

function requireModel(info) {
  if (info?.model !== EXPECTED_MODEL)
    throw new Error(
      "CareKoala requires V5 Protect. Quit CareKoala from the tray, stop any older local backend and reopen the app.",
    );
  return info;
}

module.exports = { mockMode, endpoint, validateResult, requireModel, localEndpoint };

