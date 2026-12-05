import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / 'tooling/emukey/research/analyze-review6-p2.py'


def dump(path, value):
    path.write_text(json.dumps(value), encoding='utf-8')


def make_attempt(root, unit, number=1, valid=True, mode='child', deadline=5000, mode_in_config=False, allow_count=1):
    folder = root / 'raw' / f'{unit}-attempt{number}'
    folder.mkdir(parents=True)
    config = dict(rate=50, revokeMode='delivered')
    if mode_in_config:
        config['probeMode'] = mode
    dump(folder/'result.json', dict(u=dict(id=unit, block=1, config=config), validation=dict(valid=valid, reason=None if valid else 'failed'), retryOf=f'{unit}-attempt1' if number > 1 else None))
    meta = dict(phiMs=123, blockIntervalMs=2000)
    if not mode_in_config:
        meta['probeMode'] = mode
    dump(folder/'meta.json', meta)
    rows = [dict(type='precondition', oldDeadline=deadline, issueTrace=dict(snapshotVersion=1)),
            dict(type='fixture', index=0, fixture=dict(license='L')),
            dict(type='revocation', clientSubmittedAt=900, result=dict(referenceAt=1000, receipt=dict(transactionHash='tx'))),
            dict(type='revocation-chain', mempoolObservedAt=920, blockNumber=7, blockTimestampMs=800),
            dict(type='synchronization', events=[dict(type='poll', startedAt=950, completedAt=1050), dict(type='version-applied', path='event', license='L', version=2, appliedAt=1060)]),
            dict(type='sample', decision='ALLOW'), dict(type='sample', decision='DENY'), dict(type='end', elapsedMs=2000)]
    rows.extend(dict(type='sample', decision='ALLOW') for _ in range(allow_count - 1))
    (folder/'load.ndjson').write_text(''.join(json.dumps(r)+'\n' for r in rows), encoding='utf-8')
    if mode != 'none':
        probes = [dict(type='probe', cohort='old-token', startedAt=1010, endedAt=1020, decision='ALLOW'), dict(type='probe', cohort='old-token', startedAt=1110, endedAt=1120, decision='DENY', reason='LICENSE_INACTIVE'), dict(type='probe-slot', cohort='old-token', outcome='SENT', dispatchLagMs=1), dict(type='probe-slot', cohort='old-token', outcome='SENT', dispatchLagMs=2), dict(type='probe-slot', cohort='old-token', outcome='DROPPED', dispatchLagMs=3)]
        (folder/'probe-child.ndjson').write_text(''.join(json.dumps(r)+'\n' for r in probes), encoding='utf-8')
    dump(folder/'checksums.json', {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir() if p.is_file()})
    return folder


def csv_rows(path):
    with path.open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


class Review6P2Test(unittest.TestCase):
    def test_e08_probe_mode_in_result_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_attempt(root, 'process-a', mode='process', mode_in_config=True, allow_count=2)
            make_attempt(root, 'process-b', mode='process', mode_in_config=True, allow_count=6)
            make_attempt(root, 'baseline', mode='none', mode_in_config=True, allow_count=10)
            proc = subprocess.run([sys.executable, str(SCRIPT), 'e08', str(root)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            out = root/'analysis'
            runs = {r['run']: r['probe_mode'] for r in csv_rows(out/'per-run.csv')}
            self.assertEqual(runs, {'process-a': 'process', 'process-b': 'process', 'baseline': 'none'})
            baseline = csv_rows(out/'e08-baseline-goodput.csv')
            self.assertEqual(len(baseline), 1)
            self.assertEqual((baseline[0]['unit'], float(baseline[0]['no_probe_goodput']),
                              float(baseline[0]['probe_goodput_median']), baseline[0]['probe_runs']),
                             ('baseline', 5.0, 2.0, '2'))

    def test_retry_e07_e08_and_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_attempt(root, 'a', valid=False)
            make_attempt(root, 'a', 2)
            make_attempt(root, 'baseline', mode='none')
            make_attempt(root, 'short', deadline=1500)
            for phase in ('e07', 'e08'):
                proc = subprocess.run([sys.executable, str(SCRIPT), phase, str(root)], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                out = root/'analysis' if phase == 'e07' else sorted((root/'analysis').glob('run-*'))[-1]
                inventory = csv_rows(out/'runs.csv')
                self.assertEqual(len(inventory), 4)
                self.assertEqual(next(r for r in inventory if r['unit'] == 'a' and r['attempt'] == '2')['retryOf'], 'a-attempt1')
                if phase == 'e07':
                    r = next(r for r in csv_rows(out/'e07-per-run.csv') if r['unit'] == 'a')
                    for field, expected in [('submit_to_confirm_ms',100), ('submit_to_mempool_ms',20), ('confirm_to_first_deny_old_ms',110), ('submit_to_first_deny_old_ms',210), ('last_allow_old_ms',10), ('probe_gap_p50_ms',100)]:
                        self.assertEqual(float(r[field]), expected)
                    self.assertEqual(r['first_applied_path'], 'event')
                    self.assertEqual(csv_rows(out/'e07-summary.csv')[0]['n'], '2')
                else:
                    r = next(r for r in csv_rows(out/'per-run.csv') if r['run'] == 'a')
                    self.assertEqual((r['nearest_poll_start_ms'],r['nearest_poll_end_ms'],r['confirm_in_poll']), ('-50','50','True'))
                    c = next(r for r in csv_rows(out/'per-cohort.csv') if r['run'] == 'a' and r['cohort'] == 'old-token')
                    self.assertEqual((c['first_deny_ms'], c['last_allow_ms']), ('120','20'))
                    g = next(r for r in csv_rows(out/'e08-probe-gap.csv') if r['unit'] == 'a' and r['cohort'] == 'old-token')
                    self.assertEqual((float(g['gap_p95_ms']),g['sent'],g['dropped']), (100, '2', '1'))
                    b = csv_rows(out/'e08-baseline-goodput.csv')[0]
                    self.assertEqual((float(b['no_probe_goodput']),float(b['probe_goodput_median'])), (.5,.5))
            (root/'raw'/'a-attempt1'/'load.ndjson').write_text('corrupt', encoding='utf-8')
            proc = subprocess.run([sys.executable, str(SCRIPT), 'e07', str(root)], capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn('CHECKSUM', proc.stderr)


if __name__ == '__main__':
    unittest.main()
