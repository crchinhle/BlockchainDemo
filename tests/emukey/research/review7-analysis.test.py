import csv
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
ANALYZE=ROOT/'tooling/emukey/research/analyze-review7.py'
PACKAGE=ROOT/'tooling/emukey/research/package-review7.py'

def csvrows(path):
    with path.open(encoding='utf-8',newline='') as f: return list(csv.DictReader(f))

def attempt(root,phase,block,condition,allows,number=1,valid=True):
    label=condition.split('@')[0]; unit=f'{phase}-b{block}-{condition}'; folder=root/'raw'/f'{unit}-attempt{number}'; folder.mkdir(parents=True)
    config={'rate':100,'tokenMs':3000 if '@3000' in condition else 800,'cacheMs':1000,'concurrency':64,'licenses':10}
    result={'u':{'id':unit,'phase':phase,'block':block,'position':0,'label':label,'condition':condition,'config':config},'validation':{'valid':valid,'reason':None if valid else 'failed'},'retryOf':None,'externalLoad':False,'idleCpu':{'meanPct':5}}
    (folder/'result.json').write_text(json.dumps(result)); (folder/'meta.json').write_text('{}'); (folder/'idle-cpu.json').write_text(json.dumps({'checks':[{'meanPct':5}]}))
    samples=[]
    for i in range(allows):
        samples.append({'type':'sample','decision':'ALLOW','latencyMs':100,'metrics':{'rpcCalls':2},'trace':{'issue':{'tokenIssuedAtMs':100,'tokenDeadlineMs':200,'snapshotObservedAtMs':-800},'verify':{'tokenCheckedAtMs':180,'tokenDeadlineMs':200,'decisionAtMs':220,'snapshotObservedAtMs':100}}})
    samples.append({'type':'sample','decision':'DENY','latencyMs':200,'metrics':{'rpcCalls':2},'trace':{'issue':{'tokenIssuedAtMs':100,'tokenDeadlineMs':200,'snapshotObservedAtMs':-800},'verify':{'tokenCheckedAtMs':250,'cause':'TOKEN_EXPIRED'}}})
    samples.append({'type':'end','elapsedMs':1000})
    (folder/'samples.ndjson').write_text('\n'.join(map(json.dumps,samples)),encoding='utf-8')

class Review7Tests(unittest.TestCase):
    def test_analysis(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for block in (1,2):
                for condition,n in {'TT':1,'H1':2,'H5':6+block,'PG':1,'PG1':2,'PG5':4}.items(): attempt(root,'e12',block,condition,n)
                for condition,n in {'H1@800':2,'H5@800':4,'TT@800':1,'H1@3000':2,'H5@3000':7+block,'TT@3000':1}.items(): attempt(root,'e13',block,condition,n)
            attempt(root,'e12',1,'H1',1,2,False)
            def analyze(phase):
                result=subprocess.run([sys.executable,str(ANALYZE),phase,str(root)],capture_output=True,text=True,check=True)
                return Path(result.stdout.strip())
            out=analyze('e12'); again=analyze('e12'); self.assertNotEqual(out,again)
            self.assertEqual((out/'paired.csv').read_bytes(),(again/'paired.csv').read_bytes())
            rows=csvrows(out/'per-run.csv'); failed=next(r for r in rows if r['attempt']=='2'); self.assertEqual(failed['selected'],'False')
            row=next(r for r in rows if r['run']=='e12-b1-H1' and r['attempt']=='1')
            for field,value in {'goodput':2,'sign_to_check_p50':80,'sign_to_check_p95':143,'sign_to_check_max':150,'life_p50':100,'life_p05':100,'expired_life_p50':100,'expired_sign_to_check_p50':150,'alloc_after_deadline_share':1,'dec_minus_deadline_p50':20,'dec_minus_deadline_p95':20,'dec_minus_deadline_max':20,'check_to_dec_p50':40,'check_to_dec_p95':40,'check_to_dec_max':40}.items(): self.assertAlmostEqual(float(row[field]),value)
            pair=next(r for r in csvrows(out/'paired.csv') if r['pair']=='(H5-H1)-(PG5-PG1)' and r['metric']=='goodput'); self.assertAlmostEqual(float(pair['mean']),3.5); self.assertEqual(pair['n_blocks'],'2')
            out13=analyze('e13'); pair=next(r for r in csvrows(out13/'paired.csv') if r['pair']=='(H5-H1)@3000-(H5-H1)@800' and r['metric']=='goodput'); self.assertAlmostEqual(float(pair['mean']),4.5)
    def test_package(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); evidence=root/'EmuKey_Review7_20261204'; folder=evidence/'e12-central-2x3'/'raw'/'a-attempt1'; folder.mkdir(parents=True)
            (folder/'login.json').write_text('secret'); (folder/'safe.txt').write_text('safe'); (root/'REVIEW7_STATE.md').write_text('state')
            command=[sys.executable,str(PACKAGE),'--root',str(root),'--evidence',str(evidence)]
            subprocess.run(command,check=True,capture_output=True)
            archive=root/(evidence.name+'.zip'); report=json.loads(Path(str(archive)+'.verification.json').read_text(encoding='utf-8')); self.assertTrue(report['valid'])
            with zipfile.ZipFile(archive) as z: self.assertFalse(any(x.endswith('login.json') for x in z.namelist())); self.assertIsNone(z.testzip())
            before=archive.read_bytes(); self.assertNotEqual(subprocess.run(command,capture_output=True).returncode,0); self.assertEqual(before,archive.read_bytes())

if __name__=='__main__': unittest.main()
