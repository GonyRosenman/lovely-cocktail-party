"""Measure incremental diagnostic workload on fixed public examples."""
from replay import *
from near import review_event
from service import Pipeline
from types import SimpleNamespace
from room_context import Conference
def run():
    profile=Profiles(':memory:')
    engine=Pipeline(profile,consensus=True,fast=True)
    times=[];cases=0;mismatches=0
    expected={(r['meeting'],r['ms']):r['new'] for r in map(json.loads,(HERE/'near-windows.jsonl').read_text().splitlines())}
    for path in files:
        cache=json.loads(path.read_text())
        z=np.load(HERE/('all'+path.stem+'.npz'))
        engine.book=SimpleNamespace(db=z['gallery'],labels=z['labels'].tolist())
        meta=json.loads((DATA/path.stem/'case.json').read_text())
        example=meta['examples'][1]
        x=read(DATA/path.stem/example['path'])
        features=np.load(DATA/path.stem/'acoustics.npz')['features']
        for i in (9,25,40,58,73):
            j=80+i
            row=cache[j];event=row['event']
            assert row['clip']==example['kind']
            probs=np.zeros(3,'f')
            love.room_vote(features[j],weights,probs)
            event['room']=dict(available=True,zero=round(float(probs[0]),4),overlap=round(float(probs[2]),4))
            engine.last=([],[np.frombuffer(base64.b64decode(l['embedding_f32']),dtype='<f4') for l in event['lanes']])
            context=x[max(0,4000*(i+1)-48000):4000*(i+1)]
            t=time.perf_counter()
            out=review_event(invoke,engine,event,context)
            if out is not None:times.append((time.perf_counter()-t)*1000)
            cases+=1
            labels=[l['id'] for l in out or []]
            mismatches+=int(labels!=expected[(path.stem,row['at_ms'])])
    result=dict(frames=cases,active=len(times),disagreements=mismatches,
      diagnostic_ms_p50_p95=np.percentile(times,[50,95]).tolist())
    print(result)
    (HERE/'smoke.json').write_text(json.dumps(result,indent=2))
    engine.close();profile.close()
if __name__=='__main__':run()
