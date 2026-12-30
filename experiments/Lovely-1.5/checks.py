"""Local integration checks with only bundled demo files. No microphone."""
from engines import ROOT, read, np
from service import Pipeline, Profiles, HOP
import native
import unittest,tempfile, pathlib

def wave(name):return read(ROOT/'demo'/f'{name}.flac')
class Check(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=pathlib.Path(self.tmp.name)/'db.sqlite'
        self.profiles=Profiles(self.db)
        self.pipe=Pipeline(self.profiles)
    def tearDown(self):
        self.pipe.close()
        self.profiles.close()
        self.tmp.cleanup()
    def test_store(self):
        s=self.pipe
        s.enroll('A',[wave('A0'),wave('A1')])
        first=self.profiles.db.copy()
        with self.assertRaises(ValueError):s.enroll('A',[wave('A2'),wave('B0')])
        self.profiles.load()
        np.testing.assert_array_equal(self.profiles.db,first)
        s.enroll('A',[wave('A2')])
        self.assertEqual(self.profiles.counts,[3])
        with self.assertRaises(ValueError):s.enroll('noise',[np.zeros(48000,'f')])
        with self.assertRaises(ValueError):s.enroll('bad',[wave('mix')])
        second=Profiles(self.db)
        self.assertEqual(second.counts,[3])
        self.assertEqual(second.forget('A')['removed'],1)
        self.assertEqual(second.labels,[])
        second.close()
    def test_stream(self):
        for speaker in ['A','B']:
            self.pipe.enroll(speaker,[wave(speaker+str(i)) for i in range(3)])
        before=self.profiles.db.copy()
        session=wave('session')
        events=[self.pipe.step(session[j:j+HOP]) for j in range(0,len(session),HOP)]
        picks=[{a['identity'] for a in e['lanes'] if a['identity']} for e in events]
        self.assertIn({'A'},picks[:10])
        self.assertTrue(all(not a for a in picks[12:22]))
        self.assertIn({'B'},picks[24:34])
        self.assertIn({'A','B'},picks[36:])
        self.assertEqual(events[-1]['route'],'quiet')
        self.assertTrue(all(e['window_ms']<=2500 for e in events))
        np.testing.assert_array_equal(before,self.profiles.db)
    def test_rank(self):
        rng=np.random.default_rng(611)
        row=lambda:native.template(rng.normal(size=192),rng.normal(size=192))
        q=row()
        db=np.array([row() for i in range(500)])
        code,t=native.rank(db,q,1500)
        scores=(db@q)*.5
        self.assertEqual(list(t[:6:2]),list(np.argsort(-scores)[:3]))
        np.testing.assert_allclose(t[1:6:2],sorted(scores,reverse=True)[:3],atol=1e-6)
        self.assertEqual(native.rank(np.empty((0,384),'f'),q,2000)[0],6)
        with self.assertRaises(ValueError):native.template(np.full(192,np.nan),q[:192])
if __name__=='__main__':unittest.main()
