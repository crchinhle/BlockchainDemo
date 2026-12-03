import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {probeScheduler} from '../../../tooling/emukey/research/probe-scheduler.mjs';
const results=[];
for(const delay of [20,100,300,1000,'timeout','abnormal']){
 const rows=[],start=performance.now();let active=0,max=0;
 await probeScheduler({cohort:'test',stopped:()=>performance.now()-start>1250,record:async r=>rows.push(r),request:async()=>{
  active++;max=Math.max(max,active);await new Promise(r=>setTimeout(r,typeof delay==='number'?delay:300));active--;
  if(delay==='timeout'){const e=new Error();e.name='TimeoutError';throw e;}
  if(delay==='abnormal')throw new TypeError('malformed response');
  return {decision:performance.now()-start<550?'ALLOW':'DENY',reason:performance.now()-start<550?undefined:'TOKEN_INVALIDATED'};
 }});
 const slots=rows.filter(r=>r.type==='probe-slot'),probes=rows.filter(r=>r.type==='probe');
 assert.equal(max,1);assert.equal(slots.length,probes.length+slots.filter(r=>r.outcome==='DROPPED').length);
 assert(slots.every((r,i)=>r.sequence===i));assert(probes.every(r=>r.endedMonoMs>=r.startedMonoMs&&r.startedMonoMs>=r.scheduledMonoMs-2));
 if(typeof delay==='number'&&delay>=300)assert(slots.some(r=>r.outcome==='DROPPED'));
 if(delay==='timeout')assert(probes.every(r=>r.decision==='TIMEOUT'));
 results.push({delay,maxInFlight:max,slots:slots.length,probes:probes.length,dropped:slots.filter(r=>r.outcome==='DROPPED').length,rows});
}
const start=performance.now(),times={};await Promise.all(['slow','fast'].map(cohort=>probeScheduler({cohort,stopped:()=>performance.now()-start>450,record:async r=>{if(r.type==='probe')times[cohort]=(times[cohort]??0)+1;},request:async()=>{await new Promise(r=>setTimeout(r,cohort==='slow'?1000:20));return {decision:'ALLOW'};}})));assert(times.fast>times.slow);
await writeFile(process.argv[2],JSON.stringify({kind:'UNIT_REAL_TIMER',status:'PASS',results,independence:times},null,2),{flag:'wx'});console.log('SCHEDULER PASS');
