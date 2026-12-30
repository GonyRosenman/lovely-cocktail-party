"""Check the public ICSI decisions, including lane identity, score provenance and raw diagnostic vectors.
The reference CSV contains public corpus speaker indices only. No recording or embedding is distributed.
"""
import resource_guard
resource_guard.enter()
from pathlib import Path
from collections import Counter
from base64 import b64decode
import argparse,csv,json
import numpy as np

ROOT=Path(__file__).resolve().parent
def vector(text):
    q=np.frombuffer(b64decode(text,validate=True),dtype='<f4')
    assert q.shape==(384,) and np.isfinite(q).all()
    return q

def check(cache,reference):
    with reference.open(encoding='utf-8') as f:
        expected=list(csv.DictReader(f))
    assert len(expected)==1280
    c=Counter()
    for meeting in sorted({i['meeting'] for i in expected}):
        rows=json.loads((cache/('ICSI-'+meeting+'.json')).read_text())
        target=[i for i in expected if i['meeting']==meeting]
        assert len(rows)==len(target)==320
        for r,t in zip(rows,target):
            event=r['event']
            key=(meeting,t['clip'],t['start_ms'])
            assert (r['clip'],r['at_ms'])==(t['clip'],int(t['start_ms'])),key
            assert sorted(r['truth'])==t['truth'].split(),key
            assert sorted(r['labels'])==t['names_12'].split(),key
            assert r['active']==int(t['count_12']),key
            assert len(r['labels'])==len(set(r['labels'])),key
            assert 'recent_error' not in event and event['room']['available'],key
            c['decisions']+=1
            if not event['lanes']: continue
            if 2<=len(r['gallery'])<=7:
                vector(event['recent_embedding_f32'])
                assert 0<event['recent_window_ms']<=700,key
                c['short_vectors']+=1
                if event.get('recent_parallel'):c['prefetched']+=1
            for lane in event['lanes']:
                vector(lane['embedding_f32'])
                c['lane_vectors']+=1
                if not lane.get('match_source'): continue
                assert lane['identity'] in r['gallery'],key
                score=lane['matched_similarity_pct']
                assert np.isfinite(score) and -100.01<=score<=100.01,key
                nearest={match['id']:match['similarity_pct'] for match in lane['nearest']}
                if lane['identity'] in nearest:
                    assert abs(nearest[lane['identity']]-score)<.12,key
                c['matches']+=1
                if lane['identity']!=lane['nearest'][0]['id']:c['not_first']+=1
    assert c['prefetched'] and c['matches']
    return dict(c)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('cache',type=Path)
    p.add_argument('--reference',type=Path,default=ROOT/'results/icsi-windows.csv')
    a=p.parse_args()
    print(json.dumps(check(a.cache,a.reference),indent=2))
