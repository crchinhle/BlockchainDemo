import {readFile,writeFile,readdir} from 'node:fs/promises';
import {resolve} from 'node:path';
import {db,redis,initialize,json} from '../../../EmuKey/backend/dist/modules/research/infrastructure.js';
import {ChainV2} from '../../../EmuKey/backend/dist/modules/research/protocol-v2.js';
const root=resolve(process.argv[2]),old=resolve('EmuKey/backend/.research-local/evidence/EmuKey_Final_Validation_20261114');
process.chdir('EmuKey/backend');
await initialize();
try{
 const chain=new ChainV2();await chain.init();const metadata=await chain.rpc.request({method:'hardhat_metadata'}),prior=JSON.parse(await readFile(resolve(old,'source-provenance.json')));
 if(metadata.instanceId!==prior.hardhat.instanceId)throw new Error('HISTORICAL_CHAIN_UNAVAILABLE');
 const cache=new Map();const block=async n=>{n=BigInt(n);if(!cache.has(String(n)))cache.set(String(n),await chain.rpc.getBlock({blockNumber:n}));return cache.get(String(n));};
 const rows=[],evidence=[];
 for(const phase of ['e03-abba','e02-revoke-under-load'])for(const name of await readdir(resolve(old,phase,'raw'))){
  const dir=resolve(old,phase,'raw',name),files=await readdir(dir),raw=files.find(f=>f.endsWith('.ndjson'));if(!raw)continue;
  const lines=(await readFile(resolve(dir,raw),'utf8')).trim().split('\n').map(JSON.parse),manifest=lines.find(r=>r.type==='manifest'),end=lines.find(r=>r.type==='end');
  const events=(await db.query('SELECT kind,data,at FROM research.http_benchmark_events WHERE session_id=$1 ORDER BY id',[manifest.session])).rows;
  evidence.push({phase,run:name,session:manifest.session,events});
  const receipts=events.filter(e=>e.kind==='transaction_receipt');
  for(const e of events.filter(e=>e.kind==='transaction_intent'&&e.data.operation==='issue')){
   const receipt=receipts.find(r=>r.data.commandId===e.data.commandId)?.data.receipt;
   if(!receipt){rows.push({phase,run:name,status:'UNVERIFIED_MISSING_RECEIPT'});continue;}
   const b=await block(receipt.blockNumber),expiry=Number(e.data.args[3]);
   const samples=lines.filter(r=>r.type==='sample'),inactive=samples.filter(r=>r.reason==='LICENSE_INACTIVE');
   rows.push({phase,run:name,license:e.data.args[0],expirySeconds:expiry,issueBlock:Number(b.number),issueTimestamp:Number(b.timestamp),issueBlockHash:b.hash,receiptHashMatches:b.hash===receipt.blockHash,receiptStatus:receipt.status,issueRemainingSeconds:expiry-Number(b.timestamp),hostEndSeconds:end.endedAt/1000,hostRemainingAtEnd:expiry-end.endedAt/1000,inactiveDecisions:inactive.length,status:b.hash===receipt.blockHash&&receipt.status==='success'&&expiry>Number(b.timestamp)&&expiry>end.endedAt/1000?'ISSUE_AND_HOST_END_VALID':'UNVERIFIED'});
  }
 }
 await writeFile(resolve(root,'clock-audit/historical-transactions.json'),json(evidence),{flag:'wx'});
 await writeFile(resolve(root,'clock-audit/formal-impact-raw.json'),json(rows),{flag:'wx'});
 const timeline=[];for(const [n,b] of cache)timeline.push({blockNumber:n,timestamp:String(b.timestamp),hash:b.hash});
 const latest=await chain.rpc.getBlock();await writeFile(resolve(root,'clock-audit/chain-context.json'),json({metadata,latest,hostAt:Date.now(),activeRuns:(await db.query("SELECT id,state FROM research.runs WHERE state IN ('QUEUED','PREPARING','RUNNING')")).rows,activeBenchmarks:(await db.query("SELECT id,state FROM research.http_benchmarks WHERE state='PREPARING'")).rows}),{flag:'wx'});
 await writeFile(resolve(root,'clock-audit/chain-timeline.json'),json(timeline),{flag:'wx'});
 console.log(json({fixtures:rows.length,statuses:rows.reduce((a,r)=>(a[r.status]=(a[r.status]??0)+1,a),{}),blocks:cache.size}));
}finally{await db.end();redis.disconnect();}
