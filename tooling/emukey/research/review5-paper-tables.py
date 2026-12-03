"""Reproduce the compact E03 paper table from per-run normalized observations."""
import csv, pathlib, statistics, sys

def compact(normal):
    rows=[]
    for rate in ['50','100']:
        for label,strategy,cache in [('A','HYBRID','1000'),('B','HYBRID','5000'),('C','DIRECT_ONCHAIN','5000')]:
            rr=[r for r in normal if r['phase']=='E03' and r['rate']==rate and r['strategy']==strategy and r['cache_ms']==cache]
            assert len(rr)==12, (rate,label,len(rr))
            rows.append({'Tải':rate,'Cấu hình':label,'n':len(rr),**{k:statistics.median(float(r[k]) for r in rr) for k in ['goodput','rpc_sent','rpc_allowed','rpc_observed','cache_hits_observed','allowed_scheduled','rejected_sent','dropped_scheduled','p95_ms']}})
    return rows

if __name__=='__main__':
    with pathlib.Path(sys.argv[1]).open(encoding='utf-8',newline='') as f:rows=compact(list(csv.DictReader(f)))
    with pathlib.Path(sys.argv[2]).open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
