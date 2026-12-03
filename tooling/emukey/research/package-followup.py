"""Allowlisted followup packaging with checksum, extraction and offline reanalysis QA."""
import pathlib,json,sys,hashlib,subprocess,zipfile,tempfile,shutil,re,datetime,csv,io,collections,statistics
root=pathlib.Path(sys.argv[1]).resolve();repo=pathlib.Path(__file__).resolve().parents[3];python=sys.executable
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(args,cwd=repo):return subprocess.run(args,cwd=cwd,capture_output=True,text=True,encoding='utf-8',errors='replace')
m=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
nested_audit=[]
for p in sorted((root/'raw').glob('*/checksums.json')):
 for name,expected in json.loads(p.read_text(encoding='utf-8')).items():
  actual=sha(p.parent/name)
  if actual!=expected:
   known=p.parent.name.startswith('first-pass-') and name=='process.log'
   nested_audit.append({'file':(p.parent/name).relative_to(root).as_posix(),'recordedHash':expected,'finalHash':actual,'knownWriterRace':known})
   if not known:raise RuntimeError('Unexpected nested checksum mismatch '+str(p.parent/name))
m['nestedChecksumAudit']={'mismatches':nested_audit,'explanation':'First-pass generator hashed process.log before its final stdout lines were appended. Original files retained unchanged. Revised generator excludes this live launcher log; final checksums.sha256 covers every closed artifact, including these logs. All measurement NDJSON hashes match.'}
files=['Run-ReviewerFollowup.ps1','followup-run.mjs','followup-authorities.mjs','followup-keys.mjs','followup-key-child.mjs','followup-context.mjs','http-load.mjs','analyze-followup.py','package-followup.py','prepare-followup-v2.py','Continue-ReviewerRevision.ps1']
for f in files:shutil.copy2(repo/'tooling/emukey/research'/f,root/'scripts'/f)
patch=run(['git','diff','--','EmuKey/backend/src/modules/research/protocol-v2.ts','EmuKey/backend/src/modules/research/http-benchmark.ts','tooling/emukey/research/http-load.mjs','tests/emukey/research/protocol-v2.mjs'])
(root/'scripts/source.patch').write_text(patch.stdout,encoding='utf-8')
for path in ['EmuKey/backend/package.json','EmuKey/backend/contracts/package.json','EmuKey/backend/contracts/hardhat.config.ts']:
 target=root/'scripts/reference'/path;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(repo/path,target)
for p in sorted((repo/'tooling/emukey/research').glob('followup-*.mjs')):m.setdefault('allHarnessHashes',{})[p.name]=sha(p)
old=repo/'BlockchainDemo_Evidence_20261112-092156.zip'
if old.exists():
 m['historicalReference']={'file':old.name,'sha256':sha(old),'use':'reference only; no historical raw observations included or reclassified'}
 with zipfile.ZipFile(old) as z:
  for f in ['manifest.json','tables/http-runs.csv']:
   target=root/'reference'/('old-manifest.json' if f=='manifest.json' else 'old-http-runs.csv');target.parent.mkdir(exist_ok=True);target.write_bytes(z.read(f))
  oldrows=list(csv.DictReader(io.StringIO(z.read('tables/http-runs.csv').decode('utf-8'))));reference=[]
  for strategy in ['CENTRALIZED','CENTRALIZED_CACHE','DIRECT_ONCHAIN','HYBRID']:
   rr=[r for r in oldrows if r['strategy']==strategy and int(r['rate_ops_s'])==100];reasons=collections.Counter();sources=[]
   for r in rr:
    name=r['file'].replace('\\','/');content=z.read(name);sources.append({'file':name,'sha256':hashlib.sha256(content).hexdigest()})
    for line in content.decode('utf-8').splitlines():
     x=json.loads(line)
     if x['type']=='sample' and x['decision']=='DENY':reasons[x.get('reason','unknown')]+=1
   reference.append({'strategy':strategy,'runs':len(rr),'scheduled_ops':sum(int(r['scheduled_ops']) for r in rr),'allow_ops':sum(int(r['allow_ops']) for r in rr),'deny_ops':sum(int(r['deny_ops']) for r in rr),'response_ops_s_mean':statistics.mean(float(r['response_ops_s']) for r in rr),'original_denial_codes':dict(reasons),'sourceFiles':sources})
  (root/'reference/old-summary.json').write_text(json.dumps(reference,ensure_ascii=False,indent=2),encoding='utf-8')
