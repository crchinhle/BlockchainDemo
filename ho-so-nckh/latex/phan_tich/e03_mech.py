import json, os, sys, glob, statistics as st, csv, collections
root = sys.argv[1]; out = sys.argv[2]
rows = []
causes_all = collections.Counter()
for d in sorted(glob.glob(os.path.join(root, 'raw', '*-attempt*'))):
    res = json.load(open(os.path.join(d, 'result.json')))
    if not res['validation']['valid']: continue
    u = res['u']; cfg = u['config']
    f = glob.glob(os.path.join(d, '*.ndjson'))[0]
    C = cfg['cacheMs']; T = cfg['tokenMs']
    n = collections.Counter(); deny = collections.Counter(); stage = collections.Counter()
    age_allow = []; rem_issue_allow = []; rem_issue_deny = []; rem_check_deny = []; cbound = 0; tbound = 0; issued = 0
    lat_allow = []; rem_check_allow = []
    end = None
    for l in open(f):
        o = json.loads(l)
        if o['type'] == 'end': end = o
        if o['type'] != 'sample': continue
        dec = o['decision']; n[dec] += 1
        tr = o.get('trace') or {}
        iss = tr.get('issue') or {}; ver = tr.get('verify') or {}
        if iss.get('tokenIssuedAtMs'):
            issued += 1
            dl = iss['tokenDeadlineMs']; anchor = iss.get('issuanceAnchorAtMs'); snap = iss.get('snapshotObservedAtMs')
            if snap is not None and dl == snap + C: cbound += 1
            elif anchor is not None and dl == anchor + T: tbound += 1
        if dec == 'ALLOW':
            lat_allow.append(o['latencyMs'])
            if ver.get('decisionAtMs') and ver.get('snapshotObservedAtMs'):
                age_allow.append(ver['decisionAtMs'] - ver['snapshotObservedAtMs'])
            if iss.get('tokenIssuedAtMs'): rem_issue_allow.append(iss['tokenDeadlineMs'] - iss['tokenIssuedAtMs'])
            if ver.get('tokenCheckedAtMs') and ver.get('tokenDeadlineMs'): rem_check_allow.append(ver['tokenDeadlineMs'] - ver['tokenCheckedAtMs'])
        elif dec == 'DENY':
            c = (ver.get('cause') if ver else None) or o.get('reason') or (iss.get('stage') if iss else None)
            deny[str(c)] += 1; stage[(iss.get('stage'), ver.get('stage') if ver else None)] += 1
            if iss.get('tokenIssuedAtMs'): rem_issue_deny.append(iss['tokenDeadlineMs'] - iss['tokenIssuedAtMs'])
            if ver.get('tokenCheckedAtMs') and (ver.get('tokenDeadlineMs') or iss.get('tokenDeadlineMs')): rem_check_deny.append((ver.get('tokenDeadlineMs') or iss.get('tokenDeadlineMs')) - ver['tokenCheckedAtMs'])
    causes_all.update({(u['label'], cfg['rate'], k): v for k, v in deny.items()})
    med = lambda a: st.median(a) if a else None
    def pct(a, p):
        if not a: return None
        a = sorted(a); k = max(0, min(len(a)-1, int(round(p/100*len(a)+0.5))-1)); return a[k]
    sched = end['scheduled']; el = end['elapsedMs']/1000
    rows.append(dict(run=u['id'], rate=cfg['rate'], label=u['label'], block=u['block'], order=u['order'], position=u['position'],
        scheduled=sched, allow=n['ALLOW'], deny=n['DENY'], dropped=n['DROPPED'], timeout=n['TIMEOUT'], error=n['ERROR'],
        goodput=n['ALLOW']/el, issued=issued, c_bound=cbound, t_bound=tbound,
        deny_token_expired=sum(v for k,v in deny.items() if 'EXPIRED' in k), deny_other=sum(v for k,v in deny.items() if 'EXPIRED' not in k),
        age_allow_p50=med(age_allow), age_allow_p95=pct(age_allow,95), age_allow_max=max(age_allow) if age_allow else None,
        rem_issue_allow_p50=med(rem_issue_allow), rem_issue_deny_p50=med(rem_issue_deny), rem_check_deny_p50=med(rem_check_deny),
        rem_check_allow_p50=med(rem_check_allow), lat_allow_p50=med(lat_allow), lat_allow_p95=pct(lat_allow,95),
        deny_causes=json.dumps(dict(deny))))
with open(out, 'w', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
print(len(rows))
for k, v in sorted(causes_all.items()): print(k, v)
