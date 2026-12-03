import unittest,importlib.util,pathlib,tempfile,csv
spec=importlib.util.spec_from_file_location('audit',pathlib.Path(__file__).resolve().parents[3]/'tooling/emukey/research/review5-offline.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class KnownAnswers(unittest.TestCase):
 def test_quantiles(self):
  self.assertEqual(m.percentile([4,1,3,2],.5),2);self.assertEqual(m.percentile([4,1,3,2],.95),4);self.assertIsNone(m.percentile([],.5))
 def test_missing_preserved(self):
  with tempfile.TemporaryDirectory() as t:
   p=pathlib.Path(t)/'table.csv';m.writecsv(p,[{'last_allow':None,'status':'no_allow_observed'}]);r=list(csv.DictReader(p.read_text().splitlines()))[0];self.assertEqual(r['last_allow'],'');self.assertEqual(r['status'],'no_allow_observed')
 def test_refuse_replace(self):
  with tempfile.TemporaryDirectory() as t:
   p=pathlib.Path(t)/'table.csv';m.writecsv(p,[{'x':1}]);self.assertRaises(FileExistsError,m.writecsv,p,[{'x':2}])
if __name__=='__main__':unittest.main()
