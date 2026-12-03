import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {db,redis,initialize,json} from '../../../EmuKey/backend/dist/modules/research/infrastructure.js';
import {ChainV2,VerifierV2,deviceIdentity} from '../../../EmuKey/backend/dist/modules/research/protocol-v2.js';
import {uuidToBytes16} from '../../../EmuKey/backend/dist/platform/crypto/license-crypto.js';
const out=resolve(process.argv[2]),results=[];await initialize();
try{const chain=new ChainV2();await chain.init();
for(const mode of ['event','poll','request','race']){
 const license=randomUUID(),product=randomUUID(),key=chain.owner,device=deviceIdentity(license,key),id=uuidToBytes16(license),v=new VerifierV2(chain,'HYBRID',randomUUID(),12000,12000),events=[];
 v.observer=e=>events.push(e);await chain.send(chain.signer,'registerProduct',[uuidToBytes16(product),chain.signer]);await chain.send(chain.signer,'issue',[id,uuidToBytes16(product),key,(await chain.rpc.getBlock()).timestamp+600n,2,true]);await chain.send(key,'activate',[id,device,1n,'0x'+randomUUID().replaceAll('-','').padEnd(64,'0')]);
 const before=await v.observe(license,device),cursor=randomUUID();await v.synchronize([license],cursor);const receipt=await chain.send(chain.signer,'revoke',[id]);
 const poll=async()=>{const s=await chain.read(license,device);events.push({type:'poll-detected',at:Date.now(),version:s.version});await v.invalidate(license,s);events.push({type:'poll-applied',at:Date.now(),version:s.version});};
 if(mode==='event')await v.synchronize([license],cursor);
 if(mode==='poll'){await v.synchronize([license],cursor,true);assert.equal(Number(await redis.get(v.key(license)+':version')),before.version);await poll();}
 if(mode==='request'){await v.synchronize([license],cursor,true);await redis.del(v.key(license)+':'+device);const s=await v.observe(license,device);assert(s.revoked);assert(events.some(e=>e.type==='request-version-applied'&&e.version>before.version));}
 if(mode==='race')await Promise.all([v.synchronize([license],cursor),poll()]);
 const after=Number(await redis.get(v.key(license)+':version'));assert(after>before.version);await v.invalidate(license,{...before,version:before.version});assert.equal(Number(await redis.get(v.key(license)+':version')),after);
 results.push({mode,kind:'INTEGRATION_CONTROLLED_INTERVENTION',passed:true,beforeVersion:before.version,afterVersion:after,receipt,events,scope:mode==='request'?'forced cache miss to isolate request path; not a latency benchmark':'explicitly scheduled mechanisms, not measured periodic timing'});
}
await writeFile(out,json({status:'PASS',results}),{flag:'wx'});console.log('DETECTION PASS',results.length);
}finally{await db.end();redis.disconnect();}
