"""Recent speaker activity model on independently timed meeting transcripts.
Use to audit lag after turns. Warning only. The original names are retained."""
import resource_guard
resource_guard.enter()
import numpy as np,json,sys
from fit_rooms import TRAIN,fit,softmax,Path
from collections import Counter
from room_context import presence_features as features
def assess(root,cache):
    items=[]
    for path in sorted(cache.glob('*.json')):
        f=np.load(root/path.stem/'acoustics.npz')['features']
        for v,row in zip(f,json.loads(path.read_text())):
            e=row['event']
            for j,l in enumerate(e['lanes']):
                if l['display'] and l['identity'] is not None:
                    items.append((features(v,e,j),int(l['identity'] in row['truth']),path.stem in TRAIN))
    x,y,dev=map(np.array,zip(*items))
    assert TRAIN<={p.stem for p in cache.glob('*.json')}
    w=fit(x[dev],y[dev],2,1.25)
    Path("models/presence.json").write_text(json.dumps(dict(trained_on=sorted(TRAIN),weights=(w[1]-w[0]).tolist()),indent=2))
    probs=softmax(x@w.T,axis=1)[:,1]
    for name,m in (('development',dev),('test',~dev)):
        print(name,len(x[m]))
        for p in (0,.50):
            mask=m&(probs>=p)
            print(p,'correct',sum(y[mask]),'false',sum(1-y[mask]),'precision',round(y[mask].mean(),3))
if __name__=='__main__':assess(*map(Path,sys.argv[1:]))
