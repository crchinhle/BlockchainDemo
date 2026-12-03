"""Recompute tables/figures solely from raw observations; no network/app imports."""
import csv,json,math,statistics,sys,collections,itertools,pathlib,hashlib
from PIL import Image,ImageDraw,ImageFont
root=pathlib.Path(sys.argv[1]); tables=root/'tables';figures=root/'figures'
tables.mkdir(exist_ok=True);figures.mkdir(exist_ok=True)
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def rows(p): return [json.loads(s) for s in p.read_text(encoding='utf-8').splitlines() if s.strip()]
def pct(v,q): return sorted(v)[max(0,math.ceil(len(v)*q)-1)] if v else None
def mean(v): return statistics.mean(v) if v else None
def csvout(name,data):
 keys=list(dict.fromkeys(k for r in data for k in r));p=tables/(name+'.csv')
 with p.open('w',newline='',encoding='utf-8') as f:
  w=csv.DictWriter(f,fieldnames=keys or ['no_observations']);w.writeheader();w.writerows(data)
def get(rr,t):return [r for r in rr if r['type']==t]
http=[];issue=[];revoke=[];contention=[];validation=[];smoke=[];functional=[]
for path in sorted((root/'raw').rglob('*.ndjson')):
 rr=rows(path);ms=get(rr,'manifest');end=get(rr,'end');state=end[-1].get('state','INCOMPLETE') if end else 'INCOMPLETE'
 if not ms:validation.append({'file':str(path.relative_to(root)),'check':'manifest present','passed':False});continue
 m=ms[0];s=get(rr,'sample');counts=collections.Counter(x['decision'] for x in s)
 if 'smoke' in str(path.relative_to(root)) or m.get('smoke'):smoke.append({'file':str(path.relative_to(root)),'state':state,'samples':len(s)});continue
 if m.get('harnessHash') and (root/'scripts/campaign-authorities.mjs').exists():validation.append({'file':str(path.relative_to(root)),'check':'measurement harness matches exported source','passed':m['harnessHash']==hashlib.sha256((root/'scripts/campaign-authorities.mjs').read_bytes()).hexdigest()})
 base={'file':str(path.relative_to(root)),'state':state,'repetition':m.get('repetition'),'seed':m.get('seed')}
 if 'session' in m:
  config=read(path.parent/'config.json');duration=end[-1].get('elapsedMs') if end else None
  response=[x for x in s if x.get('responseReceived')];lat=[x['latencyMs'] for x in response];metrics=[x for x in s if 'metrics' in x]
  r={**base,'strategy':m['strategy'],'rate_ops_s':config['rate'],'scheduled_ops':end[-1].get('scheduled',config['rate']*config['durationMs']//1000) if end else config['rate']*config['durationMs']//1000,'sent_ops':len(s)-counts['DROPPED'],'dropped_ops':counts['DROPPED'],'allow_ops':counts['ALLOW'],'deny_ops':counts['DENY'],'timeout_ops':counts['TIMEOUT'],'technical_error_ops':counts['ERROR'],'responses_ops':len(response),'quantile_denominator_responses':len(lat),'measurement_ms':duration,'configured_measurement_ms':config['durationMs'],'response_ops_s':len(response)/(duration/1000) if duration else None,'p50_ms':pct(lat,.5),'p95_ms':pct(lat,.95),'p99_ms':pct(lat,.99),'rpc_read_attempts_numerator':sum(x['metrics']['rpcCalls'] for x in metrics),'rpc_coverage_denominator_ops':len(metrics),'http_component_requests_known':sum(x['metrics'].get('httpRequests',0) for x in metrics),'http_count_unknown_ops':len(s)-counts['DROPPED']-len(metrics),'cache_hit_ops':sum(x['metrics'].get('cacheHits',0)>0 for x in metrics),'cache_denominator_ops':len(metrics),'max_dispatch_lag_ms':max((x['lagMs'] for x in s),default=None),'background_rpc':'not implemented in HTTP benchmark; no synchronization loop','pg_source_reads':'not instrumented'}
  for scope in ['server','generator']:
   res=get(rr,'resource');cpu=[]
   for a,b in zip(res,res[1:]):
    dt=b[scope]['at']-a[scope]['at'];delta=sum(b[scope]['cpu'].values())-sum(a[scope]['cpu'].values())
    if dt>0 and delta>=0:cpu.append(100*delta/(dt*1000))
   r[scope+'_cpu_one_core_percent_mean']=mean(cpu);r[scope+'_rss_bytes_max']=max((x[scope]['memory']['rss'] for x in res),default=None)
   r[scope+'_pid']=res[0][scope]['pid'] if res else None
  http.append(r);validation.append({'file':base['file'],'check':'scheduled = sent + dropped = outcomes','passed':r['scheduled_ops']==r['sent_ops']+r['dropped_ops']==sum(counts.values())})
 elif m['group']=='issuance':
  mm=get(rr,'measurement');mm=mm[-1] if mm else {};final=get(rr,'final-state');lat=[x['latencyMs'] for x in s if x['decision']=='ALLOW'];gas=[int(x['gasUsed']) for x in s if x.get('gasUsed') is not None]
  r={**base,'authority':m['authority'],'rate_ops_s':m['rate'],'scheduled_ops':mm.get('scheduled'),'sent_ops':mm.get('sent'),'dropped_ops':counts['DROPPED'],'completed_ops':counts['ALLOW'],'final_issued_licenses':sum(x.get('exists',False) for x in final),'timeout_ops':counts['TIMEOUT'],'technical_error_ops':counts['ERROR'],'measurement_ms':mm.get('elapsedMs'),'completion_ops_s':counts['ALLOW']/(mm['elapsedMs']/1000) if mm.get('elapsedMs') else None,'p50_ms':pct(lat,.5),'p95_ms':pct(lat,.95),'p99_ms':pct(lat,.99),'quantile_denominator_successes':len(lat),'gas_sum':sum(gas) if gas else 'not-applicable' if m['authority']=='CENTRALIZED' else None,'gas_mean':mean(gas),'gas_receipts':len(gas),'completion_boundary':'DB autocommit acknowledgement / canonical receipt confirmation 1; direct call, no HTTP response'}
  issue.append(r);validation.extend([{'file':base['file'],'check':'scheduled = outcomes','passed':mm.get('scheduled')==len(s)},{'file':base['file'],'check':'successes = final issued, all sent reconciled','passed':counts['ALLOW']==r['final_issued_licenses'] and len(final)==mm.get('sent') and all(x.get('exists') is not None for x in final)}])
 elif m['group']=='revocation':
  refs=get(rr,'revocation');fault=get(rr,'fault-evidence');tc=refs[-1]['referenceAt'] if refs else None;fe=fault[-1] if fault else {};stop=fe.get('observationEndAt')
  for cohort in ['old-token','refresh']:
   post=sorted([x for x in s if x['cohort']==cohort and tc is not None and x['startedAt']>=tc],key=lambda x:x['startedAt']);allows=[x for x in post if x['decision']=='ALLOW'];last=max((x['decisionAt'] for x in allows),default=None);denials=[x for x in post if x['decision']=='DENY' and (last is None or x['startedAt']>last)]
   revoke.append({**base,'authority':m['authority'],'drop_events':m['dropEvents'],'poll_ms':m['pollMs'],'cohort':cohort,'reference_at_ms':tc,'post_reference_requests':len(post),'stale_allow_requests':len(allows),'technical_error_requests':sum(x['decision']=='ERROR' for x in post),'last_allow_after_reference_ms':last-tc if last else None,'next_deny_after_reference_ms':denials[0]['decisionAt']-tc if denials else None,'no_stale_allow_observed':not allows,'right_censored':bool(allows and not denials),'observation_ms':stop-tc if stop and tc else None,'dropped_relevant_logs':fe.get('droppedLogs'),'event_invalidations':fe.get('deliveredInvalidations'),'independent_revocations':1})
  if m['authority']=='HYBRID' and m['dropEvents']:validation.append({'file':base['file'],'check':'dropped event observed','passed':fe.get('droppedLogs',0)>0})
 elif m['group']=='contention':
  initial=get(rr,'initial-state');final=get(rr,'final-state');members=get(rr,'membership');receipts=get(rr,'reconciled-receipt');before=initial[0]['state']['activeDevices'] if initial else None;after=final[-1]['state']['activeDevices'] if final else None
  contention.append({**base,'authority':m['authority'],'initial_devices':before,'requests':len(s),'accepted_requests':counts['ALLOW'],'denied_requests':counts['DENY'],'technical_errors':counts['ERROR'],'final_devices':after,'active_new_members':sum(x['state']['active'] for x in members),'reconciled_transactions':len(receipts),'successful_transactions':sum(x['receipt']['status']=='success' for x in receipts)})
  validation.append({'file':base['file'],'check':'device invariant, membership and receipts','passed':before is not None and after==3 and before+counts['ALLOW']==after and sum(x['state']['active'] for x in members)==counts['ALLOW'] and (m['authority']=='CENTRALIZED' or len(receipts)==10)})
for p in sorted((root/'raw').glob('*.log')):
 if p.stem in ['domain','protocol','faults','check-http-functional']:
  for line in p.read_text(encoding='utf-8').splitlines():
   if line.startswith('PASS ') or line.startswith('ok ') or line.startswith('not ok '):functional.append({'suite':p.stem,'case':line,'result':'FAIL' if line.startswith('not ok') else 'PASS'})
functional_transactions=[]
for p in sorted((root/'raw').glob('protocol-v2-*.json')):
 data=read(p);tx=data.get('transactions',[]);functional_transactions.append({'file':str(p.relative_to(root)),'test_runs':1,'passed_functional_cases':len(data.get('checks',[])),'outcome':data.get('outcome'),'transaction_evidence_records':len(tx),'unique_recorded_transaction_hashes':len({x['hash'] for x in tx if x.get('hash')}),'rpc_revert_records_without_hash':sum(x.get('status')=='rpc-revert' for x in tx)})
csvout('functional-transaction-counts',functional_transactions)
current_manifest=read(root/'manifest.json');csvout('functional-suites',[{'suite':r['id'],'state':r['state'],'exit_code':r.get('exitCode')} for r in current_manifest['runs'] if r['id'] in ['domain','protocol','faults','check-http-functional']])
ledger=read(root/'raw/http-retry-ledger.json') if (root/'raw/http-retry-ledger.json').exists() else []
if (root/'raw/dist-build-comparison.json').exists():
 for r in read(root/'raw/dist-build-comparison.json'):
  if r['file'].endswith('.js'):validation.append({'file':r['file'],'check':'measured compiled JS matches clean rebuild','passed':r['before']==r['after']})
excluded={x['original']:x for x in ledger};all_http=http
for r in all_http:
 if r['file'].replace('\\','/') in excluded:r['analysis_exclusion']=excluded[r['file'].replace('\\','/')]['reason']
http=[r for r in all_http if 'analysis_exclusion' not in r]
csvout('http-all-runs',all_http);csvout('excluded-runs',[r for r in all_http if 'analysis_exclusion' in r]);csvout('retry-ledger',ledger)
for name,data in [('http-runs',http),('issuance-runs',issue),('revocation-runs',revoke),('contention-runs',contention),('validation',validation),('smoke',smoke),('functional-cases',functional)]:csvout(name,data)
summary=[]
for group,data,label,metrics in [('http',http,'strategy',['p95_ms','response_ops_s','dropped_ops','rpc_read_attempts_numerator']),('issuance',issue,'authority',['p95_ms','completion_ops_s','dropped_ops'])]:
 for key in sorted(set((r[label],r['rate_ops_s']) for r in data)):
  rr=[r for r in data if (r[label],r['rate_ops_s'])==key]
  for metric in metrics:
   vals=[r[metric] for r in rr if r[metric] is not None];summary.append({'group':group,'configuration':key[0],'rate_ops_s':key[1],'metric':metric,'runs':len(rr),'mean':mean(vals),'sd':statistics.stdev(vals) if len(vals)>1 else None,'min':min(vals) if vals else None,'max':max(vals) if vals else None})
csvout('summary',summary)
paired=[]
for rate in sorted(set(r['rate_ops_s'] for r in http)):
 for left,right in itertools.combinations(sorted(set(r['strategy'] for r in http)),2):
  a={r['seed']:r for r in http if r['rate_ops_s']==rate and r['strategy']==left};b={r['seed']:r for r in http if r['rate_ops_s']==rate and r['strategy']==right}
  for seed in sorted(a.keys()&b.keys()):
   if a[seed]['p95_ms'] is not None and b[seed]['p95_ms'] is not None:paired.append({'rate_ops_s':rate,'seed':seed,'left':left,'right':right,'p95_difference_ms':a[seed]['p95_ms']-b[seed]['p95_ms'],'response_ops_s_difference':a[seed]['response_ops_s']-b[seed]['response_ops_s'],'dropped_ops_difference':a[seed]['dropped_ops']-b[seed]['dropped_ops']})
csvout('paired',paired)
colors=['#175ca4','#c75318','#187a50','#8248aa'];fontpath=next((p for p in ['C:/Windows/Fonts/arial.ttf','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'] if pathlib.Path(p).exists()),None)
font=ImageFont.truetype(fontpath,18) if fontpath else ImageFont.load_default()
def plot(name,title,series,ylabel):
 im=Image.new('RGB',(1200,650),'white');d=ImageDraw.Draw(im);d.text((35,18),title,fill='black',font=font);d.text((35,50),ylabel,fill='black',font=font)
 vals=[y for vv in series.values() for x,y in vv if y is not None];xs=sorted(set(x for vv in series.values() for x,y in vv));mx=max(vals,default=1) or 1
 for k in range(6):
  y=535-k*80;d.line((100,y,1150,y),fill='#dddddd');d.text((10,y-10),f'{mx*k/5:.2f}',fill='black',font=font)
 for i,x in enumerate(xs):d.text((130+i*950/max(1,len(xs)-1),550),str(x),fill='black',font=font)
 d.text((450,575),'Offered load (operations/s)',fill='black',font=font)
 for j,(label,vv) in enumerate(series.items()):
  points=[(140+xs.index(x)*950/max(1,len(xs)-1),535-y/mx*400) for x,y in vv if y is not None]
  if len(points)>1:d.line(points,fill=colors[j%4],width=3)
  for x,y in points:d.ellipse((x-4,y-4,x+4,y+4),fill=colors[j%4])
  d.text((40+(j%4)*290,600),label,fill=colors[j%4],font=font)
 im.save(figures/(name+'.png'))
for metric,title,ylabel in [('p95_ms','HTTP response latency by offered load','Mean run P95 (ms); responses only'),('response_ops_s','HTTP response throughput by offered load','Responses / second, including drain'),('dropped_ops','HTTP operations dropped before dispatch','Mean dropped operations / run')]:
 data=[r for r in summary if r['group']=='http' and r['metric']==metric];csvout('figure-http-'+metric,data)
 plot('http-'+metric,title,{k:[(r['rate_ops_s'],r['mean']) for r in data if r['configuration']==k] for k in sorted(set(r['configuration'] for r in data))},ylabel)
for metric in ['p95_ms','completion_ops_s']:
 data=[r for r in summary if r['group']=='issuance' and r['metric']==metric];csvout('figure-issuance-'+metric,data);plot('issuance-'+metric,'Issuance by offered load',{k:[(r['rate_ops_s'],r['mean']) for r in data if r['configuration']==k] for k in sorted(set(r['configuration'] for r in data))},metric)
revfig=[]
for k in sorted(set((r['authority'],r['drop_events'],r['poll_ms'],r['cohort']) for r in revoke)):
 rr=[r for r in revoke if (r['authority'],r['drop_events'],r['poll_ms'],r['cohort'])==k];revfig.append({'scenario':str(k),'independent_revocations':len(rr),'observed_requests':sum(r['post_reference_requests'] for r in rr),'stale_allows':sum(r['stale_allow_requests'] for r in rr),'censored_revocations':sum(r['right_censored'] for r in rr)})
csvout('figure-revocation',revfig)
im=Image.new('RGB',(1400,80+len(revfig)*55),'white');d=ImageDraw.Draw(im);d.text((20,15),'Post-revocation stale allows / observed requests (five independent revocations per row)',fill='black',font=font)
for i,r in enumerate(revfig):
 y=65+i*55;d.text((20,y),r['scenario'],fill='black',font=font);width=450*r['stale_allows']/max(1,r['observed_requests']);d.rectangle((730,y,730+width,y+24),fill='#c75318');d.text((1200,y),f"{r['stale_allows']}/{r['observed_requests']}",fill='black',font=font)
im.save(figures/'revocation.png')
status={}
for name,data,expected in [('http',http,60),('issuance',issue,30),('revocation',revoke[::2],25),('contention',contention,30)]:status[name]={'expected':expected,'actual':len(data),'completed':sum(r['state']=='COMPLETED' for r in data),'failed_or_incomplete':sum(r['state']!='COMPLETED' for r in data)}
result={'groups':status,'excluded_timing_runs':len(excluded),'retained_http_runs_total':len(all_http),'functional_cases':len(functional),'validation_checks':len(validation),'validation_failures':[r for r in validation if not r['passed']]}
(tables/'analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
lines=['# Báo cáo bằng chứng thực nghiệm mới','', 'Các bảng tính lại từ raw; không gộp lịch sử hay smoke. Đơn vị độc lập là lượt chạy hoặc sự kiện thu hồi, không phải từng HTTP request.','', '## Số lượt','',json.dumps(status,ensure_ascii=False,indent=2),'','## RQ1','',f'Có {len(functional)} ca chức năng được liệt kê trong tables/functional-cases.csv. Trạng thái từng suite ở functional-suites.csv; số ca, số lượt và số hash giao dịch duy nhất ở functional-transaction-counts.csv (không đếm đôi bản ghi đối chiếu cùng hash). Tranh chấp xem tables/contention-runs.csv; receipt và trạng thái từng khóa nằm trong raw. Thiết bị là khóa logic, không chứng minh một máy vật lý duy nhất.','', '## RQ2','', 'Centralized và Centralized-cache cùng ghi PostgreSQL; Direct On-chain và Hybrid cùng ghi hợp đồng V2. Cấp phát đo trực tiếp authority, không qua HTTP: kết thúc tại ACK autocommit hoặc receipt canonical một confirmation. Không so trực tiếp độ trễ này với độ trễ xác minh HTTP. Xem tables/issuance-runs.csv và http-runs.csv.','']
for r in summary:
 if r['metric'] in ['p95_ms','response_ops_s','completion_ops_s','dropped_ops']:lines.append(f"- {r['group']} {r['configuration']} @ {r['rate_ops_s']} ops/s: {r['metric']} trung bình {r['mean']}, SD {r['sd']}, min/max {r['min']}/{r['max']} ({r['runs']} lượt).")
lines+=['','So sánh ghép seed và tải trong tables/paired.csv; không xếp hạng chỉ bằng P95. P99 mô tả; số mẫu dưới 10.000/lượt.']
lines+=['','Tổng kết kết quả HTTP theo cấu hình/tải (từ http-runs.csv); COMPLETED là hoàn tất lượt đo, không có nghĩa mọi yêu cầu đều ALLOW:']
for key in sorted(set((r['strategy'],r['rate_ops_s']) for r in http)):
 rr=[r for r in http if (r['strategy'],r['rate_ops_s'])==key]
 lines.append(f"- {key}: "+', '.join(f"{name}={sum(r[name] for r in rr)}" for name in ['scheduled_ops','sent_ops','dropped_ops','allow_ops','deny_ops','timeout_ops','technical_error_ops','rpc_read_attempts_numerator']))
for k in sorted(set((r['rate_ops_s'],r['left'],r['right']) for r in paired)):
 vals=[r['p95_difference_ms'] for r in paired if (r['rate_ops_s'],r['left'],r['right'])==k]
 if min(vals)<0<max(vals):lines.append(f'- Thứ tự P95 đổi chiều giữa các seed: {k}.')
lines+=['','## RQ3','', 'Thu hồi đo gọi trực tiếp verifier, tách hai nhóm token cũ/xin mới; cùng lịch offset cache, TTL và nhịp gửi. Event consumer kiểm tra log mỗi 100 ms, polling 1/10 giây. Bằng chứng log bị bỏ và số invalidation trong raw; bảng revocation-runs.csv cho số yêu cầu, lần chấp nhận cuối và lần từ chối tiếp theo. Không có stale allow quan sát được không đồng nghĩa độ trễ thu hồi bằng 0; lần chấp nhận cuối không phải cận bảo đảm.','']
for r in revfig:lines.append(f"- {r['scenario']}: {r['stale_allows']}/{r['observed_requests']} yêu cầu bắt đầu sau mốc xác nhận vẫn được phép; {r['independent_revocations']} sự kiện độc lập; censored={r['censored_revocations']}.")
lines+=['','## Giới hạn','', 'Hardhat local automining, confirmation=1; không suy rộng sang mạng công cộng. Không cách ly CPU với các ứng dụng khác. CPU/RAM chỉ API và load generator; không phải toàn hệ thống. Thời gian cấp phát 5 giây/lượt cho xu hướng ngắn hạn, không chứng minh bền tải. HTTP refresh không đo token reuse; các phiên HTTP không chạy đồng bộ nền. RPC đếm các lần đọc trên đường request có metrics; lỗi transport có thể thiếu metrics; SQL source reads chưa được instrument. Không phân tách nguyên nhân từ chối nếu runtime không cung cấp. Thu hồi nền không đếm toàn bộ RPC. Script mới không thay semantics runtime.','', 'Đối chiếu tự động: tables/validation.csv. Các lượt lỗi và thiếu phải được giữ và đánh giá riêng.','',json.dumps(result['validation_failures'],ensure_ascii=False,indent=2)]
if ledger:lines+=['','## Gián đoạn và chạy lại','', 'Quy tắc kiểm tra bổ sung sau khi phát hiện gián đoạn: khoảng trống mẫu tài nguyên generator >60 giây đồng thời elapsed > thời gian đặt +120 giây. Đây là loại trừ hậu nghiệm về tính toàn vẹn thời gian, không phải loại bỏ quá tải bình thường. Không xác định nguyên nhân gián đoạn. Bản gốc nguyên vẹn ở raw và tables/http-all-runs.csv, excluded-runs.csv; retry cùng cấu hình/seed liên kết trong raw/http-retry-ledger.json. Bảng tổng hợp chính dùng retry, không gộp bản gốc.','',json.dumps(ledger,ensure_ascii=False,indent=2)]
if (root/'raw/power-events.json').exists():lines+=['','Nhật ký Windows bổ sung (raw/power-events.json) ghi Critical Battery Trigger Met và Sleep Reason: Battery trong khoảng gián đoạn; đây là bằng chứng về sự kiện nguồn điện, không phải kết quả năng lực xử lý của mô hình. Trạng thái nguồn điện không được cố định suốt phiên, nên xu hướng giữa các mức tải có thể bị ảnh hưởng bởi máy chủ/điện năng. Chạy lại một lượt gián đoạn không loại bỏ được nhiễu này; không suy diễn quan hệ nhân quả hay ưu thế tổng quát.']
(root/'report.md').write_text('\n'.join(lines),encoding='utf-8')
print(json.dumps(result,ensure_ascii=False))
if result['validation_failures']:sys.exit(2)
