"""Deterministic, offline reanalysis of new reviewer observations only."""
import json,csv,sys,pathlib,math,statistics,collections,itertools,hashlib
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
root=pathlib.Path(sys.argv[1]);m=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
tables=root/'tables';figures=root/'figures';tables.mkdir(exist_ok=True);figures.mkdir(exist_ok=True)
def readrows(a):
 return [json.loads(line) for p in sorted((root/a['path']).glob('*.ndjson')) for line in p.read_text(encoding='utf-8').splitlines() if line.strip()]
def pct(v,q):return sorted(v)[max(0,math.ceil(len(v)*q)-1)] if v else None
def avg(v):return statistics.mean(v) if v else None
def med(v):return statistics.median(v) if v else None
def out(name,data,paper=False):
 keys=list(dict.fromkeys(k for r in data for k in r)) or ['no_data']
 with (tables/(name+'.csv')).open('w',encoding='utf-8',newline='') as f:
  w=csv.DictWriter(f,fieldnames=keys,delimiter=';' if paper else ',');w.writeheader()
  for r in data:w.writerow({k:(format(v,'.3f').replace('.',',') if isinstance(v,float) else v) if paper else v for k,v in r.items()})
http=[];denial=[];lifetimes=[];rev=[];keys=[];checks=[];schedules={};inventory=[]
for a in m['attempts']:
 inventory.append({**{k:a.get(k) for k in ['id','group','smoke','attempt','state','originalState','originCampaign','reusedFrom','reuseReason','path','retryOf','startedAt','finishedAt']},'validation_reason':a.get('validation',{}).get('reason')})
 if a['state']!='VALID' or a['smoke']:continue
 rr=readrows(a);end=[x for x in rr if x['type']=='end'];checks.append({'run':a['id'],'check':'complete end','passed':len(end)==1 and end[0]['state']=='COMPLETED'})
 if a['group']=='http':
  s=[x for x in rr if x['type']=='sample'];cnt=collections.Counter(x['decision'] for x in s);response=[x for x in s if x.get('responseReceived')];allowed=[x for x in s if x['decision']=='ALLOW'];duration=end[0]['elapsedMs'];config=a['config'];strategy=config['strategies'][0];seed=config['seed'];schedule=[(x['sequence'],x['index']) for x in sorted(s,key=lambda x:x['sequence'])];sh=hashlib.sha256(json.dumps(schedule).encode()).hexdigest();schedules[(strategy,seed)]=sh
  missing=sum(x['decision']!='DROPPED' and (not x.get('trace') or not x['trace'].get('issue')) for x in s)
  http.append({'run':a['id'],'raw':a['path'],'strategy':strategy,'seed':seed,'scheduled_ops':config['rate']*config['durationMs']//1000,'dropped_ops':cnt['DROPPED'],'sent_ops':len(s)-cnt['DROPPED'],'allow_ops':cnt['ALLOW'],'deny_ops':cnt['DENY'],'timeout_ops':cnt['TIMEOUT'],'technical_error_ops':cnt['ERROR'],'responses_ops':len(response),'elapsed_ms':duration,'response_ops_s':len(response)/(duration/1000),'allow_ops_s':len(allowed)/(duration/1000),'allow_scheduled_ratio':len(allowed)/len(s),'p95_response_ms':pct([x['latencyMs'] for x in response],.95),'p95_response_n':len(response),'p95_allow_ms':pct([x['latencyMs'] for x in allowed],.95),'p95_allow_n':len(allowed),'rpc_request_attempts':sum(x.get('metrics',{}).get('rpcCalls',0) for x in s),'rpc_denominator_ops':sum('metrics' in x for x in s),'missing_trace_ops':missing,'schedule_sha256':sh})
  checks.append({'run':a['id'],'check':'scheduled=drop+allow+deny+timeout+error','passed':len(s)==config['rate']*config['durationMs']//1000 and sum(cnt[k] for k in ['DROPPED','ALLOW','DENY','TIMEOUT','ERROR'])==len(s)})
  checks.append({'run':a['id'],'check':'correlation and successful issuance timestamps','passed':all(x.get('trace',{}).get('issue',{}).get('correlationId')==x.get('trace',{}).get('correlationId') and bool(x.get('trace',{}).get('correlationId')) and (not x['trace'].get('verify') or (x['trace']['verify'].get('correlationId')==x['trace']['correlationId'] and isinstance(x['trace']['issue'].get('tokenIssuedAtMs'),int) and x['trace']['issue']['tokenIssuedAtMs']>=x['trace']['issue'].get('issuanceAnchorAtMs',float('inf')))) for x in response)})
  reasons=collections.Counter()
  for x in s:
   if x['decision']=='DROPPED':continue
   t=x.get('trace') or {};issue=t.get('issue') or {};verify=t.get('verify') or {};chosen=verify or issue;cause=chosen.get('cause','INSUFFICIENT_INFORMATION') if x['decision']!='ALLOW' else 'ALLOW'
   if cause=='TECHNICAL_OR_UNCLASSIFIED':cause='TECHNICAL_ERROR' if x['decision']=='ERROR' else 'INSUFFICIENT_INFORMATION'
   if x['decision']=='TIMEOUT':cause='TIMEOUT'
   if x['decision']=='DENY':reasons[cause]+=1
   issued=issue.get('tokenIssuedAtMs');deadline=issue.get('tokenDeadlineMs');checked=verify.get('tokenCheckedAtMs')
   lifetimes.append({'run':a['id'],'strategy':strategy,'seed':seed,'sequence':x['sequence'],'correlation_id':t.get('correlationId'),'decision':x['decision'],'cause':cause,'stage':chosen.get('stage'),'snapshot_observed_at_unix_ms':issue.get('snapshotObservedAtMs'),'issuance_anchor_unix_ms':issue.get('issuanceAnchorAtMs'),'token_issued_at_unix_ms':issued,'deadline_unix_ms':deadline,'token_checked_unix_ms':checked,'remaining_at_issue_ms':deadline-issued if deadline is not None and issued is not None else None,'remaining_at_check_ms':deadline-checked if deadline is not None and checked is not None else None,'observed_conditions':json.dumps(chosen.get('observedConditions',[])),'jwt_error_code':chosen.get('jwtErrorCode'),'missing_trace':not bool(issue)})
  for cause,n in sorted(reasons.items()):denial.append({'run':a['id'],'strategy':strategy,'seed':seed,'cause':cause,'denied_numerator':n,'denied_denominator':cnt['DENY'],'scheduled_denominator':len(s)})
 elif a['group']=='revocation':
  ref=next(x for x in rr if x['type']=='revocation');tc=ref['referenceAt'];fault=next(x for x in rr if x['type']=='fault-evidence');poll=[x for x in rr if x['type']=='poll' and x['state']['revoked']];r={'run':a['id'],'raw':a['path'],'offset_s':a['config']['offsetMs']/1000,'repetition':a['config']['repetition'],'scheduled_at_unix_ms':ref['scheduledAt'],'confirmed_at_unix_ms':tc,'confirmation_after_schedule_ms':tc-ref['scheduledAt'],'first_poll_revoked_after_confirmation_ms':poll[0]['readCompletedAt']-tc if poll else None,'first_version_applied_after_confirmation_ms':poll[0]['appliedAt']-tc if poll else None,'dropped_logs':fault['droppedLogs'],'observation_ms':fault['observationEndAt']-tc}
  checks.append({'run':a['id'],'check':'event really dropped','passed':fault['droppedLogs']>0 and fault['deliveredInvalidations']==0})
  for cohort in ['old-token','refresh']:
   ss=sorted([x for x in rr if x['type']=='sample' and x['cohort']==cohort and x['startedAt']>=tc],key=lambda x:x['startedAt']);allows=[x for x in ss if x['decision']=='ALLOW'];last=max((x['decisionAt'] for x in allows),default=None)
   stable=next((x for i,x in enumerate(ss) if x['decision']=='DENY' and all(y['decision']=='DENY' for y in ss[i:])),None)
   status='no_allow_observed' if not allows else 'transition_observed' if stable and stable['startedAt']>last else 'still_allowing_at_end' if ss and ss[-1]['decision']=='ALLOW' else 'indeterminate_due_to_errors'
   prefix=cohort.replace('-','_');r.update({prefix+'_requests':len(ss),prefix+'_stale_allows':len(allows),prefix+'_technical_errors':sum(x['decision']=='ERROR' for x in ss),prefix+'_last_allow_ms':last-tc if last is not None else None,prefix+'_stable_deny_ms':stable['decisionAt']-tc if stable else None,prefix+'_status':status,prefix+'_last_sample_ms':ss[-1]['decisionAt']-tc if ss else None})
  rev.append(r)
 else:
  r=next(x for x in rr if x['type']=='key-result');keys.append({'case':r['case'],'raw':a['path'],'pid_before':r['before']['pid'],'pid_after':r['after']['pid'],'public_key_id_before':r['before']['fingerprint'],'public_key_id_after':r['after']['fingerprint'],'restarted':r['restarted'],'key_changed':r['keyChanged'],'checkpoint_read_matches_saved':r['checkpointRead'],'pre_token_accepted':r['preAccepted'],'expected_old_accepted':r['expectedOldAccepted'],'observed_old_accepted':r['oldAccepted'],'old_rejection_stage':r['oldProbe']['trace'].get('stage'),'old_rejection_cause':r['oldProbe']['trace'].get('cause'),'old_reason':r['oldProbe'].get('reason'),'new_control_accepted':r['newAccepted'],'old_remaining_ms':r['remainingMs'],'grace_period_ms':r['oldKeyGraceMs'],'conditions_match':r['conditionsMatch'],'expectation_matched':r['expectationMatched']});checks.append({'run':a['id'],'check':'equivalent state, unexpired token and new control','passed':r['conditionsMatch'] and r['preAccepted'] and r['newAccepted'] and r['remainingMs']>0})
for seed in [4101,4102,4103,4104,4105]:
 v=[h for (strategy,k),h in schedules.items() if k==seed];checks.append({'run':str(seed),'check':'same fixture schedule across four strategies','passed':len(v)==4 and len(set(v))==1})
summary=[]
for strategy in sorted(set(r['strategy'] for r in http)):
 rr=[r for r in http if r['strategy']==strategy];summary.append({'strategy':strategy,'valid_runs':len(rr),**{k:sum(r[k] for r in rr) for k in ['scheduled_ops','sent_ops','allow_ops','deny_ops','dropped_ops','timeout_ops','technical_error_ops','missing_trace_ops','rpc_request_attempts']},**{k+'_mean':avg([r[k] for r in rr if r[k] is not None]) for k in ['response_ops_s','allow_ops_s','allow_scheduled_ratio','p95_response_ms','p95_allow_ms']},**{k+'_sd':statistics.stdev([r[k] for r in rr if r[k] is not None]) if len([r[k] for r in rr if r[k] is not None])>1 else None for k in ['response_ops_s','allow_ops_s','p95_response_ms']}})
life_summary=[]
for strategy in sorted(set(r['strategy'] for r in lifetimes)):
 for decision in ['ALL','ALLOW','DENY']:
  rr=[r for r in lifetimes if r['strategy']==strategy and (decision=='ALL' or r['decision']==decision)]
  for field in ['remaining_at_issue_ms','remaining_at_check_ms']:
   vals=[r[field] for r in rr if r[field] is not None];life_summary.append({'strategy':strategy,'decision':decision,'metric':field,'total_ops':len(rr),'available_n':len(vals),'missing_n':len(rr)-len(vals),'median_ms':med(vals),'min_ms':min(vals) if vals else None,'max_ms':max(vals) if vals else None})
paired=[]
life_runs=[]
for h in http:
 rr=[x for x in lifetimes if x['run']==h['run']];row={'run':h['run'],'strategy':h['strategy'],'seed':h['seed'],'sent_ops':h['sent_ops']}
 for field in ['remaining_at_issue_ms','remaining_at_check_ms']:
  vals=[x[field] for x in rr if x[field] is not None];row[field+'_median']=med(vals);row[field+'_n']=len(vals);row[field+'_missing']=len(rr)-len(vals)
 life_runs.append(row)
out('token-lifetimes-per-run',life_runs)
for left,right in itertools.combinations(sorted(set(r['strategy'] for r in http)),2):
 for seed in range(4101,4106):
  a=next((r for r in http if r['strategy']==left and r['seed']==seed),None);b=next((r for r in http if r['strategy']==right and r['seed']==seed),None)
  if a and b:
   la=next(r for r in life_runs if r['run']==a['run']);lb=next(r for r in life_runs if r['run']==b['run']);pair={'left':left,'right':right,'seed':seed,'response_ops_s_difference':a['response_ops_s']-b['response_ops_s'],'allow_ops_s_difference':a['allow_ops_s']-b['allow_ops_s'],'allow_count_difference':a['allow_ops']-b['allow_ops'],'left_denied_n':a['deny_ops'],'left_sent_denominator':a['sent_ops'],'right_denied_n':b['deny_ops'],'right_sent_denominator':b['sent_ops'],'p95_response_ms_difference':a['p95_response_ms']-b['p95_response_ms'] if a['p95_response_ms'] is not None and b['p95_response_ms'] is not None else None}
   for field in ['remaining_at_issue_ms','remaining_at_check_ms']:pair[field+'_median_difference']=la[field+'_median']-lb[field+'_median'] if la[field+'_median'] is not None and lb[field+'_median'] is not None else None
   paired.append(pair)
revsum=[]
for offset in [.5,2,4,7,10]:
 for cohort in ['old_token','refresh']:
  rr=[r for r in rev if r['offset_s']==offset];v=[r[cohort+'_last_allow_ms'] for r in rr if r[cohort+'_last_allow_ms'] is not None];revsum.append({'offset_s':offset,'cohort':cohort,'valid_runs':len(rr),'expected_runs':5,'last_allow_available_n':len(v),'no_allow_observed_n':sum(r[cohort+'_status']=='no_allow_observed' for r in rr),'transition_observed_n':sum(r[cohort+'_status']=='transition_observed' for r in rr),'still_allowing_at_end_n':sum(r[cohort+'_status']=='still_allowing_at_end' for r in rr),'last_allow_median_ms':med(v),'last_allow_min_ms':min(v) if v else None,'last_allow_max_ms':max(v) if v else None})
for name,data in [('http-runs',http),('http-summary',summary),('denial-reasons',denial),('token-lifetimes',lifetimes),('token-lifetime-summary',life_summary),('paired-seeds',paired),('revocation-runs',rev),('revocation-summary',revsum),('keys-cases',keys),('checks',checks),('attempt-inventory',inventory)]:out(name,data)
for name,data in [('http-summary',summary),('revocation-summary',revsum),('keys-cases',keys)]:out(name+'-paper',data,True)
# Vector figure: every independent repetition, two cohorts, fixed axes in seconds.
c=canvas.Canvas(str(figures/'revocation-repetitions.pdf'),pagesize=(840,600),invariant=1)
c.setFont('Helvetica-Bold',16);c.drawString(45,565,'Post-revocation last observed allow: all repetitions')
c.setFont('Helvetica',10);c.drawString(45,545,'Hybrid; events dropped; poll=10 s; cache/token=12 s; probe ~100 ms; observe 13 s after confirmation')
for panel,cohort in enumerate(['old_token','refresh']):
 left=70+panel*400;bottom=100;width=330;height=380;c.setFont('Helvetica-Bold',12);c.drawString(left,515,'Old token' if cohort=='old_token' else 'Refresh token')
 c.setFont('Helvetica',9)
 for y in range(0,14,2):
  py=bottom+y/13*height;c.setStrokeColor(HexColor('#dddddd'));c.line(left,py,left+width,py);c.setFillColor(HexColor('#222222'));c.drawRightString(left-8,py-3,str(y))
 for i,offset in enumerate([.5,2,4,7,10]):
  px=left+25+i*70;c.drawCentredString(px,bottom-18,str(offset));rr=sorted([r for r in rev if r['offset_s']==offset],key=lambda r:r['repetition'])
  for r in rr:
   x=px+(r['repetition']-3)*5;v=r[cohort+'_last_allow_ms'];c.setFillColor(HexColor('#2166ac' if panel==0 else '#b35806'))
   if v is not None:c.circle(x,bottom+v/1000/13*height,3,fill=1,stroke=0)
   else:c.setFont('Helvetica',7);c.drawCentredString(x,bottom+5,'NA')
 c.setFillColor(HexColor('#222222'));c.setFont('Helvetica',10);c.drawString(left,70,'Scheduled revocation offset in cache cycle (s)')
c.setFont('Helvetica',10);c.drawString(45,38,'Y: seconds after confirmed revocation. Each dot = one revocation. NA = no allow observed; not zero.')
c.drawString(45,22,'Observed extrema are not guaranteed system bounds. Source: tables/revocation-runs.csv.');c.save()
result={'valid':{'http':len(http),'revocation':len(rev),'keys':len(keys)},'expected':{'http':20,'revocation':25,'keys':4},'invalid_attempts':sum(a['state']=='INVALID' for a in m['attempts']),'excluded_telemetry_v1_attempts':sum(a['state']=='EXCLUDED_TELEMETRY_V1' for a in m['attempts']),'checks':len(checks),'failed_checks':[r for r in checks if not r['passed']]}
(tables/'analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
lines=['# Kết quả bổ sung gửi người biên tập','', 'Đây là dữ liệu mới, tách khỏi bộ 145 lượt trong BlockchainDemo_Evidence_20261112-092156.zip. Các tỷ lệ mới không phân loại ngược 1.167 trường hợp TOKEN_BINDING_OR_EXPIRED cũ.','', '## Nhóm 1 — Nguyên nhân từ chối ở tải cao','', f"Có {len(http)}/20 lượt hợp lệ: 100 thao tác/s, 10 giấy phép 80/20, warmup 2 s, đo 20 s, concurrency 64, cache 1 s/token tối đa 0,8 s. HTTP refresh gồm challenge, ký, cấp token và verify. Không có vòng đồng bộ nền trong benchmark, giống đợt cũ. Elapsed tính từ đầu lịch tới drain xong. Timestamp server Date.now Unix ms; độ trễ client performance.now. Mốc phát ghi ngay sau khi ký JWT thành công, không phải thời điểm gửi byte cuối ra socket. issuance_anchor_unix_ms ghi riêng mốc tính deadline trước ký. Thao tác lỗi trước phát có token_issued_at_unix_ms để trống.",'']
for r in summary:lines.append(f"- {r['strategy']}: {r['valid_runs']} lượt; phản hồi/s trung bình {r['response_ops_s_mean']:.3f}; cho phép/s {r['allow_ops_s_mean']:.3f}; cho phép {r['allow_ops']}/{r['scheduled_ops']}; từ chối {r['deny_ops']}; bỏ trước gửi {r['dropped_ops']}. Căn cứ: http-summary.csv, các cột cùng tên; số từng lượt và mẫu số P95 ở http-runs.csv.")
for strategy in ['HYBRID','CENTRALIZED_CACHE']:
 cnt=collections.Counter();
 for r in denial:
  if r['strategy']==strategy:cnt[r['cause']]+=r['denied_numerator']
 lines.append(f'- {strategy} nguyên nhân từ chối: '+json.dumps(dict(cnt),ensure_ascii=False)+'. Căn cứ: denial-reasons.csv, cause/denied_numerator; log metrics.trace ghi bước quyết định và các điều kiện sai quan sát được.')
lines+=['','Các chỉ số tổng hợp là trung bình không trọng số của 5 lượt, SD giữa lượt ở http-summary.csv. paired-seeds.csv chứa đúng 5 cặp/so sánh; mỗi hàng chênh lệch trái trừ phải. token-lifetime-summary.csv ghi trung vị, min/max, available_n và missing_n; token-lifetimes.csv giữ từng mẫu và các mốc đầy đủ. Bước chưa xảy ra để trống. Hết hạn JWT được nhận diện bằng mã lỗi jose tại bước JWT; ràng buộc/hạn millisecond chỉ được kiểm tra sau JWT theo thứ tự gốc. Các điều kiện ở bước chưa đi tới không được suy đoán.','']
if (root/'reference/old-summary.json').exists():
 old=json.loads((root/'reference/old-summary.json').read_text(encoding='utf-8'));comparison=[]
 for r in summary:
  previous=next(x for x in old if x['strategy']==r['strategy']);comparison.append({'strategy':r['strategy'],'old_response_ops_s':previous['response_ops_s_mean'],'new_response_ops_s':r['response_ops_s_mean'],'old_allow_ops':previous['allow_ops'],'new_allow_ops':r['allow_ops'],'old_scheduled_ops':previous['scheduled_ops'],'new_scheduled_ops':r['scheduled_ops'],'old_deny_ops':previous['deny_ops'],'new_deny_ops':r['deny_ops']})
 out('old-new-comparison',comparison)
 lines+=['Đối chiếu mô tả hai đợt (tables/old-new-comparison.csv; số cũ trích trực tiếp ZIP, nguồn và hash trong reference/old-summary.json):']
 for r in comparison:lines.append(f"- {r['strategy']}: phản hồi/s cũ→mới {r['old_response_ops_s']:.3f}→{r['new_response_ops_s']:.3f}; cho phép cũ {r['old_allow_ops']}/{r['old_scheduled_ops']}, mới {r['new_allow_ops']}/{r['new_scheduled_ops']}; từ chối cũ→mới {r['old_deny_ops']}→{r['new_deny_ops']}.")
for r in life_summary:
 if r['strategy'] in ['HYBRID','CENTRALIZED_CACHE'] and r['decision']=='DENY':lines.append(f"- {r['strategy']} DENY {r['metric']}: trung vị {r['median_ms']} ms, [{r['min_ms']}, {r['max_ms']}] ms, có mốc {r['available_n']}/{r['total_ops']}, thiếu {r['missing_n']}.")
lines+=['','Đoạn đề xuất cho bài: “Thí nghiệm bổ sung ghi nguyên nhân tại bước quyết định, với cùng TTL và tải mục tiêu. Thông lượng phản hồi được báo cùng thông lượng cho phép, tỷ lệ cho phép trên toàn lịch và số thao tác bị bỏ; phản hồi từ chối không được coi là cấp quyền thành công. Kết quả này giải thích các lượt mới, không suy gán nguyên nhân cho các mã lỗi gộp trong bộ dữ liệu cũ.”','', 'Giới hạn: log thêm dữ liệu vào phản hồi HTTP, có overhead; mới khởi động Hardhat; môi trường/nguồn điện không cách ly. Không coi khác biệt giữa hai đợt là tác động riêng của việc bổ sung log.','', '## Nhóm 2 — Dao động sau thu hồi','',f'Có {len(rev)}/25 lần thu hồi độc lập; 5 lượt tại mỗi offset 0,5/2/4/7/10 s. Hybrid bỏ sự kiện, polling 10 s, cache/token 12 s, probe khoảng 100 ms, theo dõi 13 s sau receipt canonical một confirmation. Hai khóa thiết bị khác nhau quan sát cùng lần thu hồi.','']
for r in revsum:lines.append(f"- Offset {r['offset_s']} s, {r['cohort']}: lần cho phép cuối trung vị {r['last_allow_median_ms']} ms; min–max {r['last_allow_min_ms']}–{r['last_allow_max_ms']} ms; mẫu có quan sát cho phép {r['last_allow_available_n']}/{r['valid_runs']} (mục tiêu 5); không thấy cho phép {r['no_allow_observed_n']}; chuyển sang từ chối {r['transition_observed_n']}; còn cho phép khi hết cửa sổ {r['still_allowing_at_end_n']}. Nguồn: revocation-summary.csv.")
lines+=['','revocation-runs.csv có một hàng/lần thu hồi, cột riêng old_token_* và refresh_*. stable_deny_ms là mẫu từ chối đầu tiên mà mọi mẫu tiếp theo đến hết cửa sổ đều từ chối. first_poll_revoked_after_confirmation_ms và first_version_applied_after_confirmation_ms tách lần đọc thấy revoked và khi invalidate hoàn thành. Bằng chứng dropped log nằm trong raw/*/samples.ndjson, event-observed/fault-evidence. Hình vector figures/revocation-repetitions.pdf hiển thị từng lượt.','', 'Đoạn đề xuất cho bài: “Khi bỏ sự kiện và giữ polling 10 giây, thời điểm thu hồi so với chu kỳ kiểm tra ảnh hưởng tới các lần chấp nhận sau xác nhận. Chúng tôi báo phân bố của năm lần thu hồi độc lập tại mỗi offset và tách nhóm token cũ với nhóm xin token mới. Giá trị muộn nhất quan sát được chỉ mô tả cửa sổ thử nghiệm, không phải giới hạn bảo đảm.”','', '## Nhóm 3 — Khởi động lại và đổi khóa ký','',f'Có {len(keys)}/4 ca độc lập; token/cache 120 s cho phép giữ token chưa hết hạn qua can thiệp, giấy phép và membership còn hiệu lực. B và D khởi động lại tiến trình con thật; fingerprint là SHA-256 JWK thumbprint công khai. Không có grace period chấp nhận khóa cũ.','']
for r in keys:lines.append(f"- Ca {r['case']}: restart={r['restarted']}, đổi khóa={r['key_changed']}, checkpoint đọc khớp={r['checkpoint_read_matches_saved']}; token cũ expected/observed={r['expected_old_accepted']}/{r['observed_old_accepted']}; token mới={r['new_control_accepted']}; còn hạn={r['old_remaining_ms']} ms; bước/lý do={r['old_rejection_stage']}/{r['old_rejection_cause']}. Nguồn keys-cases.csv; raw key-result chứa checkpoint trước/sau và fingerprint.")
lines+=['','Đoạn đề xuất cho bài: “Kiểm thử tách riêng vòng đời tiến trình và khóa ký bằng bốn ca đối chứng. Kết quả đọc lại checkpoint được đánh giá độc lập với khả năng xác minh token cũ; token mới là đối chứng dịch vụ sẵn sàng. Cơ chế thử giữ khóa qua IPC hoặc thay riêng thuộc tính khóa trong cùng verifier, không yêu cầu khởi động lại để đại diện cho đổi khóa.”','', 'Giới hạn: injection khóa chỉ trong harness nghiên cứu; runtime gốc tạo khóa mới mỗi instance và chưa có API lưu/đổi khóa vận hành. Kết quả B/C chứng minh hành vi khi kiểm soát khóa, không khẳng định có triển khai quản lý khóa bền vững. Khóa riêng và token đầy đủ không ghi ra log/disk.','', '## Kiểm tra toàn vẹn và lỗi','',json.dumps(result,ensure_ascii=False,indent=2),'', 'Manifest giữ mọi attempt, trạng thái, seed/config, lý do chạy bù. Smoke không nằm trong bảng chính. Bảng *-paper.csv dùng dấu phẩy thập phân, dấu chấm phẩy phân cột; các bảng còn lại giữ độ chính xác máy đọc.']
questions={'## Nhóm 1 — Nguyên nhân từ chối ở tải cao':'Câu hỏi: Với cùng tải và TTL, các quyết định từ chối mới xảy ra tại bước nào; thông lượng phản hồi khác thông lượng cho phép bao nhiêu?', '## Nhóm 2 — Dao động sau thu hồi':'Câu hỏi: Thời điểm thu hồi trong chu kỳ polling làm lần cho phép cuối dao động thế nào giữa năm lần lặp và hai cách dùng token?', '## Nhóm 3 — Khởi động lại và đổi khóa ký':'Câu hỏi: Khởi động lại tiến trình hay thay khóa ký quyết định khả năng dùng token cũ, khi checkpoint và quyền đều được kiểm soát?'}
for heading,question in questions.items():
 at=lines.index(heading);lines[at+1:at+1]=['',question]
hp=[r for r in paired if r['left']=='DIRECT_ONCHAIN' and r['right']=='HYBRID']
if hp:
 lines+=['','## So sánh ghép cặp theo seed','',f"Direct On-chain trừ Hybrid, {len(hp)} cặp seed: chênh lệch phản hồi/s trung bình {avg([r['response_ops_s_difference'] for r in hp]):.3f}; chênh lệch cho phép/s trung bình {avg([r['allow_ops_s_difference'] for r in hp]):.3f}. Đây là trung bình không trọng số của chênh lệch từng cặp, không phải so sánh các request độc lập. Nguồn: paired-seeds.csv, response_ops_s_difference/allow_ops_s_difference; mẫu số từ chối và các chênh lệch trung vị thời hạn còn lại được giữ theo từng seed."]
(root/'KET_QUA_CHO_BAI_BAO.md').write_text('\n'.join(lines),encoding='utf-8')
if m.get('telemetryCorrection'):
 with (root/'KET_QUA_CHO_BAI_BAO.md').open('a',encoding='utf-8') as f:f.write('\n\n## Sửa telemetry và giữ dữ liệu trước sửa\n\nLượt HTTP đầu ghi nhầm tên mốc trước ký thành mốc phát, kể cả một số SOURCE_STALE chưa phát token. Toàn bộ HTTP trước sửa được giữ ở raw/first-pass-*, loại khỏi tổng hợp chính theo EXCLUDED_TELEMETRY_V1, và cả 20 lượt được đo lại với mốc phát chỉ ghi sau ký thành công. Không đổi TTL hay thứ tự quyết định. Các nhóm thu hồi/khóa có đủ dữ liệu và không dùng mốc phát HTTP nên được tái sử dụng, giữ sourceHashes và originCampaign từng lượt. Patch trước sửa ở scripts/telemetry-v1.patch; patch cuối ở scripts/source.patch. Lỗi HTTP_429 ban đầu xảy ra ở đăng nhập, không có mẫu đo; runner bổ sung chờ 65 giây trước chạy bù.\n')
print(json.dumps(result,ensure_ascii=False))
if result['failed_checks']:sys.exit(2)
