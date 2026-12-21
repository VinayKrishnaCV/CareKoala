function batches(messages) {
  const parts = messages.flatMap((m) => {
    const text = m.text.trim();
    if (!text) return [];
    if (text.length <= 2000) return [{ ...m, text }];
    const segments = [];
    for (let start = 0; start < text.length;) {
      let end = Math.min(start + 2000, text.length);
      if (end < text.length && text.codePointAt(end - 1) > 0xffff) end--;
      const part = text.slice(start, end);
      if (part.trim()) {
        segments.push({ ...m, id: `${m.id}.${segments.length + 1}`, text: part });
      }
      start = end;
    }
    return segments;
  });
  const result = [];
  for (let start = 0; start < parts.length; ) {
    let end = start,
      size = 0;
    while (
      end < parts.length &&
      end - start < 40 &&
      size + parts[end].text.length <= 6000
    ) {
      size += parts[end++].text.length;
    }
    result.push(parts.slice(start, end));
    if (end === parts.length) break;
    start = Math.max(start + 1, end - 4);
  }
  return result;
}
function* screenRequests(payload, grouped) {
  const parts = batches(payload.messages);
  if (!parts.length) throw new Error("No readable screen text.");
  const width = grouped ? 4 : 1;
  for (let i = 0; i < parts.length; i += width) {
    const requests = parts.slice(i, i + width).map(messages => ({
      conversation_id: payload.conversation_id, boundaries: payload.boundaries, messages,
    }));
    yield requests.length === 1 ? requests[0] : { requests };
  }
}

function merge(results) {
  const scored = results.filter((r) => Number.isInteger(r.score));
  if (scored.length) {
    if (scored.length !== results.length)
      throw new Error("Incomplete trained-model results");
    const best = scored.reduce((a, b) => (b.score > a.score ? b : a));
    return {
      ...best,
      windows: scored.reduce((n, r) => n + (r.windows || 0), 0),
    };
  }
  const concerns = new Map();
  for (const result of results)
    for (const c of result.concerns) {
      const existing = concerns.get(c.type);
      if (!existing)
        concerns.set(c.type, { ...c, evidence_ids: [...c.evidence_ids] });
      else
        existing.evidence_ids = [
          ...new Set([...existing.evidence_ids, ...c.evidence_ids]),
        ];
    }
  if (concerns.size)
    return {
      status: "concern_detected",
      concerns: [...concerns.values()],
      clarifying_question: null,
    };
  return (
    results.find((r) => r.status === "insufficient_context") || {
      status: "no_clear_concern",
      concerns: [],
      clarifying_question: null,
    }
  );
}
function protectPipe(stream) {
  stream.on("error", (error) => {
    if (error.code !== "EPIPE" && error.code !== "ERR_STREAM_DESTROYED")
      throw error;
  });
}
module.exports = { batches, merge, protectPipe, screenRequests };
