"""Causal regression of the shipped runtime using cached public meeting decisions.
Rows contain no user audio. Never use a private recording as an enrollment source.
"""
import argparse,base64,copy,json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from scipy.optimize import linear_sum_assignment
from meetings import summarize,Room,read,np
from service import Profiles
from current_voice import CurrentVoice
from room_context import Conference
from fit_rooms import TRAIN
import native as love

def fingerprints(room,folder,cache):
    if cache.is_file():return np.load(cache)
    room.main.conn.execute('delete from voices_v1');room.main.conn.commit();room.main.load()
    meta=json.loads((folder/'case.json').read_text())
    for r in meta['refs']:
        try: room.engine.enroll(r['speaker'],[read(folder/r['path'])])
        except ValueError: continue
    short=[]
    for sample in meta['examples']:
        x=read(folder/sample['path'])
        for j in range(4000,len(x)+1,4000):short.append(room.engine.fingerprint(x[max(0,j-11200):j]))
    cache.parent.mkdir(exist_ok=True,parents=True)
    np.savez(cache,gallery=room.book.db,labels=room.book.labels,q=np.array(short))
    return np.load(cache)

def clear(row,masked):
    e=copy.deepcopy(row['event'])
    if e.get('room'):e['active']=e['room']['original']
    for l in e['lanes']:
        for k in ('track','track_number','session_similarity_pct','display','check_turn','current_score','room_reference_updated','candidate_support_ms','temporary_status'):l.pop(k,None)
        if masked:l.update(identity=None,nearest=[],reason='empty_gallery')
    return e

def isolated(gallery,names,local=True):
    r=Room.__new__(Room)
    r.main=SimpleNamespace(labels=names,db=gallery,conn=SimpleNamespace(execute=lambda s:SimpleNamespace(fetchone=lambda:[0])))
    r.engine=SimpleNamespace(book=r.main,reset=lambda:None)
    r.conference=r.current=None
    r.clear()
    r.local_enabled=local
    return r

def track_metrics(states,people):
    matrix=np.zeros((len(people),max([k for _,tracks in states for k in tracks]+[0])),dtype=int)
    for truth,tracks in states:
        if len(truth)==1 and len(tracks)==1:matrix[people.index(truth[0]),tracks[0]-1]+=1
    i,j=linear_sum_assignment(-matrix)
    matched=matrix[i,j].sum()
    return Counter(conversations=1,distinct_reference=len(people),tracks=matrix.shape[1],
                   one_speaker_windows=sum(len(t)==1 for t,_ in states),
                   attributed=int(matrix.sum()),aligned=int(matched),misaligned=int(matrix.sum()-matched))

def compare(root,cache,tailcache,save):
    all_results={}
    room=Room(':memory:');conference=Conference()
    for data in sorted(cache.glob('*.json')):
        group='development' if data.stem in TRAIN else 'comparison'
        folder=root/data.stem
        npz=fingerprints(room,folder,tailcache/('all'+data.stem+'.npz'))
        db=npz['gallery'];names=npz['labels'].tolist();short=npz['q']
        rows=json.loads(data.read_text());x=np.load(folder/'acoustics.npz')['features']
        assert names==rows[0]['gallery'] and len(rows)==len(x)==len(short)
        cases={}
        for i,row in enumerate(rows):
            case=row['clip']
            if case not in cases:
                cases[case]=([],[],[],[])
                tracker=isolated(db,names)
                masked=[isolated(np.empty((0,384),'f'),[],v) for v in [False,True]]
                gate=CurrentVoice()
            before,after,anon0,anon1=cases[case]
            e=clear(row,False)
            q=[np.frombuffer(base64.b64decode(l['embedding_f32']),'<f4') for l in e['lanes']]
            obs=([np.empty(0,'f')for l in q],q)
            prob=np.zeros(3,'f');raw=love.room_vote(x[i],conference.weights,prob)
            prev=dict(row,active=max(len(row['labels']),raw) if e['peak'] else 0)
            before.append(prev)
            tracker.engine.last=obs
            gate.choose(db,names,e,q,short[i],x[i],prob)
            tracker.assign(e);conference.apply(e,x[i],0.)
            preds=[l['identity'] for l in e['lanes']if l.get('display') and l['identity'] is not None]
            assert len(preds)==len(set(preds)) and len(preds)<=e['active']
            after.append(dict(row,active=e['active'],labels=preds))
            for participant,series in zip(masked,(anon0,anon1)):
                participant.engine.last=obs
                m=clear(row,True)
                participant.assign(m);conference.apply(m,x[i],0.)
                series.append((row['truth'],[l['track_number'] for l in m['lanes'] if l.get('display') and l.get('track_number')]))
        reports=all_results.setdefault(group,dict(before=Counter(),after=Counter(),anonymous_before=Counter(),anonymous_after=Counter(),cases=[]))
        for kind,(before,after,a,b)in cases.items():
            people=sorted(set(n for t,_ in a for n in t))
            stats=dict(before=summarize(before),after=summarize(after),anonymous_before=track_metrics(a,people),anonymous_after=track_metrics(b,people))
            for key,values in stats.items():reports[key].update(values)
            reports['cases'].append(dict(case=kind,meeting=data.stem,**stats))
    room.close()
    save.write_text(json.dumps(all_results,indent=2))
    for key,report in all_results.items():
        print(key,{k:v for k,v in report.items()if k!='cases'})
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('root','cache','tailcache','save'):p.add_argument(name,type=Path)
    compare(**vars(p.parse_args()))
