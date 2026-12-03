"""Package only observed evidence; refuse overwrite and verify extraction."""
import collections,csv,datetime,hashlib,json,pathlib,re,shutil,subprocess,sys,tempfile,zipfile
repo=pathlib.Path(__file__).resolve().parents[3];root=pathlib.Path(sys.argv[1]).resolve()
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
validation=json.loads((root/'analysis/validation-report.json').read_text());manifest=json.loads((root/'manifest.json').read_text());source=json.loads((root/'source-provenance.json').read_text())
def csvrows(name):
    with (root/'analysis'/name).open(encoding='utf-8',newline='') as f:return list(csv.DictReader(f))
e03=csvrows('e03-per-run.csv');e02=csvrows('e02-per-run.csv');censored=csvrows('censored-observations.csv')
audit=next(p for p in root.glob('audit-e01-*') if (p/'reproduction-checks.json').exists());a=json.loads((audit/'reproduction-checks.json').read_text())
deadline=json.loads((root/'deadline/raw/boundary-tests.json').read_text())['rows']
stateful=[json.loads(line) for line in (root/'invariants/raw/stateful.ndjson').read_text().splitlines()]
state_end=stateful[-1]
ui=json.loads((root/'checks/ui-e2e-result.json').read_text(encoding='utf-8-sig'))
acceptance='COMPLETE' if validation['status']=='COMPLETE' and ui['exitCode']==0 else 'PARTIAL'
def number(x):return f'{float(x):.3f}' if x not in ['',None] else 'NA'
def table(rows,cols):return '| '+' | '.join(cols)+' |\n| '+' | '.join(['---']*len(cols))+' |\n'+'\n'.join('| '+' | '.join(str(r.get(c,'NA')) for c in cols)+' |' for r in rows)
import statistics
comparison=[]
for rate in [50,100]:
 for label in ['A','B','C']:
  rr=[r for r in e03 if r['rate']==str(rate) and r['label']==label]
  comparison.append({'Tải':rate,'Cấu hình':label,'n':len(rr),**{name:number(statistics.median(float(r[key]) for r in rr if r[key])) if rr else 'NA' for name,key in [('Goodput','goodput'),('P95 ms','p95_ms'),('RPC','rpc_calls_observed'),('Cache hits','cache_hits_observed'),('Reject/sent','rejected_sent'),('Drop/scheduled','dropped_scheduled')]}})
summary=[{k:number(v) if isinstance(v,float) else v for k,v in s.items()} for s in validation['summaries']]
pilot_inventory=[]
for phase in ['smoke-v1','pilot-v1','pilot','pilot-revocation']:
 for f in (root/phase/'raw').glob('*/result.json'):
  r=json.loads(f.read_text());pilot_inventory.append({'phase':phase,'run':r['u']['id'],'valid':r['validation']['valid'],'reason':r['validation'].get('reason'),'raw':f.parent.relative_to(root).as_posix()})
(root/'analysis/pilot-inventory.json').write_text(json.dumps(pilot_inventory,indent=2),encoding='utf-8')
e02summary=[]
for rate in [50,100]:
 for cache in [1000,5000]:
  for mode in ['delivered','missed']:
   rr=[r for r in e02 if r['rate']==str(rate) and r['cache_ms']==str(cache) and r['event_mode']==mode]
   cc=[r for r in censored if r['rate']==str(rate) and r['cache_ms']==str(cache) and r['event_mode']==mode]
   e02summary.append({'Tải':rate,'C ms':cache,'Event':mode,'n':len(rr),'Goodput trước':number(statistics.median(float(r['goodput_before']) for r in rr)) if rr else 'NA','Goodput sau':number(statistics.median(float(r['goodput_after']) for r in rr)) if rr else 'NA','Không thấy ALLOW sau xác nhận':sum(r['status']=='no_allow_observed' for r in cc),'Right censored':sum(r['status']=='right_censored' for r in cc)})
