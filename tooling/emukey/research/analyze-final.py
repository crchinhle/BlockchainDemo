"""Offline analysis: experimental blocks, never individual requests, are replicates."""
import collections,csv,hashlib,json,math,pathlib,random,statistics,sys

def quantile(values,q):
    return sorted(values)[max(0,math.ceil(q*len(values))-1)] if values else None
def bootstrap(values,stat=statistics.mean,seed=20261114,n=10000):
    if len(values)<2:return [None,None]
    rng=random.Random(seed)
    sampled=sorted(stat(rng.choices(values,k=len(values))) for _ in range(n))
    return [quantile(sampled,.025),quantile(sampled,.975)]
def counts(samples):
    c=collections.Counter(s['decision'] for s in samples);scheduled=len(samples);sent=scheduled-c['DROPPED']
    if sent!=sum(c[k] for k in ['ALLOW','DENY','ERROR','TIMEOUT']):raise ValueError('unclassified outcome')
    return dict(scheduled=scheduled,sent=sent,dropped=c['DROPPED'],allowed=c['ALLOW'],rejected=c['DENY'],errors=c['ERROR'],timeouts=c['TIMEOUT'])
def pair(rows):
    groups=collections.defaultdict(dict)
    for r in rows:
        key=(r['rate'],r['block'])
        if r['label'] in groups[key]:raise ValueError('duplicate valid experimental unit')
        groups[key][r['label']]=r
    return [(key,g) for key,g in sorted(groups.items()) if all(x in g for x in ['A','B','C'])]
def censor(samples,reference):
    ss=sorted([s for s in samples if s['startedAt']>=reference],key=lambda s:s['endedAt'])
    allows=[s['endedAt']-reference for s in ss if s['decision']=='ALLOW'];denies=[s['endedAt']-reference for s in ss if s['decision']=='DENY']
    status='unobserved' if not ss else 'no_allow_observed' if not allows else 'right_censored' if ss[-1]['decision']=='ALLOW' else 'transition_observed' if ss[-1]['decision']=='DENY' else 'indeterminate'
    completed_after=[s for s in samples if s['endedAt']>=reference and s['decision']=='ALLOW']
    return {'status':status,'last_observed_allow_ms':max(allows) if allows else None,'first_observed_deny_ms':min(denies) if denies else None,'allow_started_after_confirmation':len(allows),'allow_completed_after_confirmation':len(completed_after),'inflight_allow_completed_after_confirmation':sum(s['startedAt']<reference for s in completed_after),'probes':len(ss),'last_probe_ms':ss[-1]['endedAt']-reference if ss else None}
def correlation(x,y):
    if len(x)<3 or len(set(x))<2 or len(set(y))<2:return None
    return statistics.correlation(x,y)
def write_csv(path,rows):
    with path.open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)) or ['no_observations']);w.writeheader();w.writerows(rows)
