import argparse, datetime, hashlib, json, pathlib, subprocess, zipfile

DEFAULT_ROOT = pathlib.Path(__file__).resolve().parents[3]
RPATH = pathlib.Path('EmuKey/backend/.research-local/evidence/EmuKey_Review6_20261203')
CAMPAIGNS = {'P1': ['e04-central-2x2','e04b-write-cost','e05-contention','e06-rpc-delay'], 'P2P3': ['e07-block-interval','e08-revocation-probe','e09-workload','e11-slither']}
def allowed(path):
    return path.name.lower() != 'login.json' and path.suffix.lower() not in ('.key', '.pem')
def main():
    p=argparse.ArgumentParser(); p.add_argument('part', choices=CAMPAIGNS); p.add_argument('--root',type=pathlib.Path,default=DEFAULT_ROOT,help=argparse.SUPPRESS); p.add_argument('--out',type=pathlib.Path,help=argparse.SUPPRESS); a=p.parse_args()
    root=a.root.resolve(); evidence=root/RPATH; out=(a.out or root).resolve(); out.mkdir(parents=True,exist_ok=True)
    files={}; summaries=[]; provenance=[]
    def include(path, name):
        if path.is_file() and allowed(path): files[name]=path.read_bytes()
    for campaign in CAMPAIGNS[a.part]:
        directory=evidence/campaign
        if not directory.exists(): summaries.append(f'| {campaign} | 0 | 0 | NOT_IMPLEMENTED or missing |'); continue
        valid=failed=0
        for result in directory.glob('raw/*/result.json'):
            try:
                obj=json.loads(result.read_text(encoding='utf-8-sig')); valid+=int(obj.get('exitCode')==0 and obj.get('validation',{}).get('valid') is True); failed+=int(not (obj.get('exitCode')==0 and obj.get('validation',{}).get('valid') is True))
            except (ValueError,OSError): failed+=1
        summaries.append(f'| {campaign} | {valid} | {failed} | |')
        source=directory/'source-provenance.json'
        if source.exists(): provenance.append(f'{campaign}: '+source.read_text(encoding='utf-8-sig'))
        for f in directory.rglob('*'):
            if f.is_file(): include(f, f.relative_to(evidence).as_posix())
    for f in (evidence/'regression').rglob('*') if (evidence/'regression').exists() else []: include(f,f.relative_to(evidence).as_posix())
    for f in evidence.glob('run-review6-*.log'): include(f,f.name)
    include(root/'REVIEW6_CHECKLIST.md','REVIEW6_CHECKLIST.md')
    def git(*args):
        try: return subprocess.run(['git',*args],cwd=root,check=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',errors='replace').stdout
        except (OSError,subprocess.CalledProcessError): return 'Unavailable\n'
    patch=git('diff','--','tooling/emukey/research','tests/emukey/research'); files['tooling-tests.patch']=patch.encode()
    untracked=git('ls-files','--others','--exclude-standard','--','tooling/emukey/research','tests/emukey/research')
    deviations=evidence/'deviations.md'; deviation=deviations.read_text(encoding='utf-8-sig') if deviations.exists() else 'Không có tệp deviations.md.'
    readme=f'''# Review6 {a.part}\n\n## Môi trường và nguồn\n\nCommit hiện tại: {git('rev-parse','HEAD').strip()}\n\n```
{''.join(provenance) or 'Không có source-provenance.json.'}
```\n\n## Lệnh\n\nXem log run-review6 và tệp started.json của từng lượt; điều phối: `Run-Review6.ps1 -Part {a.part}`.\n\n## Lượt\n\n| Chiến dịch | Hợp lệ | Lỗi | Ghi chú |\n|---|---:|---:|---|\n{chr(10).join(summaries)}\n\n## Sai lệch\n\n{deviation}\n\n## Tệp chưa theo dõi liên quan\n\n```\n{untracked}```\n\nPatch các tệp đã theo dõi: tooling-tests.patch.\n'''
    files['README.md']=readme.encode('utf-8'); checks=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())); files['checksums.sha256']=checks.encode()
    stem=f'EmuKey_Review6_{a.part}_{datetime.datetime.now():%Y%m%d}'; number=1
    while True:
        target=out/(stem+('' if number==1 else f'-{number}')+'.zip')
        try:
            with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED) as z:
                for name,data in sorted(files.items()): z.writestr(name,data)
            break
        except FileExistsError: number+=1
    with zipfile.ZipFile(target) as z:
        entries=z.read('checksums.sha256').decode().splitlines(); errors=[]
        for line in entries:
            digest,name=line.split('  ',1)
            if hashlib.sha256(z.read(name)).hexdigest()!=digest: errors.append(name)
        if set(z.namelist()) != {line.split('  ',1)[1] for line in entries}|{'checksums.sha256'}: errors.append('entry set mismatch')
    verification={'zip':str(target),'valid':not errors,'filesChecked':len(entries),'errors':errors}
    with open(str(target)+'.verification.json','x',encoding='utf-8') as f: json.dump(verification,f,ensure_ascii=False,indent=2)
    if errors: raise RuntimeError('ZIP verification failed')
    print(target)
if __name__=='__main__': main()
