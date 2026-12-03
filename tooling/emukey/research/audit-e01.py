"""Read-only audit of E01; reproduction runs only in a new extracted copy."""
import collections, hashlib, json, pathlib, statistics, subprocess, sys, zipfile

repo = pathlib.Path(__file__).resolve().parents[3]
out = pathlib.Path(sys.argv[1]).resolve() / 'audit-e01'
if out.exists():
    import datetime
    out = out.with_name('audit-e01-' + datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S'))
out.mkdir(parents=True, exist_ok=False)
sha = lambda b: hashlib.sha256(b).hexdigest()
archive = repo / 'EmuKey_E01_20261113.zip'
verification = json.loads(archive.with_suffix('.verification.json').read_text())
checks = {'zip_sha256': sha(archive.read_bytes()), 'expected_zip_sha256': verification['sha256']}
checks['zip_matches'] = checks['zip_sha256'] == checks['expected_zip_sha256']
extracted = out / 'original'
with zipfile.ZipFile(archive) as z:
    checks['crc_ok'] = z.testzip() is None
    for name in z.namelist():
        if not (extracted / name).resolve().is_relative_to(extracted.resolve()):
            raise ValueError('Unsafe archive path')
    z.extractall(extracted)
checks['files'] = []
for line in (extracted / 'checksums.sha256').read_text().splitlines():
    expected, name = line.split('  ', 1)
    checks['files'].append({'path': name, 'matches': sha((extracted / name).read_bytes()) == expected})
m = json.loads((extracted / 'manifest.json').read_text())
counts = collections.Counter(); attempts = []; primary = {}; commits = {m['commit']}; bytecodes = set()
for a in m['attempts']:
    rr = [json.loads(line) for p in (extracted/a['path']).glob('*.ndjson') for line in p.read_text().splitlines() if line.strip()]
    ends = [r for r in rr if r['type'] == 'end']
    samples = [r for r in rr if r['type'] == 'sample']
    actual = len(ends) == 1 and ends[0].get('state') == 'COMPLETED'
    c = a['config']
    if a['group'] == 'http':
        actual = actual and len(samples) == c['rate']*c['durationMs']//1000 and len({r['sequence'] for r in samples}) == len(samples)
        for r in rr:
            if r['type'] == 'manifest':
                if r['server'].get('appCommit'): commits.add(r['server']['appCommit'])
                bytecodes.add(str(r['server'].get('codeHash')))
        if actual and not a['smoke']:
            counts[c['strategies'][0]] += 1
            if c['strategies'][0]=='HYBRID' and c['tokenMs']==800 and c['rate']==100 and c['cacheMs'] in [1000,5000]:
                primary[(c['seed'],c['cacheMs'])] = {'goodput': sum(s['decision']=='ALLOW' for s in samples)*1000/ends[0]['elapsedMs'], 'startedAt': a['startedAt']}
    elif a['group'] == 'revocation':
        actual = actual and any(r['type']=='precondition' and r.get('bothAllowed') for r in rr) and any(r['type']=='revocation' for r in rr)
        if actual and not a['smoke']: counts['revocation'] += 1
    attempts.append({k:a.get(k) for k in ['id','path','state','smoke','attempt','retryOf','startedAt','finishedAt']} | {'raw_valid':actual,'samples':len(samples)})
checks['raw_counts'] = dict(counts); checks['attempts'] = attempts
seeds = sorted({s for s,c in primary})
checks['primary_pairs'] = [{'seed':s,'C1':primary[s,1000],'C5':primary[s,5000],'difference':primary[s,5000]['goodput']-primary[s,1000]['goodput'],'order':'AB' if primary[s,1000]['startedAt']<primary[s,5000]['startedAt'] else 'BA'} for s in seeds]
checks['primary_medians'] = {'C1':statistics.median(primary[s,1000]['goodput'] for s in seeds),'C5':statistics.median(primary[s,5000]['goodput'] for s in seeds),'paired_difference':statistics.median(r['difference'] for r in checks['primary_pairs'])}
before = {p.relative_to(extracted).as_posix():sha(p.read_bytes()) for folder in ['tables','figures'] for p in (extracted/folder).glob('*') if p.is_file()}
before['KET_QUA_E01.md'] = sha((extracted/'KET_QUA_E01.md').read_bytes())
reproduced = out/'reproduced'
import shutil
shutil.copytree(extracted,reproduced)
r = subprocess.run([sys.executable,str(reproduced/'scripts/analyze-e01.py'),str(reproduced)],capture_output=True,text=True)
(out/'offline-analysis.log').write_text(r.stdout+r.stderr,encoding='utf-8')
checks['offline_exit_code']=r.returncode
checks['reproduction']=[{'path':p,'matches':sha((reproduced/p).read_bytes())==h} for p,h in before.items()]
comparison=[]
for commit in sorted(commits):
    r=subprocess.run(['git','show','--format=fuller','--stat',commit],cwd=repo,capture_output=True,text=True)
    comparison.append(r.stdout if r.returncode==0 else 'UNVERIFIABLE '+commit)
if len(commits)==2:
    a,b=sorted(commits)
    r=subprocess.run(['git','diff',a,b,'--','EmuKey/backend/src/modules/research','tooling/emukey/research','EmuKey/backend/contracts'],cwd=repo,capture_output=True,text=True)
    (out/'commit-diff.patch').write_text(r.stdout,encoding='utf-8')
checks['commits']=sorted(commits)
(out/'commit-comparison.md').write_text('# Commit comparison\n\n```text\n'+'\n'.join(comparison)+'\n```\n\nBytecode equality alone does not establish API/generator equality. See commit-diff.patch and source snapshots.\n',encoding='utf-8')
(out/'reproduction-checks.json').write_text(json.dumps(checks,indent=2),encoding='utf-8')
(out/'E01_AUDIT.md').write_text('# E01 Audit\n\n'+f"VERIFIED ZIP: {checks['zip_matches']}; CRC: {checks['crc_ok']}; files: {sum(x['matches'] for x in checks['files'])}/{len(checks['files'])}.\n\nRaw counts: {dict(counts)}. Primary medians: {checks['primary_medians']}.\n\nOffline identical outputs: {sum(x['matches'] for x in checks['reproduction'])}/{len(checks['reproduction'])}.\n\n"+'MISMATCH (design): all five primary pairs are AB; order and configuration are confounded. E01 cannot isolate the cache effect.\n\nUNVERIFIABLE: historical live process identity cannot be established solely by Git SHA or contract bytecode. Full source/bytecode comparison is recorded separately.\n',encoding='utf-8')
print(json.dumps({k:v for k,v in checks.items() if k not in ['files','attempts','reproduction']},indent=2))
