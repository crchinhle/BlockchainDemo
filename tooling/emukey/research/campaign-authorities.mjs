// Real v2 authorities; all keys/tokens remain in memory. Raw evidence is append-only.
import {randomUUID,createHash} from 'node:crypto';
import {open,readFile,access} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
const require=createRequire(new URL('../../../EmuKey/backend/package.json',import.meta.url));
const {privateKeyToAccount,generatePrivateKey}=await import(pathToFileURL(require.resolve('viem/accounts')).href);
const {keccak256,toHex}=await import(pathToFileURL(require.resolve('viem')).href);
const {db,redis,initialize,json}=await import('../../../EmuKey/backend/dist/modules/research/infrastructure.js');
const {ChainV2,VerifierV2,centralIssue,centralMutate,centralSnapshot,deviceIdentity}=await import('../../../EmuKey/backend/dist/modules/research/protocol-v2.js');
const {uuidToBytes16}=await import('../../../EmuKey/backend/dist/platform/crypto/license-crypto.js');
const [out,group]=process.argv.slice(2),plan=JSON.parse(await readFile(resolve(out,'scripts/campaign-plan.json')));
const harnessHash=createHash('sha256').update(await readFile(new URL(import.meta.url))).digest('hex');
const sleep=ms=>new Promise(r=>setTimeout(r,Math.max(0,ms))),req=()=>keccak256(toHex(randomUUID())),zero='0x'+'00'.repeat(32);
await initialize();const chain=new ChainV2();await chain.init();
const issuer=chain.signer,owner=chain.owner;
let failed=0;
async function unit(id,meta,fn){
 const path=resolve(out,'raw',id+'.ndjson');if(await access(path).then(()=>true,()=>false)){console.log('PRESERVED',id);return;}
 const file=await open(path,'wx');let writes=Promise.resolve();const record=value=>{writes=writes.then(()=>file.write(json(value)+'\n'));return writes;};
 await record({type:'manifest',id,group,...meta,harnessHash,startedAt:Date.now(),boundary:'direct v2 authority/verifier calls in separate process, not HTTP',chain:await chain.fingerprint()});
 try{await fn(record);await record({type:'end',state:'COMPLETED',endedAt:Date.now()});console.log('COMPLETED',id);}catch(e){failed++;await record({type:'end',state:'FAILED',reason:e.shortMessage??e.message,endedAt:Date.now()});console.log('FAILED',id,e.shortMessage??e.name);}finally{await writes;await file.close();}
}
async function product(central){const p=randomUUID();if(central)await db.query('INSERT INTO research.v2_products VALUES($1,$2)',[p,issuer]);else await chain.send(issuer,'registerProduct',[uuidToBytes16(p),issuer]);return p;}
async function issue(central,l,p,max=3){if(central){await centralIssue(l,p,issuer,owner,Date.now()+86400000,max);return {reference:'database-autocommit-ack',confirmedAt:Date.now(),gasUsed:null};}
 const receipt=await chain.send(issuer,'issue',[uuidToBytes16(l),uuidToBytes16(p),owner,BigInt(Math.floor(Date.now()/1000)+864000),max,true]);
 if((await chain.rpc.getBlock({blockNumber:receipt.blockNumber})).hash!==receipt.blockHash)throw new Error('NONCANONICAL_RECEIPT');
 return {reference:'canonical-receipt-confirmation-1',confirmedAt:Date.now(),receipt,gasUsed:String(receipt.gasUsed)};}
const snapshot=(central,l,d=zero)=>central?centralSnapshot(l,d):chain.read(l,d);
async function activate(central,l,d){return central?centralMutate(l,owner,'activate',d,randomUUID(),1):chain.send(owner,'activate',[uuidToBytes16(l),d,1n,req()]);}
async function issuance(rate,repetition,central,smoke=false){const durationMs=smoke?1000:plan.issuance.durationMs;
 await unit(`${smoke?'smoke-':''}issuance-${central?'CENTRALIZED':'ONCHAIN'}-${rate}-${repetition}`,{rate,repetition,seed:plan.seeds[repetition]??4100,authority:central?'CENTRALIZED':'ONCHAIN',durationMs,smoke},async record=>{
  const p=await product(central);for(let i=0;i<plan.issuance.warmupOperations;i++)await issue(central,randomUUID(),p);
  const start=performance.now(),utc=Date.now(),tasks=new Set(),sent=[];const count=rate*durationMs/1000;
  for(let sequence=0;sequence<count;sequence++){
   const due=sequence*1000/rate;await sleep(due-(performance.now()-start));const scheduledAt=utc+due;
   if(tasks.size>=plan.issuance.concurrency){await record({type:'sample',sequence,scheduledAt,decision:'DROPPED',reason:'GENERATOR_CONCURRENCY'});continue;}
   const license=randomUUID();sent.push(license);await record({type:'intent',sequence,license,scheduledAt});
   const task=(async()=>{const began=performance.now(),startedAt=Date.now();try{const result=await issue(central,license,p);await record({type:'sample',sequence,license,scheduledAt,startedAt,endedAt:Date.now(),latencyMs:performance.now()-began,decision:'ALLOW',...result});}catch(e){await record({type:'sample',sequence,license,scheduledAt,startedAt,endedAt:Date.now(),latencyMs:performance.now()-began,decision:/timeout/i.test(e.name+e.message)?'TIMEOUT':'ERROR',reason:e.shortMessage??e.name,outcome:'unknown-until-reconciled'});}})();tasks.add(task);void task.finally(()=>tasks.delete(task));
  }
  await Promise.allSettled(tasks);const elapsedMs=performance.now()-start;
  let issued=0;for(const license of sent){try{const state=await snapshot(central,license);issued++;await record({type:'final-state',license,exists:true,state});}catch(e){await record({type:'final-state',license,exists:/LICENSE_NOT_FOUND/.test(e.message)?false:null,reason:e.shortMessage??e.name});}}
  await record({type:'measurement',scheduled:count,sent:sent.length,issued,elapsedMs,scheduleDurationMs:durationMs,gasUnit:central?'not-applicable':'gas'});
 });}
