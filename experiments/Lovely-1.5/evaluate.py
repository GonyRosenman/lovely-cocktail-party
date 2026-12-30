from corpus import *
from native import *
import csv
from collections import Counter
def joined(uid):
    a,b=[cached(m,uid) for m in ['cam','red']]
    assert np.array_equal(a['files'],b['files'])
    return [(a[k],b[k]) for k in ['ref','out']],a['files']
def gallery(ids):
    centers=[]
    for uid in ids:
        refs=joined(uid)[0][0]
        c=np.zeros(384,'f')
        for k,ab in enumerate(zip(*refs)):
            c=add(c,template(*ab),k)
        centers.append(c)
    return np.array(centers)
def eval_single():
    labels=TEST[:16]
    db=gallery(labels)
    rows=[]; summary={}
    for u in TEST:
        (_,probes),files=joined(u)
        for j in range(16):
            for k,d in enumerate(DUR):
                q=template(probes[0][j,k],probes[1][j,k])
                code,trace=rank(db,q,d)
                top=labels[int(trace[0])]
                rows.append(dict(uid=u,file=files[j+3],ms=d,known=u in labels,top1=top,score=round(float(trace[1]),6),
                                 margin=round(float(trace[7]),6),reason=WHY[code],accepted=code==1))
    for d in DUR:
        known=[r for r in rows if r['ms']==d and r['known']]
        novel=[r for r in rows if r['ms']==d and not r['known']]
        summary[d]=dict(known=len(known),unknown=len(novel),rank1=sum(r['top1']==r['uid'] for r in known),
            correct=sum(r['accepted'] and r['top1']==r['uid'] for r in known),
            wrong=sum(r['accepted'] and r['top1']!=r['uid'] for r in known),
            abstained=sum(not r['accepted'] for r in known),false_accepts=sum(r['accepted'] for r in novel),
            max_unknown=max(r['score'] for r in novel))
    print(summary)
    with open(ROOT/'results/identification.csv','w') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    (ROOT/'results/identification.json').write_text(json.dumps(summary,indent=2))
def scale():
    q=template(*[cached(m,DEV[0])['out'][0,2] for m in ['cam','red']])
    rng=np.random.default_rng(904)
    out={}
    for n in [16,1000,10000,100000]:
        db=rng.standard_normal((n,2,192),dtype='f')
        db/=np.linalg.norm(db,axis=2,keepdims=True)
        db=db.reshape(n,384)
        db[-1]=q
        t=[]
        for _ in range(40):
            start=time.perf_counter()
            code,tr=rank(db,q,1500)
            t.append((time.perf_counter()-start)*1e3)
            assert code==1 and int(tr[0])==n-1
        out[n]=np.round(np.percentile(t[3:],[50,95]),3).tolist()
    print(out)
    (ROOT/'results/scale.json').write_text(json.dumps(out,indent=2))
if __name__=='__main__':
    scale()
    eval_single()
