import csv, sys, collections, glob, os
import numpy as np
mine = list(csv.DictReader(open('/home/claude/r7/mine/per-run.csv')))
# cross-check vs agent per-run
agent = {}
for f in glob.glob('/home/claude/r7/zip/*/analysis/*/per-run.csv'):
    for r in csv.DictReader(open(f)): agent[r['run']] = r
mx = 0
for r in mine:
    a = agent[r['run']]
    for k_m, k_a in [('goodput','goodput'),('p','deny_per_sent'),('Rbar','mean_latency_s')]:
        mx = max(mx, abs(float(r[k_m]) - float(a[k_a])))
print('max abs diff vs agent (goodput, p, Rbar):', round(mx, 6))
F = lambda r, k: float(r[k]) if r[k] not in ('', 'None') else np.nan
def summ(phase_set, key_fn):
    g = collections.defaultdict(list)
    for r in mine:
        if r['phase'] in phase_set: g[key_fn(r)].append(r)
    for k in sorted(g, key=str):
        v = g[k]
        med = lambda c: np.nanmedian([F(x, c) for x in v])
        print(k, 'n', len(v), 'G %.2f resp %.2f p95 %.0f R %.3f p %.3f drop %.3f L %.1f Gm %.2f age95 %.0f ceff %.3f s2c %.0f life %.0f late %.3f dead %.3f afterD %.4f' % tuple(med(c) for c in ['goodput','responses','p95','Rbar','p','drop','L','G_model','age_p95','ceff_share','s2c_p50','life_p50','late_share','dead_share','afterD_share']))
def boot(d, seed=20261218, B=10000):
    rng = np.random.default_rng(seed); d = np.array(d)
    m = rng.choice(d, size=(B, len(d)), replace=True).mean(1)
    return np.percentile(m, 2.5), np.percentile(m, 97.5)
def paired(phase_set, a, b, cond_fn, group_fn=lambda r: '', metric='goodput'):
    idx = {(group_fn(r), r['block'], cond_fn(r)): F(r, metric) for r in mine if r['phase'] in phase_set}
    out = {}
    for grp in sorted(set(k[0] for k in idx)):
        blocks = sorted(set(k[1] for k in idx if k[0] == grp), key=int)
        d = [idx[(grp, bl, a)] - idx[(grp, bl, b)] for bl in blocks if (grp, bl, a) in idx and (grp, bl, b) in idx]
        lo, hi = boot(d)
        out[grp] = d
        print('  %s %s-%s %s: mean %+.2f [%.2f; %.2f] median %+.2f pos %d/%d' % (metric, a, b, grp, np.mean(d), lo, hi, np.median(d), sum(x > 0 for x in d), len(d)))
    return out
def did(phase_set, a, b, c, d_, cond_fn, group_fn=lambda r: ''):
    idx = {(group_fn(r), r['block'], cond_fn(r)): F(r, 'goodput') for r in mine if r['phase'] in phase_set}
    for grp in sorted(set(k[0] for k in idx)):
        blocks = sorted(set(k[1] for k in idx if k[0] == grp), key=int)
        dd = [(idx[(grp,bl,a)]-idx[(grp,bl,b)])-(idx[(grp,bl,c)]-idx[(grp,bl,d_)]) for bl in blocks]
        lo, hi = boot(dd)
        print('  DiD (%s-%s)-(%s-%s) %s: mean %+.2f [%.2f; %.2f] pos %d/%d' % (a,b,c,d_,grp,np.mean(dd),lo,hi,sum(x>0 for x in dd),len(dd)))
print('\n=== E12 ===')
summ({'e12'}, lambda r: (int(r['rate']), r['label']))
for a, b in [('H5','H1'),('PG5','PG1'),('H1','TT'),('H5','TT'),('PG1','PG'),('PG5','PG'),('PG','TT'),('PG1','H1'),('PG5','H5')]:
    paired({'e12'}, a, b, lambda r: r['label'], lambda r: 'r'+r['rate'])
did({'e12'}, 'H5','H1','PG5','PG1', lambda r: r['label'], lambda r: 'r'+r['rate'])
for a, b in [('H5','H1'),('PG5','PG1'),('H5','TT'),('PG5','PG')]:
    paired({'e12'}, a, b, lambda r: r['label'], lambda r: 'r'+r['rate'], metric='p95')
print('\n=== E13 ===')
summ({'e13','e13b'}, lambda r: (int(r['rate']), r['condition']))
for T in ['800','3000']:
    for a, b in [('H5','H1'),('H5','TT'),('H1','TT')]:
        paired({'e13','e13b'}, f'{a}@{T}', f'{b}@{T}', lambda r: r['condition'], lambda r: 'r'+r['rate'])
for X in ['H1','H5','TT']:
    paired({'e13','e13b'}, f'{X}@3000', f'{X}@800', lambda r: r['condition'], lambda r: 'r'+r['rate'])
did({'e13','e13b'}, 'H5@3000','H1@3000','H5@800','H1@800', lambda r: r['condition'], lambda r: 'r'+r['rate'])
print('\n=== E14 ===')
summ({'e14'}, lambda r: (int(r['N']), r['label']))
for N in ['32','64','128']:
    for a, b in [('H5','H1'),('H5','TT')]:
        paired({'e14'}, f'{a}-N{N}', f'{b}-N{N}', lambda r: r['condition'])
for X in ['H1','H5','TT']:
    paired({'e14'}, f'{X}-N128', f'{X}-N64', lambda r: r['condition'])
    paired({'e14'}, f'{X}-N32', f'{X}-N64', lambda r: r['condition'])
print('\n=== E16 ===')
summ({'e16'}, lambda r: (int(r['licenses']), r['label']))
for L in ['10','100']:
    for a, b in [('H5','H1'),('H5','TT')]:
        paired({'e16'}, f'{a}@L{L}', f'{b}@L{L}', lambda r: r['condition'])
for X in ['H1','H5','TT']:
    paired({'e16'}, f'{X}@L100', f'{X}@L10', lambda r: r['condition'])
did({'e16'}, 'H5@L100','H1@L100','H5@L10','H1@L10', lambda r: r['condition'])
