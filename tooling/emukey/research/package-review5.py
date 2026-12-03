"""Seal Review5 evidence, extract, verify all hashes and reproduce both analyses."""
import pathlib,json,csv,statistics,collections,hashlib,subprocess,sys,shutil,zipfile,tempfile,datetime,re
repo=pathlib.Path(__file__).resolve().parents[3];root=pathlib.Path(sys.argv[1]).resolve();sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def readcsv(p):
 with p.open(encoding='utf-8',newline='') as f:return list(csv.DictReader(f))
def table(rows,cols):
 def fmt(x):return f'{x:.3f}' if isinstance(x,float) else str(x)
 return '| '+' | '.join(cols)+' |\n| '+' | '.join('---' for c in cols)+' |\n'+'\n'.join('| '+' | '.join(fmt(r.get(c,'')) for c in cols)+' |' for r in rows)
source=json.loads((root/'source-provenance.json').read_text());assert all(sha(repo/p)==h for p,h in source['hashes'].items()),'Frozen source changed'
pilot=json.loads((root/'source-provenance-pilot.json').read_text())
assert pilot['chain']['contract']==source['chain']['contract'] and pilot['chain']['bytecodeHash']==source['chain']['bytecodeHash']
assert pilot['hardhat']['instanceId']==source['hardhat']['instanceId']
subprocess.run([sys.executable,str(repo/'tooling/emukey/research/review5-mechanisms.py'),str(root),str(repo/'EmuKey_Final_Validation_20261114.zip'),str(root/'analysis/mechanisms')],check=True)
assert json.loads((root/'analysis/mechanisms/validation.json').read_text())['formal_run_cohorts']==48
assert json.loads((root/'regression/mechanism-analysis-tests.json').read_text())['exitCode']==0
e02=json.loads((root/'e02-reanalysis/reanalysis-summary.json').read_text());formal=root/'e02c-valid-old-token/analysis';validation=json.loads((formal/'validation.json').read_text());runs=readcsv(formal/'per-run.csv');cohorts=readcsv(formal/'per-cohort.csv');paths=readcsv(formal/'detection-paths.csv');summary=readcsv(formal/'statistical-summary.csv');reg=json.loads((root/'regression/test-results.json').read_text());services=json.loads((root/'regression/final-service-tests.json').read_text());smoke=json.loads((root/'regression/http-smoke-final-attempt2.json').read_text());clock=json.loads((root/'clock-audit/regression-tests.json').read_text());scheduler=json.loads((root/'regression/observer-tests.json').read_text());detection=json.loads((root/'regression/detection-tests.json').read_text());ui=next(x for x in services if x['name']=='ui-final');acceptance='COMPLETE' if validation['status']=='COMPLETE' and validation['eligible']==24 and all(x['exitCode']==0 for x in reg) and ui['exitCode']==0 and smoke['exitCode']==0 and clock['status']==scheduler['status']==detection['status']=='PASS' else 'PARTIAL'
normal=readcsv(root/'e02-reanalysis/normalized-rpc-cache.csv');compact=[]
for rate in ['50','100']:
 for label,strategy,cache in [('A','HYBRID','1000'),('B','HYBRID','5000'),('C','DIRECT_ONCHAIN','5000')]:
  rr=[r for r in normal if r['phase']=='E03' and r['rate']==rate and r['strategy']==strategy and r['cache_ms']==cache]
  compact.append({'Tải':rate,'Cấu hình':label,'n':len(rr),**{k:statistics.median(float(r[k]) for r in rr) for k in ['goodput','rpc_sent','rpc_allowed','rpc_observed','cache_hits_observed','allowed_scheduled','rejected_sent','dropped_scheduled','p95_ms']}})
