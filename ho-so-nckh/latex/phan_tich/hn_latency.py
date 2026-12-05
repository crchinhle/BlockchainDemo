import json, os, csv, sys
base = sys.argv[1]; out = sys.argv[2]
rows = []
for d in sorted(os.listdir(base)):
    p = os.path.join(base, d)
    f = [x for x in os.listdir(p) if x.endswith('.ndjson')][0]
    lat = []; sent = deny = allow = 0
    for line in open(os.path.join(p, f)):
        r = json.loads(line)
        if r.get('type') != 'sample': continue
        if r.get('latencyMs') is None or r.get('decision') == 'DROPPED': continue
        sent += 1; lat.append(r['latencyMs'])
        if r['decision'] == 'ALLOW': allow += 1
        elif r['decision'] == 'DENY': deny += 1
    rid = d.replace('-attempt1', '')
    rate, blk, lab = rid.split('-')
    rows.append(dict(run=rid, rate=rate[1:], block=blk[1:], label=lab, sent=sent, mean_latency_s=sum(lat)/len(lat)/1000, deny_per_sent=deny/sent))
w = csv.DictWriter(open(out, 'w', newline=''), fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
