import json, glob, os, sys, csv, statistics as st, collections
base = sys.argv[1]; out = sys.argv[2]
def stamp(e):
    for k in ('appliedAt','completedAt','at','detectedAt'):
        if e.get(k) is not None: return e[k]
rows_out = []
for folder in sorted(glob.glob(os.path.join(base, '*-attempt*'))):
    res = json.load(open(os.path.join(folder, 'result.json')))
    if not (res.get('exitCode') == 0 and res['validation'].get('valid')): continue
    u = res['u']; cfg = u['config']
    rows = []
    for f in glob.glob(os.path.join(folder, '*.ndjson')):
        rows += [json.loads(l) for l in open(f) if l.strip()]
    rev = next(r for r in rows if r.get('type') == 'revocation'); ref = rev['result']['referenceAt']; sub = rev.get('clientSubmittedAt')
    pre = next(r for r in rows if r.get('type') == 'precondition')
    fixture = next((r for r in rows if r.get('type') == 'fixture' and r.get('index') == 0), {})
    lic = fixture.get('fixture', {}).get('license'); ver = pre.get('issueTrace', {}).get('snapshotVersion'); ver = ver + 1 if ver is not None else None
    events = [e for r in rows if r.get('type') == 'synchronization' for e in r.get('events', [])]
    applied = sorted((e for e in events if e.get('license') == lic and (e.get('version') or 0) >= ver and e.get('type') in ('version-applied','request-version-applied') and stamp(e) is not None), key=stamp)
    old = sorted((r for r in rows if r.get('type') == 'probe' and r.get('cohort') == 'old-token' and r['startedAt'] >= ref), key=lambda r: r['startedAt'])
    deny = next((r for r in old if r.get('decision') == 'DENY'), None)
    rows_out.append(dict(unit=u['id'], interval=cfg.get('blockIntervalMs'), mode=cfg['revokeMode'], submit_to_confirm=ref-sub,
        apply_ms=stamp(applied[0])-ref if applied else None, apply_path=applied[0].get('path','request') if applied else None,
        deny_start_ms=deny['startedAt']-ref if deny else None, deny_end_ms=deny['endedAt']-ref if deny else None,
        submit_to_deny_end=deny['endedAt']-sub if deny else None, submit_to_apply=stamp(applied[0])-sub if applied else None,
        reason=deny.get('reason') if deny else None, remaining=pre['oldDeadline']-ref))
w = csv.DictWriter(open(out,'w',newline=''), fieldnames=list(rows_out[0])); w.writeheader(); w.writerows(rows_out)
g = collections.defaultdict(list)
for r in rows_out: g[(r['interval'], r['mode'])].append(r)
for k, v in sorted(g.items()):
    def mm(key):
        xs = [x[key] for x in v if x[key] is not None]
        return '%.0f (%.0f)' % (st.median(xs), max(xs))
    print(k, len(v), 'sub->tc', mm('submit_to_confirm'), '| apply', mm('apply_ms'), '| deny_end', mm('deny_end_ms'), '| deny_start', mm('deny_start_ms'), '| sub->apply', mm('submit_to_apply'), '| sub->deny_end', mm('submit_to_deny_end'), collections.Counter(x['apply_path'] for x in v), collections.Counter(x['reason'] for x in v))
