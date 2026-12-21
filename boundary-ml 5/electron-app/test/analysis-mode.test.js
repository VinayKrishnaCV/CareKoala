const test=require('node:test');
const assert=require('node:assert/strict');
const {mockMode,endpoint,validateResult,requireModel,localEndpoint}=require('../analysis-mode');
const model = 'CareKoala Llama-3.2-1B Q4_K_M + LoRA V5 Protect';

test('local analysis accepts only loopback origins', () => {
  assert.equal(localEndpoint(), 'http://127.0.0.1:8765');
  assert.equal(localEndpoint('http://localhost:9876/'), 'http://localhost:9876');
  assert.equal(localEndpoint('http://[::1]:8765'), 'http://[::1]:8765');
  for (const url of ['https://example.org', 'http://localhost.example.org',
                     'http://user@localhost', 'http://127.0.0.1/private', 'file:///tmp']) {
    assert.throws(() => localEndpoint(url), /local backend/);
  }
});

test('reused backends and scored responses must declare V5 Protect', () => {
  const safe = {score:0,category:'safe',contact_guardian:false,status:'no_clear_concern'};
  assert.equal(requireModel({status:'ok',model}).model, model);
  for (const previous of [undefined, 'CareKoala v2', 'CareKoala V4 Context']) {
    assert.throws(() => requireModel({status:'ok', model:previous}), /V5 Protect/);
    assert.throws(() => validateResult({...safe,model:previous},false), /V5 Protect/);
  }
});
test('normal and periodic analysis use real inference even with inherited mock environment',()=>{
 const previous=process.env.CAREKOALA_MOCK;process.env.CAREKOALA_MOCK='1';
 try{assert.equal(mockMode(['electron','.']),false);assert.equal(endpoint(false,false),'/analyze/real');}
 finally{if(previous===undefined)delete process.env.CAREKOALA_MOCK;else process.env.CAREKOALA_MOCK=previous;}
});
test('mock needs an explicit flag and real mode always bypasses it',()=>{
 assert.equal(mockMode(['electron','.','--mock']),true);
 assert.equal(endpoint(true,false),'/analyze/mock');assert.equal(endpoint(true,true),'/analyze/real');
});
test('unscored mock/old results cannot appear as a real safety result',()=>{
 const demo={status:'no_clear_concern',concerns:[]};
 assert.throws(()=>validateResult(demo,false),/did not return/);
 assert.equal(validateResult(demo,true).mock,true);
 assert.equal(validateResult({model,score:8,category:'self_harm',contact_guardian:true,status:'concern_detected'},false).score,8);
});