def main(root,output):
    root=pathlib.Path(root);output=pathlib.Path(output);output.mkdir(parents=True,exist_ok=False)
    inventory=[];data={};revocations=[];censored=[];validation=[];late=[]
    for phase,folder in [('e03','e03-abba'),('e02','e02-revoke-under-load')]:
        runs=[];base=root/folder
        if not base.exists():data[phase]=[];continue
        for directory in sorted((base/'raw').glob('*')):
            result=directory/'result.json'
            if not result.exists():inventory.append({'phase':phase,'path':str(directory.relative_to(root)),'status':'INTERRUPTED_OR_RUNNING'});continue
            a=json.loads(result.read_text());u=a['u'];c=u['config'];valid=a['validation']['valid']
            inventory.append({'phase':phase,'path':str(directory.relative_to(root)),'status':'VALID' if valid else 'INVALID','reason':a['validation'].get('reason'),'retryOf':a.get('retryOf')})
            if not valid:continue
            sums=json.loads((directory/'checksums.json').read_text())
            for name,h in sums.items():
                if hashlib.sha256((directory/name).read_bytes()).hexdigest()!=h:raise ValueError('checksum mismatch '+name)
            rows=[json.loads(line) for p in directory.glob('*.ndjson') for line in p.read_text().splitlines() if line.strip()]
            samples=[r for r in rows if r['type']=='sample'];end=next(r for r in rows if r['type']=='end');cnt=counts(samples)
            if cnt['scheduled']!=c['durationMs']*c['rate']//1000:raise ValueError('schedule mismatch')
            responses=[s for s in samples if s.get('responseReceived')];sent=[s for s in samples if s['decision']!='DROPPED']
            n=cnt['sent'];elapsed=end['elapsedMs'];resource=[s for s in rows if s['type']=='resource']
            r={'run':u['id'],'raw':directory.relative_to(root).as_posix(),'block':u['block'],'label':u.get('label'),'order':u.get('order'),'position':u.get('position'),'rate':c['rate'],'cache_ms':c['cacheMs'],'token_ms':c['tokenMs'],'strategy':c['strategies'][0],'seed':c['seed'],**cnt,'goodput':cnt['allowed']*1000/elapsed,'response_throughput':len(responses)*1000/elapsed,'response_n':len(responses),'allowed_scheduled':cnt['allowed']/cnt['scheduled'],'allowed_sent':cnt['allowed']/n if n else None,'rejected_sent':cnt['rejected']/n if n else None,'dropped_scheduled':cnt['dropped']/cnt['scheduled'],'rpc_calls_observed':sum(s.get('metrics',{}).get('rpcCalls',0) for s in samples),'cache_hits_observed':sum(s.get('metrics',{}).get('cacheHits',0) for s in samples),'metrics_n':sum('metrics' in s for s in samples),'elapsed_ms':elapsed,'dispatch_end_ms':end.get('dispatchEndMs'),'drain_ms':end.get('drainMs'),'max_inflight':end.get('maxInFlight'),'start':a['start'],'end':a['end'],'source_commit':next(x for x in rows if x['type']=='manifest')['server'].get('appCommit')}
            for q in [.5,.95,.99]:r['p'+str(int(q*100))+'_ms']=quantile([s['latencyMs'] for s in responses],q)
            r['p99_descriptive_only']=len(responses)<10000;r['dispatch_lag_p95_ms']=quantile([s['lagMs'] for s in samples],.95)
            cache_age=[];remaining=[]
            for s in responses:
                t=s.get('trace',{}).get('issue') or {};observed=t.get('snapshotObservedAtMs');signed=t.get('tokenIssuedAtMs');deadline=t.get('tokenDeadlineMs')
                if signed is not None and observed is not None:cache_age.append(signed-observed)
                if signed is not None and deadline is not None:remaining.append(deadline-signed)
                v=s.get('trace',{}).get('verify') or {};checked=v.get('tokenCheckedAtMs');decided=v.get('decisionAtMs');d=v.get('tokenDeadlineMs')
                if s['decision']=='ALLOW' and d is not None and checked is not None and decided is not None:
                    late.append({'run':u['id'],'phase':phase,'sequence':s['sequence'],'raw':r['raw'],'deadline_ms':d,'check_ms':checked,'decision_ms':decided,'at_check_valid':checked<d,'late_completion':decided>=d,'completion_after_check_ms':decided-checked})
            r.update(cache_age_p95_ms=quantile(cache_age,.95),cache_age_n=len(cache_age),token_remaining_p50_ms=quantile(remaining,.5),token_remaining_n=len(remaining))
            for who in ['server','generator']:
                values=[]
                for a0,b in zip(resource,resource[1:]):
                    x=a0[who];y=b[who];dt=y['at']-x['at']
                    if dt>0:values.append(((y['cpu']['user']+y['cpu']['system'])-(x['cpu']['user']+x['cpu']['system']))/dt/10)
                r[who+'_cpu_mean_percent_one_core']=statistics.mean(values) if values else None
                r[who+'_rss_max_bytes']=max((x[who]['memory']['rss'] for x in resource),default=None)
            r['generator_event_loop_p95_max_ms']=max((x['generator'].get('eventLoopDelayMs',{}).get('p95',0) for x in resource),default=None)
            schedule=[(s['sequence'],s['index']) for s in sorted(samples,key=lambda s:s['sequence'])]
            r['schedule_sha256']=hashlib.sha256(json.dumps(schedule).encode()).hexdigest();runs.append(r)
            validation.append({'run':r['run'],'checksum':True,'counts':True,'samples':len(samples)})
            if phase=='e02':
                ref=next(x for x in rows if x['type']=='revocation');tc=ref['result']['referenceAt'];r['event_mode']=c['revokeMode'];r['reference_at']=tc
                for part,predicate,duration in [('before',lambda s:s.get('startedAt',tc)>=end['measurementStartUtc'] and s.get('endedAt',tc)<tc,tc-end['measurementStartUtc']),('after',lambda s:s.get('startedAt',0)>=tc,end['endedAt']-tc)]:
                    ss=[s for s in sent if predicate(s)];r['goodput_'+part]=sum(s['decision']=='ALLOW' for s in ss)*1000/duration if duration>0 else None;r['p95_'+part]=quantile([s['latencyMs'] for s in ss if s.get('responseReceived')],.95);r['samples_'+part]=len(ss)
                events=[e for x in rows if x['type']=='synchronization' for e in x['events']]
                transaction=ref['result']['receipt']['transactionHash']
                matching=[e for e in events if e['type']=='event-observed' and e.get('transactionHash')==transaction]
                if not matching or any(e.get('dropped')!=(c['revokeMode']=='missed') for e in matching):raise ValueError('revocation event fault evidence not matched to receipt')
                fixture=next(x['fixture'] for x in rows if x['type']=='fixture' and x['index']==0)
                applied=[e for e in events if e['type']=='version-applied' and e.get('license')==fixture['license'] and (e.get('revoked') or e.get('path')=='event')]
                polls=[e for e in events if e['type']=='poll' and e.get('license')==fixture['license'] and e.get('revoked')]
                r['event_observed_after_confirmation_ms']=min(e['at'] for e in matching)-tc
                r['version_applied_after_confirmation_ms']=min((e['appliedAt']-tc for e in applied),default=None)
                r['poll_detected_after_confirmation_ms']=min((e['completedAt']-tc for e in polls),default=None)
                r['scheduled_revoke_at']=ref['scheduledAt'];r['submitted_revoke_at']=ref['result']['submittedAt'];r['submit_lag_ms']=ref['result']['submittedAt']-ref['scheduledAt']
                pre=next(x for x in rows if x['type']=='precondition');r['old_token_remaining_at_confirmation_ms']=pre['oldDeadline']-tc
                r['background_allow_completed_after_confirmation']=sum(s['decision']=='ALLOW' and s.get('endedAt',0)>=tc for s in samples)
                r['background_inflight_allow_completed_after_confirmation']=sum(s['decision']=='ALLOW' and s.get('startedAt',tc)<tc<=s.get('endedAt',0) for s in samples)
                for e in events:revocations.append({'run':r['run'],'event_mode':c['revokeMode'],**e})
                for cohort in ['old-token','refresh']:
                    censored.append({'run':r['run'],'raw':r['raw'],'rate':r['rate'],'cache_ms':r['cache_ms'],'event_mode':c['revokeMode'],'cohort':cohort,**censor([s for s in rows if s['type']=='probe' and s['cohort']==cohort],tc)})
        data[phase]=runs;write_csv(output/(phase+'-per-run.csv'),runs)
    paired=[];summaries=[];orders=[]
    for (rate,block),g in pair(data['e03']):
        if len({x['schedule_sha256'] for x in g.values()})!=1:raise ValueError('paired request schedules differ')
        paired.append({'rate':rate,'block':block,'seed':g['A']['seed'],'order':'AB' if g['A']['position']<g['B']['position'] else 'BA','A':g['A']['goodput'],'B':g['B']['goodput'],'C':g['C']['goodput'],'difference':g['B']['goodput']-g['A']['goodput'],'B_minus_Direct':g['B']['goodput']-g['C']['goodput'],'A_minus_Direct':g['A']['goodput']-g['C']['goodput'],'raw_A':g['A']['raw'],'raw_B':g['B']['raw'],'raw_C':g['C']['raw']})
    for rate in [50,100]:
        pp=[p for p in paired if p['rate']==rate];diff=[p['difference'] for p in pp]
        summaries.append({'rate':rate,'pairs':len(pp),'mean_difference':statistics.mean(diff) if diff else None,'median_difference':statistics.median(diff) if diff else None,'mean_ci_low':bootstrap(diff)[0],'mean_ci_high':bootstrap(diff)[1],'median_ci_low':bootstrap(diff,statistics.median)[0],'median_ci_high':bootstrap(diff,statistics.median)[1],'positive':sum(d>0 for d in diff),'negative':sum(d<0 for d in diff),'zero':sum(d==0 for d in diff)})
        for order in ['AB','BA']:
            ds=[p['difference'] for p in pp if p['order']==order];orders.append({'rate':rate,'order':order,'pairs':len(ds),'mean_difference':statistics.mean(ds) if ds else None,'median_difference':statistics.median(ds) if ds else None,'ci_low':bootstrap(ds)[0],'ci_high':bootstrap(ds)[1]})
    associations=[]
    for rate in [50,100]:
        for label in ['A','B','C']:
            rr=[r for r in data['e03'] if r['rate']==rate and r['label']==label]
            for metric in ['rejected_sent','cache_hits_observed','rpc_calls_observed']:
                ss=[r for r in rr if r[metric] is not None];associations.append({'rate':rate,'label':label,'metric':metric,'n':len(ss),'pearson_descriptive':correlation([r['goodput'] for r in ss],[r[metric] for r in ss])})
    for name,rows in [('run-inventory',inventory),('paired-analysis',paired),('statistical-summary',summaries),('order-effect',orders),('associations',associations),('revocation-events',revocations),('censored-observations',censored),('late-completions',late)]:write_csv(output/(name+'.csv'),rows)
    plots=[]
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        for rate in [50,100]:
            pp=[p for p in paired if p['rate']==rate]
            if not pp:continue
            fig,ax=plt.subplots(figsize=(7,4));ax.axhline(0,color='gray',linewidth=1)
            for order,marker in [('AB','o'),('BA','s')]:
                ss=[p for p in pp if p['order']==order];ax.scatter([p['block'] for p in ss],[p['difference'] for p in ss],label=order,marker=marker)
            ax.set(xlabel='Independent block',ylabel='Goodput B minus A (operations/s)',title=f'Target {rate} operations/s');ax.legend();fig.tight_layout();fig.savefig(output/f'paired-{rate}.png',dpi=180);plt.close(fig);plots.append(f'paired-{rate}.png')
        if censored:
            fig,axes=plt.subplots(1,2,figsize=(11,4))
            for ax,cohort in zip(axes,['old-token','refresh']):
                ss=[r for r in censored if r['cohort']==cohort]
                for mode,marker in [('delivered','o'),('missed','s')]:
                    points=[(i,r) for i,r in enumerate(ss) if r['event_mode']==mode and r['last_observed_allow_ms'] is not None]
                    ax.scatter([i+1 for i,r in points],[r['last_observed_allow_ms'] for i,r in points],label=mode,marker=marker)
                absent=sum(r['last_observed_allow_ms'] is None for r in ss)
                ax.set(title=f'{cohort}: no post-confirm allow in {absent}/{len(ss)}',xlabel='Independent revocation index',ylabel='Last observed allow after confirmation (ms)');ax.legend()
            fig.tight_layout();fig.savefig(output/'revocation-last-allow.png',dpi=180);plt.close(fig);plots.append('revocation-last-allow.png')
    except ImportError:plots=['NOT_AVAILABLE: matplotlib']
    report={'status':'COMPLETE' if len(data['e03'])==72 and len(data['e02'])==48 else 'PARTIAL','valid_e03':len(data['e03']),'valid_e02':len(data['e02']),'planned_e03':72,'planned_e02':48,'inventory':inventory,'checks':validation,'summaries':summaries,'order':orders,'plots':plots,'deadline_observations':{'traced_allows':len(late),'at_check_violations':sum(not r['at_check_valid'] for r in late),'late_completions':sum(r['late_completion'] for r in late)}}
    (output/'validation-report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ['inventory','checks']},indent=2))
if __name__=='__main__':main(sys.argv[1],sys.argv[2])