async function contention(initial,repetition,central,smoke=false){
 await unit(`${smoke?'smoke-':''}contention-${central?'CENTRALIZED':'ONCHAIN'}-${initial}-${repetition}`,{initial,repetition,authority:central?'CENTRALIZED':'ONCHAIN',smoke},async record=>{
  const license=randomUUID(),p=await product(central);await issue(central,license,p);for(let i=0;i<initial;i++)await activate(central,license,req());
  await record({type:'initial-state',license,state:await snapshot(central,license)});
  const devices=Array.from({length:10},req),startBlock=central?null:await chain.rpc.getBlockNumber({cacheTime:0}),nonce=central?null:await chain.rpc.getTransactionCount({address:owner,blockTag:'pending'});
  await Promise.all(devices.map(async(device,index)=>{await record({type:'intent',license,device,index,nonce:central?null:nonce+index});try{
   let receipt;if(central)await centralMutate(license,owner,'activate',device,randomUUID(),1);else{const hash=await chain.wallet.writeContract({address:chain.address,abi:chain.abi,functionName:'activate',args:[uuidToBytes16(license),device,1n,req()],account:owner,chain:chain.wallet.chain,nonce:nonce+index,gas:400000n});receipt=await chain.rpc.waitForTransactionReceipt({hash,timeout:30000});}
   await record({type:'sample',index,device,decision:!receipt||receipt.status==='success'?'ALLOW':'DENY',receipt});
  }catch(e){await record({type:'sample',index,device,decision:/DEVICE_LIMIT/.test(e.message)?'DENY':'ERROR',reason:/DEVICE_LIMIT/.test(e.message)?'DEVICE_LIMIT':e.shortMessage??e.name});}}));
  if(!central){const last=await chain.rpc.getBlockNumber({cacheTime:0});for(let n=startBlock+1n;n<=last;n++){const block=await chain.rpc.getBlock({blockNumber:n,includeTransactions:true});for(const t of block.transactions)if(t.from.toLowerCase()===owner.toLowerCase()&&t.nonce>=nonce&&t.nonce<nonce+10)await record({type:'reconciled-receipt',nonce:t.nonce,receipt:await chain.rpc.getTransactionReceipt({hash:t.hash})});}}
  for(const device of devices)await record({type:'membership',device,state:await snapshot(central,license,device)});
  const final=await snapshot(central,license);await record({type:'final-state',license,state:final});if(final.activeDevices!==3)throw new Error('FINAL_DEVICE_COUNT_MISMATCH');
 });}
