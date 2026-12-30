"""Diagnostic ceilings on archived public fingerprints. Labels are read only for scoring."""
import sys,os,json,base64
from collections import Counter
from pathlib import Path
assert os.environ.get('VL_GUARD_PID')
work=Path(__file__).resolve().parents[2]/'work'
sys.path.insert(0,str(work/'side-overlap/engine'))
from engines import np
import native as love

def inspect(name):
    path=next(p for p in (work/'meeting-cache'/(name+'.json'),work/'inspo/additional'/(name+'.json')) if p.exists())
    rows=json.loads(path.read_text())
    with np.load(work/'fresh-agent'/('all'+name+'.npz'))as archive:
        db=archive['gallery'];labels=archive['labels'].tolist()
    assert labels==rows[0]['gallery']
    c=Counter()
    for row in rows:
        t=set(row['truth'])
        if len(t)!=2:continue
        c['pairs']+=1
        if not t.issubset(labels):continue
        c['both_enrolled']+=1
        e=row['event']
        if len(e['lanes'])!=2:
            c['under_two_lanes']+=1
            continue
        c['two_lanes']+=1
        ranked=[]
        for lane in e['lanes']:
            q=np.frombuffer(base64.b64decode(lane['embedding_f32']),'<f4')
            fields=love.fields(love.rank(db,q,e['window_ms'],True),labels)
            ranked.append([x['id']for x in fields['nearest']])
        if ranked[0][0]==ranked[1][0]:c['same_top']+=1
        for depth in (1,2,3):
            c['reachable_top_'+str(depth)]+=int(any({i,j}==t for i in ranked[0][:depth] for j in ranked[1][:depth]))
    return dict(c)
if __name__=='__main__':
    metrics={m:inspect(m) for m in sys.argv[1:]}
    total=Counter()
    for m in metrics.values():total.update(m)
    (Path(os.environ['RUN_DIR'])/'coverage.json').write_text(json.dumps(dict(meetings=metrics,total=dict(total)),indent=2))
    print(dict(total))
