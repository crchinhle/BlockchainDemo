import collections
import csv
import datetime
import hashlib
import json
import random
import re
import statistics
import sys
from pathlib import Path


def quantile(values, p):
    values = sorted(values)
    if not values:
        return None
    x = (len(values) - 1) * p
    i = int(x)
    return values[i] + (values[min(i + 1, len(values) - 1)] - values[i]) * (x - i)


def ratio(a, b):
    return a / b if b else None


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def verify(folder):
    path = folder / 'checksums.json'
    if not path.is_file():
        raise ValueError(f'CHECKSUM missing: {path}')
    sums = read_json(path)
    if not isinstance(sums, dict) or not sums:
        raise ValueError(f'CHECKSUM empty or invalid: {path}')
    for name, digest in sums.items():
        if Path(name).name != name or name in ('.', '..') or '/' in name or '\\' in name:
            raise ValueError(f'CHECKSUM invalid path: {name}')
        target = folder / name
        if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            raise ValueError(f'CHECKSUM mismatch or missing: {target}')


def write_csv(path, fields, rows):
    with path.open('x', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def run_data(folder, result, phase):
    u = result['u']
    config = u.get('config', {})
    meta = read_json(folder / 'meta.json') if (folder / 'meta.json').exists() else {}
    rows = []
    for path in sorted(folder.glob('*.ndjson')):
        for line in path.read_text(encoding='utf-8').splitlines():
            if line.strip():
                rows.append(json.loads(line))
    samples = [s for s in rows if s.get('type') == 'sample']
    ends = [s for s in rows if s.get('type') == 'end']
    if len(ends) != 1:
        raise ValueError(f'Expected one end record: {folder}')
    end = ends[0]
    elapsed = end.get('elapsedMs', 0) / 1000
    counts = collections.Counter(s.get('decision') for s in samples)
    sent = len(samples) - counts['DROPPED']
    responses = [s for s in samples if s.get('responseReceived', s.get('decision') in ('ALLOW', 'DENY'))]
    latencies = [s['latencyMs'] for s in responses if isinstance(s.get('latencyMs'), (int, float))]
    mean = statistics.mean(latencies) / 1000 if latencies else None
    causes = collections.Counter()
    ages, remaining = [], {'ALLOW': [], 'DENY': []}
    issued = bound = missing = 0
    for s in samples:
        if s.get('decision') == 'DROPPED':
            continue
        trace = s.get('trace') or {}
        issue, ver = trace.get('issue') or {}, trace.get('verify') or {}
        decision = s.get('decision')
        if decision == 'DENY':
            cause = ver.get('cause') or (issue.get('stage') if not ver else None) or s.get('reason') or 'UNKNOWN'
            causes[cause] += 1
        if decision == 'ALLOW' and all(isinstance(ver.get(k), (int, float)) for k in ('decisionAtMs', 'snapshotObservedAtMs')):
            ages.append(ver['decisionAtMs'] - ver['snapshotObservedAtMs'])
        if decision in remaining and all(isinstance(issue.get(k), (int, float)) for k in ('tokenDeadlineMs', 'tokenIssuedAtMs')):
            remaining[decision].append(issue['tokenDeadlineMs'] - issue['tokenIssuedAtMs'])
        if isinstance(issue.get('tokenIssuedAtMs'), (int, float)):
            issued += 1
            if all(isinstance(issue.get(k), (int, float)) for k in ('tokenDeadlineMs', 'snapshotObservedAtMs')) and isinstance(config.get('cacheMs'), (int, float)):
                bound += abs(issue['tokenDeadlineMs'] - issue['snapshotObservedAtMs'] - config['cacheMs']) <= 1
        if not issue or (decision == 'ALLOW' and (not ver or not all(isinstance(ver.get(k), (int, float)) for k in ('decisionAtMs', 'snapshotObservedAtMs')))) or (issue.get('tokenIssuedAtMs') is not None and not all(isinstance(issue.get(k), (int, float)) for k in ('tokenDeadlineMs', 'snapshotObservedAtMs'))):
            missing += 1
    metric_samples = [s for s in samples if isinstance(s.get('metrics'), dict)]
    def metric(key, denominator):
        return ratio(sum(s['metrics'][key] for s in metric_samples if isinstance(s['metrics'].get(key), (int, float))), denominator) if metric_samples and all(isinstance(s['metrics'].get(key), (int, float)) for s in metric_samples) and len(metric_samples) == sent else None
    delay = meta.get('rpcDelayMs', u.get('rpcDelayMs'))
    d = meta.get('d', u.get('d', u.get('delayLevel', delay)))
    setting = meta.get('setting', u.get('setting'))
    if setting is None:
        setting = {('uniform', 64, 50): 'S1', ('hot80', 32, 100): 'S2', ('hot80', 128, 100): 'S3'}.get((config.get('distribution'), config.get('concurrency'), config.get('rate')))
    r = dict(unit=u['id'], block=u.get('block'), label=u.get('label'), rate=config.get('rate'), concurrency=config.get('concurrency'), rpc_delay_ms=delay, d=d, setting=setting, scheduled=len(samples), sent=sent, allow=counts['ALLOW'], deny=counts['DENY'], dropped=counts['DROPPED'], timeout=counts['TIMEOUT'], error=counts['ERROR'], elapsed_s=elapsed or None, goodput=ratio(counts['ALLOW'], elapsed), responses_per_s=ratio(len(responses), elapsed), p50_latency_ms=quantile(latencies, .5), p95_latency_ms=quantile(latencies, .95), p99_latency_ms=quantile(latencies, .99), rpc_per_sent=metric('rpcCalls', sent), cache_hit_per_sample=metric('cacheHits', len(samples)), allow_per_scheduled=ratio(counts['ALLOW'], len(samples)), deny_per_sent=ratio(counts['DENY'], sent), drop_per_scheduled=ratio(counts['DROPPED'], len(samples)), deny_causes=json.dumps(dict(sorted(causes.items())), ensure_ascii=False, sort_keys=True), age_allow_p50=quantile(ages, .5), age_allow_p95=quantile(ages, .95), age_allow_max=max(ages, default=None), ceff_bound_share=ratio(bound, issued), rem_issue_allow_p50=quantile(remaining['ALLOW'], .5), rem_issue_deny_p50=quantile(remaining['DENY'], .5), mean_latency_s=mean, little_L=ratio(sent, elapsed) * mean if elapsed and mean is not None else None, G_model=min(config['rate'], config['concurrency'] / mean) * (1 - counts['DENY'] / sent) if mean and sent and config.get('rate') is not None and config.get('concurrency') is not None else None, max_in_flight=end.get('maxInFlight'), rpc_added_ms_p50=((meta.get('proxyStats') or {}).get('addedMs') or {}).get('p50'), missing_trace=missing)
    # A missing deadline/observation for an issued token makes the bound share unknown.
    if any(isinstance((s.get('trace') or {}).get('issue', {}).get('tokenIssuedAtMs'), (int, float)) and not all(isinstance((s.get('trace') or {}).get('issue', {}).get(k), (int, float)) for k in ('tokenDeadlineMs', 'snapshotObservedAtMs')) for s in samples if isinstance((s.get('trace') or {}).get('issue'), dict)) or (issued and not isinstance(config.get('cacheMs'), (int, float))):
        r['ceff_bound_share'] = None
    return r, causes


RUN_FIELDS = ['unit','block','label','rate','concurrency','rpc_delay_ms','d','setting','scheduled','sent','allow','deny','dropped','timeout','error','elapsed_s','goodput','responses_per_s','p50_latency_ms','p95_latency_ms','p99_latency_ms','rpc_per_sent','cache_hit_per_sample','allow_per_scheduled','deny_per_sent','drop_per_scheduled','deny_causes','age_allow_p50','age_allow_p95','age_allow_max','ceff_bound_share','rem_issue_allow_p50','rem_issue_deny_p50','mean_latency_s','little_L','G_model','max_in_flight','rpc_added_ms_p50','missing_trace']
SUMMARY_METRICS = ['goodput','responses_per_s','p50_latency_ms','p95_latency_ms','p99_latency_ms','rpc_per_sent','cache_hit_per_sample','allow_per_scheduled','deny_per_sent','drop_per_scheduled','timeout','error','age_allow_p50','age_allow_p95','age_allow_max','ceff_bound_share','rem_issue_allow_p50','rem_issue_deny_p50','mean_latency_s','little_L','G_model','max_in_flight','concurrency','rpc_added_ms_p50','missing_trace']


def main(phase, root):
    attempts = []
    for folder in sorted((root / 'raw').iterdir()):
        match = re.fullmatch(r'(.+)-attempt(\d+)', folder.name)
        if not folder.is_dir() or not match:
            continue
        verify(folder)
        result = read_json(folder / 'result.json')
        attempts.append((match.group(1), int(match.group(2)), folder, result))
    attempts.sort(key=lambda x: (x[0], x[1]))
    selected = {}
    for unit, number, folder, result in attempts:
        if result.get('validation', {}).get('valid') is True:
            selected[unit] = (folder, result)
    runs = [dict(unit=unit, attempt=number, valid=result.get('validation', {}).get('valid', False), reason=result.get('validation', {}).get('reason'), retryOf=result.get('retryOf')) for unit, number, _, result in attempts]
    data, causes = [], collections.Counter()
    group = {'e04': 'rate', 'e06': 'd', 'e09': 'setting'}[phase]
    for folder, result in selected.values():
        r, c = run_data(folder, result, phase)
        if r[group] is None:
            raise ValueError(f'Missing {group} in {folder}')
        data.append(r)
        for cause, count in c.items():
            causes[(str(r[group]), str(r['label']), cause)] += count
    grouped = collections.defaultdict(list)
    for row in data:
        grouped[(str(row[group]), str(row['label']))].append(row)
    summary = []
    for (value, label), items in sorted(grouped.items()):
        row = {group: value, 'label': label, 'n': len(items)}
        for key in SUMMARY_METRICS:
            values = [r[key] for r in items if r[key] is not None]
            row[key] = statistics.median(values) if values else None
        summary.append(row)
    pairs = {'e04': [('Q','B'),('P','C'),('B','C'),('Q','P')], 'e06': [('B','C'),('Q','B')], 'e09': [('B','A'),('B','C')]}[phase]
    rng = random.Random({'e04':20261203,'e06':20261204,'e09':20261206}[phase])
    paired = []
    for value in sorted({str(r[group]) for r in data}):
        by_block = collections.defaultdict(dict)
        for r in data:
            if str(r[group]) == value:
                if r['label'] in by_block[str(r['block'])]:
                    raise ValueError(f'Duplicate block/label: {value}, {r["block"]}, {r["label"]}')
                by_block[str(r['block'])][r['label']] = r
        for a, b in pairs:
            for metric in ('goodput','p95_latency_ms','deny_per_sent'):
                diffs = [labels[a][metric]-labels[b][metric] for _, labels in sorted(by_block.items()) if a in labels and b in labels and labels[a][metric] is not None and labels[b][metric] is not None]
                boot = [statistics.mean(rng.choices(diffs, k=len(diffs))) for _ in range(10000)] if diffs else []
                paired.append({group:value,'pair':a+'-'+b,'metric':metric,'n_blocks':len(diffs),'mean':statistics.mean(diffs) if diffs else None,'median':statistics.median(diffs) if diffs else None,'ci95_low':quantile(boot,.025),'ci95_high':quantile(boot,.975),'positive_blocks':sum(x>0 for x in diffs),'negative_blocks':sum(x<0 for x in diffs)})
    analysis = root / 'analysis'
    if analysis.exists():
        stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        out = analysis / ('run-' + stamp)
        out.mkdir()
    else:
        analysis.mkdir()
        out = analysis
    write_csv(out / 'runs.csv', ['unit','attempt','valid','reason','retryOf'], runs)
    write_csv(out / 'per-run.csv', RUN_FIELDS, data)
    write_csv(out / (phase+'-summary.csv'), [group,'label','n']+SUMMARY_METRICS, summary)
    write_csv(out / (phase+'-paired.csv'), [group,'pair','metric','n_blocks','mean','median','ci95_low','ci95_high','positive_blocks','negative_blocks'], paired)
    if phase in ('e04','e06'):
        write_csv(out / (phase+'-denials.csv'), [group,'label','cause','count'], [{group:k[0], 'label':k[1], 'cause':k[2], 'count':v} for k,v in sorted(causes.items())])
    (out / 'README-analysis.md').write_text('''# Review6 analysis\n\nChecksums are verified for every attempt before selection; the manifest covers only the files it lists, and result.json may be written after it. The latest validation.valid=true attempt per unit is used; all attempts remain in runs.csv. Missing or invalid manifests fail the analysis. No performance-based exclusions are made.\n\nSample rows alone count toward scheduled; sent excludes DROPPED. Response throughput and latency quantiles use responseReceived (fallback ALLOW/DENY for older records); TIMEOUT and ERROR remain in counts, with censored latencies excluded. Elapsed time is end.elapsedMs, including drain. Percentiles use linear interpolation. RPC/sent and cache hits/scheduled are blank when sent metrics are incomplete. Age uses verify.decisionAtMs minus verify.snapshotObservedAtMs; no substitute timestamp is invented when absent. Issue remaining time is deadline minus issued time. Issued tokens are identified by issue.tokenIssuedAtMs; ceff is the fraction within 1 ms of snapshotObservedAtMs + configured cacheMs, and is blank if any issued token lacks required fields. missing_trace counts sent samples with absent issue, missing ALLOW verify/age, or missing issued-token deadline/observation. Denials use verify.cause, otherwise issue.stage when verify is absent, then reason, then UNKNOWN.\n\nLittle L = sent/elapsed_s * mean response latency in seconds; G_model = min(rate, concurrency/mean response latency) * (1 - deny/sent). These estimates use completed response latency, so censored requests limit interpretation. Summaries are medians of available run values, not pooled observations. Paired differences use complete within-block pairs; 10,000 bootstrap resamples of blocks estimate the mean difference percentile interval. Missing inputs remain blank. E06 d must explicitly distinguish the return-to-zero condition as 0b in unit delayLevel or unit/meta d; rpcDelayMs alone cannot identify it. E09 setting can be inferred from the documented distribution/concurrency/rate profile.\n''', encoding='utf-8')
    print(f'Analysis written: {out}')


if __name__ == '__main__':
    try:
        if len(sys.argv) != 3 or sys.argv[1] not in ('e04','e06','e09'):
            raise ValueError('Usage: analyze-review6.py <e04|e06|e09> <campaignDir>')
        main(sys.argv[1], Path(sys.argv[2]))
    except (ValueError, OSError, KeyError, json.JSONDecodeError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        sys.exit(1)
