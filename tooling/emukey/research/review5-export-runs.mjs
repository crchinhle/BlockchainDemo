import {readFile,writeFile,mkdir} from 'node:fs/promises';
import {resolve} from 'node:path';
import {db,redis,initialize,json} from '../../../EmuKey/backend/dist/modules/research/infrastructure.js';
const root=resolve(process.argv[2]);process.chdir('EmuKey/backend');await initialize();
try{
 const manifest=JSON.parse(await readFile(resolve(root,'manifest.json'))),creds=JSON.parse(await readFile('.research-local/login.json'));
 const login=await fetch('http://127.0.0.1:3100/api/research/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(creds)});if(!login.ok)throw new Error('LOGIN_FAILED');const cookie=login.headers.get('set-cookie').split(';')[0];
 const runs=(await db.query('SELECT id,name,state FROM research.runs WHERE created_at >= $1 ORDER BY created_at',[manifest.createdAt])).rows;const dir=resolve(root,'regression/service-runs');await mkdir(dir,{recursive:true});
 for(const run of runs){const r=await fetch(`http://127.0.0.1:3100/api/research/runs/${run.id}`,{headers:{Cookie:cookie}});const data=await r.json();try{await writeFile(resolve(dir,run.id+'.json'),json(data),{flag:'wx'});}catch(e){if(e.code!=='EEXIST')throw e;}
 console.log(json({id:run.id,name:run.name,state:run.state,events: [...new Set((data.events??[]).map(e=>e.kind))],reasons:(data.samples??[]).reduce((a,s)=>(a[s.reason??s.decision]=(a[s.reason??s.decision]??0)+1,a),{})}));}
}finally{await db.end();redis.disconnect();}