windows=[]
for rate in [50,100]:
 for cache in [1000,5000]:
  for mode in ['delivered','missed']:
   for cohort in ['old-token','refresh']:
    ss=[r for r in censored if r['rate']==str(rate) and r['cache_ms']==str(cache) and r['event_mode']==mode and r['cohort']==cohort]
    values=[float(r['last_observed_allow_ms']) for r in ss if r['last_observed_allow_ms']]
    denies=[float(r['first_observed_deny_ms']) for r in ss if r['first_observed_deny_ms']]
    windows.append({'Tải':rate,'C ms':cache,'Event':mode,'Cohort':cohort,'n':len(ss),'Có ALLOW':len(values),'Last allow median ms':number(statistics.median(values)) if values else 'NA','First deny median ms':number(statistics.median(denies)) if denies else 'NA'})
interpretations=[]
for s in validation['summaries']:
 if not s['pairs']:continue
 direction='CI trung bình nằm hoàn toàn trên 0' if s['mean_ci_low'] is not None and s['mean_ci_low']>0 else 'CI trung bình nằm hoàn toàn dưới 0' if s['mean_ci_high'] is not None and s['mean_ci_high']<0 else 'CI trung bình bao gồm 0 hoặc chưa xác định'
 os=[x for x in validation['order'] if x['rate']==s['rate'] and x['mean_difference'] is not None]
 ordertext='Hiệu trung bình đổi dấu giữa AB và BA.' if len(os)==2 and os[0]['mean_difference']*os[1]['mean_difference']<0 else 'Chưa thấy đổi dấu hiệu trung bình giữa hai nhóm thứ tự; điều này không chứng minh không có tác động thứ tự.'
 interpretations.append(f"Tải {s['rate']}: {s['pairs']} khối, hiệu trung bình B−A={s['mean_difference']:.3f}, trung vị={s['median_difference']:.3f} thao tác/s; CI 95% trung bình [{number(s['mean_ci_low'])}, {number(s['mean_ci_high'])}]. {direction}. {ordertext}")
if len(e03)==72:
 for label,baseline in [('A',a['primary_medians']['C1']),('B',a['primary_medians']['C5'])]:
  current=statistics.median(float(r['goodput']) for r in e03 if r['rate']=='100' and r['label']==label)
  interpretations.append(f"Đối chiếu mô tả với E01 ở tải 100: {label} trung vị mới {current:.3f}, E01 {baseline:.3f}, chênh {current-baseline:+.3f} thao tác/s. Hai profile khác thời lượng/warm-up và instrumentation, không coi chênh này là hiệu ứng nhân quả.")
