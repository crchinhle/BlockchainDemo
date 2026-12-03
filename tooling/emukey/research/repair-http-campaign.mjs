// Retain original timing interruptions; rerun only their exact configuration/seed.
import {readFile,writeFile,readdir,cp} from 'node:fs/promises';
import {spawn} from 'node:child_process';
import {resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
const repo=resolve(dirname(fileURLToPath(import.meta.url)),'../../..'),out=resolve(process.argv[2]);
let ledger;try{ledger=JSON.parse(await readFile(resolve(out,'raw/http-retry-ledger.json')));}catch{ledger=[];}
for(const dir of await readdir(resolve(out,'raw'),{withFileTypes:true})){
 if(!dir.isDirectory()||!/^http-(25|50|100)$/.test(dir.name))continue;
 const config=JSON.parse(await readFile(resolve(out,'raw',dir.name,'config.json')));
 for(const name of await readdir(resolve(out,'raw',dir.name))){
  if(!name.endsWith('.ndjson'))continue;
  const rr=(await readFile(resolve(out,'raw',dir.name,name),'utf8')).trim().split('\n').map(JSON.parse),m=rr.find(r=>r.type==='manifest'),end=rr.findLast(r=>r.type==='end'),resources=rr.filter(r=>r.type==='resource');
  const gap=Math.max(0,...resources.slice(1).map((r,i)=>r.generator.at-resources[i].generator.at));
  if(!m||gap<60000||end?.elapsedMs<config.durationMs+120000)continue;
  const original='raw/'+dir.name+'/'+name;if(ledger.some(r=>r.original===original))continue;
  const entry={original,reason:'Post-hoc integrity exclusion: generator resource-sample gap >60 s and elapsed > planned +120 s. Cause unknown; not treated as ordinary capacity result.',maximumResourceGapMs:gap,originalElapsedMs:end.elapsedMs,strategy:m.strategy,seed:m.seed,rate:config.rate,startedAt:new Date().toISOString(),state:'STARTED'};ledger.push(entry);await writeFile(resolve(out,'raw/http-retry-ledger.json'),JSON.stringify(ledger,null,2));
  const id=`http-retry-${config.rate}-${m.seed}-${m.strategy}`,path=resolve(out,'scripts',id+'.json');await writeFile(path,JSON.stringify({...config,strategies:[m.strategy],seed:m.seed,repetitions:1},null,2));
  const result=await new Promise(ok=>{const p=spawn(process.execPath,['tooling/emukey/research/http-load.mjs',path],{cwd:repo,windowsHide:true});let stdout='',stderr='';p.stdout.on('data',b=>stdout+=b);p.stderr.on('data',b=>stderr+=b);p.on('close',code=>ok({code,stdout,stderr}));});
  await writeFile(resolve(out,'raw',id+'.log'),result.stdout+result.stderr);const source=result.stdout.match(/Evidence: (.+)/)?.[1]?.trim();if(source){await cp(source,resolve(out,'raw',id),{recursive:true,errorOnExist:true,force:false});entry.retryDirectory='raw/'+id;}
  entry.state=result.code===0?'COMPLETED':'FAILED';entry.finishedAt=new Date().toISOString();await writeFile(resolve(out,'raw/http-retry-ledger.json'),JSON.stringify(ledger,null,2));console.log(id,entry.state);
 }
}
