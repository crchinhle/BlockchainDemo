"""Supplementary milestone and probe audit; reads immutable raw only."""
import pathlib, json, csv, sys, zipfile, collections, statistics, importlib.util

spec = importlib.util.spec_from_file_location('offline', pathlib.Path(__file__).with_name('review5-offline.py'))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def analyze(root, archive, out):
    root, out = pathlib.Path(root), pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    milestones, decisions, checks, gaps = [], [], [], []
    def inspect(rows, run, phase, config, raw):
        pre = next(r for r in rows if r['type'] == 'precondition')
        rev = next(r['result'] for r in rows if r['type'] == 'revocation')
        ref = rev['referenceAt']; deadline = pre['oldDeadline']
        license_id = next(r['fixture']['license'] for r in rows if r['type'] == 'fixture' and r['index'] == 0)
        events = [e for r in rows if r['type'] == 'synchronization' for e in r['events']]
        # Receipt log's first ABI word is rightsVersion; do not infer it from time.
        log = next(l for l in rev['receipt']['logs'] if l['data'] and len(l['data']) >= 66)
        version = int(log['data'][2:66], 16)
        target = [e for e in events if e.get('license') == license_id and e.get('version', -1) >= version]
        event = [e for e in events if e['type'] == 'event-observed' and e.get('transactionHash') == rev['receipt']['transactionHash']]
        stamp = lambda e: e.get('appliedAt', e.get('completedAt', e.get('at', e.get('detectedAt'))))
        def first(predicate):
            times = [stamp(e) for e in target if predicate(e)]
            return min(times)-ref if times else None
        applied = sorted([e for e in target if e['type'] in ('version-applied', 'request-version-applied')], key=stamp)
        row = dict(phase=phase, run=run, rate=config['rate'], event=config['revokeMode'], target_version=version,
                   submitted_ms=rev['submittedAt']-ref, confirmed_ms=0, token_expiry_ms=deadline-ref,
                   event_observed_ms=min((e['at'] for e in event), default=ref)-ref if event else None,
                   event_dropped=any(e.get('dropped') for e in event),
                   event_handler_ms=first(lambda e:e['type']=='invalidation-started' and e.get('path')=='event'),
                   event_applied_ms=first(lambda e:e['type']=='version-applied' and e.get('path')=='event'),
                   poll_detected_ms=first(lambda e:e['type']=='poll'),
                   poll_applied_ms=first(lambda e:e['type']=='version-applied' and e.get('path')=='poll'),
                   request_observed_ms=first(lambda e:e['type']=='request-state-observed'),
                   request_applied_ms=first(lambda e:e['type']=='request-version-applied'),
                   first_instrumented_application=applied[0].get('path','request') if applied else 'UNVERIFIED',
                   attribution='INCOMPLETE_REQUEST_PATH_INSTRUMENTATION' if phase=='E02' else
                     'AMBIGUOUS_NEAR_COMPLETIONS' if len(applied)>1 and stamp(applied[1])-stamp(applied[0])<=5 else 'OBSERVED_COMPLETION_ORDER', raw=raw)
        milestones.append(row)
        for cohort in ('old-token','refresh'):
            probes=sorted([r for r in rows if r['type']=='probe' and r['cohort']==cohort],key=lambda r:r['startedAt'])
            for a,b in zip(probes,probes[1:]):
                gaps.append(dict(phase=phase,run=run,cohort=cohort,previous_start_ms=a['startedAt']-ref,next_start_ms=b['startedAt']-ref,gap_ms=b['startedAt']-a['startedAt'],raw=raw))
            if phase=='E02':continue
            slots=[r for r in rows if r['type']=='probe-slot' and r['cohort']==cohort]
            sent={r['sequence']:r for r in slots if r['outcome']=='SENT'}
            assert len(sent)==len(probes)
            assert len({r['sequence'] for r in slots})==len(slots)
            assert len({r['sequence'] for r in probes})==len(probes)
            for p in probes:
                assert p['endedAt']>=p['startedAt'] and p['endedMonoMs']>=p['startedMonoMs']
                assert p['sequence'] in sent and sent[p['sequence']]['startedAt']==p['startedAt']
                tr=p.get('trace',{}); issue=tr.get('issue') or {}; verify=tr.get('verify') or {}; trace=verify or issue
                signed_deadline=trace.get('tokenDeadlineMs')
                # Outer JWT rejection can omit the decoded trace; old signed deadline remains in precondition.
                if cohort=='old-token' and signed_deadline is not None:assert signed_deadline==deadline
                decisions.append(dict(run=run,rate=config['rate'],event=config['revokeMode'],cohort=cohort,sequence=p['sequence'],
                    started_ms=p['startedAt']-ref,ended_ms=p['endedAt']-ref,post_confirm_start=p['startedAt']>=ref,
                    inflight_at_confirmation=p['startedAt']<ref<=p['endedAt'],decision=p['decision'],reason=p.get('reason'),cause=trace.get('cause'),
                    old_signed_deadline=deadline if cohort=='old-token' else None,trace_signed_deadline=signed_deadline,
                    token_version=trace.get('tokenVersion',p.get('version')),known_version=trace.get('knownVersion'),
                    snapshot_version=trace.get('snapshotVersion'),snapshot_revoked=trace.get('snapshotRevoked'),
                    issue_snapshot_age_ms=issue['tokenIssuedAtMs']-issue['snapshotObservedAtMs'] if issue.get('tokenIssuedAtMs') is not None and issue.get('snapshotObservedAtMs') is not None else None,
                    issue_succeeded=issue.get('stage')=='token-issue',correlation_id=trace.get('correlationId'),raw=raw))
            checks.append(dict(run=run,cohort=cohort,slots=len(slots),sent=len(probes),dropped=sum(r['outcome']=='DROPPED' for r in slots),timestamps=True,slot_join=True,old_signed_deadline_consistent=True))
        if phase=='E02C':
            t=pre['issueTrace'];assert pre['bothAllowed'];assert rev['receipt']['status']=='success'
            assert rev['submittedAt']<=ref and t['tokenIssuedAtMs']<=deadline
            assert deadline<=t['snapshotObservedAtMs']+config['cacheMs']
            assert deadline<=t['issuanceAnchorAtMs']+config['tokenMs']
            assert deadline<=t['licenseExpiryMs']
    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            if name.startswith('e02-revoke-under-load/raw/') and name.endswith('.ndjson'):
                inspect([json.loads(l) for l in z.read(name).splitlines()],name.split('/')[2],'E02',json.loads(z.read(name.rsplit('/',1)[0]+'/input.json')),name)
    plan=json.loads((root/'e02c-valid-old-token/experiment-plan.json').read_text())
    for unit in plan['units']:
        for folder in sorted((root/'e02c-valid-old-token/raw').glob(unit['id']+'-attempt*')):
            if not (folder/'result.json').exists():continue
            if not json.loads((folder/'result.json').read_text())['validation']['valid']:continue
            f=next(folder.glob('*.ndjson'))
            inspect([json.loads(l) for l in f.read_text().splitlines()],unit['id'],'E02C',unit['config'],f.relative_to(root).as_posix())
    m.writecsv(out/'old-detection-paths.csv',[r for r in milestones if r['phase']=='E02'])
    m.writecsv(out/'formal-milestones.csv',[r for r in milestones if r['phase']=='E02C'])
    m.writecsv(out/'formal-probe-decisions.csv',decisions)
    m.writecsv(out/'probe-observation-gaps.csv',gaps)
    m.writecsv(out/'timestamp-deadline-checks.csv',checks)
    (out/'validation.json').write_text(json.dumps(dict(status='PASS',formal_run_cohorts=len(checks),historical_revocations=sum(r['phase']=='E02' for r in milestones),receipt_version_decoded=True),indent=2))

if __name__=='__main__':analyze(*sys.argv[1:])
