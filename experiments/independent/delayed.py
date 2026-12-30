"""Trial a second, delayed estimate for retrospective review."""
from verify import *
def shifted(data,hops):
    x,y,rows=data
    assert len(rows)%80==0
    out=[];j=0
    for i in range(0,len(rows),80):
        n=len(rows[i][1])
        q=x[j:j+n*80].reshape(80,n,-1)
        j+=n*80
        pieces=[q]
        for k in hops:
            pieces.append(np.concatenate([q[k:],q[-1:].repeat(k,axis=0)]))
        out.append(np.concatenate(pieces,axis=2).reshape(80*n,-1))
    return np.vstack(out),y,rows
def delayed(key,F,omit,hops):
    name=HERE/('delay'+str(hops)+key+'.pickle')
    if omit and name.exists():return pickle.loads(name.read_bytes())
    if not omit:return shifted(read_set(key,F,False),hops)
    data=[]
    for path in F:
        if not (HERE/('all'+path.stem+'.npz')).exists():continue
        names=np.load(HERE/('all'+path.stem+'.npz'))['labels'].tolist()
        if len(names)<2:continue
        for name_ in names:
            x,y,rows=shifted(dataset(path,name_),hops)
            mask=np.array([name_ in t for t,_,_,_ in rows])
            data.append((x[np.repeat(mask,len(names)-1)],y[np.repeat(mask,len(names)-1)],[r for i,r in enumerate(rows) if mask[i]]))
    if not data:return
    res=merge(data)
    if all((HERE/('all'+f.stem+'.npz')).exists() for f in F):name.write_bytes(pickle.dumps(res))
    return res
if __name__=='__main__':
    sets=lists()
    for hops in [[1],[1,2,4]]:
        print('delay',hops)
        dev=delayed('dev',sets['dev'],False,hops)
        omit=delayed('dev',sets['dev'],True,hops)
        model=fit_aug(dev,omit,1)
        for key in ['dev','test','more']:
            if not all((HERE/('all'+f.stem+'.npz')).exists() for f in sets[key]):continue
            d=delayed(key,sets[key],False,hops)
            p=model.predict_proba(d[0])[:,1]
            grid(key,d,p)
            # evaluate thresholds on held-back voices
            if key=='dev':
                p=model.predict_proba(omit[0])[:,1]
                grid('devTrue',omit,p)
