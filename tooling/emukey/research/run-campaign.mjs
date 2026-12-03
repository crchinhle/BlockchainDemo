import {readFile,writeFile,mkdir,cp,access} from 'node:fs/promises';
import {execFileSync,spawn} from 'node:child_process';
import {resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import os from 'node:os';
const root=resolve(dirname(fileURLToPath(import.meta.url)),'../../..');
const out=process.argv[2]?resolve(process.argv[2]):resolve(root,'EmuKey/backend/.research-local/evidence/BlockchainDemo_Evidence_'+new Date().toISOString().replace(/[:.]/g,'-'));
await mkdir(out,{recursive:true});for(const d of ['raw','scripts','tables','figures'])await mkdir(resolve(out,d),{recursive:true});
const exists=async p=>access(p).then(()=>true,()=>false);
const plan=JSON.parse(await readFile(resolve(root,'tooling/emukey/research/campaign-plan.json')));
const manifestPath=resolve(out,'manifest.json');
let manifest=await exists(manifestPath)?JSON.parse(await readFile(manifestPath)):{id:out.split(/[\\/]/).at(-1),startedAt:new Date().toISOString(),commit:execFileSync('git',['rev-parse','HEAD'],{cwd:root,encoding:'utf8'}).trim(),host:{platform:os.platform(),release:os.release(),cpu:os.cpus()[0].model,logicalCpus:os.cpus().length,memoryBytes:os.totalmem()},node:process.version,plan,runs:[],status:'RUNNING'};
const save=()=>writeFile(manifestPath,JSON.stringify(manifest,null,2));await save();
console.log('CAMPAIGN',out);
await cp(resolve(root,'tooling/emukey/research/campaign-plan.json'),resolve(out,'scripts/campaign-plan.json'));
await writeFile(resolve(out,'scripts/source.patch'),execFileSync('git',['diff','--','tooling/emukey/research/http-load.mjs'],{cwd:root}));
async function command(id,args,cwd=root){
 const previous=manifest.runs.find(r=>r.id===id);if(previous){console.log('Preserved',id,previous.state);return previous;}
 const r={id,args,state:'STARTED',startedAt:new Date().toISOString()};manifest.runs.push(r);await save();
 const log=await new Promise(ok=>{const p=spawn(process.execPath,args,{cwd,windowsHide:true,stdio:['ignore','pipe','pipe']});let s='';p.stdout.on('data',b=>s+=b);p.stderr.on('data',b=>s+=b);p.on('error',e=>{s+=e.name;});p.on('close',code=>ok({code,text:s}));});
 // Never export signed credentials; these commands print only public measurements/test results.
 const clean=log.text.replace(/eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/g,'[REDACTED_JWT]');
 await writeFile(resolve(out,'raw',id+'.log'),clean);r.state=log.code===0?'COMPLETED':'FAILED';r.exitCode=log.code;r.finishedAt=new Date().toISOString();
 const source=clean.match(/Evidence: (.+)/)?.[1]?.trim();if(source){await cp(source,resolve(out,'raw',id),{recursive:true,errorOnExist:true,force:false});r.raw='raw/'+id;}
 await save();console.log(id,r.state);return r;
}
const smoke=await command('smoke-http',['tooling/emukey/research/http-load.mjs']);
if(smoke.state!=='COMPLETED'){manifest.status='BLOCKED';await save();process.exit(1);}
for(const rate of plan.http.rates){
 const config={...plan.http,rate,repetitions:5,seed:plan.seeds[0],purpose:'formal'};delete config.rates;
 const path=resolve(out,'scripts','http-'+rate+'.json');await writeFile(path,JSON.stringify(config,null,2));
 await command('http-'+rate,['tooling/emukey/research/http-load.mjs',path]);
}
for(const group of ['issuance','revocation','contention'])await command(group,[resolve(root,'tooling/emukey/research/campaign-authorities.mjs'),out,group],resolve(root,'EmuKey/backend'));
await command('domain',['--test','tests/emukey/research/domain.test.mjs']);
await command('protocol',[resolve(root,'tests/emukey/research/protocol-v2.mjs')],resolve(root,'EmuKey/backend'));
await command('faults',[resolve(root,'tests/emukey/research/faults-v2.mjs')],resolve(root,'EmuKey/backend'));
manifest.status='MEASUREMENTS_FINISHED';await save();console.log('MEASUREMENTS_FINISHED',out);
