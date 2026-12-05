import {spawn} from 'node:child_process';
import {createHash, randomBytes, randomUUID} from 'node:crypto';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {resolve, join} from 'node:path';
import {readFile, writeFile, mkdir, appendFile, readdir} from 'node:fs/promises';
import net from 'node:net';

const root=process.cwd(), contracts=resolve(root,'EmuKey/backend/contracts');
const require=createRequire(resolve(root,'EmuKey/backend/package.json'));
const {encodeFunctionData,encodeDeployData,decodeFunctionResult}=await import(pathToFileURL(require.resolve('viem')).href);
const {Pool}=require('pg');
const args=process.argv.slice(2), out=resolve(args[0]||'');
if (!args[0] || (args.length!==1 && !(args.length===3 && args[1]==='--repetitions')) || (args.length===3 && !/^[1-9]\d*$/.test(args[2]))) throw Error('Usage: e05-contention.mjs <outDir> [--repetitions N]');
const repetitions=args.length===3?Number(args[2]):30;
if(!Number.isSafeInteger(repetitions)) throw Error('INVALID_REPETITIONS');
const startedAt=new Date().toISOString(), errors=[], rows=[], raw=join(out,'raw/e05.ndjson');
const sha=x=>createHash('sha256').update(x).digest('hex');
const source=await readFile(resolve(root,'tests/emukey/research/fixtures/MutantRegistryNoCap.sol'),'utf8');
const mutantSourceSha256=sha(source);
await mkdir(out,{recursive:true});
const frozen=async(name,data)=>{const p=join(out,name),s=JSON.stringify(data,null,2)+'\n';try{await writeFile(p,s,{flag:'wx'});}catch(e){if(e.code!=='EEXIST'||await readFile(p,'utf8')!==s)throw Error('FROZEN_PLAN_CHANGED: '+name);}};
await frozen('experiment-plan.json',{experiment:'R6-E05',repetitions,chainId:31337,contenders:10,maximum:3,initial:1});
await frozen('source-provenance.json',{mutantSourceSha256,contractArtifactSha256:sha(await readFile(join(contracts,'artifacts/solidity/ResearchLicenseRegistryV2.sol/ResearchLicenseRegistryV2.json')))});
const order='variant,repetition\n'+Array.from({length:repetitions},(_,i)=>['V1','V2','V3','V4','V5'].map(v=>`${v},${i+1}`).join('\n')).join('\n')+'\n';
try{await writeFile(join(out,'run-order.csv'),order,{flag:'wx'});}catch(e){if(e.code!=='EEXIST'||await readFile(join(out,'run-order.csv'),'utf8')!==order)throw Error('FROZEN_PLAN_CHANGED: run-order.csv');}
await mkdir(join(out,'raw'),{recursive:true});await mkdir(join(out,'analysis'),{recursive:true});
// Never overwrite evidence from a previous execution.
await writeFile(raw,'',{flag:'wx'});
const record=async x=>appendFile(raw,JSON.stringify(x)+'\n');
const artifact=JSON.parse(await readFile(join(contracts,'artifacts/solidity/ResearchLicenseRegistryV2.sol/ResearchLicenseRegistryV2.json'),'utf8'));
const hh=join(contracts,'node_modules/hardhat/dist/src/internal/builtin-plugins/solidity/build-system/compiler');
const list=JSON.parse(await readFile(join(process.env.LOCALAPPDATA,'hardhat-nodejs/Cache/compilers-v3/wasm/list.json'),'utf8'));
const solpath=join(process.env.LOCALAPPDATA,'hardhat-nodejs/Cache/compilers-v3/wasm',list.releases['0.8.34']);
const {default:wrapper}=await import(pathToFileURL(join(hh,'solcjs-wrapper.js')).href);
const {default:soljson}=await import(pathToFileURL(solpath).href);const compiler=wrapper(soljson),compilerVersion=compiler.version();
if(!compilerVersion.startsWith('0.8.34+'))throw Error('COMPILER_VERSION');
const compiled=JSON.parse(compiler.compile(JSON.stringify({language:'Solidity',sources:{'MutantRegistryNoCap.sol':{content:source}},settings:{evmVersion:'osaka',optimizer:{enabled:true,runs:200},viaIR:true,outputSelection:{'*':{'*':['abi','evm.bytecode.object']}}}})));
if(compiled.errors?.some(e=>e.severity==='error'))throw Error('SOLC_COMPILE_FAILED');
const c=compiled.contracts['MutantRegistryNoCap.sol'].MutantRegistryNoCap, mutant={abi:c.abi,bytecode:'0x'+c.evm.bytecode.object};
const url='http://127.0.0.1:58546';let rpcId=0,child,pool,ownedSchema=false,chainId=null;
async function rpc(method,params=[]){const r=await fetch(url,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:++rpcId,method,params}),signal:AbortSignal.timeout(15000)});const x=await r.json();if(x.error){const e=Error(x.error.message);e.data=x.error.data;throw e;}return x.result;}
const hex=n=>'0x'+BigInt(n).toString(16),rand=n=>'0x'+randomBytes(n).toString('hex');
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function freePort(){return new Promise((res,rej)=>{const s=net.createServer();s.once('error',()=>rej(Error('ISOLATED_PORT_OCCUPIED')));s.listen(58546,'127.0.0.1',()=>s.close(res));});}
async function receipt(hash){for(let i=0;i<100;i++){const r=await rpc('eth_getTransactionReceipt',[hash]);if(r)return r;await pause(100);}throw Error('RECEIPT_TIMEOUT');}
let account;
async function send(to,data,nonce){return rpc('eth_sendTransaction',[{from:account,...(to?{to}:{}),data,gas:hex(4000000),...(nonce===undefined?{}:{nonce:hex(nonce)})}]);}
async function invoke(address,a,name,args){const h=await send(address,encodeFunctionData({abi:a.abi,functionName:name,args}));const r=await receipt(h);if(r.status!=='0x1')throw Error('SETUP_TX_REVERTED');return r;}
async function deploy(a){const h=await send(null,encodeDeployData({abi:a.abi,bytecode:a.bytecode,args:[account,100]}));const r=await receipt(h);if(r.status!=='0x1')throw Error('DEPLOY_FAILED');return r.contractAddress;}
async function license(address,a){const id=rand(16),product=rand(16);await invoke(address,a,'registerProduct',[product,account]);const block=await rpc('eth_getBlockByNumber',['latest',false]);await invoke(address,a,'issue',[id,product,account,BigInt(block.timestamp)+86400n,3,true]);await invoke(address,a,'activate',[id,rand(32),1n,rand(32)]);return id;}
async function active(address,a,id){const data=encodeFunctionData({abi:a.abi,functionName:'getLicense',args:[id]});return decodeFunctionResult({abi:a.abi,functionName:'getLicense',data:await rpc('eth_call',[{to:address,data},'latest'])});}
async function chainRun(variant,rep,address,a){
 const id=await license(address,a),start=Number(BigInt(await rpc('eth_blockNumber'))),base=Number(BigInt(await rpc('eth_getTransactionCount',[account,'pending']))), submitted=Array(10).fill(null), sendErrors=Array(10).fill(null);
 if(variant!=='V1')await rpc('evm_setAutomine',[false]);
 try{
  const request=async i=>{if(variant==='V3'){const l=await active(address,a,id);if(Number(l.activeDevices)>=Number(l.maxDevices))return;}const data=encodeFunctionData({abi:a.abi,functionName:'activate',args:[id,rand(32),1n,rand(32)]});try{submitted[i]=await send(address,data,base+i);}catch(e){sendErrors[i]=String(e.message);}};
  if(variant==='V3')await Promise.all(Array.from({length:10},(_,i)=>request(i)));else for(let i=0;i<10;i++)await request(i);
  if(variant!=='V1')await rpc('evm_mine');
 }finally{if(variant!=='V1')await rpc('evm_setAutomine',[true]);}
 const end=Number(BigInt(await rpc('eth_blockNumber'))), found=new Map();
 for(let n=start+1;n<=end;n++){const b=await rpc('eth_getBlockByNumber',[hex(n),true]);for(const t of b.transactions){const nonce=Number(BigInt(t.nonce));if(t.from.toLowerCase()===account.toLowerCase()&&nonce>=base&&nonce<base+10)found.set(nonce-base,await receipt(t.hash));}}
 let successes=0;const blocks=[];
 for(let i=0;i<10;i++){const r=found.get(i);if(r){successes+=r.status==='0x1'?1:0;blocks.push(Number(BigInt(r.blockNumber)));}await record({type:'request',variant,repetition:rep,request:i+1,nonce:base+i,txHash:r?.transactionHash??submitted[i],status:r?(r.status==='0x1'?'success':'reverted'):'error',blockNumber:r?Number(BigInt(r.blockNumber)):null,gasUsed:r?Number(BigInt(r.gasUsed)):null,error:r?null:sendErrors[i]});}
 const count=Number((await active(address,a,id)).activeDevices);if(found.size!==10)throw Error(`MISSING_RECEIPTS ${found.size}/10`);
 const unique=[...new Set(blocks)];if(variant==='V2'&&unique.length!==1)throw Error('V2_NOT_SAME_BLOCK');
 return {variant,repetition:rep,contenders:10,free_seats:2,successes,final_active_count:count,over_allocation:Math.max(0,count-3),block_numbers:unique.join('|'),tx_in_same_block:unique.length===1};
}
async function sqlRun(variant,rep){const id=randomUUID();await pool.query('INSERT INTO research_r6_tmp.licenses(id, max_devices) VALUES ($1,3)',[id]);await pool.query('INSERT INTO research_r6_tmp.devices(license_id, device) VALUES ($1,$2)',[id,randomUUID()]);
 const outcomes=await Promise.all(Array.from({length:10},async(_,i)=>{const client=await pool.connect();try{await client.query('BEGIN ISOLATION LEVEL READ COMMITTED');if(variant==='V4')await client.query('SELECT id FROM research_r6_tmp.licenses WHERE id=$1 FOR UPDATE',[id]);const q=await client.query('SELECT count(*)::int AS n FROM research_r6_tmp.devices WHERE license_id=$1',[id]);if(variant==='V5')await client.query('SELECT pg_sleep(0.005)');const ok=q.rows[0].n<3;if(ok)await client.query('INSERT INTO research_r6_tmp.devices(license_id,device) VALUES ($1,$2)',[id,randomUUID()]);await client.query('COMMIT');return {i,status:ok?'success':'denied'};}catch(e){await client.query('ROLLBACK').catch(()=>{});return {i,status:'error',error:String(e.message)};}finally{client.release();}}));
 for(const x of outcomes)await record({type:'request',variant,repetition:rep,request:x.i+1,txHash:null,status:x.status,blockNumber:null,gasUsed:null,...(x.error?{error:x.error}:{})});
 const count=(await pool.query('SELECT count(*)::int AS n FROM research_r6_tmp.devices WHERE license_id=$1',[id])).rows[0].n;if(outcomes.some(x=>x.status==='error'))throw Error('SQL_REQUEST_FAILED');return {variant,repetition:rep,contenders:10,free_seats:2,successes:outcomes.filter(x=>x.status==='success').length,final_active_count:count,over_allocation:Math.max(0,count-3),block_numbers:'',tx_in_same_block:''};}
