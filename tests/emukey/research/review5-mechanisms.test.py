"""Use a copy of one real completed run to test detection of corrupted evidence."""
import importlib.util, pathlib, json, tempfile, zipfile, unittest, sys, copy

repo=pathlib.Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('mechanisms',repo/'tooling/emukey/research/review5-mechanisms.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
campaign=pathlib.Path(sys.argv.pop(1))
plan=json.loads((campaign/'e02c-valid-old-token/experiment-plan.json').read_text())
unit=plan['units'][0]
original=next((campaign/'e02c-valid-old-token/raw').glob(unit['id']+'-attempt*/result.json')).parent
rows=[json.loads(l) for l in next(original.glob('*.ndjson')).read_text().splitlines()]
# Keep observer and synchronization records; background samples are not inputs to this audit.
rows=[r for r in rows if r['type'] in ('fixture','precondition','revocation','probe-slot','probe','synchronization')]

class CorruptionDetection(unittest.TestCase):
    def analyze_copy(self, mutate=None):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td); phase=root/'e02c-valid-old-token'; folder=phase/'raw'/(unit['id']+'-attempt1');folder.mkdir(parents=True)
            (phase/'experiment-plan.json').write_text(json.dumps({'units':[unit]}))
            (folder/'result.json').write_text(json.dumps({'validation':{'valid':True}}))
            rr=copy.deepcopy(rows)
            if mutate:mutate(rr)
            (folder/'run.ndjson').write_text('\n'.join(json.dumps(r) for r in rr))
            archive=root/'old.zip'
            with zipfile.ZipFile(archive,'w'):pass
            m.analyze(root,archive,root/'out')
            return json.loads((root/'out/validation.json').read_text())
    def test_original_retained_run(self):
        self.assertEqual(self.analyze_copy()['formal_run_cohorts'],2)
    def test_reversed_probe_time_rejected(self):
        def mutate(rr):
            p=next(r for r in rr if r['type']=='probe');p['endedAt']=p['startedAt']-1
        with self.assertRaises(AssertionError):self.analyze_copy(mutate)
    def test_missing_sent_slot_rejected(self):
        def mutate(rr):
            slot=next(r for r in rr if r['type']=='probe-slot' and r['outcome']=='SENT');rr.remove(slot)
        with self.assertRaises(AssertionError):self.analyze_copy(mutate)
    def test_invalid_signed_deadline_rejected(self):
        def mutate(rr):
            pre=next(r for r in rr if r['type']=='precondition');pre['oldDeadline']+=60000
        with self.assertRaises(AssertionError):self.analyze_copy(mutate)

if __name__=='__main__':unittest.main()