with (root/'analysis/normalized-e03-paper.csv').open('x',encoding='utf-8',newline='') as f:w=csv.DictWriter(f,fieldnames=compact[0]);w.writeheader();w.writerows(compact)
pathcounts=collections.Counter(r['first_applied_path'] for r in paths);reasons=collections.Counter(r['first_deny_reason'] or 'NONE' for r in cohorts if r['cohort']=='old-token');oldallows=sum(int(r['post_start_allows'])>0 for r in cohorts if r['cohort']=='old-token');refreshallows=sum(int(r['post_start_allows'])>0 for r in cohorts if r['cohort']=='refresh');right=sum(r['status']=='right_censored' for r in cohorts)
mechanism_rows=readcsv(root/'analysis/mechanisms/formal-milestones.csv');probe_rows=readcsv(root/'analysis/mechanisms/formal-probe-decisions.csv');detail=[]
for rate in ['50','100']:
 for mode in ['delivered','missed']:
  pp=[r for r in paths if r['rate']==rate and r['event']==mode]
  for cohort in ['old-token','refresh']:
   rr=[r for r in cohorts if r['rate']==rate and r['event']==mode and r['cohort']==cohort]
   detail.append(dict(rate=rate,event=mode,cohort=cohort,n=len(rr),runs_with_allow=sum(int(r['post_start_allows'])>0 for r in rr),
    first_deny_ms_median=statistics.median(float(r['first_deny_ms']) for r in rr if r['first_deny_ms']),
    gap_p50_ms_median=statistics.median(float(r['gap_p50']) for r in rr),gap_p95_ms_median=statistics.median(float(r['gap_p95']) for r in rr),
    dispatch_p95_ms_median=statistics.median(float(r['dispatch_p95']) for r in rr),
    slots=sum(int(r['scheduled']) for r in rr),sent=sum(int(r['sent']) for r in rr),dropped=sum(int(r['dropped']) for r in rr),
    first_application_ms_median=statistics.median(float(r['first_applied_ms']) for r in pp if r['first_applied_ms'])))