m['versions']={'node':run(['node','--version']).stdout.strip(),'python':sys.version.split()[0],'docker':run(['docker','--version']).stdout.strip()}
m.setdefault('verification',[])
context=run(['node',str(repo/'tooling/emukey/research/followup-context.mjs'),str(root)],repo/'EmuKey/backend')
if context.returncode:raise RuntimeError('Runtime metadata export failed '+context.stderr)
checks=[('backend-typecheck',['cmd','/c','corepack','pnpm','--dir','EmuKey/backend','typecheck']),('backend-lint',['cmd','/c','corepack','pnpm','--dir','EmuKey/backend','lint']),('domain-tests',['node','--test','tests/emukey/research/domain.test.mjs']),('protocol-tests',['node',str(repo/'tests/emukey/research/protocol-v2.mjs')]),('fault-tests',['node',str(repo/'tests/emukey/research/faults-v2.mjs')]),('http-smoke',['node','tests/emukey/research/http-load.mjs']),('frontend-build',['cmd','/c','corepack','pnpm','--dir','EmuKey/frontend','build']),('frontend-typecheck',['cmd','/c','corepack','pnpm','--dir','EmuKey/frontend','typecheck']),('frontend-lint',['cmd','/c','corepack','pnpm','--dir','EmuKey/frontend','lint'])]
for name,args in checks:
 if any(x['name']==name for x in m['verification']):continue
 result=run(args,repo/'EmuKey/backend' if name in ['protocol-tests','fault-tests'] else repo)
 (root/'raw'/('check-'+name+'.log')).write_text(result.stdout+result.stderr,encoding='utf-8')
 m['verification'].append({'name':name,'exitCode':result.returncode,'log':'raw/check-'+name+'.log'})
 (root/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf-8')
result=run([python,str(repo/'tooling/emukey/research/analyze-followup.py'),str(root)])
if result.returncode:raise RuntimeError('Analysis checks failed: '+result.stdout+result.stderr)
summary=json.loads((root/'tables/analysis.json').read_text(encoding='utf-8'));m['summary']=summary
m['status']='COMPLETE_WITH_LIMITATIONS' if summary['valid']==summary['expected'] and not summary['failed_checks'] and all(x['exitCode']==0 for x in m['verification']) else 'PARTIAL'
m['notes']=['The original 145-run dataset is unchanged','Instrumentation preserves rejection codes, check order and TTL; added per-request CPU/response-byte overhead','Signature retention/rotation is test-only IPC injection, not a production feature','No background synchronization in HTTP path; revocation monitor is direct verifier harness','No retrospective categorization of ambiguous historical denials','New local Hardhat process and chain snapshot versus historical campaign']
(root/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf-8')
# A per-attempt manifest makes incomplete/invalid runs self-describing.
for a in m['attempts']:(root/a['path']/'run-manifest.json').write_text(json.dumps({'campaign':m['id'],'commit':m['commit'],**a},ensure_ascii=False,indent=2),encoding='utf-8')
readme=f'''# Bằng chứng bổ sung cho người biên tập

Phiên {m['id']}; commit {m['commit']}. Máy Windows {m['host']['release']}, CPU {m['host']['cpu']}, {m['host']['logicalCpus']} CPU logic, RAM {m['host']['memoryBytes']} byte. Node {m['host']['node']}; PostgreSQL/Redis local Docker; API/EVM trên host. Docker và dịch vụ cũ đã dừng trước phiên này; đã khởi động lại, tạo phiên Hardhat mới chain 31337. So sánh với số cũ chỉ mô tả, không giữ môi trường hoàn toàn đồng nhất.

## Chạy và tiếp tục trên Windows

Từ repo đúng commit, áp dụng scripts/source.patch bằng git apply. Sao chép các script ở scripts/ (trừ reference/) về tooling/emukey/research/. Cài dependency theo lockfile và Python requirements trong README repo. Lệnh sau chạy nền, độc lập với phiên hội thoại:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tooling/emukey/research/Run-ReviewerFollowup.ps1 -Directory "D:\\duong-dan\\ReviewerFollowup"
```

Tiếp tục: chạy lại đúng lệnh và Directory. Runner khóa PID; tự bỏ qua lượt đã kết thúc, đúng hash/config và qua kiểm tra đủ mẫu. Lượt lỗi/dở giữ nguyên, attempt mới ghi retryOf. Mỗi lượt ghi trạng thái nguyên tử vào manifest.json. Không khởi động hai tiến trình cho cùng phiên.

```powershell
$m = Get-Content "D:\\duong-dan\\ReviewerFollowup\\manifest.json" -Raw | ConvertFrom-Json
$m.attempts | Select-Object id,attempt,state,validation
Get-Content "D:\\duong-dan\\ReviewerFollowup\\supervisor-*.log" -Tail 20
```

Nếu dịch vụ chưa chạy, lệnh tự build và khởi động local supervisor với RESEARCH_DECISION_TRACE=1. Nếu đang chạy API cũ không có trace, smoke sẽ thất bại và giữ log; cần dừng đúng API đang rảnh, chạy lại với biến này, giữ chain/DB. Không tự reset volume. Tiếp tục khi phiên gián đoạn phải dùng cùng code hash; đổi code cần phiên mới.

## Đọc kết quả

- KET_QUA_CHO_BAI_BAO.md: câu hỏi, cấu hình, kết quả định lượng và đoạn văn đề xuất cho từng nhóm.
- raw/: mọi attempt; run-manifest.json, input-config.json, process.log và NDJSON. Smoke và invalid giữ riêng, không cộng vào mẫu chính.
- tables/http-runs.csv, denial-reasons.csv, token-lifetimes.csv, paired-seeds.csv: số theo lượt, nguyên nhân tại bước quyết định, mốc token và 5 cặp seed.
- tables/revocation-runs.csv: một hàng/lần thu hồi, hai cohort trên cùng sự kiện. revocation-summary.csv: trung vị/min/max và số mẫu có quan sát trên 5.
- tables/keys-cases.csv: 4 điều kiện, PID, thumbprint khóa công khai, checkpoint, token cũ và token mới đối chứng.
- figures/revocation-repetitions.pdf: vector, từng lượt lặp; trục giây sau xác nhận, nhịp dò khoảng 100 ms. Dữ liệu nguồn là revocation-runs.csv.
- Bảng *-paper.csv dùng dấu phẩy thập phân, dấu chấm phẩy phân cột; bảng máy đọc giữ độ chính xác gốc.
- reference/: manifest và bảng HTTP từ gói cũ, chỉ để đối chiếu. Gói cũ không bị chỉnh sửa.

Nhóm 1: 20 lượt, 100 ops/s, seed 4101–4105, 10 license 80/20, warmup 2 s, đo 20 s, concurrency 64, cache 1 s, token tối đa 0,8 s. Chuỗi fixture chọn theo seed giống nhau, thứ tự cấu hình luân phiên. HTTP gồm cấp proof, ký, cấp token và verify; không đồng bộ nền, mẫu số throughput gồm drain. Log chỉ trả về bộ nhớ theo response, không fsync trong đường server. Timestamps server Date.now (Unix ms); duration client performance.now. tokenIssuedAt là mốc sau ký thành công; issuanceAnchorAt là mốc tính hạn trước ký. Các điều kiện chưa đi tới không suy đoán, trường chưa xảy ra để null. HTTP telemetry bản đầu được giữ riêng và đo lại toàn bộ sau sửa; đọc mục sửa telemetry trong báo cáo và per-attempt manifest.

Nhóm 2: 25 lần thu hồi mới, offset 0,5/2/4/7/10 s x 5; bỏ event; polling 10 s; cache/token 12 s; quan sát 13 s. Quyền thiết bị được biểu diễn bằng khóa. Không thấy allow sau xác nhận không phải số 0 cho thời điểm allow cuối; không coi cực đại quan sát là bảo đảm.

Nhóm 3: token/cache 120 s, khóa cũ không có thời gian chuyển tiếp. A giữ PID/khóa; B đổi PID giữ khóa; C giữ PID đổi khóa; D đổi cả hai. Giữ khóa bằng IPC riêng trong harness; không lưu khóa riêng/token ra đĩa. Đây không phải tính năng quản lý khóa bền vững của sản phẩm.

## Tính lại không chạy thí nghiệm

Từ gói đã giải nén, Python có reportlab:

```powershell
python scripts/analyze-followup.py .
```

checksums.sha256 bao phủ mọi file trừ chính nó. File verification.json cạnh ZIP ghi kiểm tra CRC, SHA-256 và tính lại từ thư mục giải nén. Dữ liệu mới không dùng để phân loại ngược 1.167 lỗi cũ. Overhead logging, CPU nền, nguồn điện và phiên chain khác nhau đều giới hạn so sánh giữa đợt.
'''
readme+='\n## Checksum của lượt trước sửa\n\nCác checksums.json cục bộ trong raw/first-pass-* được giữ nguyên. Có '+str(len(nested_audit))+' mục process.log bị băm trước khi ghi xong dòng stdout cuối; manifest.nestedChecksumAudit ghi từng hash cũ/cuối. Các file đo NDJSON đều khớp. Bộ tạo tải mới loại log còn mở khỏi checksum cục bộ. Dùng checksums.sha256 ở gốc gói để kiểm tra đầy đủ mọi file đã đóng, gồm cả các log này.\n'
(root/'README.md').write_text(readme,encoding='utf-8')
# Export only the artifact tree, excluding live process files and unstructured launcher logs.
allowed=[]
for p in sorted(root.rglob('*')):
 if not p.is_file() or p.name in ['checksums.sha256','runner.lock','manifest.json.tmp'] or p.name.startswith('supervisor-'):continue
 if p.name.startswith('.env') or p.name=='login.json':raise RuntimeError('Forbidden export '+str(p))
 if p.suffix in ['.json','.ndjson','.log','.csv','.md']:
  s=p.read_text(encoding='utf-8-sig')
  if re.search(r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+',s):raise RuntimeError('JWT leak detected '+str(p))
  if re.search(r'"(?:privateKey|devicePrivateKey|password|access_token|refresh_token)"\s*:\s*"[^\"]+"',s,re.I):raise RuntimeError('Secret value detected '+str(p))
 allowed.append(p)
checks={p.relative_to(root).as_posix():sha(p) for p in allowed};(root/'checksums.sha256').write_text(''.join(f'{h}  {n}\n' for n,h in checks.items()),encoding='utf-8')
stamp=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7))).strftime('%Y%m%d-%H%M');target=repo/f'BlockchainDemo_ReviewerFollowup_{stamp}.zip'
if target.exists():raise RuntimeError('ZIP already exists; preserve it and retry in next minute')
with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
 for p in allowed+[root/'checksums.sha256']:z.write(p,p.relative_to(root).as_posix())
unpacked=pathlib.Path(tempfile.mkdtemp(prefix='reviewer-followup-verify-'))
with zipfile.ZipFile(target) as z:
 assert z.testzip() is None;z.extractall(unpacked)
for name,h in checks.items():assert sha(unpacked/name)==h,name
result=run([python,str(unpacked/'scripts/analyze-followup.py'),str(unpacked)],unpacked)
if result.returncode:raise RuntimeError('Extracted reanalysis failed '+result.stdout+result.stderr)
for name,h in checks.items():
 if name.startswith(('tables/','figures/')) or name=='KET_QUA_CHO_BAI_BAO.md':assert sha(unpacked/name)==h,'Reanalysis difference '+name
verification={'zip':str(target),'sha256':sha(target),'checkedFiles':len(checks),'crc':'PASS','extractedChecksums':'PASS','offlineReanalysisIdentical':True,'summary':summary,'status':m['status'],'extractedDirectory':str(unpacked)}
target.with_suffix('.verification.json').write_text(json.dumps(verification,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(verification,ensure_ascii=False))
