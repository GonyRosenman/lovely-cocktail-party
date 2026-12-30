"""Paired creative sound tests. Public examples only, never enroll from local recordings."""
import os,json,sys,struct,time,copy,argparse
from pathlib import Path
from engines import ROOT,np,read
from live_room import Room
from service import HOP
from scipy.signal import butter,sosfilt,fftconvolve

def simulate(x,db=0,hz=7350,wet=.0,tail=.15,snr=45,seed=0):
    rng=np.random.default_rng(seed)
    y=sosfilt(butter(3,[120,hz],fs=16000,btype='bandpass',output='sos'),x)
    ir=rng.standard_normal(int(16000*tail))*np.exp(-6.9*np.arange(int(16000*tail))/(16000*tail))
    ir[:144]=0
    z=fftconvolve(y,ir)[:len(x)]
    y=y+z*(wet*np.linalg.norm(y)/max(np.linalg.norm(z),1e-7))
    y=y*.075/max(np.sqrt(np.mean(y*y)),1e-7)
    y=y*10**(db/20)+rng.standard_normal(len(x))*.075*10**(-snr/20)
    return np.clip(y,-.98,.98).astype('<f4')

def design():
    # Independent directions over GF(3). Every pair of levels occurs three times.
    for n in range(27):
        i,j,k=n//9,n//3%3,n%3
        yield [i,j,k,(i+j)%3,(i+k)%3,(j+k)%3,(i+j+k)%3,(i+2*j+k)%3]
def plan():
    for n,(a,b,c,d,e,f,g,h) in enumerate(design()):
        yield dict(index=n,speaker=n%12,other=(n+1+f)%12,db=[-6,-13,-20][a],hz=[2300,3400,6000][b],wet=[.2,.75,1.35][c],tail=[.15,.35,.6][d],snr=[30,38,46][e],ratio=[-6,0,6][g],delay=[0,200,450][h])
    for n in range(12):
        yield dict(index=n+27,speaker=n+12,other=12+(n+5)%12,db=[-9,-17,-22][n%3],hz=[2700,3850,5100][n//4],wet=[.35,.9,1.15][(n+1)%3],tail=.42,snr=[31,39,42][(n*2)%3],ratio=[-5,0,5][n//4],delay=[100,350][n%2])
def source(i,k,small):
    if small:
        name=['solo-a','solo-b','guest'][i%3]
        return read(ROOT/'demo'/f'{name}.flac')[:40000]
    from live_eval import excerpt,TEST,cached
    return excerpt(cached('cam',TEST[i])['files'][3+k],True)
def mix(a,b,ratio,delay):
    start=int(delay*16)
    shift=np.pad(b,(start,0))[:len(a)]
    tot=a+shift*10**(ratio/20)
    return (tot/max(1,np.max(np.abs(tot))/.94)).astype('<f4')
def scene(row,small=False):
    i=row['speaker'];j=row['other']
    if small and i%3==j%3:j+=1
    a=simulate(source(i,1,small));b=simulate(source(j,3,small))
    params={k:row[k] for k in ('db','hz','wet','tail','snr')}
    moving=simulate(source(i,6,small),**params,seed=row['index'])
    overlap=mix(simulate(source(i,10,small),hz=row['hz'],wet=row['wet']*.6),simulate(source(j,14,small)),row['ratio'],row['delay'])
    return [a,moving,b,overlap]
def extract(room,clips):
    room.begin('mic',True)
    events=[];vectors=[];seq=0
    for k,clip in enumerate(clips):
        for j in range(0,len(clip)+8000,HOP):
            seq+=1
            block=clip[j:j+HOP] if j<len(clip) else np.zeros(4000,'f')
            e=room.feed(struct.pack('<II',seq,0)+block.tobytes())['event']
            _,qs=room.engine.last
            e['part']=k
            events.append(e);vectors.append(np.stack(qs) if qs else np.zeros((0,384),'f'))
    return events,vectors
def outcome(events):
    parts=[[] for _ in range(4)];seen=set();pairs=[];hallucinations=0
    for e in events:
        ks=[l['track_number'] for l in e['lanes'] if l.get('track') and l['display']]
        parts[e['part']].extend(ks);seen.update(ks)
        if e['part']==3 and len(ks)==2:pairs.append(ks)
        if e['part']<3 and e['active']==2:hallucinations+=1
    def best(a):return max(set(a),key=a.count) if a else None
    a,far,b,_=map(best,parts)
    return dict(n=len(seen),extra=len(seen)>2,miss=len(seen)<2,stable=a is not None and far==a,
      separate=b is not None and a is not None and b!=a,swapped=b is not None and a==b,
      both=a is not None and b is not None and a!=b and any(set(p)=={a,b} for p in pairs),
      no_far=far is None,solo_double=hallucinations>0,assignments=[a,far,b],overlap=pairs)
def summarize(rows):
    return {name:dict(n=len(chunk),**{k:sum(r['out'][k] for r in chunk) for k in ['stable','extra','miss','swapped','no_far','separate','both','solo_double']}) for name,chunk in [('design',rows[:27]),('holdout',rows[27:])] if chunk}
def save(path,rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(summary=summarize(rows),runs=rows),indent=2));tmp.replace(path)
def run(out,cache,small,replay=False,source_events=False):
    room=Room(':memory:');result=[]
    if cache:cache.mkdir(exist_ok=True,parents=True)
    for r in plan():
        if small and r['index']>=27:break
        if cache:path=cache/f"scene{r['index']}.npz"
        if replay:
            with np.load(path,allow_pickle=False) as z:
                es=json.loads(str(z['events']));vectors=z['vectors']
            if not source_events:
                room.begin('mic',True);i=0
                for e in es:
                    for l in e['lanes']:
                        for key in ('track','track_number','display','session_similarity_pct','temporary_status','basis'):l.pop(key,None)
                    n=len(e['lanes'])
                    room.engine.last=([np.zeros(1,'f')]*n,vectors[i:i+n]);i+=n
                    room.assign(e)
        else:
            es,qs=extract(room,scene(r,small))
            if cache:np.savez(path,events=json.dumps(es),vectors=np.concatenate(qs))
        result.append(dict(params=r,out=outcome(es)))
        save(out,result)
        print(r['index'],summarize(result),flush=True)
    room.close()
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--output',type=Path,required=True);p.add_argument('--cache',type=Path)
    p.add_argument('--small',action='store_true');p.add_argument('--replay',action='store_true');p.add_argument('--original',action='store_true')
    a=p.parse_args();run(a.output,a.cache,a.small,a.replay,a.original)
