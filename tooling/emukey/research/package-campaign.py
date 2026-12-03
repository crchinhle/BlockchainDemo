"""Package allowlisted research evidence, verify extraction and independent reanalysis."""
import pathlib,sys,json,subprocess,hashlib,zipfile,shutil,tempfile,re,datetime,csv
root=pathlib.Path(sys.argv[1]).resolve();repo=pathlib.Path(__file__).resolve().parents[3]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def cmd(args,cwd=repo):return subprocess.run(args,cwd=cwd,capture_output=True,text=True,encoding='utf-8',errors='replace')
retry=cmd(['node',str(repo/'tooling/emukey/research/repair-http-campaign.mjs'),str(root)])
if retry.returncode:raise RuntimeError('HTTP retry stage failed '+retry.stderr)
manifest_file=root/'manifest.json';checks_manifest=json.loads(manifest_file.read_text(encoding='utf-8'))
checks_to_run=[('contracts-build',['cmd','/c','corepack','pnpm','--dir','EmuKey/backend/contracts','build']),('backend-build',['cmd','/c','corepack','pnpm','--dir','EmuKey/backend','build']),('backend-typecheck',['cmd','/c','corepack','pnpm','--dir','EmuKey/backend','typecheck']),('backend-lint',['cmd','/c','corepack','pnpm','--dir','EmuKey/backend','lint']),('frontend-build',['cmd','/c','corepack','pnpm','--dir','EmuKey/frontend','build']),('frontend-typecheck',['cmd','/c','corepack','pnpm','--dir','EmuKey/frontend','typecheck']),('frontend-lint',['cmd','/c','corepack','pnpm','--dir','EmuKey/frontend','lint']),('http-functional',['node','tests/emukey/research/http-load.mjs']),('diff-check',['git','diff','--check'])]
for name,args in checks_to_run:
 if any(r['id']=='check-'+name for r in checks_manifest['runs']):continue
 r={'id':'check-'+name,'args':args,'state':'STARTED','startedAt':datetime.datetime.now(datetime.timezone.utc).isoformat()};checks_manifest['runs'].append(r);manifest_file.write_text(json.dumps(checks_manifest,ensure_ascii=False,indent=2),encoding='utf-8')
 result=cmd(args);(root/'raw'/('check-'+name+'.log')).write_text(result.stdout+result.stderr,encoding='utf-8');r.update(state='COMPLETED' if result.returncode==0 else 'FAILED',exitCode=result.returncode,finishedAt=datetime.datetime.now(datetime.timezone.utc).isoformat());manifest_file.write_text(json.dumps(checks_manifest,ensure_ascii=False,indent=2),encoding='utf-8')
 if name=='http-functional':
  match=re.search(r'Retained evidence (.+)',result.stdout)
  if match:shutil.copytree(match.group(1).strip(),root/'raw/smoke-http-validation',dirs_exist_ok=False)
before=root/'raw/dist-hashes-before-build.json'
if before.exists():
 original=json.loads(before.read_text(encoding='utf-8-sig'));comparison=[{'file':r['File'],'before':r['SHA256'].lower(),'after':sha(repo/'EmuKey/backend/dist/modules/research'/r['File'])} for r in original]
 (root/'raw/dist-build-comparison.json').write_text(json.dumps(comparison,indent=2),encoding='utf-8')
export=cmd(['node',str(repo/'tooling/emukey/research/export-campaign-context.mjs'),str(root)],repo/'EmuKey/backend')
if export.returncode:raise RuntimeError('Evidence context export failed: '+export.stderr)
files=['Run-Evidence.ps1','run-campaign.mjs','campaign-authorities.mjs','campaign-plan.json','analyze-campaign.py','package-campaign.py','export-campaign-context.mjs','repair-http-campaign.mjs','http-load.mjs','analyze-http.py','verify-export.py']
patch=cmd(['git','diff','--','tooling/emukey/research/http-load.mjs','tests/emukey/research/protocol-v2.mjs'])
(root/'scripts/source.patch').write_text(patch.stdout,encoding='utf-8')
for f in files:shutil.copy2(repo/'tooling/emukey/research'/f,root/'scripts'/f)
source_hashes={}
for area in ['EmuKey/backend/src/modules/research','EmuKey/backend/src/entrypoints/research','EmuKey/backend/dist/modules/research']:
 for p in sorted((repo/area).glob('*')):
  if p.is_file():source_hashes[str(p.relative_to(repo)).replace('\\','/')]=sha(p)
(root/'scripts/runtime-hashes.json').write_text(json.dumps(source_hashes,indent=2),encoding='utf-8')
for f in ['EmuKey/backend/contracts/hardhat.config.ts','EmuKey/backend/package.json','EmuKey/backend/contracts/package.json','tests/emukey/research/protocol-v2.mjs','tests/emukey/research/faults-v2.mjs','tests/emukey/research/domain.test.mjs']:
 target=root/'scripts'/'reference'/f;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(repo/f,target)
