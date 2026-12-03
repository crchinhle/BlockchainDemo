// Controlled-clock test of the real signed-token verifier. Proof and authority
// reads are isolated; this measures semantics, not Windows timer precision.
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {writeFile,mkdir} from 'node:fs/promises';
import {resolve} from 'node:path';
import {db,redis,initialize,json} from '../../../EmuKey/backend/dist/modules/research/infrastructure.js';
import {VerifierV2,decisionMetrics} from '../../../EmuKey/backend/dist/modules/research/protocol-v2.js';
import {uuidToBytes16} from '../../../EmuKey/backend/dist/platform/crypto/license-crypto.js';
const out=resolve(process.argv[2]);await mkdir(out,{recursive:true});
const rows=[],realNow=Date.now;await initialize();
try {
 for(const strategy of ['DIRECT_ONCHAIN','HYBRID','CENTRALIZED_CACHE'])for(const offset of [-1,0,1])for(const delay of [0,100,300,600]){
  const base=realNow(),license=randomUUID(),product=randomUUID(),key='0x0000000000000000000000000000000000000001';let clock=base;
  Date.now=()=>clock;
  const verifier=new VerifierV2({address:'0x0000000000000000000000000000000000000002'},strategy,randomUUID(),5000,800);
  verifier.proof=async()=>{};
  verifier.observe=async()=>({product:uuidToBytes16(product),owner:key,issuer:key,expiresAt:base+60000,maxDevices:1,activeDevices:1,revoked:false,transferable:true,version:2,generation:1,active:true,observedAt:base,blockNumber:'0',blockHash:'',rpcCalls:0});
  const issued=await verifier.issue(license,product,key,'','0x');clock=issued.deadline+offset;
  const trace=new Proxy({}, {set(target,k,v){target[k]=v;if(k==='tokenCheckedAtMs'&&target.stage==='token-binding-and-deadline')clock+=delay;return true;}});
  const row={strategy,offsetMs:offset,postCheckDelayMs:delay,deadline:issued.deadline,startedAt:clock,clock:'controlled Date.now; JWT crypto real; proof/authority mocked',expected:offset<0?'ALLOW':'DENY'};
  await decisionMetrics.run({rpcCalls:0,cacheHits:0,trace},async()=>{try{await verifier.verify(license,product,key,issued.token,'','0x');row.decision='ALLOW';}catch(e){row.decision='DENY';row.reason=e.message;}});
  Object.assign(row,{checkedAt:trace.tokenCheckedAtMs,decisionAt:clock,trace,atCheckCorrect:offset<0?row.decision==='ALLOW':row.decision==='DENY',lateCompletion:row.decision==='ALLOW'&&clock>=issued.deadline});
  rows.push(row);assert.equal(row.decision,row.expected);
 }
}finally{Date.now=realNow;await writeFile(resolve(out,'boundary-tests.json'),json({scope:'controlled-clock verifier unit integration, not end-to-end client enforcement',rows}),{flag:'wx'});await db.end();redis.disconnect();}
console.log(JSON.stringify({cases:rows.length,lateAllows:rows.filter(r=>r.lateCompletion).length,passed:rows.every(r=>r.atCheckCorrect)}));
