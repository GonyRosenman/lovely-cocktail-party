"""Rebuild accepted galleries in memory and extract short embeddings from public test clips."""
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
APP=HERE.parent.parent/'outputs/VoiceLab'
sys.path.insert(0,str(APP))
from engines import *
import json,time
from concurrent.futures import ThreadPoolExecutor
import native as love
from service import Profiles
from fit_rooms import TRAIN
DATA=HERE.parent/'meetings'
CACHES=[HERE.parent/'meeting-cache',HERE.parent/'inspo/additional']
files=sorted([f for c in CACHES for f in c.glob('*.json')],key=lambda p:(p.stem not in TRAIN,p.parent.name=='additional',p.stem))
def prep(path,kind='all'):
 out=HERE/(kind+path.stem+'.npz')
 if out.exists():return
 start=time.perf_counter()
 folder=DATA/path.stem
 meta=json.loads((folder/'case.json').read_text())
 cache=json.loads(path.read_text())
 db=Profiles(':memory:')
 seg=Graph('pyannote',1)
 red=Encoder('red',1)
 cam=Encoder('cam',1)
 def template(x):return love.template(cam(x),red(x))
 for r in meta['refs']:
  x=read(folder/r['path'])
  _,stats=love.route(x,seg(x))
  if not love.enrollable(stats,len(x)):continue
  try:db.enroll(r['speaker'],[template(x)])
  except ValueError:continue
 assert db.labels==cache[0]['gallery'], (path.stem,db.labels,cache[0]['gallery'])
 times=[];short=[];links=[];means=[]
 for example in meta['examples']:
  wav=read(folder/example['path'])
  for i in range(1,len(example['truth'])+1):
   tick=time.perf_counter()
   x=wav[max(0,i*4000-48000):i*4000]
   tail=x[-11200:]
   q=template(tail)
   short.append(q)
   # Segmentation uses the same backwards-looking context as room_context.Acoustics.stream
   p=seg(x)
   act=p[:,1:4]+p[:,4:]@np.array([[1,1,0],[1,0,1],[0,1,1]],'f')
   links.append(np.pad(act,((175-len(act),0),(0,0))))
   times.append((time.perf_counter()-tick)*1000)
 np.savez(out,gallery=db.db,labels=db.labels,q=np.stack(short),seg=np.stack(links),runtime=times)
 print(path.stem,'done %.1fs'%(time.perf_counter()-start),np.percentile(times,[50,95]),flush=True)
 db.close()
if __name__=='__main__':
 with ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(prep,files))
