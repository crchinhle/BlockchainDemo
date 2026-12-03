import {readFile,writeFile,readdir} from 'node:fs/promises';
import {resolve,relative} from 'node:path';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import os from 'node:os';
import {db,redis,initialize,json} from '../../../EmuKey/backend/dist/modules/research/infrastructure.js';
import {ChainV2} from '../../../EmuKey/backend/dist/modules/research/protocol-v2.js';
const repo=resolve('../..'),out=resolve(process.argv[2]);
const hashes={};
async function scan(dir){for(const e of await readdir(resolve(repo,dir),{withFileTypes:true})){const p=dir+'/'+e.name;if(e.isDirectory())await scan(p);else hashes[p]=createHash('sha256').update(await readFile(resolve(repo,p))).digest('hex');}}
for(const p of ['EmuKey/backend/src','EmuKey/backend/dist','EmuKey/backend/contracts/solidity'])await scan(p);
for(const p of ['tooling/emukey/research/http-load.mjs','EmuKey/backend/contracts/hardhat.config.ts','EmuKey/backend/contracts/artifacts/solidity/ResearchLicenseRegistryV2.sol/ResearchLicenseRegistryV2.json'])hashes[p]=createHash('sha256').update(await readFile(resolve(repo,p))).digest('hex');
for(const p of ['tooling/emukey/research/probe-scheduler.mjs','tooling/emukey/research/final-run.mjs'])hashes[p]=createHash('sha256').update(await readFile(resolve(repo,p))).digest('hex');
await initialize();
try{const chain=new ChainV2();await chain.init();const head=await chain.rpc.getBlock();
const context={recordedAt:new Date().toISOString(),commit:execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8'}).trim(),hashes,chain:await chain.fingerprint(),hardhat:await chain.rpc.request({method:'hardhat_metadata'}),head:{number:String(head.number),hash:head.hash,timestamp:String(head.timestamp)},environment:{node:process.version,cpu:os.cpus()[0],logicalCpus:os.cpus().length,totalMemory:os.totalmem(),freeMemory:os.freemem(),platform:os.platform(),release:os.release(),temperature:'NOT_AVAILABLE'},activeBenchmarks:(await db.query("SELECT state,count(*) FROM research.http_benchmarks WHERE state='PREPARING' GROUP BY state")).rows};
await writeFile(out,json(context),{flag:'wx'});console.log(JSON.stringify({out,chainId:context.chain.chainId,instanceId:context.hardhat.instanceId,active:context.activeBenchmarks}));
}finally{await db.end();redis.disconnect();}
