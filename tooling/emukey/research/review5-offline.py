"""Read-only reanalysis of the prior sealed ZIP. No running services required."""
import csv,json,math,pathlib,statistics,sys,zipfile,hashlib,collections
def percentile(xs,p):
 s=sorted(xs);return s[max(0,math.ceil(len(s)*p)-1)] if s else None
def writecsv(path,rows):
 if not rows:return
 with path.open('x',encoding='utf-8',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)
def analyze(archive,out):
 out=pathlib.Path(out);out.mkdir(parents=True,exist_ok=True)
 life=[];resolution=[];censor=[];normal=[];inventory=[]
 with zipfile.ZipFile(archive) as z:
  sums=dict(line.split('  ',1)[::-1] for line in z.read('checksums.sha256').decode().splitlines())
  for name in z.namelist():
   if not name.endswith('.ndjson') or not name.startswith(('e03-abba/raw/','e02-revoke-under-load/raw/')):continue
   data=z.read(name);assert hashlib.sha256(data).hexdigest()==sums[name],name
   rows=[json.loads(l) for l in data.splitlines()];run=name.split('/')[2];phase='E02' if name.startswith('e02') else 'E03'
   conf=json.loads(z.read('/'.join(name.split('/')[:-1])+'/input.json'));rate=conf['rate'];end=next(r for r in rows if r['type']=='end');samples=[r for r in rows if r['type']=='sample'];sent=[r for r in samples if r['decision']!='DROPPED'];obs=[r for r in sent if 'metrics' in r];allowed=sum(r['decision']=='ALLOW' for r in sent);rejected=sum(r['decision']=='DENY' for r in sent);errors=sum(r['decision']=='ERROR' for r in sent);timeouts=sum(r['decision']=='TIMEOUT' for r in sent)
   assert len(samples)==len(sent)+sum(r['decision']=='DROPPED' for r in samples);assert len(sent)==allowed+rejected+errors+timeouts
   rpc=sum(r['metrics']['rpcCalls'] for r in obs);hits=sum(r['metrics']['cacheHits'] for r in obs);lat=[r['latencyMs'] for r in sent if r.get('responseReceived')];resources=[r for r in rows if r['type']=='resource'];
   ratio=lambda a,b:a/b if b else None
   normal.append(dict(phase=phase,run=run,rate=rate,cache_ms=conf['cacheMs'],strategy=conf['strategies'][0],scheduled=len(samples),sent=len(sent),observed_operations=len(obs),allowed=allowed,rejected=rejected,errors=errors,timeouts=timeouts,rpc=rpc,rpc_sent=ratio(rpc,len(sent)),rpc_allowed=ratio(rpc,allowed),rpc_observed=ratio(rpc,len(obs)),cache_hits_observed=ratio(hits,len(obs)),cache_hit_rate=None,allowed_scheduled=ratio(allowed,len(samples)),allowed_sent=ratio(allowed,len(sent)),rejected_sent=ratio(rejected,len(sent)),dropped_scheduled=ratio(len(samples)-len(sent),len(samples)),timeout_sent=ratio(timeouts,len(sent)),p95_ms=percentile(lat,.95),latency_n=len(lat),dispatch_p95=percentile([r['lagMs'] for r in samples],.95),generator_loop_p95_max=max((r['generator']['eventLoopDelayMs']['p95'] for r in resources),default=None),goodput=allowed/(end['elapsedMs']/1000),raw=name))
   inventory.append({'raw':name,'checksum':True,'counts':True})
   if phase!='E02':continue
   ref=next(r['result']['referenceAt'] for r in rows if r['type']=='revocation');pre=next(r for r in rows if r['type']=='precondition');remaining=pre['oldDeadline']-ref
   lp=dict(run=run,rate=rate,cache_ms=conf['cacheMs'],event=conf['revokeMode'],deadline=pre['oldDeadline'],confirmation=ref,remaining_ms=remaining,valid_at_confirmation=remaining>0,raw=name)
   old=[r for r in rows if r['type']=='probe' and r['cohort']=='old-token' and r['startedAt']>=ref]
   cause=lambda r:(r.get('trace',{}).get('verify') or {}).get('cause')
   lp.update(logged_expiry_denials=sum(cause(r)=='TOKEN_EXPIRED' for r in old),logged_rights_denials_while_unexpired=sum(r['reason']=='TOKEN_INVALIDATED' and (r.get('trace',{}).get('verify') or {}).get('tokenCheckedAtMs',r['endedAt'])<pre['oldDeadline'] for r in old if r.get('reason')),first_reason=old[0].get('reason') if old else None)
   life.append(lp)
   for cohort in ['old-token','refresh']:
    ps=sorted([r for r in rows if r['type']=='probe' and r['cohort']==cohort],key=lambda r:r['startedAt']);post=[r for r in ps if r['startedAt']>=ref];gaps=[b['startedAt']-a['startedAt'] for a,b in zip(ps,ps[1:])];allows=[r for r in post if r['decision']=='ALLOW'];denies=[r for r in post if r['decision']=='DENY'];rights=[r for r in denies if r.get('reason')=='TOKEN_INVALIDATED' or cause(r)=='RIGHTS_INVALIDATED'];responses=[r['endedAt']-r['startedAt'] for r in ps]
    resolution.append(dict(run=run,rate=rate,cohort=cohort,target_sleep_ms=100,scheduled_count=None,started=len(ps),completed=len(ps),gap_p50=percentile(gaps,.5),gap_p90=percentile(gaps,.9),gap_p95=percentile(gaps,.95),gap_p99=percentile(gaps,.99),gap_max=max(gaps,default=None),response_p95=percentile(responses,.95),first_start_after_confirm_ms=post[0]['startedAt']-ref if post else None,dispatch_lag=None,skipped_slots=None,schedule_evidence='NOT_RECORDED: sequential completion plus sleep; no fixed dispatch schedule',raw=name))
    reversals=sum(a['decision']=='DENY' and b['decision']=='ALLOW' for a,b in zip(post,post[1:]));last=allows[-1] if allows else None;first=denies[0] if denies else None
    censor.append(dict(run=run,rate=rate,cache_ms=conf['cacheMs'],event=conf['revokeMode'],cohort=cohort,post_start_probes=len(post),post_start_allows=len(allows),inflight_allows=sum(r['startedAt']<ref<=r['endedAt'] and r['decision']=='ALLOW' for r in ps),last_allow_completion_ms=last['endedAt']-ref if last else None,first_deny_completion_ms=first['endedAt']-ref if first else None,first_deny_reason=first.get('reason') if first else None,first_policy_deny_ms=rights[0]['endedAt']-ref if rights else None,first_verified_new_version=None,deny_then_allow=reversals,status='right_censored' if post and post[-1]['decision']=='ALLOW' else 'allow_then_observed_deny' if allows else 'no_allow_observed',permanent_loss_time='UNIDENTIFIED',raw=name))
 writecsv(out/'E02_TOKEN_LIFETIME.csv',life);writecsv(out/'E02_PROBE_RESOLUTION.csv',resolution);writecsv(out/'E02_CENSORING_AUDIT.csv',censor);writecsv(out/'E02_RAW_REANALYSIS.csv',censor);writecsv(out/'normalized-rpc-cache.csv',normal)
 stats={'remaining_ms':{str(p):percentile([r['remaining_ms'] for r in life],p) for p in [0,.25,.5,.75,.95,1]},'valid_tokens':sum(r['valid_at_confirmation'] for r in life),'expired_tokens':sum(not r['valid_at_confirmation'] for r in life),'probe_by_load':{str(rate):{key:statistics.median(r[key] for r in resolution if r['rate']==rate) for key in ['gap_p50','gap_p95','gap_max','response_p95']} for rate in [50,100]},'validated_raw':inventory}
 (out/'reanalysis-summary.json').write_text(json.dumps(stats,indent=2),encoding='utf-8');print(json.dumps({k:v for k,v in stats.items() if k!='validated_raw'},indent=2))
if __name__=='__main__':analyze(sys.argv[1],sys.argv[2])
