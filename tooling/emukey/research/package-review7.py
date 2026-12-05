import argparse
import datetime
import hashlib
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CAMPAIGNS = ('e12-central-2x3','e13-token-lifetime','e14-concurrency','e16-license-count')

def allowed(path):
    return path.name.lower() != 'login.json' and path.suffix.lower() not in ('.key','.pem')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--evidence',type=Path)
    args=parser.parse_args(); root=args.root.resolve()
    evidence=(args.evidence or root/'EmuKey/backend/.research-local/evidence/EmuKey_Review7_20261204').resolve()
    if not evidence.is_dir(): raise ValueError('Evidence directory does not exist')
    if not re.fullmatch(r'EmuKey_Review7_\d{8}',evidence.name): raise ValueError('Invalid evidence directory name')
    target=root/(evidence.name+'.zip'); verification=Path(str(target)+'.verification.json')
    if target.exists() or verification.exists(): raise FileExistsError('ZIP or verification already exists')
    files={}; counts={}; external=[]
    def include(path,name):
        if path.is_file() and allowed(path): files[name]=path.read_bytes()
    for campaign in CAMPAIGNS:
        directory=evidence/campaign
        if not directory.is_dir(): continue
        for name in ('experiment-plan.json','run-order.csv','source-provenance.json'):
            include(directory/name,campaign+'/'+name)
        for sub in ('raw','analysis'):
            for path in (directory/sub).rglob('*'):
                include(path,path.relative_to(evidence).as_posix())
        for path in sorted((directory/'raw').glob('*-attempt*/result.json')):
            try:
                result=json.loads(path.read_text(encoding='utf-8-sig')); phase=(result.get('u') or {}).get('phase','unknown')
                valid=(result.get('validation') or {}).get('valid') is True
                count=counts.setdefault(phase,[0,0]); count[0 if valid else 1]+=1
                if result.get('externalLoad'):
                    external.append(f"- {campaign}/{path.parent.name}: {(result.get('idleCpu') or {}).get('meanPct')}")
            except (ValueError,OSError,TypeError): counts.setdefault('unknown',[0,0])[1]+=1
    for path in evidence.glob('run-review7-*.log'): include(path,path.name)
    include(root/'REVIEW7_STATE.md','REVIEW7_STATE.md')
    deviations=evidence/'deviations.md'; include(deviations,'deviations.md')
    deviation=deviations.read_text(encoding='utf-8-sig') if deviations.is_file() else 'Không có tệp deviations.md.'
    table='\n'.join(f'| {k} | {v[0]} | {v[1]} |' for k,v in sorted(counts.items())) or '| Không có | 0 | 0 |'
    files['README.md']=(f'''# Review 7

## Nhãn

| Nhãn | Chiến lược | cacheMs |
|---|---|---:|
| TT | DIRECT_ONCHAIN | 5000 |
| H1 | HYBRID | 1000 |
| H5 | HYBRID | 5000 |
| PG | CENTRALIZED | 5000 |
| PG1 | CENTRALIZED_CACHE | 1000 |
| PG5 | CENTRALIZED_CACHE | 5000 |

## Attempt theo phase

| Phase | Hợp lệ | Lỗi |
|---|---:|---:|
{table}

## Tải ngoài (attempt, CPU nhàn rỗi trung bình %)

{chr(10).join(external) if external else '- Không có.'}

## Sai lệch

{deviation}
''').encode('utf-8')
    files['checksums.sha256']=''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n' for name,data in sorted(files.items())).encode('utf-8')
    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,data in sorted(files.items()): archive.writestr(name,data)
    mismatches=[]
    with zipfile.ZipFile(target) as archive:
        bad=archive.testzip()
        if bad: mismatches.append('CRC: '+bad)
        entries=archive.read('checksums.sha256').decode('utf-8').splitlines()
        names=[]
        for line in entries:
            digest,name=line.split('  ',1); names.append(name)
            try:
                if hashlib.sha256(archive.read(name)).hexdigest()!=digest: mismatches.append(name)
            except KeyError: mismatches.append(name)
        if len(archive.namelist()) != len(set(archive.namelist())) or set(archive.namelist()) != set(names)|{'checksums.sha256'}: mismatches.append('entry set mismatch')
    report={'valid':not mismatches,'files':len(entries),'mismatches':mismatches,'createdAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}
    with verification.open('x',encoding='utf-8') as f: json.dump(report,f,ensure_ascii=False,indent=2)
    if mismatches: raise ValueError('ZIP verification failed')
    print(target)

if __name__=='__main__':
    try: main()
    except (ValueError,OSError,zipfile.BadZipFile) as exc:
        import sys
        print(f'ERROR: {exc}',file=sys.stderr); sys.exit(1)
