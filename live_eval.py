"""Benchmark the actual streaming engine with and without parallel lanes."""
import json,time,os
from service import Pipeline,Profiles,HOP
from engines import ROOT,np,read
from corpus import DATA,TEST,cached
from evaluate import gallery
from segment_eval import pair
from pathlib import Path
import native as love

bank=Path(os.getenv('VOICE_BANK', ROOT/'../../work/bank'))
def excerpt(stem,probe):
    if (bank/'ready').exists():return np.load(bank/(stem+'.npy'),allow_pickle=False)
    speaker,chapter,_=stem.split('-')
    x=read(DATA/speaker/chapter/(stem+'.flac'))
    return x[1600:41600] if probe else x[:64000]
def samples():
    audio={i:[excerpt(x,True) for x in cached('cam',i)['files'][3:]] for i in TEST}
    for group,n in [('single',64),('novel',48),('pair',48),('mixed',24),('neither',12),('pair2',32),('mixed2',24),('neither2',12)]:
        again=group.endswith('2')
        for i in range(n):
            unknown=group=='novel' or group.startswith('neither')
            a=TEST[16+i%12] if unknown else TEST[i%16]
            k=(9 if again else 0)+i//(12 if group=='novel' else 16)
            x=audio[a][k]
            if group in ('single','novel'):
                yield group,i,[a],x
                continue
            if group.startswith('pair'):
                b=TEST[(i+(6 if again else 1)+(i//16)*(5 if again else 4))%16]
            else:b=TEST[16+(i+(7 if again else 5 if unknown else 0))%12]
            y=audio[b][(13 if again else 5)+i//16]
            db=([-6,0,6] if again else [0,6,-6])[i%3]
            yield group,i,[a,b],pair(x,y,db)

def load(fast):
    book=Profiles(':memory:')
    book.labels=TEST[:16]
    db=gallery(book.labels)
    pipe=Pipeline(book,True,fast=fast)
    extra=json.loads((ROOT/'results/growth.json').read_text())['added']
    for i,u in enumerate(book.labels):
        for j,f in enumerate(extra[str(u)]):
            db[i]=love.add(db[i],pipe.fingerprint(excerpt(f,False)),3+j,.45)
    book.db=db
    return pipe

def timing():
    out={}
    for fast in [False,True]:
        pipe=load(fast)
        for n in ('solo-a','mix'):
            x=read(ROOT/'demo'/(n+'.flac'))
            events=[pipe.analyze(x) for _ in range(23)]
            costs=[e['cpu_wall_ms'] for e in events[3:]]
            out[f'{n}_{"parallel" if fast else "original"}']={k:np.round(np.percentile([c[k] for c in costs],[50,95]),2).tolist() for k in costs[0]}
        pipe.close();pipe.book.close()
    (ROOT/'results/live_timing.json').write_text(json.dumps(out,indent=2))
    print(out,flush=True)
def run():
    engine=load(True)
    results=[]
    for group,i,ids,x in samples():
        if i%16==0:print(group,i,flush=True)
        engine.reset()
        es=[engine.step(x[j:j+HOP]) for j in range(0,len(x),HOP)]
        results.append(dict(group=group,idx=i,speakers=ids,events=es))
    engine.close();engine.book.close()
    (ROOT/'results/live_eval.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in results))
if __name__=='__main__':
    timing(); run()
