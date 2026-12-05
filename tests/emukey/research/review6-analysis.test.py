import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / 'tooling/emukey/research/analyze-review6.py'


def dump(path, obj):
    path.write_text(json.dumps(obj), encoding='utf-8')


def attempt(root, block, label, number=1, valid=True):
    unit = f'b{block}-{label}'
    folder = root / 'raw' / f'{unit}-attempt{number}'
    folder.mkdir(parents=True)
    config = dict(rate=2, concurrency=2, cacheMs=1000, distribution='uniform')
    result = dict(u=dict(id=unit, block=block, label=label, config=config, delayLevel='0b'), validation=dict(valid=valid, reason=None if valid else 'failed'), retryOf=f'{unit}-attempt1' if number == 2 else None)
    dump(folder / 'result.json', result)
    dump(folder / 'meta.json', {'rpcDelayMs': 0, 'setting': 'S1', 'proxyStats': {'addedMs': {'p50': 4}}})
    issue = dict(stage='token-issue', tokenIssuedAtMs=1100, snapshotObservedAtMs=1000, tokenDeadlineMs=2000)
    samples = [dict(type='sample', decision='ALLOW', responseReceived=True, latencyMs=100, metrics={'rpcCalls': 2, 'cacheHits': 1}, trace={'issue':issue,'verify':{'decisionAtMs':1200,'snapshotObservedAtMs':1000}}), dict(type='sample', decision='DENY', responseReceived=True, latencyMs=300, metrics={'rpcCalls': 0, 'cacheHits': 1}, trace={'issue':issue,'verify':{'cause':'TOKEN_EXPIRED'}}), dict(type='sample', decision='DROPPED')]
    rows = [{'type':'manifest'}] + samples + [{'type':'end','elapsedMs':2000,'maxInFlight':2}]
    (folder / 'load.ndjson').write_text(''.join(json.dumps(r)+'\n' for r in rows), encoding='utf-8')
    sums = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir() if p.is_file()}
    dump(folder / 'checksums.json', sums)
    return folder


def read_csv(path):
    with path.open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


class AnalysisTest(unittest.TestCase):
    def test_all_phases_retry_reproducible_and_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for block in (1, 2):
                for label in 'ABCPQ':
                    attempt(root, block, label)
            attempt(root, 1, 'B', 2, False)
            attempt(root, 1, 'B', 3, True)
            for phase in ('e04', 'e06', 'e09'):
                p = subprocess.run([sys.executable, str(SCRIPT), phase, str(root)], capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)
                dirs = sorted((root / 'analysis').glob('run-*'))
                out = root / 'analysis' if phase == 'e04' else dirs[-1]
                for name in ('runs.csv','per-run.csv', phase+'-summary.csv', phase+'-paired.csv','README-analysis.md'):
                    self.assertTrue((out / name).exists())
                if phase != 'e09':
                    self.assertTrue((out / (phase+'-denials.csv')).exists())
                row = read_csv(out / 'per-run.csv')[0]
                for key, value in {'goodput':.5,'deny_per_sent':.5,'age_allow_p50':200,'ceff_bound_share':1,'little_L':.2,'G_model':1}.items():
                    self.assertAlmostEqual(float(row[key]), value)
                self.assertEqual(len(read_csv(out / 'runs.csv')), 12)
                self.assertEqual(len(read_csv(out / 'per-run.csv')), 10)
                self.assertEqual(int(read_csv(out / (phase+'-summary.csv'))[0]['n']), 2)
                if phase == 'e06':
                    self.assertTrue(all(x['d'] == '0b' for x in read_csv(out / 'e06-summary.csv')))
                first = (out / (phase+'-paired.csv')).read_bytes()
                p = subprocess.run([sys.executable, str(SCRIPT), phase, str(root)], capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)
                newest = sorted((root / 'analysis').glob('run-*'))[-1]
                self.assertEqual(first, (newest / (phase+'-paired.csv')).read_bytes())
            (root / 'raw' / 'b1-A-attempt1' / 'load.ndjson').write_text('corrupt', encoding='utf-8')
            p = subprocess.run([sys.executable, str(SCRIPT), 'e04', str(root)], capture_output=True, text=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn('CHECKSUM', p.stderr)


if __name__ == '__main__':
    unittest.main()
