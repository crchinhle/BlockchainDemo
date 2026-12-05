import collections
import csv
import datetime
import importlib.util
import json
import random
import re
import statistics
import sys
from pathlib import Path

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location('review6', Path(__file__).with_name('analyze-review6.py'))
r6 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r6)
METRICS = ['goodput','responses_per_s','p50_latency_ms','p95_latency_ms','mean_latency_s','deny_per_sent','drop_per_scheduled','rpc_per_sent','age_allow_p95','alloc_after_deadline_share']
FIELDS = ['run','block','position','label','condition','rate','tokenMs','cacheMs','concurrency','licenses','attempt','valid','validation_reason','retry_of','selected','scheduled','sent','allowed','denied','errors','timeouts','dropped','goodput','responses_per_s','p50_latency_ms','p95_latency_ms','mean_latency_s','deny_per_sent','drop_per_scheduled','rpc_per_sent','deny_causes','age_allow_p50','age_allow_p95','ceff_bound_share','little_L','G_model','external_load','idle_cpu_mean','fixture_prep_ms','sign_to_check_p50','sign_to_check_p95','sign_to_check_max','life_p50','life_p05','expired_life_p50','expired_sign_to_check_p50','alloc_after_deadline_share','dec_minus_deadline_p50','dec_minus_deadline_p95','dec_minus_deadline_max','check_to_dec_p50','check_to_dec_p95','check_to_dec_max']
NUMERIC = FIELDS[FIELDS.index('scheduled'):FIELDS.index('external_load')] + FIELDS[FIELDS.index('sign_to_check_p50'):]
NUMERIC = [x for x in NUMERIC if x != 'deny_causes']

def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)

def diff(a, b, x, y):
    return a[x] - b[y] if number(a.get(x)) and number(b.get(y)) else None

def extra(folder):
    values = collections.defaultdict(list)
    alloc_known = 0
    alloc_after = 0
    for path in sorted(folder.glob('*.ndjson')):
        for line in path.read_text(encoding='utf-8').splitlines():
            if not line.strip(): continue
            s = json.loads(line)
            if s.get('type') != 'sample': continue
            trace = s.get('trace') or {}; issue = trace.get('issue') or {}; verify = trace.get('verify') or {}
            sign = diff(verify, issue, 'tokenCheckedAtMs', 'tokenIssuedAtMs')
            life = diff(issue, issue, 'tokenDeadlineMs', 'tokenIssuedAtMs')
            if sign is not None: values['sign_to_check'].append(sign)
            if life is not None: values['life'].append(life)
            if s.get('decision') == 'DENY' and verify.get('cause') == 'TOKEN_EXPIRED':
                if sign is not None: values['expired_sign_to_check'].append(sign)
                if life is not None: values['expired_life'].append(life)
            if s.get('decision') == 'ALLOW':
                delta = diff(verify, verify, 'decisionAtMs', 'tokenDeadlineMs')
                if delta is not None:
                    alloc_known += 1
                    if delta >= 0:
                        alloc_after += 1; values['dec_minus_deadline'].append(delta)
                else: values['missing_allow_deadline'].append(1)
                check = diff(verify, verify, 'decisionAtMs', 'tokenCheckedAtMs')
                if check is not None: values['check_to_dec'].append(check)
    out = {}
    for name in ('sign_to_check','dec_minus_deadline','check_to_dec'):
        for suffix, p in [('p50',.5),('p95',.95)]: out[name+'_'+suffix] = r6.quantile(values[name],p)
        out[name+'_max'] = max(values[name],default=None)
    for name,p in [('life_p50',.5),('life_p05',.05),('expired_life_p50',.5),('expired_sign_to_check_p50',.5)]:
        out[name] = r6.quantile(values[name.rsplit('_',1)[0]],p)
    out['alloc_after_deadline_share'] = alloc_after / alloc_known if alloc_known and not values['missing_allow_deadline'] else None
    return out

