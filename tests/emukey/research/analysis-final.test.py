import importlib.util,pathlib,unittest,statistics
p=pathlib.Path(__file__).resolve().parents[3]/'tooling/emukey/research/analyze-final.py'
s=importlib.util.spec_from_file_location('analysis',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class AnalysisTests(unittest.TestCase):
 def test_quantile(self):
  self.assertEqual(m.quantile([1,2,3,4],.5),2);self.assertEqual(m.quantile([1,2,3,4],.95),4);self.assertIsNone(m.quantile([],.95));self.assertEqual(statistics.mean([1,2,6]),3);self.assertEqual(statistics.median([1,2,6]),2)
 def test_bootstrap(self):
  self.assertEqual(m.bootstrap([7,7,7]),[7,7]);self.assertEqual(m.bootstrap([7]),[None,None]);self.assertEqual(m.bootstrap([1,2,3],n=500),m.bootstrap([1,2,3],n=500))
 def test_counts(self):
  c=m.counts([{'decision':d} for d in ['ALLOW','ALLOW','DENY','ERROR','TIMEOUT','DROPPED']]);self.assertEqual(c,dict(scheduled=6,sent=5,dropped=1,allowed=2,rejected=1,errors=1,timeouts=1))
  with self.assertRaises(ValueError):m.counts([{'decision':'UNKNOWN'}])
 def test_censor(self):
  self.assertIsNone(m.censor([dict(startedAt=110,endedAt=120,decision='DENY')],100)['last_observed_allow_ms']);self.assertEqual(m.censor([dict(startedAt=110,endedAt=120,decision='ALLOW')],100)['status'],'right_censored')
  c=m.censor([dict(startedAt=90,endedAt=110,decision='ALLOW'),dict(startedAt=120,endedAt=130,decision='DENY')],100)
  self.assertEqual(c['allow_completed_after_confirmation'],1);self.assertEqual(c['allow_started_after_confirmation'],0);self.assertEqual(c['inflight_allow_completed_after_confirmation'],1)
 def test_pair(self):
  a=[dict(rate=50,block=1,label=x) for x in 'ABC'];self.assertEqual(len(m.pair(a)),1);self.assertEqual(m.pair(a[:2]),[])
  with self.assertRaises(ValueError):m.pair(a+[a[0]])
if __name__=='__main__':unittest.main()