report=f'''# Báo cáo kiểm toán và thực nghiệm EmuKey

Trạng thái dữ liệu formal: **{validation['status']}**. E03 hợp lệ {len(e03)}/72; E02 hợp lệ {len(e02)}/48. Kiểm thử đồng hồ điều khiển và mô hình trạng thái được báo cáo riêng với benchmark HTTP.

Trạng thái nghiệm thu tổng thể: **{acceptance}**. UI E2E sau formal trả exit code {ui['exitCode']}. Hai lần thử gặp INVALID_POLICY ở bước issue: runner-v2 đặt expiry theo đồng hồ host cộng 630 giây, trong khi timestamp chain đã tiến xa hơn. Xem checks/ui-e2e-attempt2.log và checks/ui-chain-clock.json. Lần đầu còn làm finalizer dừng do PowerShell coi stderr là exception; phân tích đã hoàn tất, đóng gói được tiếp tục riêng. Không reset chain hoặc sửa runtime sau formal để che lỗi này. UI E2E chưa đạt; không diễn giải trạng thái COMPLETE của dữ liệu thành mọi kiểm tra đều đạt.

Build, typecheck và lint backend/frontend đã đạt (frontend có cảnh báo kích thước chunk); domain 5, protocol-v2 27, faults-v2 7 và 5 nhóm kiểm thử analyzer đạt. Ledger trước formal nằm ở checks/verification-ledger.json; kết quả UI sau formal nằm riêng ở checks/ui-e2e-result.json.

## 1. Mục tiêu

Kiểm tra khả năng tái lập E01, hiệu goodput B−A khi cân bằng thứ tự, thu hồi dưới tải, thời điểm thực thi deadline và tính nhất quán trạng thái giấy phép. H0: không có khác biệt goodput có hệ thống giữa A và B; H1 hai phía. Không đặt mục tiêu chứng minh Hybrid ưu việt. Kế hoạch đóng băng nằm trong manifest.json và experiment-plan.json của từng thí nghiệm.

## 2. Môi trường

Windows {source['environment']['release']}; CPU {source['environment']['cpu']['model']}; {source['environment']['logicalCpus']} logical CPUs; RAM {source['environment']['totalMemory']} bytes; Node {source['environment']['node']}; pnpm 11.25.0; Python 3.13.9; Docker 29.8.1; Hardhat 3.15.0; Solidity WASM 0.8.34+commit.80d5c536. Chỉ chain 31337. Instance {source['hardhat']['instanceId']}. Commit nền `{source['commit']}` cộng source hashes và patch; không phải checkout sạch.

Các bản ghi environment.json trước mỗi lượt chứa nguồn điện, tần số CPU do WMI cung cấp, RAM và tiến trình nền. Nhiệt độ: NOT_AVAILABLE. Nguồn ban đầu AC, pin 100%, power plan Balanced; không suy ra ổn định nhiệt từ warm-up. API, generator, chain, PostgreSQL, Redis cùng máy. CPU/RSS mẫu liên tục chỉ bao phủ API và generator; không phải tổng chi phí hệ thống. Power request tạm thời ngăn sleep trong supervisor; không thay đổi power plan lâu dài. Công việc biên dịch và sửa runtime hoàn tất trước formal; không có resource isolation với tiến trình người dùng/OS/agent.

## 3. Phương pháp

E03: 10 giấy phép mới/lượt, hot-set 80/20, tải mục tiêu 50/100 thao tác/s, concurrency 64, warm-up 15s, đo 120s, timeout 10s **mỗi HTTP exchange**. Một thao tác gồm challenge, ký proof, issue, challenge, ký proof và verify; không phải một HTTP request đơn. Tất cả kết quả DENY/ERROR/TIMEOUT/DROPPED được giữ.

A: Hybrid C=F=1000ms; B: Hybrid C=F=5000ms; C: Direct không tái sử dụng cache, freshness 5000ms. T=800ms cho cả ba. Không cô lập riêng cache TTL khỏi freshness. Mỗi mức tải có 12 khối; sáu hoán vị ABC lặp hai lần và được xáo bằng seed 20261114; 6 AB và 6 BA. Seed và lịch chọn giấy phép giữ nguyên trong khối. Mỗi khối là một quan sát độc lập cho bootstrap 10.000 lần, không dùng từng request làm lần lặp.

Goodput = ALLOW / elapsedMs từ bắt đầu lịch đo đến end record; response throughput dùng mọi phản hồi nhận được trong cùng mẫu số. elapsedMs gồm drain và lần lấy telemetry cuối, E02 còn chờ probe kết thúc; không gọi mẫu số này là thời lượng scheduling thuần. Percentile nearest-rank trên phản hồi; timeout giữ riêng. P99 dưới 10.000 mẫu chỉ mô tả. RPC/cache là số quan sát từ metrics của thao tác hoàn tất, không bao gồm tất cả lưu lượng đồng bộ hay thao tác timeout thiếu metrics. Cache hits là số lookup hit cộng dồn trong thao tác, không được gọi là tỷ lệ hit nếu thiếu mẫu số lookup.

E02: 6 lần độc lập mỗi tổ hợp tải × cache × event, mỗi lượt 60s HTTP nền, polling 10s; mỗi cặp khối có thứ tự đảo để cân bằng precedence. Thu hồi dự kiến tại 10s nhưng chờ cả hai thiết bị đã ALLOW; mọi lần chuẩn bị thất bại và độ trễ submit được lưu. Hợp đồng có hai thiết bị cho giấy phép được thu hồi; chín giấy phép khác tạo nền. Token cũ được giữ nguyên sau xác nhận; cohort refresh tiếp tục issue/verify. Không invalidate từ đường revoke trong delivered/missed: chỉ monitor event hoặc poll tiến hành invalidate. Cửa sổ tối thiểu được xác minh bằng mẫu probe bắt đầu ít nhất 13s sau reference.

Đồng hồ UTC giữa tiến trình dùng chung system clock của cùng Windows host; duration dùng monotonic trong từng tiến trình. Không trừ các performance.now() của hai tiến trình. Chưa đo được cận skew, NTP adjustment hoặc độ phân giải hệ điều hành; mốc gần nhau không đủ chứng minh cận epsilon. Pre/post E02 phân loại theo start/end UTC, loại request cắt ngang reference khỏi hai nhóm mô tả nhưng vẫn giữ trong tổng lượt.

Loại khỏi ước lượng chính chỉ khi sai source/chain/config, checksum/schedule sai, thiếu traces, gián đoạn >60s hoặc thiếu precondition/horizon/event-poll evidence. Không loại vì hiệu năng thấp. Inventory giữ mọi attempt. Pilot không vào bảng formal. Các kế hoạch và source không đổi giữa formal; resume từ chối chain instance hoặc source khác.

## 4. Kết quả E01 Audit

VERIFIED: SHA-256 ZIP `{a['zip_sha256']}`; {sum(x['matches'] for x in a['files'])}/{len(a['files'])} checksum con; {sum(x['matches'] for x in a['reproduction'])}/{len(a['reproduction'])} đầu ra offline trùng byte. Đếm từ raw: 135 Hybrid, 45 Direct, 90 thu hồi. Manifest E01 giữ thêm 9 lượt HTTP formal INVALID và 5 smoke hợp lệ; không bỏ các lượt lỗi khỏi inventory.

Trung vị goodput C1={a['primary_medians']['C1']:.6f}; C5={a['primary_medians']['C5']:.6f}; trung vị hiệu ghép cặp={a['primary_medians']['paired_difference']:.6f} thao tác/s. Khớp số làm tròn 30,95; 41,07; 9,87. Cả năm cặp AB: thứ tự và cấu hình bị nhiễu.

Hai full SHA local được đối chiếu: fc847f316e469398f3946d445f462e5e2045c512 (base E01) và 93ce89672725770117576e03080920200b88fc3b (commit lưu E01 sau đó). Không tự nhận đây là hai commit trong nhật ký phản biện chưa được cung cấp. Contract không đổi; protocol thêm trace và lấy checkedAt trước đoạn ghi trace, nên không coi timing hoàn toàn đồng nhất từng mili giây. HTTP/generator/instrumentation và script phân tích có thay đổi; diff đầy đủ được đóng gói. Snapshot protocol/HTTP/generator trong E01 khớp commit sau khi chuẩn hóa CRLF/LF; hash byte thô có thể khác do line endings. Manifest HTTP lịch sử appCommit=null do fingerprint ghi đè; commit ở manifest chiến dịch chỉ là base commit với thay đổi chưa commit. sourceCommit=8357c8c1ca7af68ff36bd5bc87641702d6679f27 là provenance upstream MCP_API được nhập từ ZIP, không phải revision runtime; Git history upstream không có local. Đây là hạn chế provenance, không được chữa bằng cách viết lại raw.

Biên dịch WASM được pin tạo lại creation bytecode và runtime template chính xác; live runtime khớp artifact sau kiểm tra immutable administrator và maximumDevices=1000. Lần thử native compiler cùng nhãn version khác metadata trailer được giữ là MISMATCH; không âm thầm bỏ. UNVERIFIABLE: danh tính toàn bộ tiến trình lịch sử chỉ từ commit/bytecode; không suy từ bytecode rằng API/worker/generator giống nhau.

## 5. Kết quả E03

Các ô là trung vị theo lượt; số đếm RPC/cache cũng là trung vị theo lượt.

{table(comparison,['Tải','Cấu hình','n','Goodput','P95 ms','RPC','Cache hits','Reject/sent','Drop/scheduled'])}

{table(summary,['rate','pairs','mean_difference','median_difference','mean_ci_low','mean_ci_high','median_ci_low','median_ci_high','positive','negative'])}

Ảnh hưởng thứ tự có trong order-effect.csv; hiệu từng khối có trong paired-analysis.csv và paired-50.png/paired-100.png khi có dữ liệu. associations.csv báo cáo tương quan mô tả theo cấu hình và tải, không diễn giải thành nhân quả. CI rộng hoặc đổi dấu theo thứ tự phải được giữ; không gọi tải mục tiêu là throughput thực tế.

## 6. Kết quả E02

{table(e02summary,['Tải','C ms','Event','n','Goodput trước','Goodput sau','Không thấy ALLOW sau xác nhận','Right censored'])}

{table(windows,['Tải','C ms','Event','Cohort','n','Có ALLOW','Last allow median ms','First deny median ms'])}

Last-allow median chỉ tính trên cohort thực sự có mẫu ALLOW sau reference; cột Có ALLOW công bố mẫu số đó. Không gộp NA thành 0 hoặc diễn giải median điều kiện này là ước lượng đầy đủ của cửa sổ thu hồi. Hình revocation-last-allow.png bỏ trống các observation không thấy ALLOW và ghi rõ số lượng trên tiêu đề.

Hai cột censoring đếm cohort, không phải số lần thu hồi độc lập. censored-observations.csv giữ last observed allow=null khi không quan sát được ALLOW từ probe bắt đầu sau reference; không thay bằng 0. Bảng còn tách số ALLOW hoàn tất sau reference, số bắt đầu sau reference và số in-flight cắt ngang reference. Last allow và first deny là giới hạn từ lịch lấy mẫu, không phải thời điểm mất quyền chính xác. Goodput toàn bộ gồm chín giấy phép không thu hồi, không dùng thay cho tỷ lệ thu hồi thành công. revocation-events.csv ghi event observed/dropped, poll started/completed và version applied; raw còn trace deadline/snapshot/request. Poll có thể phát hiện sau đường request tự làm mới snapshot; không gán toàn bộ hiệu lực thu hồi cho poll chỉ vì có bản ghi poll.

## 7. Deadline

{len(deadline)} trường hợp tại D−1/D/D+1, delay sau check 0/100/300/600ms, ba cấu hình Direct/Hybrid/Centralized-cache. {sum(r['atCheckCorrect'] for r in deadline)} đúng at-check; {sum(r['lateCompletion'] for r in deadline)} ALLOW hoàn tất tại/sau D. Deadline ký vào JWT là min(issueAnchor+T, snapshotReadStart+C, expiry); JWT exp làm tròn lên giây, kiểm tra deadline nội bộ vẫn dùng ms và từ chối tại D.

Harness dùng chữ ký JWT thật, mock proof và snapshot authority để cô lập ranh giới, đồng hồ Date.now điều khiển; không giả định setTimeout Windows chính xác 1ms. Không phải đo end-to-end client enforcement, cũng không chứng minh cận Delta/epsilon/B. Protocol hiện không kiểm tra lại D ngay trước trả kết quả. Giữ nguyên at-check semantics; không dùng số này để hứa at-decision hoặc ngăn client chạy sau D. Raw boundary-tests.json chứa expected, actual, check/decision timestamps và clock scope.

## 8. Bất biến

Stateful: 6 seed cố định, {state_end.get('operations')} thao tác, {state_end.get('assertions')} assertion, kết quả {state_end.get('state')}. Mô hình tham chiếu độc lập theo dõi owner, v/g, member set, count, expiry, revoked và replay history; so sánh năm membership snapshot sau mỗi thao tác. Bao phủ quota, duplicate, deactivate/reactivate, renew, transfer, revoke, replay và unauthorized activation. Kết quả không phải chứng minh hình thức.

Suite protocol-v2 bổ sung 27 kiểm tra và contention 10 transaction với nonce tường minh: 2 success cho 2 chỗ trống, 8 reverted và receipts reconciled. Suite faults-v2 có 7 kiểm tra đã chạy. Sequence stateful mới tuần tự; chưa có randomized scheduler đa sender với nonce độc lập. Bản DOCX local là đề xuất gốc, không chứa định nghĩa đánh số B1–B5 của bản phản biện; không tự nhận đã chứng minh mọi mệnh đề mang các nhãn đó. Mapping theo thuộc tính thực tế ở INVARIANT_FINDINGS.md.

## 9. Thảo luận

{chr(10).join(interpretations)}

E01 tái lập được phép tính nhưng chưa loại trừ tác động thứ tự. E03 dùng lượt dài hơn và instrumentation mới, nên chênh lệch với E01 phải trình bày như hai profile, không gộp chung. Deadline 800ms có thể bị tiêu hao bởi toàn chuỗi HTTP; DENY do expiry là mất availability thực, không phải mẫu cần bỏ. Việc tăng C đồng thời tăng F có thể thay đổi cả tuổi snapshot và lifetime còn lại lúc ký.

Pilot đã lộ precondition thất bại và thiếu horizon. Sửa harness chờ precondition, ghi mọi attempt, kéo E02 từ 30s lên 60s trước formal. Không thay thuật toán cấp quyền. E02 token cũ có thể hết hạn trước reference nếu submit/confirmation chậm; cần đọc oldDeadline thay vì suy diễn event path gây từ chối. Chưa chứng minh generator không là bottleneck chỉ từ CPU thấp; xem dispatch lag, saturation, drops và event-loop delay cùng nhau.

## 10. Threats to Validity

- Internal: một host dùng chung, nhiệt độ không có sensor, power plan Balanced, không tách hiệu C/F; trạng thái node tăng theo thời gian. Cân bằng AB/BA giảm nhiễu thứ tự nhưng không loại mọi drift.
- External: Hardhat automining local không đại diện mainnet, consensus, RPC từ xa hoặc triển khai sản xuất.
- Construct: đo refresh workflow nhiều HTTP exchange, không phải throughput verifier thuần hoặc token-reuse client; CPU chỉ hai process; TTL không đại diện độ tươi của RPC đối kháng.
- Conclusion: số khối nhỏ; bootstrap theo block; P99 mô tả; correlation không nhân quả; censoring và sampling resolution hạn chế cửa sổ thu hồi.
- Reproducibility: source SHA base có uncommitted patch, historical HTTP appCommit thiếu, immutable/source compiler distribution cần pin; snapshot nguồn và scripts được đóng gói. Khóa thiết bị ngẫu nhiên không được tái tạo/đóng gói.

## 11. Đối chiếu phản biện vòng 4

| Mã | Vấn đề | Bằng chứng | Trạng thái |
| --- | --- | --- | --- |
| R4-MA01 | Thứ tự | E03 kế hoạch cân bằng và paired/order tables | {'VERIFIED trong phạm vi thiết kế' if len(e03)==72 else 'PARTIAL'} |
| R4-MA02 | Provenance | ZIP/raw reproduction, commit diff, WASM bytecode, metadata lỗi | PARTIAL: process lịch sử chưa chứng minh đầy đủ |
| R4-MA03 | Deadline | 36 boundary tests, 9 late completions | VERIFIED at-check; client/bounds còn mở |
| R4-MA04 | Đóng góp học thuật | Bằng chứng kỹ thuật bổ sung | OPEN: cần đối chiếu nghiên cứu trước |

## 12. Những kết luận có thể dùng trong bài báo

**SUPPORTED:** phép tính E01 tái lập từ archive; E01 năm cặp chính đều AB; verifier thực thi deadline tại check và có thể hoàn tất muộn; model-based tests không phát hiện sai khác trong các chuỗi đã chạy. Với E03/E02, chỉ dùng các bảng có số lượt và trạng thái validation tương ứng, giới hạn trong profile local đã đo.

**CONDITIONAL:** ước lượng hiệu B−A áp dụng cho C=F và workload refresh trên host này; cửa sổ thu hồi là khoảng quan sát theo cohort và event mode, phụ thuộc lifetime còn lại, schedule và reference; tính đúng invariant chỉ bao phủ các operation sequences đã kiểm tra.

**UNSUPPORTED:** Hybrid luôn nhanh hơn Direct/PostgreSQL; ưu thế trên mainnet; cache TTL có tác động nhân quả độc lập với F; cận Delta/epsilon/B hoặc at-decision/client enforcement; chứng minh hình thức B1–B5; tính mới học thuật đã đóng.

## 13. Khuyến nghị cập nhật bài báo

Giữ số E01 đã tái tạo nhưng bổ sung cảnh báo confounding AB. Bổ sung bảng E03 cùng CI ghép cặp và hình hiệu theo block/order; nếu chưa đủ 72 lượt, ghi PARTIAL và không thay bằng smoke/pilot. Bổ sung bảng E02 cùng cohort censoring, delivered/missed và thời gian submit thực tế. Sửa cách diễn đạt deadline thành at-check, thêm bảng 36 boundary cases; không coi 3.607 late completions cũ là bằng chứng tự động về vi phạm at-check. Bổ sung provenance source hashes, compiler distribution, commit diff và appCommit=null lịch sử. Không sửa file bài báo trong chiến dịch này.
'''
(root/'FINAL_RESEARCH_REPORT.md').write_text(report,encoding='utf-8')
(root/'deadline/DEADLINE_FINDINGS.md').write_text('# Deadline\n\n36 controlled-clock cases; 36 at-check passes; 9 late ALLOW completions. Real JWT signing; mocked proof/authority. No at-decision or client bound established. See raw/boundary-tests.json and FINAL_RESEARCH_REPORT.md section 7.\n',encoding='utf-8')
(root/'invariants/INVARIANT_FINDINGS.md').write_text('# Invariants\n\n6 seeds, 300 operations, 2100 assertions: '+state_end['state']+'.\n\nChecked: cardinality <= quota; membership/count equality; duplicate idempotency; replay historical result without regrant; authorization on activation; monotonic version/generation; transfer/revoke clear effective membership; renewal/terminal revoke behavior. Exact B1–B5 numbering unavailable in local proposal. Concurrent admission separately verified by protocol-v2 regression; no multi-sender randomized race proof.\n',encoding='utf-8')
(root/'invariants/property-test-results.json').write_text(json.dumps({'scope':'contract model-based sequences, not formal proof','end':state_end,'seeds':6,'raw':'raw/stateful.ndjson'},indent=2),encoding='utf-8')
with (root/'deadline/boundary-tests.csv').open('w',encoding='utf-8',newline='') as f:
 cols=['strategy','offsetMs','postCheckDelayMs','deadline','startedAt','checkedAt','decisionAt','decision','atCheckCorrect','lateCompletion'];w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows({k:r.get(k) for k in cols} for r in deadline)