detail_text='\n\n### Độ phân giải và hai cohort theo tải/event\n\n'+table(detail,list(detail[0]))+'\n\nCác median trên lấy ở cấp lần thu hồi; first deny gồm nguyên nhân đã ghi, không đồng nghĩa policy deny. Các slot bị bỏ không được tính như probe đã chạy. Chi tiết mốc nhận sự kiện, poll, request và deadline nằm trong analysis/mechanisms/formal-milestones.csv; quyết định, version, correlation ID và tuổi snapshot nằm trong formal-probe-decisions.csv. old-detection-paths.csv giữ đường event/poll cũ nhưng đánh dấu INCOMPLETE_REQUEST_PATH_INSTRUMENTATION; không quy nguyên nhân duy nhất cho E02 cũ.\n'
clocktext='''# Kiểm toán đồng hồ và nguyên nhân gốc

Nguyên nhân lỗi INVALID_POLICY được xác minh: runner-v2 cũ tạo expiry theo Date.now()+timeout+600000, còn hợp đồng yêu cầu expiresAt > block.timestamp. HTTP benchmark cũ dùng Date.now()+86400 giây, nên không có cùng cửa sổ ngắn. Verifier bảo thủ kiểm tra cả host và timestamp snapshot; JWT deadline vẫn dùng clock dịch vụ. Không thay công thức token/deadline.

Chain cũ được giữ nguyên. 1.200 receipt issue của 120 lượt formal khớp block hash, status success; expiry đều lớn hơn timestamp issue, thời điểm host kết thúc lượt và chain head sau toàn chiến dịch. Expiry nhỏ nhất còn cách head sau chiến dịch 62.578 giây. Vì chain instance và hash còn kiểm chứng được, E02/E03 không bị lỗi hết hạn giấy phép này; đây không phải chứng minh mọi nguồn sai lệch khác đều vắng mặt. LICENSE_INACTIVE vẫn có thể là kết quả thu hồi dự kiến. Deadline controlled-clock tests độc lập với timestamp EVM.

Timeline issue formal có skew 6.153–9.605 giây. Thử node cô lập cho thấy 10 block tăng 10 giây trong 26ms host, xác minh cơ chế tích lũy độ lệch khi automine nhanh. Không thấy lệnh increaseTime/setNextBlockTimestamp trong các script chiến dịch cũ đã rà; không có lịch sử toàn bộ RPC của node, nên không chứng minh được không có tác nhân ngoài script từng thay thời gian. Không quy toàn bộ skew lịch sử cho một lời gọi không được ghi nhận.

Sửa active runner-v2 và HTTP fixture: license-clock.ts lấy timestamp head và cộng đúng thời lượng chính sách (UI timeout+600s; HTTP 24h giữ nguyên); đọc lại head để từ chối duration đã hết trước send; ghi license-clock với skew và warning có cấu trúc khi |skew|>30s. Không tự kéo dài hạn nếu giao dịch chờ quá duration: hợp đồng có thể revert, lỗi được giữ. Không chuyển JWT sang chain clock; khi chain lùi quá xa, verifier bảo thủ có thể từ chối quyền mà chain vẫn coi còn hạn, đây là giới hạn được giữ nguyên.

Regression dùng host clock điều khiển quanh timestamp chain thật ở offset 0,30,630,9535,-30s; trường hợp cũ 630/9535 bị từ chối, chính sách mới issue thành công. Có thử block vượt expiry trước inclusion, biên send, transfer/renew/revoke. Node thử riêng port58546, chain31337; không reset node58545 hoặc volumes. Hành vi giấy phép thực hết hạn còn được suite protocol kiểm tra.

Bằng chứng: regression-tests.json; historical-transactions.json; formal-impact-audit.csv; chain-host-timeline.csv; chain-context.json; regression/service-runs/*.json. UI sau restart API/worker đạt login/start/close-tab/resume/report/export. Lần đầu retry sau restart chưa sẵn sàng bị login timeout, log giữ nguyên. Mã runtime/formal mới khác pilot ở bổ sung trường trace/correlation; profile thời gian không thay đổi. Hai provenance xác nhận cùng địa chỉ hợp đồng, bytecode và chain instance. ChainV2.init(true) cho phép deploy khi chưa có hợp đồng hợp lệ, không ép redeploy. Không gộp pilot với formal.
'''
(root/'clock-audit/ROOT_CAUSE.md').write_text(clocktext,encoding='utf-8');(root/'clock-audit/UI_E2E_RESULT.md').write_text(f'# UI E2E\n\nExit code: {ui["exitCode"]}. Xem regression/ui-final.log, final-service-tests.json và service-runs. Lỗi trước sửa nằm trong ZIP đầu vào; login timeout sau restart nằm trong ui-e2e-after-clock.log.\n',encoding='utf-8')
reanalysis=f'''# E02: phân tích lại raw

Đọc trực tiếp ZIP cũ, kiểm tra SHA mỗi NDJSON và đẳng thức số đếm. 46/48 token cũ hết hạn tại hoặc trước confirmation; hai token còn 34 và 80ms. Phân vị nearest-rank remaining_ms: {json.dumps(e02['remaining_ms'])}. Không có probe ghi TOKEN_INVALIDATED khi old token vẫn còn hạn; 4.894 old-token probe ghi cause TOKEN_EXPIRED. Đây là số probe, không phải số lần thu hồi độc lập.

Độ phân giải: mỗi số dưới đây là trung vị của chỉ số theo run/cohort, không phải CI hay nhịp cố định. Tải 50: gap P50=241ms, gap P95=501,5ms; tải 100: 1.311,5ms và 1.761,5ms. Số lịch dự kiến, dispatch lag và slot bỏ không được implementation cũ ghi; giữ NULL/NOT_RECORDED, không suy ra từ sleep100ms. Khoảng không có lần bắt đầu probe nằm giữa các startedAt liên tiếp.

First deny không phải mất quyền vĩnh viễn: có thể do expiry, lỗi hoặc version; giữ reason/cause thực tế và các lần DENY→ALLOW liền kề. Last allow là hoàn tất quan sát, không phải thời điểm quyền thật mất hiệu lực. Bảng tách in-flight và post-confirm-start. Không có ALLOW giữ NULL; first verified new-version không đủ dữ liệu cũ để xác lập nên giữ NULL. Không gán nguyên nhân từ sự gần nhau của timestamp.

File E02_TOKEN_LIFETIME.csv, E02_PROBE_RESOLUTION.csv, E02_CENSORING_AUDIT.csv, E02_RAW_REANALYSIS.csv và normalized-rpc-cache.csv tái tạo bằng review5-offline.py, không cần API/Hardhat. Script đọc input ZIP, không sửa archive.
'''
(root/'e02-reanalysis/E02_REANALYSIS.md').write_text(reanalysis,encoding='utf-8')
limits='''## NHỮNG KẾT LUẬN KHÔNG ĐƯỢC PHÉP RÚT RA TỪ DỮ LIỆU HIỆN CÓ

- Không quan sát ALLOW không có nghĩa cửa sổ quyền cũ bằng 0; first deny không bảo đảm không có ALLOW về sau.
- E02 cũ không chứng minh event/poll đã vô hiệu token còn hạn: 46 token đã hết hạn, hai token chỉ còn 34/80ms.
- Không đồng nhất event, polling và request refresh. First applied là thứ tự completion instrumentation; các cập nhật gần nhau có thể AMBIGUOUS, không phải atomic linearization timestamp.
- Không lấy trung vị last-allow của các lượt có ALLOW để đại diện toàn bộ lượt; không lấy từng probe làm lần lặp độc lập.
- C=F=T=12s của E02C khác E02 0,8s. Không gộp hai profile, không dùng E02C sửa số liệu cũ.
- Không chứng minh cache TTL có hiệu ứng độc lập với freshness, Hybrid luôn thắng, mainnet, formal verification hay cận Delta/epsilon/B/client enforcement.
- Probe và generator chạy cùng process/host, hai schedule độc lập nhưng dùng chung event loop. Probe concurrency1 mỗi cohort; slot bị bỏ là quan sát quá tải, không lý do loại lượt. Resource/event-loop metrics bao phủ process chung, không tách được chi phí CPU observer độc lập.
- Lịch sử RPC trước chiến dịch không đầy đủ; cơ chế tích lũy clock drift đã tái hiện, không đồng nghĩa truy nguyên được mọi giây skew lịch sử.
'''
paper=f'''# Gói cập nhật bài báo — Review5

Trạng thái nghiệm thu kỹ thuật: **{acceptance}**. Không sửa PDF/DOCX gốc. Đối chiếu bản PDF 6 trang BaiBao_SSRC_Final_Rewrite.pdf; giữ nguyên định nghĩa đơn vị thí nghiệm.

## 1. Lỗi đồng hồ

Lỗi cấp phép do trộn host expiry với block timestamp đã sửa ở runner-v2.ts và http-benchmark.ts qua license-clock.ts. Test trước/sau trên chain cô lập và UI E2E sau restart đạt. 1.200 fixture E02/E03 cũ được kiểm chứng không hết hạn trên chain trong chiến dịch; không cần chạy lại E03. Xem clock-audit/ROOT_CAUSE.md và formal-impact-audit.csv, cột expiryImpact/remainingAtLaterHead/receiptHashMatches. Deadline at-check semantics không đổi.

## 2. E02 tái phân tích

46/48 old token đã hết hạn ở confirmation; còn lại 34 và 80ms. Median remaining −559ms, min −1.751ms, max80ms. Gap probe thực tế (trung vị P50 theo run/cohort) 241ms ở tải50 và1.311,5ms ở tải100. Không dùng “100ms” như độ phân giải thực. First deny/last allow là quan sát, nguyên nhân expiry tách khỏi rights invalidation. File E02_TOKEN_LIFETIME.csv: remaining_ms/logged_expiry_denials/logged_rights_denials_while_unexpired; E02_PROBE_RESOLUTION.csv: gap_p50/gap_p95/schedule_evidence.

## 3. E02C

24 lượt thiết kế; {len(runs)} hợp lệ, {validation['eligible']} có old token còn ≥2s tại confirmation. C=F=T=12s, poll10s, warm-up15s, nền60s,10 giấy phép,80/20,concurrency64,timeout10s mỗi exchange; hai scheduler100ms, concurrency1/cohort. Sáu lần thu hồi độc lập/tổ hợp; thứ tự các cặp block đảo, seed20261114. Ngưỡng2s được chốt trước pilot; bốn pilot đạt9,8–11,0s. Không chọn số lần lặp theo kết quả.

{table(summary,list(summary[0]))}

Old token có post-confirm-start ALLOW trong {oldallows}/{len(runs)} lượt; refresh trong {refreshallows}/{len(runs)}; {right} cohort right-censored. First deny old-token theo reason: {dict(reasons)}. Đường hoàn tất áp dụng đầu tiên ghi nhận: {dict(pathcounts)}. Chi tiết và trường hợp AMBIGUOUS: detection-paths.csv; cặp cohort: per-cohort.csv; giới hạn lấy mẫu: observation-intervals.csv. Đây là thống kê mô tả theo lần thu hồi, không coi probe là lần lặp; n=6 mỗi tổ hợp không hỗ trợ cận vận hành phổ quát.

## 4. Hiệu năng chuẩn hóa E03

Trung vị chỉ số theo lượt, không lấy tỷ số hai trung vị. A/B Hybrid C=F=1/5s; C Direct. RPC chỉ các thao tác có metrics; cache_hit_rate giữ trống vì thiếu tổng lookup. B−A tái tạo từ raw vẫn12,9235 và8,5057 thao tác/s ở tải50/100.

{table(compact,list(compact[0]))}

## 5. Ma trận bằng chứng

| Kết luận | Trạng thái | Bằng chứng |
|---|---|---|
| Lỗi UI clock đã sửa trong profile local | SUPPORTED | clock-audit/regression-tests.json; regression/ui-final.log |
| E02/E03 không bị hết hạn license trong lượt | SUPPORTED | formal-impact-audit.csv: expiryImpact, receiptHashMatches |
| E03 hiệu goodput ghép cặp giữ nguyên | SUPPORTED | analysis/e03-paired-reproduction.json: matchesPrior |
| E02C giữ old token ≥2s | {'SUPPORTED' if validation['eligible']==24 else 'CONDITIONAL'} | precondition-results.csv: remaining_ms, primary_eligible |
| Đường phát hiện/áp dụng đầu tiên | CONDITIONAL | detection-paths.csv: attribution, first_applied_path; giới hạn completion order |
| E02 cũ chứng minh thu hồi old token còn hạn tức thì | UNSUPPORTED | E02_TOKEN_LIFETIME.csv; E02_PROBE_RESOLUTION.csv |
| Không có tác nhân RPC ngoài script thay thời gian trong toàn lịch sử | UNVERIFIED | thiếu lịch sử RPC toàn node |
| Ưu thế phổ quát Hybrid/cận client/tính mới học thuật đã đóng | UNSUPPORTED | ngoài phạm vi kiểm thử local |

## 6. Vị trí cập nhật trong PDF thực tế

- Tóm tắt, trang1; RQ3 ở phần I: bổ sung tách token còn hạn và token đã hết hạn, không gọi từ chối là thu hồi tức thời.
- IV-C “Thu hồi trong khi có tải”, trang3: giữ E02 lịch sử; bổ sung profile E02C riêng và scheduler, slot bỏ, tiền điều kiện2s.
- IV-D “Đếm kết quả và kiểm tra dữ liệu”, trang3: thêm số mẫu metrics và tỷ số RPC/observed; công bố khoảng trống probe và UNKNOWN lịch cũ.
- V-C hiệu năng và V-D “Thu hồi trong lúc xác minh dưới tải”, trang4: giữ hiệu E03; thay diễn giải E02 bằng phân tích remaining/cause; thêm bảng E02C.
- V-E “Ranh giới thời gian của quyết định”, trang4: giữ at-check, không nâng sang at-decision/client. V-F giới hạn trên trang4: cập nhật UI đã sửa, bổ sung clock drift và observer load.
- Bảng IV trang5: giữ số cũ đã tái lập, bổ sung bảng chuẩn hóa ở supplementary hoặc cột RPC/sent và RPC/observed. Bảng V và Hình2 giữ nguyên. Bảng VI trang5: giữ như quan sát E02 có chú thích token lifetime/probe resolution; thêm bảng E02C, không thay số cũ bằng profile12s.
- VI “Kết luận”, trang5: tách phát hiện hiệu năng, khả năng từ chối token còn hạn trong profile E02C và giới hạn quan sát; không biến sửa UI thành chứng minh toàn bộ nghiên cứu.

## 7. Đoạn văn đề xuất

“Kiểm toán bổ sung cho thấy 46 trong48 token cũ của E02 đã hết hạn tại hoặc trước xác nhận thu hồi; hai token còn lại chỉ còn34 và80ms. Khoảng cách thực tế giữa các lần bắt đầu dò dưới tải100 có trung vị theo lượt/cohort khoảng1,31giây. Do đó, việc không quan sát thấy truy cập được phép ở cohort token cũ không đủ để quy hiệu lực từ chối cho cơ chế sự kiện hoặc đọc định kỳ.”

“Thực nghiệm E02C được tiến hành riêng với C=F=T=12giây và ngưỡng thời gian còn hạn tối thiểu2giây tại xác nhận. Trong {len(runs)} lượt hợp lệ, {validation['eligible']} lượt thỏa tiền điều kiện; old-token cohort ghi nhận truy cập được phép bắt đầu sau xác nhận trong {oldallows} lượt. Các thời điểm cuối cho phép và đầu từ chối được trình bày như giới hạn quan sát, kèm lý do và đường cập nhật phiên bản, không xem là thời điểm mất quyền chính xác.”

{limits}
'''
paper=paper.replace('## 4. Hiệu năng chuẩn hóa E03',detail_text+'\n## 4. Hiệu năng chuẩn hóa E03')
(root/'PAPER_UPDATE_PACKET.md').write_text(paper,encoding='utf-8')
report=f'''# Báo cáo đóng Review5

Trạng thái: **{acceptance}**, tính tự động từ số lượt formal/tiền điều kiện và exit code các kiểm thử bắt buộc. COMPLETE chỉ cho phạm vi kỹ thuật của chiến dịch này, không đóng tính mới học thuật hoặc các cận chưa đo.

1. UI E2E: exit {ui['exitCode']}; sửa expiry theo chain head, giữ duration. Có before/after và raw UI sau restart.
2. Clock drift: hai nguồn thời gian khác nhau gây INVALID_POLICY; 10 block cô lập tiến10s trong26ms. Lịch sử toàn bộ RPC không có, nên nguồn mọi offset lịch sử chưa xác lập tuyệt đối.
3. E02/E03:1.200 fixture không bị expiry trên chain trong lượt. E03 mean/median B−A tái lập. E02 còn hạn chế token/probe; không chạy lại toàn bộ.
4. Probe cũ: trung vị P50 gap theo run/cohort241ms và1.311,5ms cho tải50/100, không phải100ms cố định; scheduled/dropped của observer cũ không được ghi.
5. E02C: {len(runs)}/24 lượt hợp lệ; {validation['eligible']} đạt oldRemaining≥2s. Bốn pilot riêng, không gộp.
6. Old token còn hạn: {oldallows} lượt có ALLOW bắt đầu sau confirmation; first deny reasons {dict(reasons)}. Đọc per-cohort.csv để phân biệt expiry/version.
7. Đường đầu tiên: {dict(pathcounts)} theo completion instrumentation, cho phép AMBIGUOUS; bốn controlled interventions riêng đềuPASS.
8. Lỗi mới: phát hiện assertion smoke ép stale ALLOW>0, không phải bảo đảm giao thức. Sửa tiêu chí orchestration, giữ failure và raw; không sửa kết quả hoặc thuật toán cấp quyền. Lần login sau restart bị timeout do chưa sẵn sàng cũng giữ riêng. Không phát hiện vi phạm mô hình trạng thái trong300 thao tác/2.100assertion.
9. Kết quả không thuận giả thuyết: E03 Direct vẫn có goodput trung vị cao hơn Hybrid C5 ở tải100; token cũ E02 không đủ thời gian quan sát; ALLOW sau confirmation có thể xuất hiện hoặc không theo cuộc đua các đường. Không ép stale acceptance.
10. Thực nghiệm cần thêm: không cần chạy lại E03 vì expiry; multi-host/production, nonce đa sender randomized, cận clock/decision/client và lịch sử RPC đầy đủ ngoài phạm vi. Khi cần lượng hóa hiệu riêng observer, phải thêm profile không-probe hoặc process tách riêng, không suy từ số liệu hiện có.
11. Bài báo: PAPER_UPDATE_PACKET.md chỉ rõ trang/mục/BảngIV–VI và đoạn đề xuất; không sửa PDF gốc.
12. Nghiệm thu: {acceptance}; sourcehash đóng băng, receipt/checksum/count/order kiểm chứng. Lượt failed trước sửa vẫn nằm trong inventory/log; sửa được lỗi không xóa lịch sử thất bại.

## Phương pháp và giới hạn

Formal E02C dùng profile cố định từ pilot,6blocks×4tổ hợp; mỗi cặp block đảo thứ tự. Không dùng probe làm quan sát độc lập cho suy luận. Báo số lượt có ALLOW/no-allow/right-censored thay vì trung vị điều kiện gây hiểu lầm. Ngưỡng2s độc lập với outcome. Hai scheduler cùng event loop, concurrency1/cohort; bỏ slot được ghi đúng. Background goodput loại probe traffic; RPC ghi trong thao tác không phải tổng RPC hệ thống. Token/deadline semantics không đổi. Provenance pilot/formal xác nhận cùng địa chỉ hợp đồng, bytecode và chain instance; source snapshots phân biệt thay đổi instrumentation. Compiler không đổi.

## Hồi quy

{table(reg,['name','kind','status','log'])}

UI final và HTTP smoke attempt2 đạt; smoke attempt1 fail assertionđã điều tra và giữ. Observer unit thực timer20/100/300/1000ms,timeout,abnormal,independentcohorts đạt. Deadline36cases vàstateful300operations/2100assertions là kiểm thử, không phải formalbenchmark. Phân tích offline có known-answer tests và tái lập từ ZIP giải nén.

{limits}
'''
report=report.replace('## Phương pháp và giới hạn',detail_text+'\n## Phương pháp và giới hạn')
(root/'FINAL_CLOSURE_REPORT.md').write_text(report,encoding='utf-8');(root/'regression/REGRESSION_REPORT.md').write_text(report[report.index('## Hồi quy'):],encoding='utf-8')
method='''# Methodology

Freeze provenance and run order before formal. Keep overload/drop as outcomes. Same-host wall clock correlates processes; no quantified skew bound. Independent revocation is the unit, two cohorts paired. Probe schedule uses monotonic origin and explicit dropped slots. Observe completion order is not atomic state-write order. Old ZIP lacks fixed probe slots; unavailable counts stay null. Normalized metrics divide per-run observed counts; missing lookup denominator prevents cache-hit rate. Percentiles nearest-rank. Legacy E03 differences are reproduced from raw, not changed. Pilot instrumentation was extended with correlation and snapshot-policy fields before final freeze, without changing TTL profile. Background work on analysis scripts during formal shares host resources; no isolation claim.
'''
(root/'analysis/methodology-notes.md').write_text(method,encoding='utf-8')
(root/'README_REPRODUCE.md').write_text('''# Reproduce offline

No API, Hardhat or credentials required. Python3.13; matplotlib for the PNG.

```
python analysis/scripts/review5-offline.py inputs/EmuKey_Final_Validation_20261114.zip reproduced-e02
python analysis/scripts/review5-e02c.py . reproduced-e02c
python analysis/scripts/review5-mechanisms.py . inputs/EmuKey_Final_Validation_20261114.zip reproduced-mechanisms
python analysis/scripts/review5-paper-tables.py reproduced-e02/normalized-rpc-cache.csv reproduced-e03-paper.csv
```

Compare CSV with e02-reanalysis/ and e02c-valid-old-token/analysis/. Output files use exclusive create. Verify checksums.sha256 first. Original ZIP is retained byte-for-byte; its internal checksums are independently verified at packaging. Live replay requires repository dependencies, existing local services and credentials; never reset volumes. Run-Review5.ps1 resumes only same frozen source/chain instance. Root manifest is initialization provenance; final machine status is analysis/evidence-validation.json. Pilot and formal have distinct source provenance snapshots but the same contract address, bytecode and chain instance. Full source SHA plus working-tree.patch identifies uncommitted changes. Tests are not substitutes for formal data.
''',encoding='utf-8')
scripts=root/'analysis/scripts';scripts.mkdir(exist_ok=True)
for p in (repo/'tooling/emukey/research').glob('*review5*'):
 if p.is_file():shutil.copy2(p,scripts/p.name)
