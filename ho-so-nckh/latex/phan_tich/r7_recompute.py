import json, os, sys, glob, csv, collections
import numpy as np
root = sys.argv[1]; outdir = sys.argv[2]; os.makedirs(outdir, exist_ok=True)
rows = []
for phase_dir in sorted(glob.glob(os.path.join(root, 'e1*'))):
    for run in sorted(glob.glob(os.path.join(phase_dir, 'raw', '*-attempt*'))):
        res = json.load(open(os.path.join(run, 'result.json')))
        if not (res.get('exitCode') == 0 and res['validation'].get('valid')): continue
        u = res['u']; cfg = u['config']
        samples = []; end = None
        for f in glob.glob(os.path.join(run, '*.ndjson')):
            for line in open(f):
                if not line.strip(): continue
                d = json.loads(line)
                if d.get('type') == 'sample': samples.append(d)
                elif d.get('type') == 'end': end = d
        el = end['elapsedMs'] / 1000
        dec = collections.Counter(s.get('decision') for s in samples)
        sent = [s for s in samples if s.get('decision') != 'DROPPED']
        lat = np.array([s['latencyMs'] for s in sent if s.get('latencyMs') is not None])
        resp = dec['ALLOW'] + dec['DENY']
        s2c = []; life = []; late = []; dead = 0; nis = 0; ages = []; cbound = 0; causes = collections.Counter(); after_D = []; c2d = []
        for s in sent:
            tr = s.get('trace') or {}; iss = tr.get('issue') or {}; ver = tr.get('verify') or {}
            if iss.get('tokenIssuedAtMs') is not None and iss.get('tokenDeadlineMs') is not None:
                nis += 1; l = iss['tokenDeadlineMs'] - iss['tokenIssuedAtMs']; life.append(l); dead += l <= 0
                if iss.get('snapshotObservedAtMs') is not None and iss['tokenDeadlineMs'] == iss['snapshotObservedAtMs'] + cfg['cacheMs']: cbound += 1
                if ver.get('tokenCheckedAtMs') is not None:
                    x = ver['tokenCheckedAtMs'] - iss['tokenIssuedAtMs']; s2c.append(x); late.append(x >= l)
            if s.get('decision') == 'DENY': causes[ver.get('cause') or iss.get('stage') or s.get('reason')] += 1
            if s.get('decision') == 'ALLOW' and ver.get('decisionAtMs') is not None:
                if ver.get('snapshotObservedAtMs') is not None: ages.append(ver['decisionAtMs'] - ver['snapshotObservedAtMs'])
                if ver.get('tokenCheckedAtMs') is not None: c2d.append(ver['decisionAtMs'] - ver['tokenCheckedAtMs'])
                if ver.get('tokenDeadlineMs') is not None and ver['decisionAtMs'] >= ver['tokenDeadlineMs']: after_D.append(ver['decisionAtMs'] - ver['tokenDeadlineMs'])
        Rbar = lat.mean() / 1000
        p = dec['DENY'] / len(sent)
        lam_sent = len(sent) / el
        q = lambda a, x: float(np.percentile(a, x)) if len(a) else None
        rows.append(dict(phase=u['phase'], run=u['id'], block=u['block'], position=u['position'], label=u['label'], condition=u['condition'], rate=cfg['rate'], tokenMs=cfg['tokenMs'], cacheMs=cfg['cacheMs'], N=cfg['concurrency'], licenses=cfg['licenses'],
            ext=res.get('externalLoad'), scheduled=len(samples), sent=len(sent), allow=dec['ALLOW'], deny=dec['DENY'], error=dec['ERROR'], timeout=dec['TIMEOUT'], dropped=dec['DROPPED'],
            goodput=dec['ALLOW']/el, responses=resp/el, p95=q(lat,95), Rbar=Rbar, p=p, drop=dec['DROPPED']/len(samples), L=lam_sent*Rbar, G_model=min(cfg['rate'], cfg['concurrency']/Rbar)*(1-p),
            age_p95=q(ages,95), ceff_share=cbound/nis if nis else None, s2c_p50=q(s2c,50), life_p50=q(life,50), late_share=float(np.mean(late)) if late else None, dead_share=dead/nis if nis else None,
            expired_share=causes.get('TOKEN_EXPIRED',0)/len(sent), causes=json.dumps(dict(causes)), afterD_share=len(after_D)/dec['ALLOW'] if dec['ALLOW'] else None, c2d_p95=q(c2d,95), c2d_max=max(c2d) if c2d else None))
with open(os.path.join(outdir, 'per-run.csv'), 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(len(rows), collections.Counter(r['phase'] for r in rows))
