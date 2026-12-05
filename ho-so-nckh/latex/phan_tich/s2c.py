import json, os, sys, csv, collections, numpy as np
base = sys.argv[1]; out = sys.argv[2]
lab = {'A':'H1','B':'H5','C':'TT'}
agg = collections.defaultdict(lambda: collections.defaultdict(list))
for d in sorted(os.listdir(base)):
    rid = d.replace('-attempt1',''); rate, blk, l = rid.split('-'); cfg = lab[l]
    p = os.path.join(base, d); f = [x for x in os.listdir(p) if x.endswith('.ndjson')][0]
    for line in open(os.path.join(p, f)):
        r = json.loads(line)
        if r.get('type') != 'sample' or r.get('decision') in ('DROPPED', None): continue
        tr = r.get('trace') or {}; iss = tr.get('issue') or {}; ver = tr.get('verify') or {}
        t0 = iss.get('tokenIssuedAtMs'); D = iss.get('tokenDeadlineMs'); tc = ver.get('tokenCheckedAtMs')
        if t0 is None or D is None or tc is None: continue
        a = agg[(rate[1:], cfg)]
        a['s2c'].append(tc - t0); a['life'].append(D - t0); a['late'].append(tc - t0 >= D - t0)
        a['deny_exp'].append(r.get('decision') == 'DENY' and ver.get('cause') == 'TOKEN_EXPIRED')
rows = []
for k in sorted(agg):
    a = agg[k]; s2c = np.array(a['s2c']); life = np.array(a['life']); late = np.array(a['late']); de = np.array(a['deny_exp'])
    rows.append(dict(rate=k[0], cfg=k[1], n=len(s2c), s2c_p50=np.percentile(s2c,50), s2c_p95=np.percentile(s2c,95), life_p50=np.percentile(life,50), life_p05=np.percentile(life,5),
        share_check_after_deadline=late.mean(), share_dead_on_issue=(life<=0).mean(), share_deny_expired=de.mean(), agree=(late == de).mean(), s2c_p50_expired=np.percentile(s2c[de],50) if de.any() else None, life_p50_expired=np.percentile(life[de],50) if de.any() else None))
w = csv.DictWriter(open(out,'w',newline=''), fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for r in rows: print({k:(round(v,3) if isinstance(v,float) else v) for k,v in r.items()})
