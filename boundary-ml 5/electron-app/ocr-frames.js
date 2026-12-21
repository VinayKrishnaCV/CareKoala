const MAX_BYTES = 15 * 1024 * 1024;

function* encodeFrames(images) {
  if (!images.length) throw new Error("No screens captured.");
  for (const image of images) {
    if (!Buffer.isBuffer(image) || !image.length || image.length > MAX_BYTES)
      throw new Error("Expected a captured image up to 15 MB.");
    const header = Buffer.alloc(4);
    header.writeUInt32BE(image.length);
    yield header;
    yield image;
  }
}

function parseFrames(stdout, count) {
  const results = JSON.parse(stdout);
  if (!Array.isArray(results) || results.length !== count ||
      results.some((item) => !Array.isArray(item?.lines)))
    throw new Error("Incomplete OCR response.");
  return results;
}

module.exports = { encodeFrames, parseFrames };
