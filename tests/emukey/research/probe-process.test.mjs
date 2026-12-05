import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {mkdtemp,readFile,readdir,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fork} from 'node:child_process';
import {fileURLToPath} from 'node:url';

test('isolated probes write both cohorts and stop over IPC without secrets',async t=>{
 const output=await mkdtemp(join(tmpdir(),'review6-probe-'));
 t.after(()=>rm(output,{recursive:true,force:true}));
 const token='test-secret-token',cookie='session=test-secret-cookie';
 const monitorPrivateKey='0x'+'01'.padStart(64,'0'),devicePrivateKey='0x'+'02'.padStart(64,'0');
 const server=createServer(async(req,res)=>{
  let body='';for await(const chunk of req)body+=chunk;
  res.setHeader('content-type','application/json');
  if(req.url==='/login'){res.setHeader('set-cookie',cookie);res.end('{}');return;}
  if(req.url!=='/benchmarks/session/request'){res.statusCode=404;res.end('{}');return;}
  const data=JSON.parse(body);
  if(data.operation==='challenge')res.end(JSON.stringify({nonce:'nonce',message:'test challenge'}));
  else if(data.operation==='issue')res.end(JSON.stringify({decision:'ALLOW',token,metrics:{rpcCalls:0,cacheHits:0}}));
  else res.end(JSON.stringify({decision:'ALLOW',metrics:{rpcCalls:0,cacheHits:0}}));
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 t.after(()=>new Promise(resolve=>server.close(resolve)));
 const base=`http://127.0.0.1:${server.address().port}`;
 const login=await fetch(base+'/login',{method:'POST'});assert.equal(login.status,200);
 const child=fork(fileURLToPath(new URL('../../../tooling/emukey/research/probe-process.mjs',import.meta.url)),[],{stdio:['ignore','ignore','ignore','ipc']});
 t.after(()=>{if(child.exitCode===null)child.kill();});
 const exit=new Promise(resolve=>child.once('exit',(code,signal)=>resolve({code,signal})));
 const ready=new Promise((resolve,reject)=>{child.on('message',m=>{if(m.type==='ready')resolve();if(m.type==='error')reject(new Error(m.reason));});child.once('exit',code=>reject(new Error('early exit '+code)));});
 child.send({type:'start',base,cookie,session:'session',monitorPrivateKey,devicePrivateKey,oldToken:token,intervalMs:100,probeConcurrency:1,output,timeoutMs:3000});
 await ready;await new Promise(resolve=>setTimeout(resolve,1100));child.send({type:'stop'});
 const result=await exit;assert.equal(result.code,0);
 const files=await readdir(output);assert.equal(files.length,1);assert.match(files[0],/^probe-\d+\.ndjson$/);
 const raw=await readFile(join(output,files[0]),'utf8');
 for(const secret of [token,cookie,monitorPrivateKey,devicePrivateKey])assert(!raw.includes(secret));
 const rows=raw.trim().split('\n').map(JSON.parse);
 for(const cohort of ['old-token','refresh']){assert(rows.some(r=>r.type==='probe-slot'&&r.cohort===cohort&&r.outcome==='SENT'));assert(rows.some(r=>r.type==='probe'&&r.cohort===cohort&&r.decision==='ALLOW'));}
 assert(rows.every(r=>r.pid===child.pid));
});
