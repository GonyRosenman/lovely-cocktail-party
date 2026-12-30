"""Replay frozen lanes, with independently rebuilt galleries, closer-tail fingerprints and Love checks."""
from prepare import *
from near import advise,bind
import base64
from collections import Counter
from meetings import summarize
invoke=bind()
weights=np.array(json.loads((APP/'models/room.json').read_text())['weights'],'f')
def reidentify(names,db,event,q):
    if not len(q):return []
    assert len(db)<8 # streak promotion disabled by original model at these sizes
    split=len(q)==2
    ranks=[love.rank(db,x,event['window_ms'],split) for x in q]
    skip=love.resolve(ranks[0][0],ranks[1][0],ranks[0][1],ranks[1][1]) if split else 1
    stats=np.array([event['activity'][key] for key in love.STATS],'f')
    fading=love.fading(stats,2 if split else 1)
    selected=[j for j,(code,trace) in enumerate(ranks) if code==1 and
                not (j==0 and fading) and not (skip>1 and j==3-skip)]
    if len(selected)==2 and (event['balance']<.022 or abs(event['correlation'])>.88):
        selected=[np.argmax(event['lane_rms'])]
    return [names[int(ranks[j][1][0])] for j in selected]
def replay(path,mode):
    z=np.load(HERE/('all'+path.stem+'.npz'))
    names=z['labels'].tolist();db=z['gallery'];mix=z['q']
    raw=json.loads(path.read_text())
    features=np.load(DATA/path.stem/'acoustics.npz')['features']
    probs=np.zeros(3,'f')
    mismatch=0;rows=[];log=[]
    if mode=='unrelated':
        other='AMI-IS1009d' if path.stem.startswith('AMI-EN') else 'AMI-EN2002a'
        O=np.load(HERE/('all'+other+'.npz'))
        external=['outside'+str(j) for j in O['labels']];outside_db=O['gallery']
    for i,row in enumerate(raw):
        event=row['event']
        count=love.room_vote(features[i],weights,probs)
        q=np.array([np.frombuffer(base64.b64decode(l['embedding_f32']),dtype='<f4') for l in event['lanes']])
        N=names;D=db
        if mode in ('omitted','held_steady'):
            if mode=='held_steady' and (i%80<3 or len(row['truth'])!=1 or not all(raw[j]['truth']==row['truth'] for j in range(i-3,i))):continue
            if not row['truth'] or not set(names).intersection(row['truth']):continue
            keep=[j for j,s in enumerate(names) if s not in row['truth']]
            if not keep:continue
            N=[names[j] for j in keep];D=db[keep]
        if mode=='unrelated':
            N=external;D=outside_db
            if not row['truth']:continue
        old=reidentify(N,D,event,q)
        if mode=='actual':
            mismatch+=int(set(old)!=set(row['labels']))
            old=row['labels']
        proposals=advise(invoke,D,N,q,mix[i],event['lane_rms'],old,float(probs[0]),float(probs[2]))
        new=[p['id'] for p in proposals]
        t=row['truth']
        items=[dict(truth=t,gallery=N,labels=labels,active=max(count,len(labels))) for labels in (old,new)]
        rows.append(items)
        if mode=='actual':
            log.append(dict(meeting=path.stem,clip=row['clip'],ms=row['at_ms'],truth=t,old=old,new=new,
                active=items[1]['active'],advice=proposals))
    return rows,mismatch,log

def both(rows):
    return {key:summarize([x[j] for x in rows]) for j,key in enumerate(['original','near_review'])}

if __name__=='__main__':
    result={};windows=[]
    for mode in ['actual','omitted','held_steady','unrelated']:
        groups={k:[] for k in ['development','test','additional','nondev']}
        errors=0;by_meeting={}
        for path in files:
            group='development' if path.stem in TRAIN else ('test' if path.parent.name=='meeting-cache' else 'additional')
            rows,delta,log=replay(path,mode)
            groups[group].extend(rows)
            if group!='development':groups['nondev'].extend(rows)
            by_meeting[path.stem]=both(rows);errors+=delta;windows+=log
        result[mode]={k:both(v) for k,v in groups.items()}
        result[mode]['meetings']=by_meeting
        if mode=='actual':
            result[mode]['baseline_differences']=errors
            assert errors==0
        for k,v in groups.items():
            print(mode,k,[(row.get('frames'),row.get('correct_labels'),row.get('false_labels'),row.get('exact'),row.get('both_labels'),row.get('known_overlap'),row.get('false_on_unknown'),row.get('unknown_frames')) for row in both(v).values()],'baseline mismatch',errors,flush=True)
        (HERE/'near-results.json').write_text(json.dumps(result,indent=2))
        if mode=='actual':(HERE/'near-windows.jsonl').write_text(''.join(json.dumps(w)+'\n' for w in windows))