for name in ['http-load.mjs','probe-scheduler.mjs','final-run.mjs','final-context.mjs','Run-Review5.ps1']:
 shutil.copy2(repo/'tooling/emukey/research'/name,scripts/name)
tests=root/'analysis/tests';tests.mkdir(exist_ok=True)
for p in (repo/'tests/emukey/research').glob('*'):
 if p.is_file():shutil.copy2(p,tests/p.name)
snapshot=root/'source-snapshot'
for p,h in source['hashes'].items():
 dest=snapshot/p;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(repo/p,dest);assert sha(dest)==h
(snapshot/'working-tree.patch').write_bytes(subprocess.check_output(['git','diff'],cwd=repo))
inputs=root/'inputs';inputs.mkdir(exist_ok=True);old=repo/'EmuKey_Final_Validation_20261114.zip';shutil.copy2(old,inputs/old.name)
expected=json.loads((root/'manifest.json').read_text())['inputSha256'];assert sha(old)==expected
with zipfile.ZipFile(old) as z:
 assert z.testzip() is None
 for line in z.read('checksums.sha256').decode().splitlines():h,n=line.split('  ',1);assert hashlib.sha256(z.read(n)).hexdigest()==h,n
paperpath=pathlib.Path('C:/Users/thong/Downloads/BaiBao_SSRC_Final_Rewrite.pdf');shutil.copy2(paperpath,inputs/paperpath.name)
evidence={'acceptanceStatus':acceptance,**validation,'uiExit':ui['exitCode'],'smokeFinalExit':smoke['exitCode'],'oldZipSha256':expected,'oldZipInternalChecksums':True,'runtimeSourceHashesVerified':True,'paperSha256':sha(paperpath)}
(root/'analysis/evidence-validation.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
files=[p for p in sorted(root.rglob('*')) if p.is_file() and p.name not in ['checksums.sha256','campaign.lock'] and not p.name.endswith('.tmp')]
for p in files:
 if p.suffix not in ['.json','.ndjson','.log','.csv','.md'] or 'source-snapshot' in p.parts or 'scripts' in p.parts or 'tests' in p.parts:continue
 text=p.read_text(encoding='utf-8',errors='replace');assert not re.search(r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+',text),str(p)
 assert not re.search(r'"(?:privateKey|password|token)"\s*:\s*"[^"\s]+"',text),str(p)
(root/'checksums.sha256').write_text(''.join(sha(p)+'  '+p.relative_to(root).as_posix()+'\n' for p in files),encoding='utf-8');files.append(root/'checksums.sha256');dest=repo/(root.name+'.zip')
with zipfile.ZipFile(dest,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
 for p in files:z.write(p,p.relative_to(root).as_posix())
with tempfile.TemporaryDirectory(prefix='emukey-review5-verify-') as tmp:
 extracted=pathlib.Path(tmp)
 assert extracted.resolve().is_relative_to(pathlib.Path(tempfile.gettempdir()).resolve()) and extracted.name.startswith('emukey-review5-verify-')
 with zipfile.ZipFile(dest) as z:assert z.testzip() is None;z.extractall(extracted)
 for line in (extracted/'checksums.sha256').read_text().splitlines():h,n=line.split('  ',1);assert sha(extracted/n)==h,n
 subprocess.run([sys.executable,str(extracted/'analysis/scripts/review5-offline.py'),str(extracted/'inputs'/old.name),str(extracted/'reproduced-e02')],check=True,stdout=subprocess.DEVNULL)
 subprocess.run([sys.executable,str(extracted/'analysis/scripts/review5-e02c.py'),str(extracted),str(extracted/'reproduced-e02c')],check=True,stdout=subprocess.DEVNULL)
 assert sha(extracted/'e02c-valid-old-token/analysis/old-token-precondition.png')==sha(extracted/'reproduced-e02c/old-token-precondition.png')
 compared=[]
 subprocess.run([sys.executable,str(extracted/'analysis/scripts/review5-mechanisms.py'),str(extracted),str(extracted/'inputs'/old.name),str(extracted/'reproduced-mechanisms')],check=True,stdout=subprocess.DEVNULL)
 subprocess.run([sys.executable,str(extracted/'analysis/scripts/review5-paper-tables.py'),str(extracted/'reproduced-e02/normalized-rpc-cache.csv'),str(extracted/'reproduced-e03-paper.csv')],check=True,stdout=subprocess.DEVNULL)
 assert sha(extracted/'analysis/normalized-e03-paper.csv')==sha(extracted/'reproduced-e03-paper.csv')
 compared.append('normalized-e03-paper.csv')
 for original,reproduced in [(extracted/'e02-reanalysis',extracted/'reproduced-e02'),(extracted/'e02c-valid-old-token/analysis',extracted/'reproduced-e02c'),(extracted/'analysis/mechanisms',extracted/'reproduced-mechanisms')]:
  for p in original.glob('*.csv'):assert sha(p)==sha(reproduced/p.name),p.name;compared.append(p.name)
verification={'zip':dest.name,'sha256':sha(dest),'files':len(files),'crc':True,'allExtractedChecksums':True,'offlineCsvReproduced':compared,'offlineFiguresReproduced':['old-token-precondition.png'],'acceptanceStatus':acceptance,'verifiedAt':datetime.datetime.now(datetime.timezone.utc).isoformat()};dest.with_suffix('.verification.json').write_text(json.dumps(verification,indent=2),encoding='utf-8');print(json.dumps(verification,indent=2))
