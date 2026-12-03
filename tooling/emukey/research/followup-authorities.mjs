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
const [out,group,configJson]=process.argv.slice(2),config=JSON.parse(configJson);
const plan={revocation:{cacheMs:12000,tokenMs:12000,observeMs:13000,eventCheckMs:100,probeIntervalMs:100}};
const harnessHash=createHash('sha256').update(await readFile(new URL(import.meta.url))).digest('hex');
const sleep=ms=>new Promise(r=>setTimeout(r,Math.max(0,ms))),req=()=>keccak256(toHex(randomUUID())),zero='0x'+'00'.repeat(32);
await initialize();const chain=new ChainV2();await chain.init();const issuer=chain.signer,owner=chain.owner;let failed=0;
async function unit(id,meta,fn){const file=await open(resolve(out,'samples.ndjson'),'wx');let writes=Promise.resolve();const record=v=>{writes=writes.then(()=>file.write(json(v)+'\n'));return writes;};
await record({type:'manifest',id,group,config,...meta,harnessHash,clock:'Date.now Unix ms; performance.now monotonic duration',boundary:'direct verifier calls; not HTTP',chain:await chain.fingerprint()});
try{await fn(record);await record({type:'end',state:'COMPLETED'});}catch(e){failed++;await record({type:'end',state:'FAILED',reason:e.shortMessage??e.message});}finally{await writes;await file.close();}}
async function product(central){const p=randomUUID();if(central)await db.query('INSERT INTO research.v2_products VALUES($1,$2)',[p,issuer]);else await chain.send(issuer,'registerProduct',[uuidToBytes16(p),issuer]);return p;}
async function issue(central,l,p,max=3){if(central){await centralIssue(l,p,issuer,owner,Date.now()+86400000,max);return {reference:'database-autocommit-ack',confirmedAt:Date.now(),gasUsed:null};}
 const receipt=await chain.send(issuer,'issue',[uuidToBytes16(l),uuidToBytes16(p),owner,BigInt(Math.floor(Date.now()/1000)+864000),max,true]);
 if((await chain.rpc.getBlock({blockNumber:receipt.blockNumber})).hash!==receipt.blockHash)throw new Error('NONCANONICAL_RECEIPT');
 return {reference:'canonical-receipt-confirmation-1',confirmedAt:Date.now(),receipt,gasUsed:String(receipt.gasUsed)};}
const snapshot=(central,l,d=zero)=>central?centralSnapshot(l,d):chain.read(l,d);
async function activate(central,l,d){return central?centralMutate(l,owner,'activate',d,randomUUID(),1):chain.send(owner,'activate',[uuidToBytes16(l),d,1n,req()]);}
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
  const monitor=(async()=>{while(!stop){try{if(!central){syncPhase=true;await v.synchronize([license],cursor,dropEvents);syncPhase=false;if(Date.now()-lastPoll>=pollMs){const readStartedAt=Date.now(),state=await chain.read(license,device),readCompletedAt=Date.now();await v.invalidate(license,state);lastPoll=Date.now();await record({type:'poll',readStartedAt,readCompletedAt,appliedAt:lastPoll,state});}}}catch(e){syncPhase=false;await record({type:'monitor-error',reason:e.shortMessage??e.name});}await sleep(plan.revocation.eventCheckMs);}})();
  let revocationError;
  const revoke=(async()=>{await sleep(config.offsetMs);const submittedAt=Date.now();let receipt;if(central)await centralMutate(license,issuer,'revoke','');else{receipt=await chain.send(issuer,'revoke',[uuidToBytes16(license)]);if((await chain.rpc.getBlock({blockNumber:receipt.blockNumber})).hash!==receipt.blockHash)throw new Error('NONCANONICAL_RECEIPT');}referenceAt=Date.now();await record({type:'revocation',scheduledAt:origin+config.offsetMs,offsetMs:config.offsetMs,submittedAt,referenceAt,receipt,reference:central?'database-commit-ack':'canonical-receipt-confirmation-1'});})().catch(e=>{revocationError=e;});
  try{
   while(!revocationError&&(referenceAt===null||Date.now()<referenceAt+plan.revocation.observeMs)&&Date.now()<origin+config.offsetMs+plan.revocation.observeMs+60000){
    const tick=Date.now();for(const cohort of ['old-token','refresh']){const startedAt=Date.now(),key=keys[cohort];try{let t=token.token;if(cohort==='refresh')t=(await v.issue(license,p,key.address,...await proof(cohort))).token;await v.verify(license,p,key.address,t,...await proof(cohort));await record({type:'sample',cohort,startedAt,decisionAt:Date.now(),decision:'ALLOW'});}catch(e){await record({type:'sample',cohort,startedAt,decisionAt:Date.now(),decision:/TOKEN_|LICENSE_|PRODUCT_|PROOF_|REPLAY|JWT|signature|exp.*claim/i.test(e.message)?'DENY':'ERROR',reason:e.message});}}
    await sleep(plan.revocation.probeIntervalMs-(Date.now()-tick));
   }await revoke;if(revocationError)throw revocationError;if(referenceAt===null)throw new Error('REVOCATION_REFERENCE_TIMEOUT');
  }finally{stop=true;await monitor;chain.rpc.getLogs=originalLogs;}
  await record({type:'fault-evidence',dropEvents,droppedLogs,deliveredInvalidations,observationEndAt:Date.now()});
  if(!central&&dropEvents&&droppedLogs===0)throw new Error('EVENT_DROP_NOT_OBSERVED');
 });}
try{if(group==='revocation')await revocation(true,10000,config.repetition);else {const {runKeyCase}=await import('./followup-keys.mjs');await unit('keys-'+config.case,{},record=>runKeyCase(config.case,chain,record));}}finally{await db.end();redis.disconnect();}process.exitCode=failed?1:0;
