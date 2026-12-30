"""Local numerical fitting and group checks. All acoustic inputs come from public meeting archives."""
from pathlib import Path
import os,sys,ctypes as ct,json
if not os.getenv('VL_GUARD_PID'):raise SystemExit('requires the shared resource guard')
from engines import np
import native as love
here=Path(__file__).resolve().parent
run=Path(os.environ['RUN_DIR'])
lib=ct.CDLL(str(here/'libpairs.dylib'))
features=lib.voice_duet_features
features.argtypes=love.buf*7
features.restype=ct.c_int32
bit=np.array([n.bit_count() for n in range(128)],dtype=int)
keys=1<<np.arange(7)
def group(name):
    return name[:-1] if name.startswith('AMI') else name
# Split by entire AMI series, including all recorded sessions from a team.
def train_group(s):
    return s in ('AMI-ES2004','AMI-TS3003','ICSI-Bed003','ICSI-Bro004')
def rows(bank,omit=None,replace=None):
    db,q,m,r=bank
    if replace is not None:
        db=replace
    if omit is not None:
        db=np.delete(db,omit,axis=0)
    n=len(db)
    h=np.zeros(28,'f')
    x=np.zeros((len(q),7,52),'f')
    for i,(item,meta,ref) in enumerate(zip(q,m,r)):
        if ref[5] or meta[0]<1:h.fill(0)
        if meta[0]<1:continue
        ok=features(db,db.size,item[0],384,item[1],384,item[2],384,meta,len(meta),h,28,x[i],n*52)
        assert ok==1 and not lib.blood_last_trap_code()
    return x
def load(folder):
    data={}
    for path in sorted(folder.glob('*.npz')):
        with np.load(path) as z:
            db,q,m,r=[np.ascontiguousarray(z[k])for k in ('db','q','meta','ref')]
            assert m.shape[1]==31 and len(r)==320
        data[path.stem]=(db,q,m,r)
    assert len(data)==19
    return data
def design(data,augment=False):
    result={}
    for name,bank in data.items():
        db,q,m,r=bank
        x=rows(bank)
        truth=r[:,1]
        tar=(truth[:,None]&keys)>0
        at=(m[:,0]==2)[:,None]&(np.arange(7)<len(db))[None,:]
        v=x[at,:51]
        result[name]=(x,m,r,len(db),v,tar[at].astype('f'))
    return result
def fit(dataset,groups,penalty=40):
    use=[t for name,t in dataset.items() if group(name) in groups]
    x=np.vstack([t[4] for t in use]).astype('d')
    y=np.concatenate([t[5] for t in use]).astype('d')
    avg=x.mean(axis=0);scale=x.std(axis=0).clip(.06)
    x=(x-avg)/scale
    z=np.column_stack([np.ones(len(y)),x])
    beta=np.zeros(z.shape[1])
    reg=np.eye(beta.size)*penalty;reg[0,0]=1e-6
    for _ in range(10):
        p=1/(1+np.exp(-np.clip(z@beta,-25,25)))
        d=np.linalg.solve(z.T@(z*(p*(1-p))[:,None])+reg,z.T@(p-y)+reg@beta)
        beta-=d
        if max(abs(d))<1e-5:break
    w=beta[1:]/scale
    return np.r_[beta[0]-w@avg,w].astype('f')
def flatten(dataset,choose):
    items=[]
    for name,(x,m,r,n,_,_) in dataset.items():
        w=choose(group(name))
        if w is None:continue
        v=x[:,:,:51]@w[1:]+w[0]
        v[:,n:]=-100.
        v[m[:,0]!=2]=-100.
        items.append((v,m,r,x))
    return tuple(np.concatenate(t) for t in zip(*items))
def metrics(r,h):
    t=r[:,1];u=r[:,2];n=bit[t]+u
    pure=(n==2)&(u==0)
    unknown=(n>0)&(t==0)
    return dict(frames=len(t),eligible=int(sum(pure)),pair=int(sum(pure&(h==t))),wrong=int(sum(bit[h&~t])),hit=int(sum(bit[h&t])),false_silent=int(sum(bit[h[n==0]])),wrong_unknown=int(sum((h!=0)&unknown)),strangers=int(sum(unknown)),false_speech=int(sum(bit[(h&~t)[n>0]])),miss=int(sum(n-bit[h&t])))
def options(flat):
    v,m,r,x=flat
    lane=x[:,:,51]
    top=np.argmax(v,axis=1)
    u=np.arange(len(v))
    peer=np.argmax(np.where(lane!=lane[u,top,None],v,-101),axis=1)
    pair=keys[top]|keys[peer]
    strong=v[u,top]
    weak=v[u,peer]
    allowed=(m[:,0]==2)&(r[:,4]==0)&(r[:,6]==0)&(lane[u,top]!=lane[u,peer])&(m[:,2]<.12)&((r[:,0]&~pair)==0)
    return pair,allowed,strong,weak,top,peer
def show(flat):
    v,m,r,x=flat
    base=r[:,0];t=r[:,1]
    pair,ok,strong,weak,top,peer=options(flat)
    print('base',metrics(r,base))
    for threshold in (0.,.5,1.,1.5,2.,2.5,3.):
        activate=ok&(strong>1.4)&(weak>=threshold)&(m[:,3]>.4)
        h=np.where(activate,pair,base)
        eligible=(bit[t]==2)&(r[:,2]==0)
        new=(h!=base)
        v0=metrics(r,h)
        print(threshold,*(v0[k]for k in ('pair','wrong','hit','wrong_unknown')), 'adds',sum(new), 'among correct pairs',sum(new&eligible&(h==t)), 'both new',sum(new&(base==0)))
    for cut in (-3.,-2.,-1.,0.,1.):
        reject=(v<cut)&(m[:,0]==2)[:,None]
        h=base&~np.sum(reject*keys,axis=1)
        z=metrics(r,h)
        print('veto',cut,*(z[k]for k in ('pair','wrong','hit','wrong_unknown')))
def main():
    src=Path(sys.argv[1])
    data=load(src)
    ds=design(data)
    for i,(a,(u,*_)) in enumerate(data.items()):
        for b,(v,*_) in list(data.items())[i+1:]:
            if group(a)==group(b):continue
            peak=(u@v.T).max()*.5
            if peak>.48:print('close enrollments',a,b,round(peak,3))
    groups=set(map(group,ds));dev={g for g in groups if train_group(g)}
    weight=fit(ds,dev)
    print('train groups',sorted(dev))
    show(flatten(ds,lambda g:weight if g in dev else None))
    print('other groups')
    show(flatten(ds,lambda g:weight if g not in dev else None))
    print('all group holdouts')
    omit={g:fit(ds,groups-{g}) for g in groups}
    show(flatten(ds,lambda g:omit[g]))
    np.savez(run/'fit.npz',single=weight,all=fit(ds,groups),**omit)
if __name__=='__main__':main()
