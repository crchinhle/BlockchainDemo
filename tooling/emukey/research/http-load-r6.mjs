import {readFile,mkdir,open,writeFile} from 'node:fs/promises';
import {randomUUID,createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {pathToFileURL,fileURLToPath} from 'node:url';
import {resolve} from 'node:path';
import os from 'node:os';
import {fork} from 'node:child_process';
import {monitorEventLoopDelay} from 'node:perf_hooks';
import {probeScheduler} from './probe-scheduler.mjs';
const root=fileURLToPath(new URL('../../../',import.meta.url));
const require=createRequire(new URL('../../../EmuKey/backend/package.json',import.meta.url));
const {privateKeyToAccount,generatePrivateKey}=await import(pathToFileURL(require.resolve('viem/accounts')).href);
const defaults={strategies:['CENTRALIZED','CENTRALIZED_CACHE','DIRECT_ONCHAIN','HYBRID'],licenses:3,rate:5,durationMs:2000,warmupMs:0,cacheMs:1000,tokenMs:800,concurrency:16,timeoutMs:10000,repetitions:1,seed:1001,distribution:'uniform',revokeAtMs:null,purpose:'smoke',revokeMode:'direct',pollMs:10000,probeScheduler:'sequential',probeConcurrency:1,probeMode:'in-process',blockIntervalMs:null};
const input=process.argv[2]?JSON.parse(await readFile(resolve(process.argv[2]),'utf8')):{};
for(const k of Object.keys(input))if(!(k in defaults))throw new Error('UNKNOWN_CONFIG:'+k);
const config={...defaults,...input};
for(const [key,min,max] of [['licenses',1,100000],['rate',1,400],['durationMs',1000,1800000],['warmupMs',0,300000],['cacheMs',100,120000],['tokenMs',100,120000],['concurrency',1,512],['timeoutMs',100,120000],['repetitions',1,10],['seed',1,2147483647]])if(!Number.isInteger(config[key])||config[key]<min||config[key]>max)throw new Error('INVALID_CONFIG:'+key);
if(!['uniform','hot80'].includes(config.distribution)||!['smoke','pilot','formal'].includes(config.purpose)||!Array.isArray(config.strategies)||!config.strategies.length||config.strategies.some(s=>!defaults.strategies.includes(s)))throw new Error('INVALID_MODE');
if(config.revokeAtMs!==null&&(!Number.isInteger(config.revokeAtMs)||config.revokeAtMs<0||config.revokeAtMs>=config.durationMs))throw new Error('INVALID_REVOKE_TIME');
if(!['in-process','process','none'].includes(config.probeMode)||!(config.blockIntervalMs===null||(Number.isInteger(config.blockIntervalMs)&&config.blockIntervalMs>0)))throw new Error('INVALID_CONFIG:review6');
const output=process.env.RESEARCH_LOAD_OUTPUT?resolve(process.env.RESEARCH_LOAD_OUTPUT):resolve(root,'EmuKey/backend/.research-local/evidence/http-load-'+Date.now()+'-'+randomUUID());await mkdir(output,{recursive:true});
await writeFile(resolve(output,'config.json'),JSON.stringify(config,null,2),{flag:'wx'});
const credentials=JSON.parse(await readFile(resolve(root,'EmuKey/backend/.research-local/login.json'),'utf8'));
const base='http://127.0.0.1:3100/api/research';let cookie='';
async function api(path,body,timeout=config.timeoutMs){const r=await fetch(base+path,{headers:{'Content-Type':'application/json',Cookie:cookie},signal:AbortSignal.timeout(timeout),...(body===undefined?{}:{method:'POST',body:JSON.stringify(body)})});if(!r.ok)throw new Error('HTTP_'+r.status);if(r.headers.get('set-cookie'))cookie=r.headers.get('set-cookie').split(';')[0];return r.json();}
try{await api('/login',credentials);}catch(e){await writeFile(resolve(output,'startup-failure.json'),JSON.stringify({state:'FAILED',phase:'login',reason:e.name,at:Date.now()}),{flag:'wx'});throw e;}
function random(seed){let n=seed>>>0;return()=>{n=(Math.imul(1664525,n)+1013904223)>>>0;return n/4294967296;};}
const order=[],rng=random(config.seed);
for(let repetition=0;repetition<config.repetitions;repetition++){const strategies=[...config.strategies];for(let i=strategies.length-1;i>0;i--){const j=Math.floor(rng()*(i+1));[strategies[i],strategies[j]]=[strategies[j],strategies[i]];}for(const strategy of strategies)order.push({repetition,strategy,seed:config.seed+repetition});}
await writeFile(resolve(output,'schedule.json'),JSON.stringify({order,generatorCodeHash:createHash('sha256').update(await readFile(fileURLToPath(import.meta.url))).digest('hex'),host:{platform:os.platform(),release:os.release(),cpus:os.cpus().length,cpu:os.cpus()[0]?.model,totalMemory:os.totalmem()},node:process.version,boundary:'client monotonic start before challenge HTTP; ends after full protected response; includes signing and token issue each request',generatorPid:process.pid},null,2),{flag:'wx'});
let interrupted=false;process.on('SIGINT',()=>{interrupted=true;});process.on('SIGTERM',()=>{interrupted=true;});
for(const plan of order){
 if(interrupted)break;
 const file=await open(resolve(output,`${plan.repetition}-${plan.strategy}.ndjson`),'wx');let writes=Promise.resolve();
 const record=value=>{writes=writes.then(()=>file.write(JSON.stringify(value)+'\n'));return writes;};
 let session,metricsTimer,metricTask=Promise.resolve(),revocation,probeTask,probeChild,probeExit,probeStartedAt,stopProbes=false,miningTouched=false,miningInstanceId;
 const rpc=async(method,params=[])=>{const response=await fetch('http://127.0.0.1:58545',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:1,method,params}),signal:AbortSignal.timeout(10000)});if(!response.ok)throw new Error('RPC_HTTP_'+response.status);const result=await response.json();if(result.error)throw new Error('RPC_'+method);return result.result;};
 const stopChild=async()=>{if(!probeChild)return;const child=probeChild;probeChild=null;if(child.connected)child.send({type:'stop'},()=>{});let timer;const result=await Promise.race([probeExit,new Promise(r=>{timer=setTimeout(()=>r(null),30000);})]);clearTimeout(timer);if(!result){child.kill();await record({type:'probe-process-error',reason:'STOP_TIMEOUT',pid:child.pid});await probeExit;}const exit=result??await probeExit;await record({type:'probe-process',pid:child.pid,startedAt:probeStartedAt,stoppedAt:Date.now(),exitCode:exit.code,signal:exit.signal});if(exit.code!==0)await record({type:'probe-process-error',reason:'CHILD_EXIT',pid:child.pid,exitCode:exit.code,signal:exit.signal});};const startedAt=Date.now();
 const eventLoop=monitorEventLoopDelay({resolution:20});eventLoop.enable();
 try{
  session=await api('/benchmarks',{strategy:plan.strategy,licenses:config.licenses,cacheMs:config.cacheMs,tokenMs:config.tokenMs,revokeMode:config.revokeMode,pollMs:config.pollMs});await record({type:'manifest',...plan,session:session.id,server:session.manifest,startedAt});
  const monitorPrivateKey=config.revokeMode!=='direct'?generatePrivateKey():null;const monitorKey=monitorPrivateKey?privateKeyToAccount(monitorPrivateKey):null;
  const keys=[],privateKeys=[];for(let i=0;i<config.licenses&&!interrupted;i++){const privateKey=generatePrivateKey(),account=privateKeyToAccount(privateKey);privateKeys.push(privateKey);const fixture=await api(`/benchmarks/${session.id}/fixtures`,{key:account.address,...(i===0&&monitorKey?{monitorKey:monitorKey.address}:{})},120000);keys.push(account);await record({type:'fixture',index:i,fixture});}
  if(interrupted)throw new Error('INTERRUPTED');
  const request=async(index,correlationId=randomUUID())=>{
   const metrics={rpcCalls:0,cacheHits:0,httpRequests:0};
   const proof=async()=>{metrics.httpRequests++;const c=await api(`/benchmarks/${session.id}/request`,{index,operation:'challenge',correlationId});return {nonce:c.nonce,signature:await keys[index].signMessage({message:c.message})};};
   metrics.httpRequests++;const issued=await api(`/benchmarks/${session.id}/request`,{index,operation:'issue',correlationId,...await proof()});
   metrics.rpcCalls+=issued.metrics?.rpcCalls??0;metrics.cacheHits+=issued.metrics?.cacheHits??0;
   if(issued.decision!=='ALLOW')return {...issued,metrics,trace:{correlationId,issue:issued.metrics?.trace??null,verify:null}};
   metrics.httpRequests++;const decision=await api(`/benchmarks/${session.id}/request`,{index,operation:'verify',correlationId,token:issued.token,...await proof()});
   metrics.rpcCalls+=decision.metrics?.rpcCalls??0;metrics.cacheHits+=decision.metrics?.cacheHits??0;
   return {...decision,metrics,trace:{correlationId,issue:issued.metrics?.trace??null,verify:decision.metrics?.trace??null}};
  };
  if(config.blockIntervalMs!==null){if(await rpc('eth_chainId')!=='0x7a69')throw new Error('WRONG_CHAIN');const metadata=await rpc('hardhat_metadata');miningInstanceId=metadata.instanceId;await record({type:'mining-metadata',phase:'before',instanceId:metadata.instanceId,at:Date.now()});miningTouched=true;await rpc('evm_setAutomine',[false]);await rpc('evm_setIntervalMining',[config.blockIntervalMs]);await record({type:'mining',mode:'interval',ms:config.blockIntervalMs,at:Date.now()});}
  const warmStart=performance.now();let warmIndex=0;while(performance.now()-warmStart<config.warmupMs&&!interrupted){const r=await request(warmIndex++%keys.length);await record({type:'warmup',decision:r.decision,reason:r.reason,metrics:r.metrics});}
  async function metric(){try{await record({type:'resource',server:await api('/benchmark-metrics'),generator:{pid:process.pid,at:Date.now(),cpu:process.cpuUsage(),memory:process.memoryUsage(),eventLoopDelayMs:{p50:eventLoop.percentile(50)/1e6,p95:eventLoop.percentile(95)/1e6,max:eventLoop.max/1e6}}});if(monitorKey)await record({type:'synchronization',...await api(`/benchmarks/${session.id}/request`,{index:0,operation:'sync-events'})});}catch(e){await record({type:'resource-error',reason:e.message});}}
  let oldToken,readyResolve;
  const monitorReady=new Promise(r=>{readyResolve=r;});
  const monitorProof=async correlationId=>{const c=await api(`/benchmarks/${session.id}/request`,{index:0,operation:'challenge',cohort:'old-token',correlationId});return {nonce:c.nonce,signature:await monitorKey.signMessage({message:c.message})};};
  const monitorIssue=async()=>{const correlationId=randomUUID();return api(`/benchmarks/${session.id}/request`,{index:0,operation:'issue',cohort:'old-token',correlationId,...await monitorProof(correlationId)});};
  const monitorVerify=async()=>{const correlationId=randomUUID();const r=await api(`/benchmarks/${session.id}/request`,{index:0,operation:'verify',cohort:'old-token',correlationId,token:oldToken,...await monitorProof(correlationId)});r.metrics.httpRequests=2;return r;};
  if(monitorKey)await api(`/benchmarks/${session.id}/request`,{index:0,operation:'sync-start'});
  await metric();metricsTimer=setInterval(()=>{metricTask=metricTask.then(metric);},1000);
  if(config.probeMode==='none'&&!monitorKey)await record({type:'probe-mode',mode:'none'});
  const start=performance.now(),startUtc=Date.now(),tasks=new Set(),workload=random(plan.seed);let seq=0,maxInFlight=0;
  if(monitorKey)probeTask=(async()=>{
    // Independent probe scheduler; the old credential is acquired shortly before
    // revocation, never reissued after it. Both devices must first allow.
    await new Promise(r=>setTimeout(r,Math.max(0,config.revokeAtMs-400)));
    let ready=false;
    for(let attempt=1;attempt<=10&&!ready;attempt++){
      const refresh=await request(0),issued=await monitorIssue();oldToken=issued.token;
      const before=issued.decision==='ALLOW'?await monitorVerify():issued;
      ready=before.decision==='ALLOW'&&refresh.decision==='ALLOW';
      await record({type:'precondition-attempt',attempt,bothAllowed:ready,at:Date.now(),oldDeadline:issued.deadline,issueTrace:issued.metrics?.trace,oldDecision:before.decision,oldReason:before.reason,refreshDecision:refresh.decision,refreshReason:refresh.reason});
      if(ready)await record({type:'precondition',bothAllowed:true,at:Date.now(),oldDeadline:issued.deadline,issueTrace:issued.metrics?.trace});
    }
    if(!ready)throw new Error('PRECONDITION_NOT_ESTABLISHED');
    readyResolve();
    if(config.probeMode==='none'){await record({type:'probe-mode',mode:'none'});return;}
    if(config.probeMode==='process'){
      probeStartedAt=Date.now();probeChild=fork(fileURLToPath(new URL('./probe-process.mjs',import.meta.url)),[],{stdio:['ignore','ignore','ignore','ipc']});
      probeExit=new Promise(resolve=>{probeChild.once('exit',(code,signal)=>resolve({code,signal}));probeChild.once('error',()=>resolve({code:null,signal:'SPAWN_ERROR'}));});
      probeChild.on('message',message=>{if(message?.type==='error')void record({type:'probe-process-error',reason:message.reason,pid:probeChild?.pid});});
      probeChild.send({type:'start',base,cookie,session:session.id,monitorPrivateKey,devicePrivateKey:privateKeys[0],oldToken,intervalMs:100,probeConcurrency:config.probeConcurrency,output,timeoutMs:config.timeoutMs},error=>{if(error)void record({type:'probe-process-error',reason:'IPC_SEND'});});return;
    }
    if(config.probeScheduler==='independent'){
      await Promise.all(['old-token','refresh'].map(cohort=>probeScheduler({cohort,concurrency:config.probeConcurrency,stopped:()=>stopProbes,record,request:async()=>{
        const r=cohort==='old-token'?await monitorVerify():await request(0);
        return {decision:r.decision,reason:r.reason,version:r.version,metrics:r.metrics,trace:r.trace??{verify:r.metrics?.trace}};
      }})));
      return;
    }
    while(!stopProbes){
      for(const cohort of ['old-token','refresh']){const began=performance.now(),at=Date.now();try{const r=cohort==='old-token'?await monitorVerify():await request(0);await record({type:'probe',cohort,startedAt:at,endedAt:Date.now(),latencyMs:performance.now()-began,decision:r.decision,reason:r.reason,metrics:r.metrics,trace:r.trace??{verify:r.metrics?.trace}});}catch(e){await record({type:'probe',cohort,startedAt:at,endedAt:Date.now(),decision:'ERROR',reason:e.name});}}
      await new Promise(r=>setTimeout(r,100));
    }
  })().catch(e=>{readyResolve();return record({type:'probe-error',reason:e.name});});
  const count=Math.ceil(config.rate*config.durationMs/1000);
  for(;seq<count&&!interrupted;seq++){
   const due=seq*1000/config.rate;await new Promise(r=>setTimeout(r,Math.max(0,due-(performance.now()-start))));
   let index;const hot=Math.max(1,Math.ceil(config.licenses*.2));if(config.distribution==='hot80'&&hot<config.licenses){index=workload()<0.8?Math.floor(workload()*hot):hot+Math.floor(workload()*(config.licenses-hot));}else index=Math.floor(workload()*config.licenses);
   if(config.revokeAtMs!==null&&!revocation&&performance.now()-start>=config.revokeAtMs){revocation=(async()=>{if(monitorKey)await monitorReady;const submittedAt=Date.now();try{const result=await api(`/benchmarks/${session.id}/revoke`,{index:0},120000);await record({type:'revocation',scheduledAt:startUtc+config.revokeAtMs,clientSubmittedAt:submittedAt,result});if((config.probeMode!=='in-process'||config.blockIntervalMs!==null)&&result.receipt?.transactionHash){const txHash=result.receipt.transactionHash;try{if(await rpc('eth_chainId')!=='0x7a69')throw new Error('WRONG_CHAIN');const receipt=await rpc('eth_getTransactionReceipt',[txHash]);const receiptObservedAt=Date.now();if(!receipt)throw new Error('RECEIPT_NOT_FOUND');const block=await rpc('eth_getBlockByNumber',[receipt.blockNumber,false]);if(!block)throw new Error('BLOCK_NOT_FOUND');await record({type:'revocation-chain',txHash,blockNumber:Number(BigInt(receipt.blockNumber)),blockTimestampMs:Number(BigInt(block.timestamp))*1000,receiptObservedAt,clientSubmittedAt:submittedAt,mempoolObservedAt:null,mempoolReason:'HASH_AVAILABLE_ONLY_AFTER_API_RESPONSE'});}catch(e){await record({type:'revocation-chain-error',txHash,reason:e.message});}}}catch(e){await record({type:'revocation-error',reason:e.message});}})();}
   const scheduledAt=startUtc+due,lagMs=Math.max(0,performance.now()-start-due),sequence=seq;
   maxInFlight=Math.max(maxInFlight,tasks.size);
   if(tasks.size>=config.concurrency){await record({type:'sample',sequence,index,scheduledAt,lagMs,inFlight:tasks.size,decision:'DROPPED',reason:'GENERATOR_CONCURRENCY'});continue;}
   const task=(async()=>{const began=performance.now(),at=Date.now();try{const r=await request(index);await record({type:'sample',sequence,index,scheduledAt,lagMs,startedAt:at,endedAt:Date.now(),latencyMs:performance.now()-began,decision:r.decision,reason:r.reason,metrics:r.metrics,trace:r.trace,responseReceived:true});}catch(e){await record({type:'sample',sequence,index,scheduledAt,lagMs,startedAt:at,endedAt:Date.now(),latencyMs:performance.now()-began,decision:/Timeout|Abort/.test(e.name)?'TIMEOUT':'ERROR',reason:e.name, responseReceived:false,outcome:'unknown-if-server-completed'});}})();tasks.add(task);void task.then(()=>tasks.delete(task),()=>tasks.delete(task));
  }
  const dispatchEndMs=performance.now()-start;
  await Promise.allSettled(tasks);if(revocation)await revocation;stopProbes=true;if(probeTask)await probeTask;
  await metric();await record({type:'end',state:interrupted?'INTERRUPTED':'COMPLETED',scheduled:count,attempted:seq,elapsedMs:performance.now()-start,dispatchEndMs,drainMs:performance.now()-start-dispatchEndMs,maxInFlight,measurementStartUtc:startUtc,endedAt:Date.now()});
 }catch(e){await record({type:'end',state:interrupted?'INTERRUPTED':'FAILED',reason:e.message});process.exitCode=1;}
 finally{stopProbes=true;if(probeTask)await probeTask;await stopChild();if(miningTouched){try{let resetError;try{await rpc('evm_setIntervalMining',[0]);}catch(e){resetError=e;}try{await rpc('evm_setAutomine',[true]);}catch(e){resetError??=e;}if(resetError)throw resetError;await record({type:'mining',mode:'automine',at:Date.now()});const metadata=await rpc('hardhat_metadata');await record({type:'mining-metadata',phase:'after',instanceId:metadata.instanceId,at:Date.now()});if(metadata.instanceId!==miningInstanceId)throw new Error('CHAIN_INSTANCE_CHANGED');}catch(e){process.exitCode=1;await record({type:'mining-error',reason:e.message});}}eventLoop.disable();clearInterval(metricsTimer);await metricTask;if(session)await api(`/benchmarks/${session.id}/finish`,{}).catch(e=>record({type:'finish-error',reason:e.message}));await writes;await file.close();}
 console.log(plan.strategy,'repetition',plan.repetition,'recorded');
}
const {readdir}=await import('node:fs/promises');const checksums={};for(const file of await readdir(output)){if(file==='process.log')continue;checksums[file]=createHash('sha256').update(await readFile(resolve(output,file))).digest('hex');}await writeFile(resolve(output,'checksums.json'),JSON.stringify(checksums,null,2),{flag:'wx'});
console.log('Evidence:',output);


