"""Offline source/bytecode audit with the cached, pinned compiler."""
import hashlib,json,pathlib,subprocess,sys,os
repo=pathlib.Path(__file__).resolve().parents[3];root=pathlib.Path(sys.argv[1]).resolve();out=root/'source-audit';out.mkdir(exist_ok=False)
sha=lambda b:hashlib.sha256(b).hexdigest()
commits=['fc847f316e469398f3946d445f462e5e2045c512','93ce89672725770117576e03080920200b88fc3b']
paths=['EmuKey/backend/src/modules/research/protocol-v2.ts','EmuKey/backend/src/modules/research/http-benchmark.ts','tooling/emukey/research/http-load.mjs','EmuKey/backend/contracts/solidity/ResearchLicenseRegistryV2.sol']
changes=[]
for p in paths:
    blobs=[subprocess.check_output(['git','show',c+':'+p],cwd=repo) for c in commits]
    changes.append({'path':p,'commits':commits,'sha256':[sha(b) for b in blobs],'changed':blobs[0]!=blobs[1]})
patch=subprocess.check_output(['git','diff',*commits,'--','EmuKey/backend/src/modules/research','tooling/emukey/research','EmuKey/backend/contracts'],cwd=repo)
(out/'commit-comparison.patch').write_bytes(patch)
build=next(p for p in (repo/'EmuKey/backend/contracts/artifacts/build-info').glob('*.json') if not p.name.endswith('.output.json') and 'ResearchLicenseRegistryV2.sol' in p.read_text())
b=json.loads(build.read_text());name=next(iter(b['input']['sources']));source=b['input']['sources'][name]['content']
compiler=next((pathlib.Path(os.environ['LOCALAPPDATA'])/'hardhat-nodejs/Cache/compilers-v3/windows-amd64').glob('solc*0.8.34*.exe'))
r=subprocess.run([str(compiler),'--standard-json'],input=json.dumps(b['input']),capture_output=True,text=True)
(out/'compiler-stderr.log').write_text(r.stderr,encoding='utf-8')
compiled=json.loads(r.stdout)
contract=compiled['contracts'][name]['ResearchLicenseRegistryV2']
artifact=json.loads((repo/'EmuKey/backend/contracts/artifacts/solidity/ResearchLicenseRegistryV2.sol/ResearchLicenseRegistryV2.json').read_text())
historical=json.loads((repo/'EmuKey/backend/.research-local/evidence/EmuKey_E01_20261113/scripts/reference/EmuKey/backend/contracts/artifacts/solidity/ResearchLicenseRegistryV2.sol/ResearchLicenseRegistryV2.json').read_text())
result={'commits':commits,'changes':changes,'compilerVersion':b['solcLongVersion'],'compilerSha256':sha(compiler.read_bytes()),'settings':b['input']['settings'],'compileExitCode':r.returncode,'sourceEqualsCurrent':source.replace('\r\n','\n')==(repo/paths[-1]).read_text().replace('\r\n','\n'),'sourceEqualsBothCommits':all(source.replace('\r\n','\n')==subprocess.check_output(['git','show',c+':'+paths[-1]],cwd=repo,text=True).replace('\r\n','\n') for c in commits),'creationBytecodeMatchesCurrent':('0x'+contract['evm']['bytecode']['object'])==artifact['bytecode'],'creationBytecodeMatchesE01':('0x'+contract['evm']['bytecode']['object'])==historical['bytecode'],'runtimeTemplateMatchesE01':('0x'+contract['evm']['deployedBytecode']['object'])==historical['deployedBytecode'],'immutableReferences':contract['evm']['deployedBytecode']['immutableReferences']}
(out/'compiler-input.json').write_text(json.dumps(b['input']),encoding='utf-8')
(out/'compiler-output.json').write_text(r.stdout,encoding='utf-8')
(out/'verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
(out/'commit-comparison.md').write_text('# Source comparison\n\n'+ '\n'.join(f"- {c['path']}: {'CHANGED' if c['changed'] else 'UNCHANGED'}" for c in changes)+'\n\nThe protocol diff adds telemetry and preserves the pre-existing deadline comparison. HTTP changes add verifier timing metadata and issuance anchoring. The generator diff changes trace capture and evidence detail; it cannot be treated as identical across commits. E01 preserves uncommitted source hashes and source.patch. appCommit is null in HTTP records because fingerprint() overwrites it; campaign commit is the base revision, not proof of a clean worktree.\n\nPinned compiler reproducibility: see verification.json. Runtime immutable fields must be checked against deployment values, not blindly compared with template zeros. Historical process identity remains UNVERIFIABLE.\n',encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k not in ['changes','settings','immutableReferences']},indent=2))
