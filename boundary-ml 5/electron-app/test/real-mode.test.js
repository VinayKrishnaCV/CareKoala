const {test}=require('node:test');
const assert=require('node:assert/strict');
const {AutoMode, screenDigest}=require('../auto-mode');

test('native image digests include geometry, all pixels, display order and triggers', () => {
  const image = (width, height, pixels) => ({
    getSize: () => ({ width, height }),
    toBitmap: () => Buffer.from(pixels),
    toPNG: () => assert.fail('unchanged screens must not be compressed'),
  });
  const a = image(2, 1, [1, 2]);
  const b = image(2, 1, [1, 3]);
  assert.equal(screenDigest([a]), screenDigest([image(2, 1, [1, 2])]));
  assert.notEqual(screenDigest([a]), screenDigest([b]));
  assert.notEqual(screenDigest([a]), screenDigest([image(1, 2, [1, 2])]));
  assert.notEqual(screenDigest([a, b]), screenDigest([b, a]));
  assert.notEqual(screenDigest([a]), screenDigest([a], ['added']));
  assert.throws(() => screenDigest([image(0, 0, [])]), /unavailable/);
});

test('unchanged displays skip OCR until a display or personal trigger changes', async () => {
  const frames = [
    ['a', 'bc'], ['a', 'bc'], ['a', 'bc'], ['ab', 'c'], ['ab', 'c'], ['ab', 'd'],
  ];
  let index = 0, reads = 0, checks = 0, alerts = 0;
  const list = [];
  const auto = new AutoMode({
    capture: async () => {
      if (index === 2) list.push('bc');
      if (index === frames.length) { auto.stop(); return []; }
      return frames[index++];
    },
    frameKey: images => screenDigest(images, list),
    ocr: async image => { reads++; return {lines: [{text: image}]}; },
    hash: text => text,
    triggers: rows => list.filter(word => rows.some(row => row.text === word)),
    decide: async () => { checks++; return false; },
    alert: async () => { alerts++; return 'published'; },
  });
  auto.start();
  await auto.pending;
  assert.equal(auto.snapshot().error, null);
  assert.equal(auto.cycles, 6);
  assert.equal(reads, 8);
  assert.equal(checks, 4);
  assert.equal(alerts, 1);
  assert.equal(auto.snapshot().triggered, false);
});

test('incomplete OCR and unavailable decisions retry on identical frames', async () => {
  let captures = 0, checks = 0, reads = 0;
  const auto = new AutoMode({
    capture: async () => {
      if (++captures === 5) auto.stop();
      return ['one', 'two'];
    },
    frameKey: screenDigest,
    ocr: async image => {
      reads++;
      return {lines: [{text: image === 'two' && captures === 1 ? '' : image}]};
    },
    hash: text => text,
    decide: async () => ++checks === 2 ? null : false,
  });
  auto.start();
  await auto.pending;
  assert.equal(auto.snapshot().error, null);
  assert.equal(reads, 6);
  assert.equal(checks, 3);
  assert.equal(auto.snapshot().decision, false);
});

test('stop cancels the idle wait and restarting reads the screen again', async () => {
  let reads = 0;
  const auto = new AutoMode({
    capture: async () => ['stationary'],
    frameKey: screenDigest,
    hash: text => text,
    ocr: async () => { reads++; return {lines: [{text: 'test'}]}; },
    decide: async () => false,
    changed: ({status}) => {
      if (status === 'Screen unchanged') setImmediate(() => auto.stop());
    },
  });
  for (let i = 1; i <= 2; i++) {
    auto.start();
    await auto.pending;
    assert.equal(auto.status, 'Stopped');
    assert.equal(auto.cycles, 2);
    assert.equal(reads, i);
    assert.equal(auto.wake, null);
  }
});
test('changing trigger matches on stationary text refreshes the check-in decision', async () => {
  const matches = [false, true, true, false];
  let cycle = -1;
  let alerts = 0;
  let checks = 0;
  const decisions = [];
  const auto = new AutoMode({
    capture: async () => {
      if (cycle >= 0) decisions.push(auto.snapshot().decision);
      if (++cycle === matches.length) auto.stop();
      return ['screen'];
    },
    ocr: async () => ({ lines: [{ text: 'sample' }] }),
    hash: text => text,
    triggers: () => matches[cycle] ? ['sample'] : [],
    decide: async () => {
      checks++;
      return false;
    },
    alert: async () => {
      alerts++;
      return 'published';
    },
  });
  auto.start();
  await auto.pending;
  assert.deepEqual(decisions, [false, true, true, false]);
  assert.equal(alerts, 1);
  assert.equal(checks, 3);
});