manifest=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
for run in manifest['runs']:
 if run['id']=='protocol':
  start=datetime.datetime.fromisoformat(run['startedAt'].replace('Z','+00:00')).timestamp()
  end=datetime.datetime.fromisoformat(run.get('finishedAt',run['startedAt']).replace('Z','+00:00')).timestamp()
  for p in (repo/'EmuKey/backend/.research-local/evidence').glob('protocol-v2-*.json'):
   if start<=p.stat().st_mtime<=end+1:shutil.copy2(p,root/'raw'/p.name)
regenerated=cmd([sys.executable,str(repo/'tooling/emukey/research/analyze-campaign.py'),str(root)])
if regenerated.returncode not in [0,2]:raise RuntimeError('Analysis after evidence import failed '+regenerated.stderr)
manifest['measurementRuns']={name:list(csv.DictReader((root/'tables'/(name+'-runs.csv')).open(encoding='utf-8'))) for name in ['http','issuance','revocation','contention']}
manifest['httpAllRuns']=list(csv.DictReader((root/'tables/http-all-runs.csv').open(encoding='utf-8')))
if (root/'raw/http-retry-ledger.json').exists():manifest['retryLedger']=json.loads((root/'raw/http-retry-ledger.json').read_text(encoding='utf-8'))
analysis=json.loads((root/'tables/analysis.json').read_text(encoding='utf-8'))
manifest['measurementSummary']=analysis;manifest['toolVersions']={'node':cmd(['node','--version']).stdout.strip(),'python':sys.version.split()[0],'docker':cmd(['docker','--version']).stdout.strip()}
manifest['declaredPinnedDependencies']={area:json.loads((repo/area/'package.json').read_text(encoding='utf-8')) for area in ['EmuKey/backend','EmuKey/backend/contracts']}
manifest['lockfileHashes']={str(p.relative_to(repo)).replace('\\','/'):sha(p) for area in ['EmuKey/backend','EmuKey/backend/contracts'] for p in (repo/area).glob('*lock*') if p.is_file()}
manifest['sourceHashes']=source_hashes;manifest['configurationNotes']={'confirmation':'canonical receipt, 1 confirmation, local chain 31337','httpBackgroundSynchronization':'none in HttpBenchmark; worker revocation tests separate','cacheReset':'new verifier domain/session and new license IDs each run; no historical volumes reset','chainRestart':'none by campaign','sourcePatch':'scripts/source.patch plus new scripts','resourceBoundary':'API and generator only; host other services not isolated'}
manifest['missing']=['PostgreSQL source-read counts not instrumented','Background revocation RPC total not instrumented','Whole-stack CPU/RAM not measured','No long-duration issuance soak or public-chain measurements']
manifest['status']='COMPLETE_WITH_LIMITATIONS' if all(v['actual']==v['expected'] and v['failed_or_incomplete']==0 for v in analysis['groups'].values()) and not analysis['validation_failures'] and all(r['state']=='COMPLETED' for r in manifest['runs']) else 'PARTIAL_EVIDENCE'
(root/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
readme=f'''# Bộ bằng chứng EmuKey mới

Phiên: {manifest['id']}. Commit: {manifest['commit']}.
Máy: {manifest['host']['platform']} {manifest['host']['release']}, {manifest['host']['cpu']}, {manifest['host']['logicalCpus']} CPU logic, RAM {manifest['host']['memoryBytes']} byte. Node {manifest['node']}. Windows/PowerShell, PostgreSQL/Redis trong Docker, API và Hardhat trên host. Không cách ly tài nguyên với ứng dụng khác.

## Nội dung

- raw/http-25, http-50, http-100: 60 lượt HTTP chính thức; config, lịch seed/thứ tự, NDJSON, checksum từng nhóm. Một thao tác đầy đủ có bốn HTTP request; từ chối sớm có thể ít hơn. Timeout theo từng exchange, không khẳng định server chưa hoàn thành.
- raw/issuance-*, revocation-*, contention-*: authority thật, log và receipt; smoke-* tách riêng, không đưa vào bảng chính thức.
- tables/: từng lượt, tổng hợp, so sánh ghép seed, ca chức năng và kiểm tra số liệu. figures/: PNG và bảng figure-* trong tables/.
- report.md: nhận định và giới hạn; manifest.json: cấu hình, môi trường, danh sách thực thi, trạng thái; scripts/: mã tái lập và patch.

## Tái lập

Từ repo ở commit đã ghi, áp dụng scripts/source.patch bằng git apply, sao chép các script cấp ngoài cùng trong scripts/ vào tooling/emukey/research/. Giữ nguyên vị trí tương đối trong repo. Cài dependency theo lockfile và chạy môi trường local theo README repo; không khởi động supervisor thứ hai nếu cổng đã có dịch vụ. Chỉ dùng chain 31337. Tiếp theo:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tooling/emukey/research/Run-Evidence.ps1
```

Lệnh chạy smoke, ma trận, kiểm thử, phân tích và ZIP. Để tiếp tục tiến trình đã ngắt, thêm `-ResumeDirectory <thư-mục-phiên>`; không tự chạy lại unit đã bắt đầu, kể cả lỗi. Tạo phiên mới để retry, ghi liên kết phiên cũ trong báo cáo. Không gộp lượt từ phiên khác tự động.

Tính lại từ ZIP đã giải nén (không cần API/DB):

```powershell
python scripts/analyze-campaign.py .
```

Cần Pillow (đã có trong venv research). Các bảng, hình, report tính lại xác định từ raw. File checksums.sha256 bao phủ mọi file trước đóng gói, trừ chính nó.

## Phạm vi và phương pháp

HTTP: 20 giây đo, 2 giây làm nóng, cache 1000 ms/token 800 ms, 10 license 80/20, cùng 5 seed, thứ tự cấu hình xáo theo seed. Mẫu số thông lượng bao gồm drain; bảng giữ cả tải đặt và sent/drop/response. Các lượt HTTP không có background event consumer. RPC là số attempt đọc request-path, không phải tổng traffic node; số SQL read chưa được đo.

Cấp phát: 5 giây đo, 10 thao tác warmup; hai đường ghi PostgreSQL và hợp đồng, API response không nằm trong boundary. Kiểm tra cuối từng ID sau drain; gas lấy receipt. Thu hồi: cache/token 12 giây, event check 100 ms, polling 1/10 giây, offset 0,5/2/4/7/10 giây, theo dõi 13 giây sau xác nhận; hai cohort dùng hai khóa thiết bị logic khác nhau, token giữ trong bộ nhớ. Đối chứng CENTRALIZED đọc nguồn trực tiếp. Tranh chấp 10 khóa khác nhau, quota 3, số đã dùng 1/2/3, 5 lượt mỗi trạng thái trên cả PG và chain.

Không có dữ liệu mô phỏng để điền lượt thiếu. Thời gian wall-clock raw theo Unix ms, timestamps ISO UTC; người dùng ở Asia/Saigon (UTC+7). Các nhận định chỉ áp dụng cho cấu hình và thời gian đã đo. Không có cận stale-time được bảo đảm, kết luận toàn mạng hay tổng chi phí hệ thống.
'''
(root/'README.md').write_text(readme,encoding='utf-8')
# Fail on credential values, not public transaction hashes or identifiers in source code.
for p in root.rglob('*'):
 if not p.is_file():continue
 if p.name=='.env' or p.name.startswith('.env.') or p.name in ['login.json','credentials.json']:raise RuntimeError('Forbidden file '+p.name)
 if p.suffix in ['.json','.ndjson','.log','.csv','.md']:
  s=p.read_text(encoding='utf-8')
  if re.search(r'eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+',s):raise RuntimeError('JWT detected '+str(p))
  if re.search(r'"(?:privateKey|password|access_token|refresh_token)"\s*:\s*"[^\"]+"',s,re.I):raise RuntimeError('Secret value detected '+str(p))
checks={p.relative_to(root).as_posix():sha(p) for p in sorted(root.rglob('*')) if p.is_file() and p.name!='checksums.sha256'}
(root/'checksums.sha256').write_text(''.join(f'{h}  {n}\n' for n,h in checks.items()),encoding='utf-8')
stamp=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7))).strftime('%Y%m%d-%H%M%S');target=repo/f'BlockchainDemo_Evidence_{stamp}.zip'
with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
 for p in sorted(root.rglob('*')):
  if p.is_file():z.write(p,p.relative_to(root).as_posix())
unpacked=pathlib.Path(tempfile.mkdtemp(prefix='emukey-evidence-verified-'))
with zipfile.ZipFile(target) as z:
 if z.testzip() is not None:raise RuntimeError('ZIP CRC failure')
 z.extractall(unpacked)
for name,h in checks.items():
 if sha(unpacked/name)!=h:raise RuntimeError('Extracted checksum mismatch '+name)
reanalysis=cmd([sys.executable,str(unpacked/'scripts/analyze-campaign.py'),str(unpacked)],unpacked)
if reanalysis.returncode not in [0,2]:raise RuntimeError('Extracted analysis failed '+reanalysis.stdout+reanalysis.stderr)
for name,h in checks.items():
 if (name.startswith('tables/') or name.startswith('figures/') or name=='report.md') and sha(unpacked/name)!=h:raise RuntimeError('Reanalysis not deterministic '+name)
verification={'zip':str(target),'sha256':sha(target),'verifiedFiles':len(checks),'extractedAnalysisIdentical':True,'summary':analysis,'status':manifest['status']}
(repo/(target.stem+'.verification.json')).write_text(json.dumps(verification,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(verification,ensure_ascii=False))
