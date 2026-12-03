"""One-time telemetry correction; retains all first-pass observations unchanged."""
import pathlib,json,sys,hashlib,shutil,datetime,subprocess
repo=pathlib.Path(__file__).resolve().parents[3];old=pathlib.Path(sys.argv[1]);new=pathlib.Path(sys.argv[2])
if (old/'runner.lock').exists():raise RuntimeError('Original runner still active')
if new.exists():raise RuntimeError('Never overwrite a followup revision')
p=repo/'EmuKey/backend/src/modules/research/protocol-v2.ts';s=p.read_text(encoding='utf-8')
before="trace({ stage: 'token-issue', snapshotObservedAtMs: s.observedAt, tokenIssuedAtMs: now, tokenDeadlineMs: deadline });"
after="trace({ stage: 'token-issue', snapshotObservedAtMs: s.observedAt, issuanceAnchorAtMs: now, tokenIssuedAtMs: null, tokenDeadlineMs: deadline });"
assert before in s;s=s.replace(before,after)
needle=".sign((await this.keys).privateKey);\n    return { token, snapshot: s, deadline };"
replacement=".sign((await this.keys).privateKey);\n    trace({ tokenIssuedAtMs: Date.now() });\n    return { token, snapshot: s, deadline };"
assert needle in s;s=s.replace(needle,replacement);p.write_text(s,encoding='utf-8')
new.mkdir();[ (new/d).mkdir() for d in ['raw','scripts','tables','figures'] ]
m=json.loads((old/'manifest.json').read_text(encoding='utf-8'));m['id']=new.name;m['parentCampaign']=old.name;m['status']='PREPARING';m.pop('error',None)
m['telemetryCorrection']={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'reason':'First-pass HTTP trace labeled the pre-sign deadline anchor as token issuance, including SOURCE_STALE before signing. Primary HTTP group rerun after fixing telemetry only. No TTL, authorization policy or check order changed.','reuse':'Revocation logs use direct verifier timing, no issue trace; key cases use actual post-intervention checks and remaining deadline, unaffected by issuance timestamp correction. Their original sourceHashes retained.'}
m['sourceHashes']={name:hashlib.sha256((repo/name).read_bytes()).hexdigest() for name in m['sourceHashes']}
for a in m['attempts']:
 src=old/a['path'];target='raw/first-pass-'+pathlib.Path(a['path']).name;shutil.copytree(src,new/target);a['path']=target;a['originCampaign']=old.name
 if a['group']=='http':a['originalState']=a['state'];a['state']='EXCLUDED_TELEMETRY_V1';a['validation']={'valid':False,'reason':m['telemetryCorrection']['reason']}
 else:a['reusedFrom']=old.name;a['reuseReason']='Same configuration and complete logs; telemetry correction affects only HTTP issuance trace, not this measurement.'
(new/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copy2(old/'scripts/source.patch',new/'scripts/telemetry-v1.patch')
if (old/'raw/power-status-during-run.json').exists():shutil.copy2(old/'raw/power-status-during-run.json',new/'raw/power-status-during-run.json')
print(new)
