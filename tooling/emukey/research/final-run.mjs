// Frozen, resumable final campaign using the existing HTTP generator.
import {readFile,writeFile,mkdir,readdir,open} from 'node:fs/promises';
import {resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {spawn,execFileSync} from 'node:child_process';
import {unlinkSync,renameSync} from 'node:fs';
const repo=resolve(dirname(fileURLToPath(import.meta.url)),'../../..'),root=resolve(process.argv[2]),phase=process.argv[3];
if(!['smoke','pilot','pilot-revocation','e03','e02','pilot-e02c','e02c'].includes(phase))throw new Error('phase required');
const sha=b=>createHash('sha256').update(b).digest('hex');
const source=JSON.parse(await readFile(resolve(root,'source-provenance.json')));
const lock=resolve(root,'campaign.lock');
try{const prior=JSON.parse(await readFile(lock));let alive=true;try{process.kill(prior.pid,0);}catch{alive=false;}if(alive)throw new Error('CAMPAIGN_ALREADY_RUNNING');renameSync(lock,lock+'.interrupted-'+Date.now());}catch(e){if(e.code!=='ENOENT')throw e;}
await writeFile(lock,JSON.stringify({pid:process.pid,phase,startedAt:new Date().toISOString()}),{flag:'wx'});
process.on('exit',()=>{try{unlinkSync(lock);}catch{}});
for(const [p,h] of Object.entries(source.hashes))if(sha(await readFile(resolve(repo,p)))!==h)throw new Error('SOURCE_CHANGED '+p);
const rpc=async method=>{const r=await fetch('http://127.0.0.1:58545',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:1,method,params:[]})});const v=await r.json();if(v.error)throw new Error('CHAIN_RPC_FAILED');return v.result;};
if(await rpc('eth_chainId')!=='0x7a69')throw new Error('WRONG_CHAIN');
if((await rpc('hardhat_metadata')).instanceId!==source.hardhat.instanceId)throw new Error('CHAIN_INSTANCE_CHANGED');
const base={licenses:10,rate:50,durationMs:120000,warmupMs:15000,cacheMs:1000,tokenMs:800,concurrency:64,timeoutMs:10000,repetitions:1,seed:8101,distribution:'hot80',purpose:'formal',revokeAtMs:null,revokeMode:'direct',pollMs:10000};
const permutations=['ABC','ACB','BAC','BCA','CAB','CBA'];let random=20261114;
function shuffle(a){for(let i=a.length-1;i>0;i--){random=(Math.imul(random,1664525)+1013904223)>>>0;const j=random%(i+1);[a[i],a[j]]=[a[j],a[i]];}return a;}
const units=[];let previousE02Order;
if(phase==='e02c'||phase==='pilot-e02c')for(let block=0;block<(phase==='e02c'?6:1);block++){
 const combos=[];for(const rate of [50,100])for(const revokeMode of ['delivered','missed'])combos.push({rate,revokeMode});
 const ordered=block%2?[...previousE02Order].reverse():shuffle(combos);previousE02Order=ordered;
 for(const [position,c] of ordered.entries())units.push({id:`b${block+1}-r${c.rate}-${c.revokeMode}`,block:block+1,position,config:{...base,...c,cacheMs:12000,tokenMs:12000,seed:12101+block,durationMs:60000,revokeAtMs:10000,strategies:['HYBRID'],probeScheduler:'independent',probeConcurrency:1,purpose:phase==='e02c'?'formal':'pilot'}});
}else if(phase==='e03')for(const rate of [50,100]){
 const orders=shuffle([...permutations,...permutations]);
 for(let block=0;block<12;block++)for(const [position,label] of [...orders[block]].entries())units.push({id:`r${rate}-b${block+1}-${label}`,block:block+1,label,position,order:orders[block],config:{...base,rate,seed:8101+block+(rate===100?100:0),cacheMs:label==='A'?1000:5000,strategies:[label==='C'?'DIRECT_ONCHAIN':'HYBRID']}});
}else if(phase==='e02')for(let block=0;block<6;block++){
 const combos=[];for(const rate of [50,100])for(const cacheMs of [1000,5000])for(const revokeMode of ['delivered','missed'])combos.push({rate,cacheMs,revokeMode});
 const ordered=block%2?[...previousE02Order].reverse():shuffle(combos);previousE02Order=ordered;
 for(const [position,c] of ordered.entries())units.push({id:`b${block+1}-r${c.rate}-c${c.cacheMs}-${c.revokeMode}`,block:block+1,position,config:{...base,...c,seed:9101+block,durationMs:60000,revokeAtMs:10000,strategies:['HYBRID']}});
}else {
 if(phase!=='pilot-revocation')for(const [position,label] of ['A','B','C'].entries())units.push({id:label,block:1,position,label,config:{...base,purpose:phase,seed:10101,rate:phase==='smoke'?5:100,durationMs:phase==='smoke'?2000:20000,warmupMs:phase==='smoke'?100:5000,cacheMs:label==='A'?1000:5000,strategies:[label==='C'?'DIRECT_ONCHAIN':'HYBRID']}});
 for(const revokeMode of ['delivered','missed'])units.push({id:revokeMode,block:2,config:{...base,purpose:phase==='smoke'?'smoke':'pilot',rate:phase==='smoke'?5:100,durationMs:60000,warmupMs:phase==='smoke'?100:5000,revokeAtMs:10000,revokeMode,strategies:['HYBRID']}});
}
const dir=resolve(root,phase==='e03'?'e03-abba':phase==='e02'?'e02-revoke-under-load':phase==='e02c'?'e02c-valid-old-token':phase);await mkdir(resolve(dir,'raw'),{recursive:true});
const plan={phase,randomizationSeed:20261114,createdFromCommit:source.commit,sourceHash:sha(Buffer.from(JSON.stringify(source.hashes))),instanceId:source.hardhat.instanceId,units,primary:'paired goodput B-A by independent block, separate rates; C and F co-vary',exclusions:['wrong chain/source/config','missing raw or incomplete schedule','missing required traces','system interruption >60s resource gap','E02 missing precondition, event/poll proof or 13s followup'],retain:['overload','drops','timeouts','technical errors','all failed attempts'],timeoutBoundary:'per HTTP exchange; four exchanges per logical operation',freshness:'A C=F=1000; B C=F=5000; Direct no cache, source freshness=5000, T=800',clock:'single Windows host wall clock; monotonic within each process; no measured interprocess skew bound'};
const planPath=resolve(dir,'experiment-plan.json');
if(phase.includes('e02c'))Object.assign(plan,{profile:'E02C_VALID_OLD_TOKEN',primary:'independent revocation with paired cohorts; minimum old-token remaining at confirmation 2000ms; classify every failed precondition separately, no performance exclusion',freshness:'C=F=T=12000ms',observer:'two fixed monotonic 100ms schedules, concurrency1 per cohort, same process as generator, separate traffic and explicit dropped slots',plannedRuns:units.length});
try{await writeFile(planPath,JSON.stringify(plan,null,2),{flag:'wx'});}catch(e){if(e.code!=='EEXIST')throw e;if(JSON.stringify(JSON.parse(await readFile(planPath)))!==JSON.stringify(plan))throw new Error('FROZEN_PLAN_CHANGED');}
try{await writeFile(resolve(dir,'run-order.csv'),'run,block,position,label,order,rate,cache_ms,seed\n'+units.map(u=>[u.id,u.block,u.position??'',u.label??'',u.order??'',u.config.rate,u.config.cacheMs,u.config.seed].join(',')).join('\n')+'\n',{flag:'wx'});}catch(e){if(e.code!=='EEXIST')throw e;}
async function validate(folder,u){
 try{
  const sums=JSON.parse(await readFile(resolve(folder,'checksums.json')));for(const [p,h] of Object.entries(sums))if(sha(await readFile(resolve(folder,p)))!==h)throw new Error('CHECKSUM '+p);
  const names=(await readdir(folder)).filter(n=>n.endsWith('.ndjson'));const rows=(await Promise.all(names.map(n=>readFile(resolve(folder,n),'utf8')))).flatMap(t=>t.trim().split('\n').map(JSON.parse));
  const ends=rows.filter(r=>r.type==='end'),samples=rows.filter(r=>r.type==='sample'),server=rows.find(r=>r.type==='manifest')?.server;
  if(ends.length!==1||ends[0].state!=='COMPLETED'||samples.length!==u.config.rate*u.config.durationMs/1000||new Set(samples.map(s=>s.sequence)).size!==samples.length)throw new Error('INCOMPLETE_SCHEDULE');
  if(server?.verifierTiming.configuredCacheMs!==u.config.cacheMs||server?.verifierTiming.tokenMs!==u.config.tokenMs)throw new Error('CONFIG_MISMATCH');
  if(samples.some(s=>s.responseReceived&&!s.trace?.issue))throw new Error('MISSING_TRACE');
  const resources=rows.filter(r=>r.type==='resource');if(resources.some((r,i)=>i&&r.generator.at-resources[i-1].generator.at>60000))throw new Error('RESOURCE_GAP');
  if(u.config.revokeMode!=='direct'){
   const ref=rows.find(r=>r.type==='revocation')?.result.referenceAt,pre=rows.find(r=>r.type==='precondition');
   if(!pre?.bothAllowed||!ref||pre.at>ref)throw new Error('INVALID_PRECONDITION');
   for(const cohort of ['old-token','refresh'])if(!rows.some(r=>r.type==='probe'&&r.cohort===cohort&&r.startedAt>=ref+13000))throw new Error('SHORT_FOLLOWUP');
   const events=rows.filter(r=>r.type==='synchronization').flatMap(r=>r.events);
   if(events.some(e=>e.type==='sync-error')||!events.some(e=>e.type==='event-observed'&&e.dropped===(u.config.revokeMode==='missed')))throw new Error('EVENT_PATH_UNPROVEN');
   if(u.config.revokeMode==='missed'&&!events.some(e=>e.type==='poll'&&e.revoked))throw new Error('POLL_FALLBACK_UNPROVEN');
  }
  const pre=rows.find(r=>r.type==='precondition'),ref=rows.find(r=>r.type==='revocation')?.result.referenceAt;
  return {valid:true,samples:samples.length,...(phase.includes('e02c')?{oldRemainingMs:pre.oldDeadline-ref,primaryEligible:pre.oldDeadline-ref>=2000,preconditionClass:pre.oldDeadline-ref>=2000?'SUFFICIENT':pre.oldDeadline-ref>0?'TOO_SHORT':'EXPIRED'}:{})};
 }catch(e){return {valid:false,reason:e.message};}
}
for(const u of units){
 if((await rpc('hardhat_metadata')).instanceId!==source.hardhat.instanceId)throw new Error('CHAIN_INSTANCE_CHANGED');
 const existing=(await readdir(resolve(dir,'raw'))).filter(n=>n.startsWith(u.id+'-attempt'));
 let completed=false;for(const n of existing){try{const a=JSON.parse(await readFile(resolve(dir,'raw',n,'result.json')));if(a.validation.valid&&(await validate(resolve(dir,'raw',n),u)).valid)completed=true;}catch{}}
 if(completed){console.log('SKIP',u.id);continue;}
 const folder=resolve(dir,'raw',u.id+'-attempt'+(existing.length+1));await mkdir(folder);
 const start=new Date().toISOString();
 const envScript="$ErrorActionPreference='Stop'; @{at=(Get-Date).ToUniversalTime().ToString('o');battery=@(Get-CimInstance Win32_Battery|Select-Object BatteryStatus,EstimatedChargeRemaining);cpu=@(Get-CimInstance Win32_Processor|Select-Object Name,CurrentClockSpeed,MaxClockSpeed);memory=(Get-CimInstance Win32_OperatingSystem|Select-Object FreePhysicalMemory,TotalVisibleMemorySize);processes=@(Get-CimInstance Win32_PerfFormattedData_PerfProc_Process|Sort-Object PercentProcessorTime -Descending|Select-Object -First 12 Name,IDProcess,PercentProcessorTime,WorkingSet);powerScheme=(powercfg /getactivescheme);temperature='NOT_AVAILABLE'}|ConvertTo-Json -Depth 5";
 try{await writeFile(resolve(folder,'environment.json'),execFileSync('powershell',['-NoProfile','-Command',envScript],{encoding:'utf8',windowsHide:true}),{flag:'wx'});}catch{await writeFile(resolve(folder,'environment.json'),JSON.stringify({status:'NOT_AVAILABLE'}),{flag:'wx'});}
 await writeFile(resolve(folder,'input.json'),JSON.stringify(u.config,null,2),{flag:'wx'});
 await writeFile(resolve(folder,'started.json'),JSON.stringify({u,start,sourceHash:plan.sourceHash,instanceId:plan.instanceId,retryOf:existing.at(-1)??null}),{flag:'wx'});
 const log=await open(resolve(folder,'process.log'),'wx');let writes=Promise.resolve();
 const exitCode=await new Promise(ok=>{const p=spawn(process.execPath,[resolve(repo,'tooling/emukey/research/http-load.mjs'),resolve(folder,'input.json')],{cwd:repo,windowsHide:true,env:{...process.env,RESEARCH_LOAD_OUTPUT:folder},stdio:['ignore','pipe','pipe']});for(const stream of [p.stdout,p.stderr])stream.on('data',b=>{writes=writes.then(()=>log.write(b));});p.on('error',()=>ok(-1));p.on('close',ok);});await writes;await log.close();
 const validation=await validate(folder,u);await writeFile(resolve(folder,'result.json'),JSON.stringify({u,start,end:new Date().toISOString(),exitCode,validation,retryOf:existing.at(-1)??null},null,2),{flag:'wx'});
 console.log(phase,u.id,validation.valid?'VALID':'INVALID',validation.reason??'');
 if(!validation.valid||exitCode!==0)throw new Error('RETAINED_FAILED_ATTEMPT '+folder);
}
console.log('PHASE_COMPLETED',phase,units.length);
