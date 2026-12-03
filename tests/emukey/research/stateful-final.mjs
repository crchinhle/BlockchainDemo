import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {open,mkdir} from 'node:fs/promises';
import {resolve} from 'node:path';
import {db,redis,initialize,json} from '../../../EmuKey/backend/dist/modules/research/infrastructure.js';
import {ChainV2} from '../../../EmuKey/backend/dist/modules/research/protocol-v2.js';
import {uuidToBytes16} from '../../../EmuKey/backend/dist/platform/crypto/license-crypto.js';
const out=resolve(process.argv[2]);await mkdir(out,{recursive:true});const file=await open(resolve(out,'stateful.ndjson'),'wx');
const record=r=>file.write(json(r)+'\n');let assertions=0,operations=0;
await initialize();
try{
 const chain=new ChainV2();await chain.init();const accounts=await chain.wallet.getAddresses();
 await record({type:'manifest',chain:await chain.fingerprint(),seeds:[7101,7102,7103,7104,7105,7106],scope:'real contract, independent finite-state reference model; sequential owner transactions; separate regression suite covers contention'});
 for(const seed of [7101,7102,7103,7104,7105,7106]){
  let r=seed;const rand=()=>{r=(Math.imul(r,1664525)+1013904223)>>>0;return r/4294967296;};
  const license=randomUUID(),product=randomUUID(),id=uuidToBytes16(license),devices=Array.from({length:5},(_,i)=>'0x'+(i+1).toString(16).padStart(64,'0'));
  const model={owner:accounts[1],version:1,generation:1,activeDevices:0,revoked:false,expiresAt:(Math.max(Number((await chain.rpc.getBlock()).timestamp),Math.floor(Date.now()/1000))+86400)*1000};
  let members=new Set(),requests=new Map(),history=[];
  await record({type:'setup',seed,operation:'registerProduct',receipt:await chain.send(accounts[0],'registerProduct',[uuidToBytes16(product),accounts[0]])});
  await record({type:'setup',seed,operation:'issue',receipt:await chain.send(accounts[0],'issue',[id,uuidToBytes16(product),model.owner,BigInt(model.expiresAt/1000),2,true])});
  const prefix=['activate','duplicate','deactivate','replay','reactivate','activate','activate','unauthorized','renew','transfer','replay'];
  for(let step=0;step<50;step++){
   const kind=step<prefix.length?prefix[step]:step===45?'revoke':['activate','deactivate','renew','transfer','duplicate','replay','unauthorized'][Math.floor(rand()*7)];
   let op=kind==='reactivate'||kind==='duplicate'||kind==='replay'||kind==='unauthorized'?'activate':kind;
   let device=devices[step<prefix.length?step===5?1:step===6?2:0:Math.floor(rand()*devices.length)],actor=op==='renew'||op==='revoke'?accounts[0]:model.owner,request='0x'+randomUUID().replaceAll('-','').padEnd(64,'0'),g=model.generation;
   if((kind==='duplicate'||kind==='replay')&&history.length){const old=history[kind==='duplicate'?history.length-1:0];({device,request,g}=old);}
   if(kind==='unauthorized')actor=accounts[4];
   const next=model.owner===accounts[1]?accounts[2]:accounts[1],expiry=model.expiresAt+60000;
   const key=actor+':'+g+':'+request;
   let expectedSuccess=true;
   if(op==='activate'){
    if(actor!==model.owner||g!==model.generation)expectedSuccess=false;
    else if(requests.has(key)){if(requests.get(key)!==device)expectedSuccess=false;}
    else if(model.revoked||(!members.has(device)&&members.size===2))expectedSuccess=false;
   }else if(model.revoked&&op!=='revoke')expectedSuccess=false;
   const args=op==='activate'?[id,device,BigInt(g),request]:op==='deactivate'?[id,device]:op==='renew'?[id,BigInt(expiry/1000)]:op==='transfer'?[id,next]:[id];
   let receipt=null,error=null;try{receipt=await chain.send(actor,op,args);}catch(e){error=(e.shortMessage??e.message).slice(0,600);}
   if(expectedSuccess){
    if(op==='activate'&&!requests.has(key)){requests.set(key,device);history.push({device,request,g});if(!members.has(device)){members.add(device);model.version++;}}
    else if(op==='deactivate'&&members.delete(device))model.version++;
    else if(op==='renew'){model.expiresAt=expiry;model.version++;}
    else if(op==='transfer'){model.owner=next;model.version++;model.generation++;members=new Set();}
    else if(op==='revoke'&&!model.revoked){model.revoked=true;model.version++;model.generation++;members=new Set();}
   }
   model.activeDevices=members.size;
   const actual=[];for(const d of devices)actual.push(await chain.read(license,d));
   const checks=[!!receipt===expectedSuccess,...actual.map((s,i)=>s.version===model.version&&s.generation===model.generation&&s.activeDevices===members.size&&s.active===members.has(devices[i])&&s.revoked===model.revoked&&s.owner.toLowerCase()===model.owner.toLowerCase()&&s.expiresAt===model.expiresAt),actual[0].activeDevices<=2];
   assertions+=checks.length;operations++;
   await record({type:'step',seed,step,kind,operation:op,actor,device,request,generation:g,expectedSuccess,expected:{...model,members:[...members]},actual,receipt,error,checks,passed:checks.every(Boolean)});
   assert(checks.every(Boolean),'Reference-model mismatch; prefix retained as reproducer seed='+seed+' step='+step);
  }
 }
 await record({type:'end',state:'COMPLETED',operations,assertions});console.log(JSON.stringify({operations,assertions}));
}catch(e){await record({type:'end',state:'FAILED',operations,assertions,reason:e.message});process.exitCode=1;}
finally{await file.close();await db.end();redis.disconnect();}
