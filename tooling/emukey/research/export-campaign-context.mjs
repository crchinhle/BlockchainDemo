import {readFile,writeFile,readdir} from 'node:fs/promises';
import {resolve} from 'node:path';
import {db,redis,initialize,json} from '../../../EmuKey/backend/dist/modules/research/infrastructure.js';
const out=resolve(process.argv[2]);await initialize();
try{
 const ids=[];for(const dir of await readdir(resolve(out,'raw'),{withFileTypes:true}))if(dir.isDirectory()&&dir.name.startsWith('http-'))for(const name of await readdir(resolve(out,'raw',dir.name)))if(name.endsWith('.ndjson')){const rows=(await readFile(resolve(out,'raw',dir.name,name),'utf8')).trim().split('\n').map(JSON.parse);const m=rows.find(r=>r.type==='manifest');if(m)ids.push(m.session);}
 // Explicitly selected evidence columns only; never export settings/login/session cookies.
 const result=await db.query('SELECT session_id,kind,data,at FROM research.http_benchmark_events WHERE session_id=ANY($1::uuid[]) ORDER BY session_id,id',[ids]);
 await writeFile(resolve(out,'raw/http-fixture-events.json'),json(result.rows));
 const versions=await db.query('SELECT version() AS postgres_version');await writeFile(resolve(out,'raw/database-version.json'),json(versions.rows));
 const rpc=async(method,params=[])=>{const r=await fetch('http://127.0.0.1:58545',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:1,method,params})});return r.json();};
 await writeFile(resolve(out,'raw/chain-environment.json'),json({capturedAt:Date.now(),chainId:await rpc('eth_chainId'),clientVersion:await rpc('web3_clientVersion'),automine:await rpc('hardhat_getAutomine'),latestBlock:await rpc('eth_getBlockByNumber',['latest',false])}));
 const info=await redis.info('server');await writeFile(resolve(out,'raw/redis-version.json'),json(Object.fromEntries(info.split('\n').filter(s=>/^(redis_version|os|arch_bits):/.test(s)).map(s=>{const i=s.indexOf(':');return [s.slice(0,i),s.slice(i+1).trim()];}))));
}finally{await db.end();redis.disconnect();}
