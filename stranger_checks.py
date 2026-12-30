"""Open-set comparisons. Each person is removed for the whole clip, never per tick."""
import resource_guard
resource_guard.enter()
import json, argparse,base64
import numpy as np
from pathlib import Path
from collections import Counter
from fit_rooms import TRAIN
from current_voice import CurrentVoice
from room_context import Conference
import native as love

def restore(names,db,e,q):
    split=len(q)==2
    hits=[love.rank(db,x,e['window_ms'],split) for x in q]
    skip=love.resolve(hits[0][0],hits[1][0],hits[0][1],hits[1][1]) if split else 1
    stats=np.array([e['activity'][k] for k in love.STATS],'f')
    fading=love.fading(stats,2 if split else 1)
    for j,hit in enumerate(hits):
        l=love.fields(hit,names)
        if (j==0 and fading) or (skip>1 and j==3-skip):l['identity']=None
        if split and (e['balance']<.022 or abs(e['correlation'])>.88) and j!=np.argmax(e['lane_rms']):l['identity']=None
        e['lanes'][j]=l
    return {l['identity'] for l in e['lanes'] if l.get('identity') is not None}

def run(root,caches,embeddings,out):
    c=Conference();report={}
    tables={file.stem:file for cache in caches for file in cache.glob('*.json') if file.stem not in TRAIN}
    for name,path in sorted(tables.items()):
        material=np.load(embeddings/('all'+name+'.npz'))
        names=material['labels'].tolist();db=material['gallery'];short=material['q']
        assert len(names)<8
        unrelated='ICSI-Bro004' if name.startswith('AMI') else 'AMI-IS1009a'
        other=np.load(embeddings/('all'+unrelated+'.npz'))['gallery']
        data=json.loads(path.read_text())
        f=np.load(root/name/'acoustics.npz')['features']
        variants=[('different_corpus',['unrelated'+str(i) for i in range(len(other))],other,None)]
        for target in names:
            ids=[i for i,k in enumerate(names) if k!=target]
            if len(ids)>=2:variants.append(('one_missing',[names[i] for i in ids],db[ids],target))
        for kind,gallery,bank,target in variants:
            group=report.setdefault(kind,Counter())
            stable=0
            for i,r in enumerate(data):
                if not i or r['clip']!=data[i-1]['clip']:gate=CurrentVoice();stable=0
                e=dict(r['event']);e['lanes']=e['lanes'].copy()
                q=[np.frombuffer(base64.b64decode(l['embedding_f32']),'<f4') for l in e['lanes']]
                truth=set(r['truth'])
                if e.get('room'):e['active']=e['room']['original']
                before=restore(gallery,bank,e,q)
                prob=np.zeros(3,'f');love.room_vote(f[i],c.weights,prob)
                gate.choose(bank,gallery,e,q,short[i],f[i],prob)
                after={l['identity'] for l in e['lanes'] if l.get('identity') is not None}
                if not truth or target is not None and truth!={target}:stable=0;continue
                stable+=1
                group.update(frames=1,old=int(bool(before)),new=int(bool(after)))
                if stable>=4:group.update(sustained=1,old_sustained=int(bool(before)),new_sustained=int(bool(after)))
    print(report);out.write_text(json.dumps(report,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for key in ('root','embeddings','out'):p.add_argument(key,type=Path)
    p.add_argument('caches',nargs='+',type=Path)
    run(**vars(p.parse_args()))
