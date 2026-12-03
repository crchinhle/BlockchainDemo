import pathlib,json,csv,sys,hashlib,statistics,collections,importlib.util
spec=importlib.util.spec_from_file_location('offline',pathlib.Path(__file__).with_name('review5-offline.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def analyze(root,out):
 root=pathlib.Path(root);out=pathlib.Path(out);out.mkdir(parents=True,exist_ok=True);runs=[];cohorts=[];intervals=[];paths=[];inventory=[];run_times=[]
 plan=json.loads((root/'e02c-valid-old-token/experiment-plan.json').read_text());source=json.loads((root/'source-provenance.json').read_text());
 for unit in plan['units']:
  for folder in sorted((root/'e02c-valid-old-token/raw').glob(unit['id']+'-attempt*')):
   result=json.loads((folder/'result.json').read_text());sums=json.loads((folder/'checksums.json').read_text());assert all(hashlib.sha256((folder/p).read_bytes()).hexdigest()==h for p,h in sums.items());start=json.loads((folder/'started.json').read_text());assert start['instanceId']==source['hardhat']['instanceId'];assert start['sourceHash']==plan['sourceHash'];assert result['u']==unit
   inventory.append({'run':folder.name,'valid':result['validation']['valid'],'reason':result['validation'].get('reason'),'raw':str(folder.relative_to(root))})
   if not result['validation']['valid']:continue
   rows=[json.loads(l) for l in next(folder.glob('*.ndjson')).read_text().splitlines()];conf=unit['config'];ref=next(r['result']['referenceAt'] for r in rows if r['type']=='revocation');revoke=next(r['result'] for r in rows if r['type']=='revocation');assert revoke['receipt']['status']=='success';pre=next(r for r in rows if r['type']=='precondition');end=next(r for r in rows if r['type']=='end');samples=[r for r in rows if r['type']=='sample'];counts=collections.Counter(r['decision'] for r in samples);assert len(samples)==conf['rate']*conf['durationMs']/1000;assert len(samples)==sum(counts[k] for k in ['ALLOW','DENY','ERROR','TIMEOUT','DROPPED']);remaining=pre['oldDeadline']-ref;license=next(r['fixture']['license'] for r in rows if r['type']=='fixture' and r['index']==0);version=pre['issueTrace']['snapshotVersion']+1
   events=[e for r in rows if r['type']=='synchronization' for e in r['events']];new=[e for e in events if e.get('license')==license and e.get('version',0)>=version];observed=[e for e in new if e['type'] in ['request-state-observed','poll','invalidation-started']];applied=[e for e in new if e['type'] in ['version-applied','request-version-applied']]
   stamp=lambda e:e.get('appliedAt',e.get('completedAt',e.get('at',e.get('detectedAt'))))
   observed.sort(key=stamp);applied.sort(key=stamp);first=applied[0] if applied else None
   paths.append(dict(run=unit['id'],rate=conf['rate'],event=conf['revokeMode'],first_observed_path=observed[0].get('path','poll') if observed else 'UNVERIFIED',first_observed_ms=stamp(observed[0])-ref if observed else None,first_applied_path=first.get('path','request') if first else 'UNVERIFIED',first_applied_ms=stamp(first)-ref if first else None,attribution='AMBIGUOUS_NEAR_COMPLETIONS' if len(applied)>1 and stamp(applied[1])-stamp(applied[0])<=5 else 'OBSERVED_COMPLETION_ORDER',raw=str(folder.relative_to(root))))
   runs.append(dict(run=unit['id'],block=unit['block'],position=unit['position'],rate=conf['rate'],event=conf['revokeMode'],remaining_ms=remaining,primary_eligible=remaining>=2000,precondition='SUFFICIENT' if remaining>=2000 else 'TOO_SHORT' if remaining>0 else 'EXPIRED',scheduled=len(samples),sent=len(samples)-counts['DROPPED'],allowed=counts['ALLOW'],rejected=counts['DENY'],errors=counts['ERROR'],timeouts=counts['TIMEOUT'],dropped=counts['DROPPED'],background_goodput=counts['ALLOW']/(end['elapsedMs']/1000),old_deadline=pre['oldDeadline'],confirmation=ref,receipt_hash=revoke['receipt']['transactionHash'],raw=str(folder.relative_to(root))))
   run_times.append((start['start'],result['end']))
   manifest=next(r for r in rows if r['type']=='manifest');server=manifest['server']
   for key in ['chainId','chainInstance','contract','codeHash','abiHash','bytecodeHash']:
    assert server[key]==source['chain'][key],(unit['id'],key)
   assert server['chainId']==31337 and server['mock'] is False
   assert manifest['seed']==conf['seed']
   assert server['verifierTiming']['configuredCacheMs']==conf['cacheMs']
   assert server['verifierTiming']['snapshotFreshnessLimitMs']==conf['cacheMs']
   assert server['verifierTiming']['tokenMs']==conf['tokenMs']
   assert revoke['receipt']['to'].lower()==source['chain']['contract'].lower()
   assert pre['at']<=ref and manifest['startedAt']<=pre['at']
   for cohort in ['old-token','refresh']:
    probes=sorted([r for r in rows if r['type']=='probe' and r['cohort']==cohort],key=lambda r:r['startedAt']);slots=[r for r in rows if r['type']=='probe-slot' and r['cohort']==cohort];assert len(slots)==len(probes)+sum(r['outcome']=='DROPPED' for r in slots);post=[r for r in probes if r['startedAt']>=ref];allows=[r for r in post if r['decision']=='ALLOW'];denies=[r for r in post if r['decision']=='DENY'];gaps=[b['startedAt']-a['startedAt'] for a,b in zip(probes,probes[1:])];trace=lambda r:(r.get('trace',{}).get('verify') or r.get('trace',{}).get('issue') or {});policy=[r for r in denies if trace(r).get('cause')=='RIGHTS_INVALIDATED'];expiry=[r for r in denies if trace(r).get('cause')=='TOKEN_EXPIRED'];reason=denies[0].get('reason') if denies else None
    cohorts.append(dict(run=unit['id'],rate=conf['rate'],event=conf['revokeMode'],cohort=cohort,remaining_ms=remaining,scheduled=len(slots),sent=len(probes),dropped=sum(r['outcome']=='DROPPED' for r in slots),probe_http_exchanges_observed=sum(r.get('metrics',{}).get('httpRequests',2 if cohort=='old-token' and 'metrics' in r else 0) for r in probes),post_start_allows=len(allows),inflight_allows=sum(r['decision']=='ALLOW' and r['startedAt']<ref<=r['endedAt'] for r in probes),first_deny_reason=reason,first_deny_ms=denies[0]['endedAt']-ref if denies else None,first_policy_deny_ms=policy[0]['endedAt']-ref if policy else None,expiry_denials=len(expiry),last_allow_ms=allows[-1]['endedAt']-ref if allows else None,status='right_censored' if post and post[-1]['decision']=='ALLOW' else 'allow_then_deny' if allows else 'no_allow_observed',gap_p50=m.percentile(gaps,.5),gap_p95=m.percentile(gaps,.95),dispatch_p95=m.percentile([r['dispatchLagMs'] for r in slots],.95),first_probe_ms=post[0]['startedAt']-ref if post else None,deny_then_allow=sum(a['decision']=='DENY' and b['decision']=='ALLOW' for a,b in zip(post,post[1:]))))
    revoked_policy=[r for r in denies if r.get('reason')=='LICENSE_INACTIVE' and trace(r).get('snapshotRevoked') is True]
    evidenced_policy=sorted(policy+revoked_policy,key=lambda r:r['endedAt'])
    new_version_decisions=[r for r in post if max(trace(r).get('knownVersion') or 0,trace(r).get('snapshotVersion') or 0)>=version]
    cohorts[-1].update(first_policy_deny_ms=evidenced_policy[0]['endedAt']-ref if evidenced_policy else None,
     first_decision_with_new_version_ms=min((r['endedAt']-ref for r in new_version_decisions),default=None),
     policy_evidence='logged RIGHTS_INVALIDATED or LICENSE_INACTIVE with snapshotRevoked=true; no time-only inference',
     probe_metrics_missing=sum('metrics' not in r for r in probes),
     logged_rights_denials_while_unexpired=sum(trace(r).get('cause')=='RIGHTS_INVALIDATED' and trace(r).get('tokenCheckedAtMs') is not None and trace(r)['tokenCheckedAtMs']<pre['oldDeadline'] for r in denies) if cohort=='old-token' else None)
    for a,b in zip(post,post[1:]):intervals.append(dict(run=unit['id'],cohort=cohort,previous_start_ms=a['startedAt']-ref,next_start_ms=b['startedAt']-ref,previous_decision=a['decision'],next_decision=b['decision'],gap_ms=b['startedAt']-a['startedAt'],interpretation='sampling_gap_not_exact_transition'))
 assert len({r['run'] for r in runs})==len(runs),'Duplicate valid experimental unit'
 assert all(a[1]<=b[0] for a,b in zip(run_times,run_times[1:])),'Observed run order differs from frozen plan'
 summary=[]
 for rate in [50,100]:
  for mode in ['delivered','missed']:
   rs=[r for r in runs if r['rate']==rate and r['event']==mode];cs=[r for r in cohorts if r['rate']==rate and r['event']==mode and r['cohort']=='old-token'];summary.append(dict(rate=rate,event=mode,runs=len(rs),eligible=sum(r['primary_eligible'] for r in rs),remaining_min=min((r['remaining_ms'] for r in rs),default=None),remaining_median=statistics.median(r['remaining_ms'] for r in rs) if rs else None,old_runs_with_allow=sum(r['post_start_allows']>0 for r in cs),old_no_allow=sum(r['status']=='no_allow_observed' for r in cs),old_right_censored=sum(r['status']=='right_censored' for r in cs),background_goodput_median=statistics.median(r['background_goodput'] for r in rs) if rs else None))
 for name,data in [('per-run.csv',runs),('per-cohort.csv',cohorts),('precondition-results.csv',runs),('observation-intervals.csv',intervals),('statistical-summary.csv',summary),('detection-paths.csv',paths),('inventory.csv',inventory)]:m.writecsv(out/name,data)
 status={'formal_runs':len(runs),'planned':24,'eligible':sum(r['primary_eligible'] for r in runs),'status':'COMPLETE' if len(runs)==24 else 'PARTIAL','checksums':True,'countIdentities':True,'sameChainInstance':True,'sameSourceHash':True,'planMatches':True};(out/'validation.json').write_text(json.dumps(status,indent=2));print(json.dumps(status))
 import matplotlib;matplotlib.use('Agg');import matplotlib.pyplot as plt
 fig,ax=plt.subplots(figsize=(9,4));
 for mode,color in [('delivered','tab:blue'),('missed','tab:orange')]:
  rr=[r for r in runs if r['event']==mode];ax.scatter([r['rate']+(r['block']-3.5) for r in rr],[r['remaining_ms'] for r in rr],label=mode,color=color)
 ax.axhline(2000,color='red',linestyle='--',label='predeclared minimum');ax.set(xlabel='Target background operations/s (jitter = block)',ylabel='Old-token remaining at confirmation (ms)');ax.legend();fig.tight_layout();fig.savefig(out/'old-token-precondition.png',dpi=160);plt.close(fig)
if __name__=='__main__':analyze(sys.argv[1],sys.argv[2])
