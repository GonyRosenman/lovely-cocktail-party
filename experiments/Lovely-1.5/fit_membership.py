"""Fit the 51-term causal speech membership score using public development clips.
Use the fingerprints written by meeting_recheck.py and the original meeting cache.
Never pass these scripts a private voice gallery. The shipped core uses only the
coefficients and the live session, without meeting IDs or language metadata.
"""
import resource_guard
resource_guard.enter()
import numpy as np, json, base64
from pathlib import Path

from fit_rooms import TRAIN,fit
import argparse
def matrix(e,f,s,c,d,last):
 # s, c and d are (n_lanes, n_gallery).
 feats=[];ids=[];current={}
 for j in range(len(s)):
  r=s[j];i=np.argmax(r);v=r[i];a=c[j,i];z=d[j,i]
  m=(v-np.partition(r,-2)[-2]) if len(r)>1 else max(0,v-.24)
  same=np.argmax(c[j])==i and np.argmax(d[j])==i
  two=len(s)>1
  if two:
   other=s[1-j];ov=other.max();dup=i==other.argmax();ovsame=other[i]
   energy=e['lane_rms'][j]/max(max(e['lane_rms']),1.e-6)
  else:ov=ovsame=0;dup=False;energy=1.
  strong=last.get(i)
  old,delta,history=(v,0,0) if strong is None else (strong[0],v-strong[0],strong[1])
  if i not in current or current[i][0]<v:current[i]=(v,.65*history+.35*v)
  a0=e['activity'];lm=e['window_ms']/2500
  speech=a0['tail_speech'];overlap=a0['tail_overlap']
  feats.append([1,(v-.40)*5,m*4,(min(a,z)-.38)*3,(a-z)*3,float(same),energy,1-energy,dup,two,ov,ovsame,lm,e['correlation'],speech,overlap,a0['speech'],a0['overlap'],a0['dominant_tail'],f[0],f[2],f[4],f[6],f[7],f[8],f[9],f[10],f[11],f[12],(old-.4)*4,delta*5,history*2,history*energy,energy*lm,energy*f[9],(1-energy)*f[10],(1-energy)*overlap,(1-energy)*f[12],(1-energy)*a0['overlap'],(1-energy)*v, (1-energy)*f[0],(1-energy)*f[6],(1-energy)*m, v*f[9], v*lm, m*lm, v*overlap, v*f[0],m*f[0],v*f[10], m*f[10]])
  ids.append(i)
 return np.array(feats),ids,current
def gather(file,withhold=False):
 rows=json.loads(file.read_text())
 Z=np.load(fingerprints/('all'+file.stem+'.npz'))
 db=Z['gallery'];names=list(Z['labels']); assert rows[0]['gallery']==names
 X=np.load(meetings/file.stem/'acoustics.npz')['features']

 records=[];last={}
 for i,row in enumerate(rows):
  e=row['event'];ls=e['lanes'];truth=set(row['truth'])
  if row['clip']!=rows[i-1]['clip'] or not i:last={}
  q=np.array([np.frombuffer(base64.b64decode(l['embedding_f32']),'<f4') for l in ls]).reshape(-1,384)
  c=q[:,:192]@db[:,:192].T;d=q[:,192:]@db[:,192:].T;s=(c+d)/2
  if len(s):
   assert abs(s[0].max()-ls[0]['nearest'][0]['similarity_pct']*.01)<.001
  idx=[j for j,n in enumerate(names) if not withhold or j not in withhold]
  if not idx: continue
  features,ids,last=matrix(e,X[i],s[:,idx],c[:,idx],d[:,idx],last)
  label=[names[idx[j]] for j in ids]
  records.append((features,label,truth,[names[h] for h in idx],e,None,file.stem))
 return records
def train(dev,reg=5):
 rows=[(v,int(k in truth))for feat,label,truth,*_ in dev for v,k in zip(feat,label)]
 x,y=map(np.array,zip(*rows))
 w=fit(x,y,2,reg)
 return w[1]-w[0]

if __name__=='__main__':
 p=argparse.ArgumentParser()
 for name in ('meetings','cache','fingerprints','out'):p.add_argument(name,type=Path)
 a=p.parse_args()
 meetings=a.meetings
 fingerprints=a.fingerprints
 orig=[];distractors=[]
 for key in sorted(TRAIN):
  file=a.cache/(key+'.json')
  raw=gather(file)
  orig.extend(raw)
  for omitted in range(len(raw[0][3])):
   for case in gather(file,(omitted,)):
    if case[2] and not set(case[3]).intersection(case[2]):distractors.append(case)
 weights=train(orig+distractors,2.5)
 a.out.write_text(json.dumps(dict(kind='logistic',features=51,trained_on=sorted(TRAIN),weights=weights.tolist()),indent=2))