async function revocation(dropEvents,pollMs,repetition,central=false,smoke=false){
 await unit(`${smoke?'smoke-':''}revocation-${central?'CENTRALIZED':dropEvents?'DROPPED':'DELIVERED'}-${pollMs}-${repetition}`,{...plan.revocation,dropEvents,pollMs,repetition,authority:central?'CENTRALIZED':'HYBRID',smoke},async record=>{
  const license=randomUUID(),p=await product(central),keys={'old-token':privateKeyToAccount(generatePrivateKey()),refresh:privateKeyToAccount(generatePrivateKey())},device=deviceIdentity(license,keys['old-token'].address);await issue(central,license,p);for(const key of Object.values(keys))await activate(central,license,deviceIdentity(license,key.address));
  const v=new VerifierV2(chain,central?'CENTRALIZED':'HYBRID',randomUUID(),plan.revocation.cacheMs,plan.revocation.tokenMs),cursor=randomUUID();
  const proof=async(cohort='old-token')=>{const key=keys[cohort],c=await v.challenge(license,p,key.address);return [c.nonce,await key.signMessage({message:c.message})];};
  const token=await v.issue(license,p,keys['old-token'].address,...await proof()),refreshToken=await v.issue(license,p,keys.refresh.address,...await proof('refresh'));const origin=Date.now();
  await record({type:'warmed',license,product:p,scheduleOriginAt:origin,cohorts:{'old-token':{publicKey:keys['old-token'].address,deadline:token.deadline,snapshot:token.snapshot},refresh:{publicKey:keys.refresh.address,deadline:refreshToken.deadline,snapshot:refreshToken.snapshot}}});
  let stop=false,lastPoll=origin,syncTask,referenceAt=null;let droppedLogs=0,deliveredInvalidations=0;
  const originalLogs=chain.rpc.getLogs.bind(chain.rpc),originalInvalidate=v.invalidate.bind(v);let syncPhase=false;
  chain.rpc.getLogs=async args=>{const logs=await originalLogs(args);const relevant=logs.filter(l=>l.args?.licenseId===uuidToBytes16(license));if(syncPhase&&relevant.length){if(dropEvents)droppedLogs+=relevant.length;await record({type:'event-observed',at:Date.now(),dropEvents,relevantLogs:relevant});}return logs;};
  v.invalidate=async(...args)=>{if(syncPhase)deliveredInvalidations++;return originalInvalidate(...args);};
  if(!central)await v.synchronize([license],cursor,false);
  const monitor=(async()=>{while(!stop){try{if(!central){syncPhase=true;await v.synchronize([license],cursor,dropEvents);syncPhase=false;if(Date.now()-lastPoll>=pollMs){const state=await chain.read(license,device);await v.invalidate(license,state);lastPoll=Date.now();await record({type:'poll',at:lastPoll,state});}}}catch(e){syncPhase=false;await record({type:'monitor-error',reason:e.shortMessage??e.name});}await sleep(plan.revocation.eventCheckMs);}})();
  let revocationError;
  const revoke=(async()=>{await sleep(plan.revocation.offsetMs[repetition]);const submittedAt=Date.now();let receipt;if(central)await centralMutate(license,issuer,'revoke','');else{receipt=await chain.send(issuer,'revoke',[uuidToBytes16(license)]);if((await chain.rpc.getBlock({blockNumber:receipt.blockNumber})).hash!==receipt.blockHash)throw new Error('NONCANONICAL_RECEIPT');}referenceAt=Date.now();await record({type:'revocation',submittedAt,referenceAt,receipt,reference:central?'database-commit-ack':'canonical-receipt-confirmation-1'});})().catch(e=>{revocationError=e;});
  try{
   while(!revocationError&&(referenceAt===null||Date.now()<referenceAt+plan.revocation.observeMs)&&Date.now()<origin+plan.revocation.offsetMs[repetition]+plan.revocation.observeMs+60000){
    const tick=Date.now();for(const cohort of ['old-token','refresh']){const startedAt=Date.now(),key=keys[cohort];try{let t=token.token;if(cohort==='refresh')t=(await v.issue(license,p,key.address,...await proof(cohort))).token;await v.verify(license,p,key.address,t,...await proof(cohort));await record({type:'sample',cohort,startedAt,decisionAt:Date.now(),decision:'ALLOW'});}catch(e){await record({type:'sample',cohort,startedAt,decisionAt:Date.now(),decision:/TOKEN_|LICENSE_|PRODUCT_|PROOF_|REPLAY|JWT|signature|exp.*claim/i.test(e.message)?'DENY':'ERROR',reason:e.message});}}
    await sleep(plan.revocation.probeIntervalMs-(Date.now()-tick));
   }await revoke;if(revocationError)throw revocationError;if(referenceAt===null)throw new Error('REVOCATION_REFERENCE_TIMEOUT');
  }finally{stop=true;await monitor;chain.rpc.getLogs=originalLogs;}
  await record({type:'fault-evidence',dropEvents,droppedLogs,deliveredInvalidations,observationEndAt:Date.now()});
  if(!central&&dropEvents&&droppedLogs===0)throw new Error('EVENT_DROP_NOT_OBSERVED');
 });}
try{
 if(group==='issuance'){await issuance(5,0,true,true);await issuance(5,0,false,true);if(failed)throw new Error('SMOKE_FAILED');for(const rate of plan.issuance.rates)for(let r=0;r<5;r++)for(const central of r%2?[false,true]:[true,false])await issuance(rate,r,central);}
 if(group==='contention'){await contention(1,0,false,true);if(failed)throw new Error('SMOKE_FAILED');for(const initial of plan.contention.initialDevices)for(let r=0;r<5;r++)for(const central of [true,false])await contention(initial,r,central);}
 if(group==='revocation'){await revocation(true,1000,0,false,true);if(failed)throw new Error('SMOKE_FAILED');for(let r=0;r<5;r++){for(const poll of plan.revocation.pollMs)for(const drop of plan.revocation.dropEvents)await revocation(drop,poll,r);await revocation(false,1000,r,true);}}
}finally{await db.end();redis.disconnect();}
process.exitCode=failed?1:0;
