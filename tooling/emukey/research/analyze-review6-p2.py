"""Offline Review6 E07/E08 analysis; never changes the raw evidence."""
import collections
import csv
import datetime
import hashlib
import json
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


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def verify(folder):
    sums = read_json(folder / 'checksums.json')
    if not isinstance(sums, dict) or not sums:
        raise ValueError('CHECKSUM empty or invalid: ' + str(folder))
    for name, digest in sums.items():
        if Path(name).name != name or '/' in name or '\\' in name or name in ('.', '..'):
            raise ValueError('CHECKSUM invalid path: ' + name)
        path = folder / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError('CHECKSUM mismatch or missing: ' + str(path))
    # Do not consume unverified evidence, including separate probe files.
    for path in folder.glob('*.ndjson'):
        if path.name not in sums:
            raise ValueError('CHECKSUM missing NDJSON: ' + str(path))


def write_csv(path, fields, rows):
    with path.open('x', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def delta(a, b):
    return a - b if a is not None and b is not None else None


def stamp(event):
    return next((event[k] for k in ('appliedAt', 'completedAt', 'at', 'detectedAt') if event.get(k) is not None), None)


RUN_FIELDS = 'run block position rate event remaining_ms primary_eligible precondition scheduled sent allowed rejected errors timeouts dropped background_goodput old_deadline confirmation receipt_hash raw phi_ms nearest_poll_start_ms nearest_poll_end_ms confirm_in_poll probe_mode'.split()
COHORT_FIELDS = 'run rate event cohort remaining_ms scheduled sent dropped probe_http_exchanges_observed post_start_allows inflight_allows first_deny_reason first_deny_ms first_policy_deny_ms expiry_denials last_allow_ms status gap_p50 gap_p95 dispatch_p95 first_probe_ms deny_then_allow first_decision_with_new_version_ms policy_evidence probe_metrics_missing logged_rights_denials_while_unexpired'.split()
PATH_FIELDS = 'run rate event first_observed_path first_observed_ms first_applied_path first_applied_ms attribution raw'.split()
INTERVAL_FIELDS = 'run cohort previous_start_ms next_start_ms previous_decision next_decision gap_ms interpretation'.split()
E07_FIELDS = 'unit block interval_ms revoke_mode phi_ms submit_to_confirm_ms submit_to_mempool_ms block_number block_timestamp_ms confirm_to_first_deny_old_ms submit_to_first_deny_old_ms last_allow_old_ms first_deny_reason first_applied_path probe_gap_p50_ms old_remaining_at_confirm_ms precondition_class valid'.split()


def analyze_attempt(folder, result):
    unit = result['u']
    config = unit.get('config', {})
    meta = read_json(folder / 'meta.json') if (folder / 'meta.json').exists() else {}
    rows = []
    for file in sorted(folder.glob('*.ndjson')):
        rows.extend(json.loads(line) for line in file.read_text(encoding='utf-8').splitlines() if line.strip())
    revrow = next(r for r in rows if r.get('type') == 'revocation')
    rev = revrow['result']
    ref = rev['referenceAt']
    pre = next(r for r in rows if r.get('type') == 'precondition')
    remaining = pre['oldDeadline'] - ref
    classification = 'SUFFICIENT' if remaining >= 2000 else 'TOO_SHORT' if remaining > 0 else 'EXPIRED'
    events = [e for r in rows if r.get('type') == 'synchronization' for e in r.get('events', [])]
    fixture = next((r for r in rows if r.get('type') == 'fixture' and r.get('index') == 0), {})
    license_id = fixture.get('fixture', {}).get('license')
    version = pre.get('issueTrace', {}).get('snapshotVersion')
    version = version + 1 if version is not None else None
    target = [e for e in events if license_id is not None and version is not None and e.get('license') == license_id and (e.get('version') or 0) >= version and stamp(e) is not None]
    observed = sorted((e for e in target if e.get('type') in ('request-state-observed', 'poll', 'invalidation-started')), key=stamp)
    applied = sorted((e for e in target if e.get('type') in ('version-applied', 'request-version-applied')), key=stamp)
    path = dict(run=unit['id'], rate=config.get('rate'), event=config.get('revokeMode'), first_observed_path=observed[0].get('path', 'poll') if observed else 'UNVERIFIED', first_observed_ms=delta(stamp(observed[0]), ref) if observed else None, first_applied_path=applied[0].get('path', 'request') if applied else 'UNVERIFIED', first_applied_ms=delta(stamp(applied[0]), ref) if applied else None, attribution='AMBIGUOUS_NEAR_COMPLETIONS' if len(applied) > 1 and stamp(applied[1])-stamp(applied[0]) <= 5 else 'OBSERVED_COMPLETION_ORDER', raw=str(folder))
    polls = [e for e in events if e.get('type') == 'poll' and e.get('startedAt') is not None and e.get('completedAt') is not None]
    poll = min(polls, key=lambda e: (max(e['startedAt']-ref, ref-e['completedAt'], 0), abs(e['startedAt']-ref))) if polls else None
    samples = [r for r in rows if r.get('type') == 'sample']
    counts = collections.Counter(r.get('decision') for r in samples)
    end = next((r for r in rows if r.get('type') == 'end'), {})
    elapsed = end.get('elapsedMs', 0)
    receipt = rev.get('receipt') or {}
    run = dict(run=unit['id'], block=unit.get('block'), position=unit.get('position'), rate=config.get('rate'), event=config.get('revokeMode'), remaining_ms=remaining, primary_eligible=remaining >= 2000, precondition=classification, scheduled=len(samples), sent=len(samples)-counts['DROPPED'], allowed=counts['ALLOW'], rejected=counts['DENY'], errors=counts['ERROR'], timeouts=counts['TIMEOUT'], dropped=counts['DROPPED'], background_goodput=counts['ALLOW']/(elapsed/1000) if elapsed else None, old_deadline=pre['oldDeadline'], confirmation=ref, receipt_hash=receipt.get('transactionHash'), raw=str(folder), phi_ms=meta.get('phiMs'), nearest_poll_start_ms=delta(poll['startedAt'], ref) if poll else None, nearest_poll_end_ms=delta(poll['completedAt'], ref) if poll else None, confirm_in_poll=poll['startedAt'] <= ref <= poll['completedAt'] if poll else None, probe_mode=meta.get('probeMode', config.get('probeMode')))
    cohorts, intervals, gaps = [], [], []
    for cohort in ('old-token', 'refresh'):
        probes = sorted((r for r in rows if r.get('type') == 'probe' and r.get('cohort') == cohort), key=lambda r: r['startedAt'])
        slots = [r for r in rows if r.get('type') == 'probe-slot' and r.get('cohort') == cohort]
        post = [r for r in probes if r['startedAt'] >= ref]
        allows = [r for r in post if r.get('decision') == 'ALLOW']
        denies = [r for r in post if r.get('decision') == 'DENY']
        trace = lambda r: (r.get('trace') or {}).get('verify') or (r.get('trace') or {}).get('issue') or {}
        policy = [r for r in denies if trace(r).get('cause') == 'RIGHTS_INVALIDATED' or (r.get('reason') == 'LICENSE_INACTIVE' and trace(r).get('snapshotRevoked') is True)]
        new = [r for r in post if version is not None and max(trace(r).get('knownVersion') or 0, trace(r).get('snapshotVersion') or 0) >= version]
        differences = [b['startedAt']-a['startedAt'] for a, b in zip(probes, probes[1:])]
        cohorts.append(dict(run=unit['id'], rate=config.get('rate'), event=config.get('revokeMode'), cohort=cohort, remaining_ms=remaining, scheduled=len(slots), sent=len(probes), dropped=sum(r.get('outcome') == 'DROPPED' for r in slots), probe_http_exchanges_observed=sum((r.get('metrics') or {}).get('httpRequests', 2 if cohort == 'old-token' and 'metrics' in r else 0) for r in probes), post_start_allows=len(allows), inflight_allows=sum(r.get('decision') == 'ALLOW' and r['startedAt'] < ref <= r['endedAt'] for r in probes), first_deny_reason=denies[0].get('reason') if denies else None, first_deny_ms=denies[0]['endedAt']-ref if denies else None, first_policy_deny_ms=min((r['endedAt']-ref for r in policy), default=None), expiry_denials=sum(trace(r).get('cause') == 'TOKEN_EXPIRED' for r in denies), last_allow_ms=allows[-1]['endedAt']-ref if allows else None, status='right_censored' if post and post[-1].get('decision') == 'ALLOW' else 'allow_then_deny' if allows else 'no_allow_observed', gap_p50=quantile(differences, .5), gap_p95=quantile(differences, .95), dispatch_p95=quantile([r['dispatchLagMs'] for r in slots if r.get('dispatchLagMs') is not None], .95), first_probe_ms=post[0]['startedAt']-ref if post else None, deny_then_allow=sum(a.get('decision') == 'DENY' and b.get('decision') == 'ALLOW' for a,b in zip(post,post[1:])), first_decision_with_new_version_ms=min((r['endedAt']-ref for r in new), default=None), policy_evidence='logged RIGHTS_INVALIDATED or LICENSE_INACTIVE with snapshotRevoked=true; no time-only inference', probe_metrics_missing=sum('metrics' not in r for r in probes), logged_rights_denials_while_unexpired=sum(trace(r).get('cause') == 'RIGHTS_INVALIDATED' and trace(r).get('tokenCheckedAtMs') is not None and trace(r)['tokenCheckedAtMs'] < pre['oldDeadline'] for r in denies) if cohort == 'old-token' else None))
        gaps.append(dict(unit=unit['id'], cohort=cohort, gap_p50_ms=quantile(differences,.5), gap_p95_ms=quantile(differences,.95), gap_max_ms=max(differences, default=None), sent=sum(r.get('outcome') == 'SENT' for r in slots), dropped=sum(r.get('outcome') == 'DROPPED' for r in slots)))
        intervals.extend(dict(run=unit['id'], cohort=cohort, previous_start_ms=a['startedAt']-ref, next_start_ms=b['startedAt']-ref, previous_decision=a.get('decision'), next_decision=b.get('decision'), gap_ms=b['startedAt']-a['startedAt'], interpretation='sampling_gap_not_exact_transition') for a,b in zip(post,post[1:]))
    old = sorted((r for r in rows if r.get('type') == 'probe' and r.get('cohort') == 'old-token' and r['startedAt'] >= ref), key=lambda r:r['startedAt'])
    deny = next((r for r in old if r.get('decision') == 'DENY'), None)
    allows = [r for r in old if r.get('decision') == 'ALLOW']
    post_applied = [e for e in applied if stamp(e) >= ref and e.get('type') == 'version-applied' and e.get('path') in ('event','poll')]
    chain = next((r for r in rows if r.get('type') == 'revocation-chain'), {})
    submitted = revrow.get('clientSubmittedAt')
    e07 = dict(unit=unit['id'], block=unit.get('block'), interval_ms=meta.get('blockIntervalMs'), revoke_mode=config.get('revokeMode'), phi_ms=meta.get('phiMs'), submit_to_confirm_ms=delta(ref, submitted), submit_to_mempool_ms=delta(chain.get('mempoolObservedAt'), submitted), block_number=chain.get('blockNumber'), block_timestamp_ms=chain.get('blockTimestampMs'), confirm_to_first_deny_old_ms=delta(deny['startedAt'],ref) if deny else None, submit_to_first_deny_old_ms=delta(deny['startedAt'],submitted) if deny else None, last_allow_old_ms=allows[-1]['startedAt']-ref if allows else None, first_deny_reason=deny.get('reason') if deny else None, first_applied_path=post_applied[0].get('path') if post_applied else None, probe_gap_p50_ms=gaps[0]['gap_p50_ms'], old_remaining_at_confirm_ms=remaining, precondition_class=classification, valid=True)
    return run, cohorts, path, intervals, gaps, e07


def main(phase, root):
    attempts = []
    for folder in (root / 'raw').iterdir():
        match = re.fullmatch(r'(.+)-attempt(\d+)', folder.name)
        if not folder.is_dir() or not match:
            continue
        verify(folder)
        result = read_json(folder / 'result.json')
        attempts.append((match.group(1), int(match.group(2)), folder, result))
    attempts.sort(key=lambda x: (x[0], x[1]))
    selected = {}
    inventory = []
    for unit, number, folder, result in attempts:
        valid = result.get('validation', {}).get('valid') is True
        inventory.append(dict(unit=unit, attempt=number, valid=valid, reason=result.get('validation', {}).get('reason'), retryOf=result.get('retryOf')))
        if valid:
            selected[unit] = (folder, result)
    runs, cohorts, paths, intervals, gaps, e07 = [], [], [], [], [], []
    for folder, result in selected.values():
        r, c, p, i, g, e = analyze_attempt(folder, result)
        runs.append(r); cohorts.extend(c); paths.append(p); intervals.extend(i); gaps.extend(g); e07.append(e)
    analysis = root / 'analysis'
    if analysis.exists():
        out = analysis / ('run-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        out.mkdir()
    else:
        analysis.mkdir(); out = analysis
    write_csv(out/'runs.csv', ['unit','attempt','valid','reason','retryOf'], inventory)
    if phase == 'e08':
        for name, fields, data in [('per-run.csv', RUN_FIELDS, runs), ('precondition-results.csv', RUN_FIELDS, runs), ('per-cohort.csv', COHORT_FIELDS, cohorts), ('detection-paths.csv', PATH_FIELDS, paths), ('observation-intervals.csv', INTERVAL_FIELDS, intervals), ('e08-probe-gap.csv', 'unit cohort gap_p50_ms gap_p95_ms gap_max_ms sent dropped'.split(), gaps)]:
            write_csv(out/name, fields, data)
        baseline = []
        for r in runs:
            if r['probe_mode'] != 'none':
                continue
            matches = [x['background_goodput'] for x in runs if x['rate'] == r['rate'] and x['event'] == r['event'] and x['probe_mode'] not in (None, 'none') and x['background_goodput'] is not None]
            baseline.append(dict(unit=r['run'], rate=r['rate'], revoke_mode=r['event'], no_probe_goodput=r['background_goodput'], probe_goodput_median=statistics.median(matches) if matches else None, probe_runs=len(matches)))
        write_csv(out/'e08-baseline-goodput.csv', 'unit rate revoke_mode no_probe_goodput probe_goodput_median probe_runs'.split(), baseline)
    else:
        write_csv(out/'e07-per-run.csv', E07_FIELDS, e07)
        metrics = ['submit_to_confirm_ms','confirm_to_first_deny_old_ms','submit_to_first_deny_old_ms']
        summary = []
        for interval, mode in sorted({(r['interval_ms'],r['revoke_mode']) for r in e07}, key=str):
            group = [r for r in e07 if r['interval_ms'] == interval and r['revoke_mode'] == mode and r['precondition_class'] == 'SUFFICIENT']
            row = dict(interval_ms=interval, revoke_mode=mode, n=len(group), old_allow_runs=sum(r['last_allow_old_ms'] is not None for r in group))
            for metric in metrics:
                vals = [r[metric] for r in group if r[metric] is not None]
                row.update({metric+'_median':quantile(vals,.5), metric+'_p95':quantile(vals,.95), metric+'_min':min(vals,default=None), metric+'_max':max(vals,default=None), metric+'_n':len(vals)})
            summary.append(row)
        write_csv(out/'e07-summary.csv', ['interval_ms','revoke_mode','n']+[m+'_'+s for m in metrics for s in ('median','p95','min','max','n')]+['old_allow_runs'], summary)
    (out/'README-analysis-p2.md').write_text('''# Review6 P2 analysis\n\nChecksums are verified before selection, including every NDJSON file. The manifest covers only listed files; result.json may be written later. All attempts are inventoried; the last valid attempt per unit is selected, without performance exclusions. Missing observations remain blank. TOO_SHORT (0 < deadline - confirmation < 2000 ms) and EXPIRED (<= 0) remain in per-run tables but are excluded from E07 primary summaries; E08 primary comparisons must likewise filter primary_eligible.\n\nE02C cohort delays use probe completion, with post-confirmation defined by probe start >= referenceAt; inflight probes are counted separately. Observation intervals are sampling gaps, not exact transitions. Policy denial requires logged RIGHTS_INVALIDATED or LICENSE_INACTIVE with snapshotRevoked=true. Detection paths filter by fixture license and issue snapshot version + 1; near completions within 5 ms are ambiguous. No probe produces no_allow_observed, not proof of a denial.\n\nE07 first DENY and last ALLOW use probe start time; no observed denial is censored and blank, not zero. Summary n is eligible runs; metric n counts observed values. E08 poll is the interval nearest confirmation (zero distance if containing it); missing poll is blank. Probe gaps use consecutive start times and linear-interpolated quantiles; SENT/DROPPED count slots. Baseline goodput is ALLOW samples divided by end elapsed seconds, compared with the median for matching rate and revoke mode with an explicitly recorded probe mode.\n''', encoding='utf-8')
    print('Analysis written: ' + str(out))


if __name__ == '__main__':
    try:
        if len(sys.argv) != 3 or sys.argv[1] not in ('e07', 'e08'):
            raise ValueError('Usage: analyze-review6-p2.py <e07|e08> <campaignDir>')
        main(sys.argv[1], Path(sys.argv[2]))
    except (ValueError, OSError, KeyError, StopIteration, json.JSONDecodeError) as exc:
        print('ERROR: ' + str(exc), file=sys.stderr)
        sys.exit(1)