def comparisons(phase):
    if phase == 'e12':
        return [(f'{a}-{b}',[(a,1),(b,-1)]) for a,b in [('H5','H1'),('PG5','PG1'),('H1','TT'),('H5','TT'),('PG1','PG'),('PG5','PG'),('PG','TT'),('PG1','H1'),('PG5','H5')]] + [('(H5-H1)-(PG5-PG1)', [('H5',1),('H1',-1),('PG5',-1),('PG1',1)])]
    if phase in ('e13','e13b'):
        items = [(f'{a}@{t}-{b}@{t}',[(f'{a}@{t}',1),(f'{b}@{t}',-1)]) for t in (800,3000) for a,b in [('H5','H1'),('H5','TT'),('H1','TT')]]
        return items + [(f'{x}@3000-{x}@800',[(f'{x}@3000',1),(f'{x}@800',-1)]) for x in ('H1','H5','TT')] + [('(H5-H1)@3000-(H5-H1)@800',[('H5@3000',1),('H1@3000',-1),('H5@800',-1),('H1@800',1)])]
    if phase == 'e14':
        return [(f'{a}-N{n}-{b}-N{n}',[(f'{a}-N{n}',1),(f'{b}-N{n}',-1)]) for n in (32,64,128) for a,b in [('H5','H1'),('H5','TT')]] + [(f'{x}-N{n}-{x}-N64',[(f'{x}-N{n}',1),(f'{x}-N64',-1)]) for x in ('H1','H5','TT') for n in (128,32)]
    return [(f'{a}@L{n}-{b}@L{n}',[(f'{a}@L{n}',1),(f'{b}@L{n}',-1)]) for n in (10,100) for a,b in [('H5','H1'),('H5','TT')]] + [(f'{x}@L100-{x}@L10',[(f'{x}@L100',1),(f'{x}@L10',-1)]) for x in ('H1','H5','TT')] + [('(H5-H1)@L100-(H5-H1)@L10',[('H5@L100',1),('H1@L100',-1),('H5@L10',-1),('H1@L10',1)])]

