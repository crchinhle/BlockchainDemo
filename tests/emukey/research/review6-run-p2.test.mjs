import {test} from 'node:test';
import assert from 'node:assert/strict';
import {buildUnits} from '../../../tooling/emukey/research/review6-run-p2.mjs';

const common=new Set(['licenses','rate','durationMs','warmupMs','cacheMs','tokenMs','concurrency','timeoutMs','repetitions','distribution','purpose','revokeAtMs','revokeMode','pollMs','seed','strategies','probeScheduler','probeConcurrency']);
test('formal plans are reproducible and use supported input keys',()=>{
 for(const [phase,count] of [['e07',24],['e08',52],['e09',54]]){
  const units=buildUnits(phase);assert.equal(units.length,count);assert.deepEqual(units,buildUnits(phase));assert.equal(new Set(units.map(u=>u.id)).size,count);
  const allowed=new Set(common);if(phase!=='e09'){allowed.add('probeMode');if(phase==='e07')allowed.add('blockIntervalMs');}
  for(const u of units){for(const key of Object.keys(u.config))assert.ok(allowed.has(key),`${phase}: ${key}`);if(phase!=='e09'){assert.ok(u.phiMs>=0&&u.phiMs<10000);assert.equal(u.config.revokeAtMs,10000+u.phiMs);assert.equal(u.config.seed,(phase==='e07'?17101:15101)+u.block-1);}else assert.equal(u.config.seed,16101+u.block-1+100*(Number(u.setting.slice(1))-1));}
 }
});
test('revocation blocks reverse the preceding block',()=>{
 for(const phase of ['e07','e08']){const units=buildUnits(phase),blocks=phase==='e07'?6:12;for(let b=1;b<=blocks;b+=2){const key=u=>phase==='e07'?`${u.config.blockIntervalMs}-${u.config.revokeMode}`:`${u.config.rate}-${u.config.revokeMode}`;assert.deepEqual(units.filter(u=>u.block===b+1).map(key),units.filter(u=>u.block===b).map(key).reverse());}}
});
test('smoke plans cover the requested combinations',()=>{
 assert.equal(buildUnits('smoke-e07').length,2);assert.equal(buildUnits('smoke-e08').length,3);assert.equal(buildUnits('smoke-e08').filter(u=>u.config.probeMode==='none').length,1);assert.equal(buildUnits('smoke-e09').length,9);
});
