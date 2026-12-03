import {fork} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {createRequire} from 'node:module';
import {pathToFileURL,fileURLToPath} from 'node:url';
const require=createRequire(new URL('../../../EmuKey/backend/package.json',import.meta.url));
const {generatePrivateKey,privateKeyToAccount}=await import(pathToFileURL(require.resolve('viem/accounts')).href);
const {keccak256,toHex}=await import(pathToFileURL(require.resolve('viem')).href);
const {deviceIdentity}=await import('../../../EmuKey/backend/dist/modules/research/protocol-v2.js');
const {uuidToBytes16}=await import('../../../EmuKey/backend/dist/platform/crypto/license-crypto.js');
function child(){const p=fork(fileURLToPath(new URL('./followup-key-child.mjs',import.meta.url)),[],{cwd:process.cwd(),windowsHide:true,stdio:['ignore','ignore','ignore','ipc']});let seq=0;const waiting=new Map();let readyResolve;const ready=new Promise(r=>readyResolve=r);p.on('message',m=>{if(m.ready)readyResolve(m);else{const h=waiting.get(m.id);if(h){waiting.delete(m.id);m.error?h.reject(new Error(m.error)):h.resolve(m.result);}}});
 return {p,ready,async call(op,data){await ready;const id=++seq;return new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(new Error('CHILD_TIMEOUT:'+op)),30000);waiting.set(id,{resolve:x=>{clearTimeout(timer);resolve(x);},reject:e=>{clearTimeout(timer);reject(e);}});p.send({id,op,data});});},async stop(){await this.call('shutdown');}};}
const clean=r=>{const {token,...publicFields}=r;return publicFields;};
export async function runKeyCase(c,chain,record){
 const license=randomUUID(),product=randomUUID(),devicePrivateKey=generatePrivateKey(),account=privateKeyToAccount(devicePrivateKey),domain=randomUUID(),cursor=randomUUID();
 await chain.send(chain.signer,'registerProduct',[uuidToBytes16(product),chain.signer]);await chain.send(chain.signer,'issue',[uuidToBytes16(license),uuidToBytes16(product),chain.owner,(await chain.rpc.getBlock()).timestamp+864000n,2,true]);await chain.send(chain.owner,'activate',[uuidToBytes16(license),deviceIdentity(license,account.address),1n,keccak256(toHex(randomUUID()))]);
 const fixture={license,product,devicePrivateKey,domain,cursor};let current=child();
 try{const before=await current.call('init',fixture),pre=await current.call('probe');await record({type:'pre-intervention',case:c,...before,probe:clean(pre)});if(!pre.accepted)throw new Error('PRECONDITION_NOT_ACCEPTED');
  const signingKeys=c==='B'?await current.call('export'):undefined;let after=before;
  if(c==='B'||c==='D'){await current.stop();current=child();after=await current.call('init',{...fixture,...(signingKeys?{signingKeys}:{})});}
  if(c==='C')after={...before,...await current.call('rotate')};
  const old=await current.call('probe',{token:pre.token,deadline:pre.deadline}),fresh=await current.call('probe');
  const restarted=before.pid!==after.pid,keyChanged=before.fingerprint!==after.fingerprint,checkpointRead=!restarted?null:JSON.stringify(before.checkpointAfter)===JSON.stringify(after.checkpointBefore),state=await chain.read(license,deviceIdentity(license,account.address));
  const conditionsMatch=restarted===['B','D'].includes(c)&&keyChanged===['C','D'].includes(c)&&(!restarted||checkpointRead)&&state.active&&!state.revoked&&state.expiresAt>Math.max(Date.now(),state.chainTimestamp);
  await record({type:'key-result',case:c,before,after,oldProbe:clean(old),newProbe:clean(fresh),preAccepted:pre.accepted,newAccepted:fresh.accepted,oldAccepted:old.accepted,remainingMs:pre.deadline-old.checkedAt,restarted,keyChanged,checkpointRead,conditionsMatch,expectedOldAccepted:['A','B'].includes(c),expectationMatched:old.accepted===['A','B'].includes(c),oldKeyGraceMs:0,mechanism:'test-only property injection; B key material retained by parent and passed via IPC, never disk; C only keys replaced, same verifier/process/checkpoint',finalLicenseState:state});
 }finally{await current.stop().catch(()=>current.p.kill());}
}