test('blank OCR clears the displayed result and preserves the last successful check', async () => {
  let cycle = 0;
  let lastCheck;
  const auto = new AutoMode({
    capture: async () => {
      if (++cycle === 2) lastCheck = auto.snapshot().lastCheck;
      if (cycle === 3) auto.stop();
      return ['screen'];
    },
    ocr: async () => ({ lines: cycle === 1 ? [{ text: 'sample' }] : [] }),
    hash: text => text,
    decide: async () => {
      auto.score = 6;
      auto.level = 'moderate';
      auto.category = 'sample';
      return true;
    },
    alert: async () => 'published',
  });
  auto.start();
  await auto.pending;
  const result = auto.snapshot();
  assert.ok(lastCheck);
  assert.equal(result.lastCheck, lastCheck);
  assert.equal(result.recognizedItems, 0);
  assert.equal(result.score, null);
  assert.equal(result.level, null);
  assert.equal(result.category, null);
  assert.equal(result.decision, null);
  assert.ok(result.lastPublication);
});
test('completion-driven stages do not overlap, unchanged text skips model, positive streak sends once',async()=>{
 let auto,captures=0,ocrActive=false,decisions=0,alerts=0;
 const texts=['same','same','changed','negative'];
 auto=new AutoMode({capture:async()=>{captures++;return ['screen'];},ocr:async()=>{assert.equal(ocrActive,false);ocrActive=true;await new Promise(r=>setImmediate(r));ocrActive=false;return {lines:[{text:texts[captures-1]}]};},hash:s=>s,
 decide:async()=>{assert.equal(ocrActive,false);decisions++;return captures<4;},alert:async()=>{alerts++;return 'published';},changed:()=>{if(auto.status==='Guardian check-in recommended: No')auto.stop();}});
 auto.start();await auto.pending;
 assert.equal(captures,4);assert.equal(decisions,3);assert.equal(alerts,1);
});
test('stop during OCR prevents inference and sending',async()=>{
 let release,entered;const ready=new Promise(r=>entered=r);const hold=new Promise(r=>release=r);
 let model=0;const auto=new AutoMode({capture:async()=>['x'],ocr:async()=>{entered();await hold;return {lines:[{text:'otp'}]};},hash:s=>s,decide:async()=>{model++;return true;},alert:async()=>{throw Error('must not send');}});
 auto.start();await ready;auto.stop();assert.throws(()=>auto.start(),/finishing/);release();await auto.pending;assert.equal(model,0);
});
test('transport failure pauses instead of repeatedly publishing',async()=>{
 const auto=new AutoMode({capture:async()=>['x'],ocr:async()=>({lines:[{text:'otp'}]}),hash:s=>s,decide:async()=>true,alert:async()=>{throw Error('offline');}});
 auto.start();await auto.pending;assert.equal(auto.running,false);assert.equal(auto.status,'Paused: offline');
 assert.equal(auto.snapshot().error,'offline');assert.equal(auto.snapshot().recognizedItems,1);
 assert.ok(auto.snapshot().lastCheck);assert.equal(auto.snapshot().lastPublication,null);
});

test('real mode retains progress and publication after the next capture starts',async()=>{
 let auto,captures=0;
 auto=new AutoMode({capture:async()=>{if(++captures===2)auto.stop();return ['x'];},ocr:async()=>({lines:[{text:'sample'}]}),hash:s=>s,decide:async()=>true,alert:async()=>'published'});
 auto.start();await auto.pending;
 const snapshot=auto.snapshot();assert.equal(snapshot.cycles,1);assert.equal(snapshot.recognizedItems,1);
 assert.ok(snapshot.lastPublication);assert.ok(snapshot.lastCheck);
});
