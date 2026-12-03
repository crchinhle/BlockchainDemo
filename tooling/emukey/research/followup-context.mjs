import {writeFile,readFile,readdir} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {resolve} from 'node:path';
import {db,redis,initialize,json} from '../../../EmuKey/backend/dist/modules/research/infrastructure.js';
import {ChainV2} from '../../../EmuKey/backend/dist/modules/research/protocol-v2.js';
await initialize();
try{const chain=new ChainV2();await chain.init();const block=await chain.rpc.getBlock();const data={at:Date.now(),fingerprint:await chain.fingerprint(),latestBlock:{number:String(block.number),hash:block.hash,timestamp:String(block.timestamp)},automine:await chain.rpc.request({method:'hardhat_getAutomine'}),postgres:(await db.query('SELECT version() AS version')).rows[0].version,redisVersion:(await redis.info('server')).split('\n').find(s=>s.startsWith('redis_version:'))?.trim(),compiledHashes:{}};
 for(const f of await readdir('dist/modules/research'))if(f.endsWith('.js'))data.compiledHashes[f]=createHash('sha256').update(await readFile('dist/modules/research/'+f)).digest('hex');
 await writeFile(resolve(process.argv[2],'raw/runtime-environment.json'),json(data));
}finally{await db.end();redis.disconnect();}
