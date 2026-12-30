"""Model selection uses only the twelve development speakers."""
from corpus import *
import itertools
def unit(x):
    return x/np.linalg.norm(x,axis=-1,keepdims=True).clip(1e-9)
def matrix(name,ids):
    data=[cached(name,u) for u in ids]
    q=unit(np.stack([d['out'] for d in data]))
    gallery=unit(unit(np.stack([d['ref'] for d in data])).mean(axis=1))
    t=np.concatenate([d['lat'] for d in data])
    return q@gallery.T,t
def summary(scores):
    same=np.diagonal(scores,axis1=0,axis2=3).transpose(2,0,1)
    diff=scores.copy()
    for i in range(len(diff)):diff[i,:,:,i]=-2
    imp=diff.max(axis=-1)
    return [(np.round(np.percentile(g,[5,50,95]),3).tolist(),
             np.round(np.percentile(f,[50,95,100]),3).tolist(),
             (g>f).sum().item(),(g>f.max()+.02).sum().item())
             for g,f in zip(same.reshape(-1,4).T,imp.reshape(-1,4).T)]
def compare():
    result={}
    runs={}
    for name in ['cam','we','res','eres','red']:
        if (CACHE/f'{name}-{DEV[-1]}.npz').exists():
            scores,lat=matrix(name,DEV)
            runs[name]=scores
            result[name]={'median_ms':np.round(np.median(lat,axis=0),2).tolist(),'dev':summary(scores)}
    for n1,n2 in itertools.combinations(runs,2):
        result[n1+'+'+n2]={'dev':summary((runs[n1]+runs[n2])*.5)}
    for name,r in result.items():
        print(name,r.get('median_ms'),r['dev'])
    (ROOT/'results/selection.json').write_text(json.dumps({'windows_ms':DUR,'trials_per_duration':192,
    'columns':['genuine p05 p50 p95','nearest wrong p50 p95 max','rank1','genuine above max impostor + 0.02'],'runs':result},indent=2))
if __name__=='__main__':compare()
