"""Probe state reset, fallback, rejection and gallery safety. Headless only."""
from pathlib import Path
import os,sys
assert os.environ.get('VL_GUARD_PID')
base=Path(__file__).resolve().parents[2]/'work/side-overlap'
sys.path.insert(0,str(base/('merged' if '--merged' in sys.argv else 'engine')))
from live_room import Room,np
from overlap_runtime import OverlapReview,energy,plan,pair,stale
from concurrent.futures import Future
test=OverlapReview()
vec=np.array([0.,.4,1.,.2,0.,0.,.52,.2,.4,.4,.1,1.],'f')
other=vec.copy()
other[0]=1
x=np.sin(np.arange(12000,dtype='f')*.09)
y=np.cos(np.arange(12000,dtype='f')*.11)
a=np.zeros(4,'f')
assert energy(x,y,a)
assert pair(vec,other,a)
assert not pair(vec,vec,a)
bad=vec.copy()
bad[1]=np.nan
assert not pair(bad,other,a)
old=a.copy()
assert energy(-.001*x,.001*y,a) and np.allclose(a,old,rtol=.001)
y[-4000:]=0.
assert energy(x,y,a) and not pair(vec,other,a)
assert energy(y,x,a) and not pair(other,vec,a)
assert stale(0.2,.92,a[0],a[2],.22)==2
assert stale(.9,.09,0.05,.5,.02)==1
assert not stale(float('nan'),0.,.1,.1,.5)
assert not energy(x[:3999],y[:3999],a)
test.memory[2]=500
job=Future()
job.set_exception(RuntimeError('mock failure'))
test.prepare(job,np.zeros(42,'f'))
assert not test.select(2,2500) and not test.available
assert test.memory[2]>=2000
s=Room(':memory:')
assert s.overlap_review is None
s.close()
s=Room(':memory:',review_overlap=True)
s.engine.prepare()
s.engine.prepare_short()
assert s.engine.shortred is s.engine.red
s.engine.release()
assert s.engine.shortred is None and s.engine.red is None and s.engine.pool is None
s.overlap_review.memory[0]=1
s.clear()
assert s.overlap_review.memory[0]==0 and s.overlap_review.memory[2]>=2000
assert not s.main.labels
s.close()
print('PASS invalid evidence, fresh and stale lanes, permutation, amplitude, context reset, opt-in and failed room estimator')
