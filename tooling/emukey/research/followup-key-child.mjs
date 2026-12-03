// Test-only signing-key injection over IPC. No secrets are written to disk/stdout.
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {randomUUID} from 'node:crypto';
const require=createRequire(new URL('../../../EmuKey/backend/package.json',import.meta.url));
const {generateKeyPair,exportJWK,importJWK,calculateJwkThumbprint}=await import(pathToFileURL(require.resolve('jose')).href);
const {privateKeyToAccount}=await import(pathToFileURL(require.resolve('viem/accounts')).href);
const {initialize,db,redis}=await import('../../../EmuKey/backend/dist/modules/research/infrastructure.js');
const {ChainV2,VerifierV2,decisionMetrics}=await import('../../../EmuKey/backend/dist/modules/research/protocol-v2.js');
await initialize();const chain=new ChainV2();await chain.init();let v,fixture,keys;
async function setKeys(jwk){keys=jwk?{publicKey:await importJWK(jwk.publicKey,'ES256'),privateKey:await importJWK(jwk.privateKey,'ES256')} : await generateKeyPair('ES256',{extractable:true});Object.defineProperty(v,'keys',{value:Promise.resolve(keys),configurable:true});return calculateJwkThumbprint(await exportJWK(keys.publicKey));}
process.on('message',async message=>{const {id,op,data}=message;try{let result;
 if(op==='init'){
  fixture=data;v=new VerifierV2(chain,'HYBRID',data.domain,120000,120000);const fingerprint=await setKeys(data.signingKeys);
  const checkpointKey='v2-checkpoint:'+v.key(data.cursor);const before=(await db.query('SELECT value FROM research.settings WHERE key=$1',[checkpointKey])).rows[0]?.value??null;
  await v.synchronize([data.license],data.cursor);const after=(await db.query('SELECT value FROM research.settings WHERE key=$1',[checkpointKey])).rows[0]?.value??null;
  result={pid:process.pid,fingerprint,checkpointBefore:before,checkpointAfter:after};
 }else if(op==='export'){result={publicKey:await exportJWK(keys.publicKey),privateKey:await exportJWK(keys.privateKey)};}
 else if(op==='rotate'){result={pid:process.pid,fingerprint:await setKeys()};}
 else if(op==='probe'){
  const account=privateKeyToAccount(fixture.devicePrivateKey),proof=async()=>{const c=await v.challenge(fixture.license,fixture.product,account.address);return [c.nonce,await account.signMessage({message:c.message})];};
  const metrics={rpcCalls:0,cacheHits:0,trace:{}};result=await decisionMetrics.run(metrics,async()=>{let token=data?.token,deadline=data?.deadline;try{if(!token){const r=await v.issue(fixture.license,fixture.product,account.address,...await proof());token=r.token;deadline=r.deadline;}
   await v.verify(fixture.license,fixture.product,account.address,token,...await proof());return {accepted:true,token,deadline,checkedAt:Date.now(),trace:metrics.trace,pid:process.pid};
  }catch(e){return {accepted:false,deadline,checkedAt:Date.now(),reason:e.message,trace:metrics.trace,pid:process.pid};}});
 }else if(op==='shutdown'){await db.end();redis.disconnect();process.send({id,result:{stopped:true}});process.exit(0);}
 else throw new Error('UNKNOWN_OPERATION');process.send({id,result});
 }catch(e){process.send({id,error:e.message});}});
process.send({ready:true,pid:process.pid,instance:randomUUID()});
