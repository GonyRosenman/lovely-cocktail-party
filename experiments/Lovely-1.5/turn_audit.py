"""Measure stale names on public meetings without updating the live recognizer.
The comparison replays only the label layer, before display/tracking, one fixed gallery per clip.
"""
import argparse,base64,json
from pathlib import Path
from collections import Counter
from stranger_checks import restore,Conference,CurrentVoice,love,np
from fit_rooms import TRAIN,fit
from scipy.special import expit

SIDE={'ICSI-Bro004','ICSI-Bdb001','AMI-IS1009a','AMI-TS3003b'}

def dataset(root,cache,fingerprints,c):
    name=cache.stem
    bank=np.load(fingerprints/('all'+name+'.npz'))
    names=bank['labels'].tolist()
    database=bank['gallery']
    acoustic=np.load(root/name/'acoustics.npz')['features']
    short=bank['q']
    data=json.loads(cache.read_text())
    assert len(data)==len(short)==len(acoustic)
    for target in [None]+names:
        ids=[i for i,k in enumerate(names) if k!=target]
        if not 2<=len(ids)<=7:continue
        gallery=[names[i] for i in ids]
        db=database[ids]
        for i,row in enumerate(data):
            if not i or row['clip']!=data[i-1]['clip']:
                gate=CurrentVoice()
                history=[];previous={}
            e=dict(row['event']);e['lanes']=e['lanes'].copy()
            if e.get('room'):e['active']=e['room']['original']
            truth=set(row['truth'])
            q=[np.frombuffer(base64.b64decode(l['embedding_f32']),'<f4') for l in e['lanes']]
            restore(gallery,db,e,q)
            f=acoustic[i]
            post=np.zeros(3,'f');love.room_vote(f,c.weights,post)
            gate.choose(db,gallery,e,q,short[i],f,post)
            evidence={}
            now={}
            for j,l in enumerate(e['lanes']):
                k=l.get('identity')
                if k is None:continue
                v=gallery.index(k)
                scores=short[i]@db.T
                a=short[i,:192]@db[v,:192]
                b=short[i,192:]@db[v,192:]
                long=q[j]@db[v]
                s=scores[v];rival=max(np.delete(scores,v))
                past=previous.get(k,[s]);peak=max(past)
                margin=s-rival
                features=[1.,(s-.35)*5,(long-.4)*5,(min(a,b)-.12)*6,margin*5,(s-peak)*5,
                          (s-past[-1])*4,(long-s)*4,len(past)/4.,float(k in previous),
                          float(l.get('match_source')=='paired'),float(len(q)==2),post[0],post[2],
                          float(e['activity']['tail_speech']),float(e['activity']['tail_overlap']),
                          float(l.get('lane_support',0)),(s-peak)*post[2]*6]
                evidence[k]=features
                now[k]=(past+[s])[-4:]
            previous=now
            if target is None or truth=={target}:
                yield (target is not None,truth,evidence,set().union(*history),history[-1] if history else set())
            history=(history+[truth])[-4:]

def score(cases,weights,protect_pairs):
    out=Counter()
    for withheld,truth,evidence,prior,prev in cases:
        guess=set(evidence)
        kept={k for k,v in evidence.items() if expit(np.dot(weights,v))>=.50}
        if protect_pairs and len(guess)>1:kept=guess
        if withheld:
            out.update(unknown_windows=1,false_before=int(bool(guess)),false_after=int(bool(kept)),
                       recent_before=int(bool(guess&prior)),recent_after=int(bool(kept&prior)),
                       previous_before=int(bool(guess&prev)),previous_after=int(bool(kept&prev)))
        else:
            out.update(windows=1,right_before=len(guess&truth),right_after=len(kept&truth),
                   wrong_before=len(guess-truth),wrong_after=len(kept-truth),
                   pairs_before=int(len(truth)==2 and truth==guess),pairs_after=int(len(truth)==2 and truth==kept),
                   exact_before=int(truth==guess),exact_after=int(truth==kept))
    return dict(out)

def run(root,caches,fingerprints,out):
    c=Conference()
    files={p.stem:p for folder in caches for p in folder.glob('*.json')}
    assert TRAIN.issubset(files) and SIDE.issubset(files)
    dev=[];side=[];others=[]
    for name,p in sorted(files.items()):
        dest=dev if name in TRAIN else side if name in SIDE else others
        dest.extend(dataset(root,p,fingerprints,c))
    examples=[(v,int(k in truth)) for withheld,truth,evidence,*_ in dev for k,v in evidence.items()]
    x,y=map(np.array,zip(*examples))
    weights=fit(x,y,2,5.)
    groups={'dev':dev,'side':side,'other':others,'combined':side+others}
    result={method:{k:score(data,weights[1]-weights[0],protect_pairs) for k,data in groups.items()}
            for method,protect_pairs in [('all',False),('solo_only',True)]}
    result['meetings']={'dev':sorted(TRAIN),'side':sorted(SIDE),'other':sorted(set(files)-TRAIN-SIDE)}
    result['weights']=(weights[1]-weights[0]).tolist()
    out.write_text(json.dumps(result,indent=2))
    print(result['solo_only']['side']);print(result['solo_only']['combined'])

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('root','fingerprints','out'):p.add_argument(k,type=Path)
    p.add_argument('caches',nargs='+',type=Path)
    run(**vars(p.parse_args()))