scripts=root/'analysis/scripts';scripts.mkdir(exist_ok=True)
for p in (repo/'tooling/emukey/research').glob('*final*'):
 if p.is_file():shutil.copy2(p,scripts/p.name)
for name in ['http-load.mjs','audit-e01.py','audit-source.py','audit-bytecode.mjs','Run-Final.ps1']:
 shutil.copy2(repo/'tooling/emukey/research'/name,scripts/name)
for name in ['deadline-boundary.mjs','stateful-final.mjs','analysis-final.test.py']:
 shutil.copy2(repo/'tests/emukey/research'/name,scripts/name)
snapshot=root/'source-snapshot'
for path in source['hashes']:
 p=repo/path;dest=snapshot/path;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest)
for path in ['AGENTS.md','source-manifest.json','EmuKey/backend/package.json','EmuKey/backend/pnpm-lock.yaml','EmuKey/backend/contracts/package.json','EmuKey/backend/contracts/pnpm-lock.yaml','EmuKey/frontend/package.json','EmuKey/frontend/pnpm-lock.yaml','docs/research/model-v2.md','docs/research/http-benchmark.md']:
 p=repo/path
 if p.exists():
  dest=snapshot/path;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest)
patch=subprocess.check_output(['git','diff','--','EmuKey/backend/src','tooling/emukey/research/http-load.mjs'],cwd=repo)
(snapshot/'working-tree.patch').write_bytes(patch)
readme='''# Reproduce EmuKey final validation

Do not require running API/Hardhat to reproduce tables. Python 3.13 standard library computes tables and bootstrap; matplotlib is needed only for PNG plots.

```
python analysis/scripts/analyze-final.py . reproduced-analysis
```

Compare reproduced CSV/validation-report.json with analysis/. Analyzer refuses an existing output folder. Check checksums.sha256 before analysis. E01 archived analyzer is in audit-e01-*/original/scripts/analyze-e01.py; run on a copy, since that historical analyzer overwrites derived tables. Raw files must never be edited.

Live resume from repository root (same source hashes and same Hardhat instance only):

```
powershell -NoProfile -ExecutionPolicy Bypass -File tooling/emukey/research/Run-Final.ps1 -Directory <evidence-directory>
```

Resume revalidates completed attempts, retains failures and allocates a new attempt directory. A changed source or restarted Hardhat requires a new campaign. Runtime services: existing research-local.mjs launcher; database initialization only through compose.research.yml database-initialize. Never reset volumes. No credentials are included. Existing local login is required for live reruns.

manifest.json is the immutable pre-formal plan. Final status lives in analysis/validation-report.json. Per-attempt result.json and raw NDJSON are the measurement authority. Smoke/pilot and invalid attempts remain separate. source-snapshot contains the precise runtime files, including dist, used for formal data; base Git SHA alone is insufficient.
'''
(root/'README_REPRODUCE.md').write_text(readme,encoding='utf-8')
files=[p for p in sorted(root.rglob('*')) if p.is_file() and p!=root/'checksums.sha256' and p.name not in ['campaign.lock','finalizer.log','finalizer.err.log'] and not p.name.endswith('.tmp')]
# Scan data for credential material; source literals describing fields are not secrets.
for p in files:
 if p.suffix.lower() not in ['.json','.ndjson','.log','.csv','.md']:continue
 if 'source-snapshot' in p.parts or 'scripts' in p.parts:continue
 text=p.read_text(encoding='utf-8',errors='replace')
 if re.search(r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+',text) or re.search(r'"(?:privateKey|password|token)"\s*:\s*"[^"\s]+"',text):raise ValueError('Possible credential material: '+str(p.relative_to(root)))
