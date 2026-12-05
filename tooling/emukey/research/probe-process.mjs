import {open} from 'node:fs/promises';
import {resolve} from 'node:path';
import {randomUUID} from 'node:crypto';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {probeScheduler} from './probe-scheduler.mjs';
const require=createRequire(new URL('../../../EmuKey/backend/package.json',import.meta.url));
const {privateKeyToAccount}=await import(pathToFileURL(require.resolve('viem/accounts')).href);
let stopped=false,started=false;
process.on('message',async message=>{
 if(message?.type==='stop'){stopped=true;return;}
 if(message?.type!=='start'||started)return;
 started=true;
 let file,writes=Promise.resolve();
 try{
  const {base,cookie,session,monitorPrivateKey,devicePrivateKey,oldToken,intervalMs,probeConcurrency,output,timeoutMs}=message;
  const monitor=privateKeyToAccount(monitorPrivateKey),device=privateKeyToAccount(devicePrivateKey);
  file=await open(resolve(output,`probe-${process.pid}.ndjson`),'wx');
  const record=row=>{writes=writes.then(()=>file.write(JSON.stringify({...row,pid:process.pid})+'\n'));return writes;};
  const api=async body=>{const r=await fetch(`${base}/benchmarks/${session}/request`,{method:'POST',headers:{'Content-Type':'application/json',Cookie:cookie},body:JSON.stringify(body),signal:AbortSignal.timeout(timeoutMs)});if(!r.ok)throw new Error('HTTP_'+r.status);return r.json();};
  const proof=async(account,correlationId,cohort)=>{const c=await api({index:0,operation:'challenge',...(cohort?{cohort}:{}),correlationId});return {nonce:c.nonce,signature:await account.signMessage({message:c.message})};};
  const request=async cohort=>{
   const correlationId=randomUUID();
   if(cohort==='old-token'){const r=await api({index:0,operation:'verify',cohort,correlationId,token:oldToken,...await proof(monitor,correlationId,cohort)});r.metrics.httpRequests=2;return {decision:r.decision,reason:r.reason,version:r.version,metrics:r.metrics,trace:r.trace??{verify:r.metrics?.trace}};}
   const metrics={rpcCalls:0,cacheHits:0,httpRequests:2};
   const issued=await api({index:0,operation:'issue',correlationId,...await proof(device,correlationId)});
   metrics.rpcCalls+=issued.metrics?.rpcCalls??0;metrics.cacheHits+=issued.metrics?.cacheHits??0;
   if(issued.decision!=='ALLOW')return {...issued,metrics,trace:{correlationId,issue:issued.metrics?.trace??null,verify:null}};
   metrics.httpRequests+=2;
   const r=await api({index:0,operation:'verify',correlationId,token:issued.token,...await proof(device,correlationId)});
   metrics.rpcCalls+=r.metrics?.rpcCalls??0;metrics.cacheHits+=r.metrics?.cacheHits??0;
   return {decision:r.decision,reason:r.reason,version:r.version,metrics,trace:{correlationId,issue:issued.metrics?.trace??null,verify:r.metrics?.trace??null}};
  };
  process.send?.({type:'ready',pid:process.pid});
  await Promise.all(['old-token','refresh'].map(cohort=>probeScheduler({cohort,intervalMs,concurrency:probeConcurrency,stopped:()=>stopped,record,request:()=>request(cohort)})));
  await writes;await file.close();file=null;
  process.disconnect?.();
 }catch(e){if(file){await writes.catch(()=>{});await file.close().catch(()=>{});}process.send?.({type:'error',reason:e.name});process.exitCode=1;process.disconnect?.();}
});
process.on('disconnect',()=>{stopped=true;});