def main(phase, root):
    attempts=[]
    for folder in sorted((root/'raw').glob('*-attempt*')):
        match = re.fullmatch(r'(.+)-attempt(\d+)',folder.name)
        if not folder.is_dir() or not match or not (folder/'result.json').is_file(): continue
        result = r6.read_json(folder/'result.json'); u = result.get('u') or {}
        if u.get('phase') != phase: continue
        attempts.append((u.get('id',match[1]),int(match[2]),folder,result))
    attempts.sort(key=lambda a:(a[0],a[1]))
    chosen={}
    for unit,attempt,folder,result in attempts:
        if (result.get('validation') or {}).get('valid') is True: chosen[unit]=attempt
    rows=[]
    for unit,attempt,folder,result in attempts:
        u=result['u']; config=u.get('config') or {}; validation=result.get('validation') or {}
        idle=r6.read_json(folder/'idle-cpu.json') if (folder/'idle-cpu.json').exists() else {}
        checks=idle.get('checks') or []; idle_mean=(checks[-1].get('meanPct') if checks else (result.get('idleCpu') or {}).get('meanPct'))
        row=dict(run=unit,block=u.get('block'),position=u.get('position'),label=u.get('label'),condition=u.get('condition'),attempt=attempt,valid=validation.get('valid') is True,validation_reason=validation.get('reason'),retry_of=result.get('retryOf'),selected=chosen.get(unit)==attempt,external_load=result.get('externalLoad',idle.get('externalLoad')),idle_cpu_mean=idle_mean,fixture_prep_ms=result.get('fixturePrepMs'))
        row.update({k:config.get(k) for k in ('rate','tokenMs','cacheMs','concurrency','licenses')})
        try:
            data,_=r6.run_data(folder,result,phase)
            for k in NUMERIC:
                if k in data: row[k]=data[k]
            for target,source in [('allowed','allow'),('denied','deny'),('errors','error'),('timeouts','timeout'),('deny_causes','deny_causes')]: row[target]=data[source]
        except (ValueError,KeyError,TypeError,ZeroDivisionError, json.JSONDecodeError, OSError):
            if row['selected']: raise
            # Retain measurable counts from incomplete attempts without inventing elapsed time.
            samples=[]
            for path in sorted(folder.glob('*.ndjson')):
                for line in path.read_text(encoding='utf-8').splitlines():
                    try:
                        sample=json.loads(line)
                        if sample.get('type') == 'sample': samples.append(sample)
                    except (ValueError,AttributeError):
                        continue
            if samples:
                counts=collections.Counter(s.get('decision') for s in samples)
                sent=len(samples)-counts['DROPPED']
                row.update(scheduled=len(samples),sent=sent,allowed=counts['ALLOW'],denied=counts['DENY'],errors=counts['ERROR'],timeouts=counts['TIMEOUT'],dropped=counts['DROPPED'],deny_per_sent=r6.ratio(counts['DENY'],sent),drop_per_scheduled=r6.ratio(counts['DROPPED'],len(samples)))
        try: row.update(extra(folder))
        except (ValueError,TypeError,KeyError,OSError):
            if row['selected']: raise
        rows.append(row)
    selected=[r for r in rows if r['selected']]
    groups=collections.defaultdict(list); blocks=collections.defaultdict(dict); causes=collections.Counter()
    for row in selected:
        groups[(row['rate'],row['condition'])].append(row)
        key=(row['rate'],row['block'])
        if row['condition'] in blocks[key]: raise ValueError('Duplicate selected condition in block')
        blocks[key][row['condition']]=row
        for cause,count in json.loads(row.get('deny_causes','{}')).items(): causes[(row['rate'],row['condition'],cause)]+=count
    summary=[]
    for (rate,condition),items in sorted(groups.items(),key=lambda x:str(x[0])):
        row=dict(rate=rate,condition=condition,n=len(items))
        for metric in NUMERIC:
            vals=[r[metric] for r in items if number(r.get(metric))]; row[metric]=statistics.median(vals) if vals else None
        summary.append(row)
    paired=[]
    for rate in sorted({r['rate'] for r in selected},key=str):
        for name,terms in comparisons(phase):
            for metric in METRICS:
                diffs=[]
                for (block_rate,block),data in sorted(blocks.items(),key=lambda x:str(x[0])):
                    if block_rate == rate and all(cond in data and number(data[cond].get(metric)) for cond,_ in terms): diffs.append(sum(data[cond][metric]*coefficient for cond,coefficient in terms))
                rng=random.Random(20261218)
                boot=[statistics.mean(rng.choices(diffs,k=len(diffs))) for _ in range(10000)] if diffs else []
                paired.append(dict(rate=rate,pair=name,metric=metric,mean=statistics.mean(diffs) if diffs else None,median=statistics.median(diffs) if diffs else None,ci95_low=r6.quantile(boot,.025),ci95_high=r6.quantile(boot,.975),n_blocks=len(diffs),n_pos=sum(x>0 for x in diffs),n_neg=sum(x<0 for x in diffs)))
    out=root/'analysis'/phase
    try: out.mkdir(parents=True,exist_ok=False)
    except FileExistsError:
        base=out/('run-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')); out=base; i=1
        while True:
            try: out.mkdir(); break
            except FileExistsError: out=base.with_name(base.name+'-'+str(i)); i+=1
    r6.write_csv(out/'per-run.csv',FIELDS,rows)
    r6.write_csv(out/'summary.csv',['rate','condition','n']+NUMERIC,summary)
    r6.write_csv(out/'paired.csv',['rate','pair','metric','mean','median','ci95_low','ci95_high','n_blocks','n_pos','n_neg'],paired)
    r6.write_csv(out/'denials.csv',['rate','condition','cause','count'],[dict(rate=k[0],condition=k[1],cause=k[2],count=v) for k,v in sorted(causes.items(),key=lambda x:str(x[0]))])
    external='\n'.join(f"- {r['run']} attempt {r['attempt']}: {r['idle_cpu_mean']}" for r in rows if r['external_load']) or '- Không có.'
    failures='\n'.join(f"- {r['run']} attempt {r['attempt']}: {r['validation_reason']}" for r in rows if not r['valid']) or '- Không có.'
    definitions='\n'.join('- `'+x+'`: '+description for x,description in [
        ('run, block, position, label, condition','định danh và thiết kế lượt'),('rate, tokenMs, cacheMs, concurrency, licenses','cấu hình lượt'),('attempt, valid, validation_reason, retry_of, selected','thử lại, xác thực và lựa chọn attempt hợp lệ mới nhất'),('scheduled, sent, allowed, denied, errors, timeouts, dropped','đếm mẫu; sent không gồm dropped'),('goodput, responses_per_s','ALLOW và phản hồi chia elapsed giây (kể cả drain)'),('p50_latency_ms, p95_latency_ms, mean_latency_s','phân vị và trung bình độ trễ phản hồi; timeout bị kiểm duyệt'),('deny_per_sent, drop_per_scheduled, rpc_per_sent','tỷ lệ theo mẫu gửi hoặc lịch; RPC trống nếu thiếu metrics'),('deny_causes','JSON đếm nguyên nhân từ chối'),('age_allow_p50, age_allow_p95','decisionAtMs trừ snapshotObservedAtMs của ALLOW'),('ceff_bound_share','tỷ lệ token đã phát có deadline trong 1 ms của snapshot + cacheMs'),('little_L, G_model','sent/elapsed × mean_latency_s; min(rate, concurrency/mean_latency_s) × (1−deny/sent)'),('external_load, idle_cpu_mean, fixture_prep_ms','cờ tải ngoài, CPU lần kiểm cuối (%), thời gian chuẩn bị fixture (ms)'),('sign_to_check_p50, sign_to_check_p95, sign_to_check_max','verify.tokenCheckedAtMs − issue.tokenIssuedAtMs (ms)'),('life_p50, life_p05','issue.tokenDeadlineMs − issue.tokenIssuedAtMs (ms)'),('expired_life_p50, expired_sign_to_check_p50','trung vị life và sign_to_check với DENY có verify.cause TOKEN_EXPIRED'),('alloc_after_deadline_share','tỷ lệ ALLOW có decisionAtMs ≥ tokenDeadlineMs; trống khi thiếu deadline'),('dec_minus_deadline_p50, dec_minus_deadline_p95, dec_minus_deadline_max','decisionAtMs − tokenDeadlineMs (ms) của ALLOW sau hạn'),('check_to_dec_p50, check_to_dec_p95, check_to_dec_max','decisionAtMs − tokenCheckedAtMs (ms) của ALLOW'),('summary n','số lượt selected; các số là trung vị theo rate và condition'),('paired pair, metric, mean, median, ci95_low, ci95_high, n_blocks, n_pos, n_neg','hiệu cùng khối; KTC percentile của trung bình qua 10000 lần bootstrap khối; n_pos/n_neg là số hiệu dương/âm'),('denials cause, count','nguyên nhân và số DENY trong các lượt selected')])
    (out/'README-analysis.md').write_text(f'# Phân tích {phase}\n\nTổng attempt: {len(rows)}; hợp lệ: {sum(r["valid"] for r in rows)}; lỗi: {sum(not r["valid"] for r in rows)}; selected: {len(selected)}. Phân vị nội suy tuyến tính; dữ liệu thiếu để trống. Không loại lượt theo hiệu năng.\n\n{definitions}\n\n## Tải ngoài\n{external}\n\n## Lượt lỗi\n{failures}\n',encoding='utf-8')
    print(out)

if __name__=='__main__':
    try:
        if len(sys.argv)!=3 or sys.argv[1] not in ('e12','e13','e13b','e14','e16'): raise ValueError('Usage: analyze-review7.py <e12|e13|e13b|e14|e16> <campaignDir>')
        main(sys.argv[1],Path(sys.argv[2]))
    except (ValueError,OSError,KeyError,TypeError) as exc:
        print(f'ERROR: {exc}',file=sys.stderr); sys.exit(1)