const csv=(columns,data)=>columns.join(',')+'\n'+data.map(r=>columns.map(k=>String(r[k]??'')).join(',')).join('\n')+'\n';
try{
 await freePort();child=spawn(process.execPath,[join(contracts,'node_modules/hardhat/dist/src/cli.js'),'node','--hostname','127.0.0.1','--port','58546'],{cwd:contracts,windowsHide:true,stdio:'ignore'});
 for(let i=0;i<100;i++){if(child.exitCode!==null)throw Error('HARDHAT_EXITED');try{chainId=Number(BigInt(await rpc('eth_chainId')));break;}catch{await pause(100);}}if(chainId!==31337)throw Error('LOCAL_CHAIN_ID_REQUIRED');
 [account]=await rpc('eth_accounts');if(!account)throw Error('NO_LOCAL_ACCOUNT');
 pool=new Pool({connectionString:process.env.RESEARCH_DATABASE_URL||'postgres://research:local-research-only@127.0.0.1:55432/emukey_research',max:12});
 // Refuse an existing schema: it may belong to another run or user.
 if((await pool.query("SELECT 1 FROM pg_namespace WHERE nspname='research_r6_tmp'")).rowCount)throw Error('TEMP_SCHEMA_ALREADY_EXISTS');
 await pool.query('CREATE SCHEMA research_r6_tmp');ownedSchema=true;
 await pool.query('CREATE TABLE research_r6_tmp.licenses(id uuid PRIMARY KEY,max_devices int NOT NULL); CREATE TABLE research_r6_tmp.devices(license_id uuid NOT NULL REFERENCES research_r6_tmp.licenses(id),device uuid NOT NULL,PRIMARY KEY(license_id,device))');
 const normalAddress=await deploy(artifact), mutantAddress=await deploy(mutant);
 for(let rep=1;rep<=repetitions;rep++)for(const variant of ['V1','V2','V3','V4','V5']){try{const row=variant==='V4'||variant==='V5'?await sqlRun(variant,rep):await chainRun(variant,rep,variant==='V3'?mutantAddress:normalAddress,variant==='V3'?mutant:artifact);rows.push(row);await record({type:'repetition',...row});}catch(e){const error=String(e.message);errors.push({variant,repetition:rep,error});await record({type:'repetition',variant,repetition:rep,status:'error',error});}}
}catch(e){errors.push({error:String(e.message)});}finally{
 if(pool){if(ownedSchema)try{await pool.query('DROP SCHEMA research_r6_tmp CASCADE');}catch(e){errors.push({error:'SCHEMA_CLEANUP: '+e.message});}await pool.end().catch(e=>errors.push({error:'POOL_CLOSE: '+e.message}));}
 if(child){child.kill();await Promise.race([new Promise(r=>child.once('exit',r)),pause(3000)]);}
}
const columns=['variant','repetition','contenders','free_seats','successes','final_active_count','over_allocation','block_numbers','tx_in_same_block'];
await writeFile(join(out,'analysis/e05-contention.csv'),csv(columns,rows),{flag:'wx'});
const summaries=['V1','V2','V3','V4','V5'].map(variant=>{const a=rows.filter(r=>r.variant===variant).map(r=>r.successes).sort((x,y)=>x-y), n=a.length;return {variant,repetitions:n,min_successes:n?a[0]:'',median_successes:n?(a[Math.floor((n-1)/2)]+a[Math.floor(n/2)])/2:'',max_successes:n?a[n-1]:'',over_allocation_runs:rows.filter(r=>r.variant===variant&&r.over_allocation>0).length,expected:['V1','V2','V4'].includes(variant)?'2':'>2'};});
await writeFile(join(out,'analysis/e05-summary.csv'),csv(['variant','repetitions','min_successes','median_successes','max_successes','over_allocation_runs','expected'],summaries),{flag:'wx'});
await writeFile(join(out,'result.json'),JSON.stringify({state:errors.length?'FAILED':'COMPLETED',startedAt,endedAt:new Date().toISOString(),repetitions,chainId,compilerVersion,mutantSourceSha256,errors},null,2)+'\n',{flag:'wx'});
const files=['experiment-plan.json','run-order.csv','source-provenance.json','raw/e05.ndjson','analysis/e05-contention.csv','analysis/e05-summary.csv','result.json'], checksums={};for(const f of files)checksums[f]=sha(await readFile(join(out,f)));await writeFile(join(out,'checksums.json'),JSON.stringify(checksums,null,2)+'\n',{flag:'wx'});
if(errors.length){console.error('E05 FAILED:',errors.map(e=>`${e.variant||'setup'} ${e.repetition||''}: ${e.error}`).join('; '));process.exitCode=1;}else console.log('E05 COMPLETED');
