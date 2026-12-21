const test = require("node:test");
const assert = require("node:assert/strict");
const { encodeFrames, parseFrames } = require("../ocr-frames");
const { AutoMode, screenDigest } = require("../auto-mode");

test("OCR stream preserves binary frame boundaries", () => {
  const first = Buffer.from([0, 255, 10]);
  const second = Buffer.from([2]);
  assert.deepEqual([...Buffer.concat([...encodeFrames([first, second])])],
    [0, 0, 0, 3, 0, 255, 10, 0, 0, 0, 1, 2]);
  assert.throws(() => [...encodeFrames([])]);
  assert.throws(() => [...encodeFrames([Buffer.alloc(0)])]);
  assert.throws(() => [...encodeFrames([Buffer.alloc(15 * 1024 * 1024 + 1)])]);
  assert.throws(() => parseFrames('[{"lines":[]}]', 2));
  assert.throws(() => parseFrames('[{}]', 1));
});

test("one OCR job reads two displays in order before the score is requested", async () => {
  let jobs = 0;
  const screens = [Buffer.from("one"), Buffer.from("two")];
  const mode = new AutoMode({
    capture: async () => screens,
    frameKey: screenDigest,
    ocrScreens: async images => {
      jobs++;
      return images.map(data => ({lines: [{text: String(data)}]}));
    },
    hash: text => text,
    decide: async rows => {
      assert.deepEqual(rows.map(r => [r.id, r.text]), [["M1", "one"], ["M2", "two"]]);
      return false;
    },
    changed: state => { if (state.status === "Screen unchanged") mode.stop(); },
  });
  mode.start();
  await mode.pending;
  assert.equal(mode.snapshot().error, null);
  assert.equal(mode.cycles, 2);
  assert.equal(jobs, 1);
  assert.equal(mode.snapshot().decision, false);
  assert.equal(mode.snapshot().skippedOcr, 1);
  assert.ok(Number.isInteger(mode.snapshot().lastOcrMs));
  assert.ok(Number.isInteger(mode.snapshot().lastInferenceMs));
});
