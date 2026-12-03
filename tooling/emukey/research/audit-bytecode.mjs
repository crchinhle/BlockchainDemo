import {readFile,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {db,redis,initialize,json} from '../../../EmuKey/backend/dist/modules/research/infrastructure.js';
import {ChainV2} from '../../../EmuKey/backend/dist/modules/research/protocol-v2.js';
const out=resolve(process.argv[2]),build=JSON.parse(await readFile('contracts/artifacts/build-info/solc-0_8_34-c753f84a61c69778f501e6dab1c993f066b944ad.json'));
const {SolcJsCompiler}=await import(pathToFileURL(resolve('contracts/node_modules/hardhat/dist/src/internal/builtin-plugins/solidity/build-system/compiler/compiler.js')));
const compiler=new SolcJsCompiler('0.8.34','0.8.34+commit.80d5c536',resolve(process.env.LOCALAPPDATA,'hardhat-nodejs/Cache/compilers-v3/wasm/soljson-v0.8.34+commit.80d5c536.js'));
const output=await compiler.compile(build.input),name=Object.keys(output.contracts)[0],compiled=output.contracts[name].ResearchLicenseRegistryV2;
const artifact=JSON.parse(await readFile('contracts/artifacts/solidity/ResearchLicenseRegistryV2.sol/ResearchLicenseRegistryV2.json'));
await initialize();
try{
 const chain=new ChainV2();await chain.init();const code=(await chain.rpc.getCode({address:chain.address})).slice(2),template=artifact.deployedBytecode.slice(2);
 const masked=code.split('');for(const refs of Object.values(artifact.immutableReferences))for(const {start,length} of refs)masked.splice(start*2,length*2,...template.slice(start*2,(start+length)*2));
 const trimMetadata=s=>s.slice(0,-(Number.parseInt(s.slice(-4),16)+2)*2);
 const checks={wasmExactCreationMatch:compiled.evm.bytecode.object===artifact.bytecode.slice(2),wasmExactRuntimeTemplateMatch:compiled.evm.deployedBytecode.object===template,wasmExecutableMatch:trimMetadata(compiled.evm.deployedBytecode.object)===trimMetadata(template),liveRuntimeMatchesArtifactAfterImmutableMask:masked.join('')===template,chain:await chain.fingerprint(),immutableValues:Object.fromEntries(Object.entries(artifact.immutableReferences).map(([key,refs])=>[key,refs.map(({start,length})=>code.slice(start*2,(start+length)*2))]))};
 await writeFile(resolve(out,'wasm-compiler-output.json'),JSON.stringify(output),{flag:'wx'});await writeFile(resolve(out,'live-bytecode-verification.json'),json(checks),{flag:'wx'});console.log(JSON.stringify(checks));
}finally{await db.end();redis.disconnect();}