(root/'checksums.sha256').write_text(''.join(sha(p)+'  '+p.relative_to(root).as_posix()+'\n' for p in files),encoding='utf-8');files.append(root/'checksums.sha256')
dest=repo/(root.name+'.zip')
with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
 for p in files:z.write(p,p.relative_to(root).as_posix())
with tempfile.TemporaryDirectory(prefix='emukey-final-verify-') as tmp:
 extracted=pathlib.Path(tmp)
 with zipfile.ZipFile(dest) as z:
  if z.testzip():raise ValueError('CRC failure')
  z.extractall(extracted)
 for line in (extracted/'checksums.sha256').read_text().splitlines():
  h,name=line.split('  ',1)
  if sha(extracted/name)!=h:raise ValueError('Extraction checksum mismatch '+name)
 subprocess.run([sys.executable,str(extracted/'analysis/scripts/analyze-final.py'),str(extracted),str(extracted/'reproduced-analysis')],check=True,stdout=subprocess.DEVNULL)
 for p in (extracted/'analysis').glob('*.csv'):
  if sha(p)!=sha(extracted/'reproduced-analysis'/p.name):raise ValueError('Offline table mismatch '+p.name)
verification={'zip':dest.name,'sha256':sha(dest),'files':len(files),'crc':True,'extractedChecksums':True,'offlineTablesReproduced':True,'status':validation['status'],'acceptanceStatus':acceptance,'uiE2EExitCode':ui['exitCode'],'verifiedAt':datetime.datetime.now(datetime.timezone.utc).isoformat()}
dest.with_suffix('.verification.json').write_text(json.dumps(verification,indent=2),encoding='utf-8');print(json.dumps(verification,indent=2))
