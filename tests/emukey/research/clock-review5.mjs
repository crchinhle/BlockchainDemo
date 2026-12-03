import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {readFile,writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {licenseClock,assertLicenseSendTime} from '../../../EmuKey/backend/dist/modules/research/license-clock.js';
const require=createRequire(new URL('../../../EmuKey/backend/package.json',import.meta.url));
const {createPublicClient,createWalletClient,http}=await import(pathToFileURL(require.resolve('viem')));
const {hardhat}=await import(pathToFileURL(require.resolve('viem/chains')));
const out=resolve(process.argv[2]),cwd=resolve('EmuKey/backend/contracts'),checks=[],receipts=[];
const child=spawn(process.execPath,[resolve(cwd,'node_modules/hardhat/dist/src/cli.js'),'node','--hostname','127.0.0.1','--port','58546'],{cwd,windowsHide:true,stdio:'ignore'});
const rpc=createPublicClient({chain:hardhat,transport:http('http://127.0.0.1:58546')}),wallet=createWalletClient({chain:hardhat,transport:http('http://127.0.0.1:58546')});
try{
 for(let n=0;n<100;n++){try{assert.equal(await rpc.getChainId(),31337);break;}catch{await new Promise(r=>setTimeout(r,200));}}
 const accounts=await wallet.getAddresses(),artifact=JSON.parse(await readFile(resolve(cwd,'artifacts/solidity/ResearchLicenseRegistryV2.sol/ResearchLicenseRegistryV2.json')));
 const deployment=await rpc.waitForTransactionReceipt({hash:await wallet.deployContract({abi:artifact.abi,bytecode:artifact.bytecode,args:[accounts[0],1000],account:accounts[0]})}),address=deployment.contractAddress;
 const send=async(fn,args,actor=accounts[0])=>{const hash=await wallet.writeContract({address,abi:artifact.abi,functionName:fn,args,account:actor});const r=await rpc.waitForTransactionReceipt({hash});const b=await rpc.getBlock({blockNumber:r.blockNumber});receipts.push({fn,status:r.status,hash,block:String(b.number),timestamp:String(b.timestamp)});return r;};
 const product='0x'+'11'.repeat(16);await send('registerProduct',[product,accounts[0]]);
 for(const offset of [0,30,630,9535,-30]){
  const head=Number((await rpc.getBlock({blockTag:'latest'})).timestamp),host=(head-offset)*1000,duration=630000,clock=licenseClock(head,host,duration),legacy=Math.floor((host+duration)/1000),id='0x'+(checks.length+1).toString(16).padStart(32,'0');
  let legacyRejected=false;try{await send('issue',[id,product,accounts[1],BigInt(legacy),2,true]);}catch{legacyRejected=true;}
  if(offset>=630)assert.equal(legacyRejected,true);
  const fixedId='0x'+(checks.length+100).toString(16).padStart(32,'0');assertLicenseSendTime(clock.expirySeconds,head);await send('issue',[fixedId,product,accounts[1],BigInt(clock.expirySeconds),2,true]);
  checks.push({kind:'INTEGRATION_CONTROLLED_HOST',offset,legacyRejected,fixedPassed:true,clock});
 }
 const head=Number((await rpc.getBlock({blockTag:'latest'})).timestamp),id='0x'+'ab'.repeat(16),clock=licenseClock(head,Date.now(),10000);
 await rpc.request({method:'evm_setNextBlockTimestamp',params:[clock.expirySeconds+1]});let expiredRejected=false;try{await send('issue',[id,product,accounts[1],BigInt(clock.expirySeconds),2,true]);}catch{expiredRejected=true;}assert(expiredRejected);checks.push({kind:'INTEGRATION',name:'block advances past expiry before inclusion',passed:true});
 assert.throws(()=>assertLicenseSendTime(100,100));checks.push({kind:'UNIT',name:'expiry at send boundary rejected',passed:true});
 const fresh=licenseClock(Number((await rpc.getBlock({blockTag:'latest'})).timestamp),Date.now(),600000);await send('issue',[id,product,accounts[1],BigInt(fresh.expirySeconds),2,true]);await send('transfer',[id,accounts[2]],accounts[1]);await send('renew',[id,BigInt(fresh.expirySeconds+60)]);await send('revoke',[id]);checks.push({kind:'INTEGRATION',name:'issue transfer renew revoke',passed:true});
 const a=await rpc.getBlock({blockTag:'latest'}),hostStart=Date.now();for(let n=0;n<10;n++)await rpc.request({method:'evm_mine'});const b=await rpc.getBlock({blockTag:'latest'});checks.push({kind:'INTEGRATION',name:'rapid automine timestamp drift',blocks:10,chainDeltaSeconds:Number(b.timestamp-a.timestamp),hostDeltaMs:Date.now()-hostStart});
 await writeFile(out,JSON.stringify({status:'PASS',scope:'isolated chain31337 port58546; simulated host offsets; actual transactions and block timestamps',checks,receipts},null,2),{flag:'wx'});console.log('CLOCK PASS',checks.length);
}finally{child.kill();}
