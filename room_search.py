from fit_rooms import *
from itertools import product
from scipy.special import logit
if len(sys.argv)!=3:raise SystemExit('python3 room_search.py MEETINGS_DIR ORIGINAL_TEN_MEETING_CACHE')
root=Path(sys.argv[1])
original=Path(sys.argv[2])
groups={}
for path in root.glob('*/acoustics.npz'):
    name=path.parent.name
    a=np.load(path);f=a['features'].astype('d');f[:,5]=0
    y=a['truth'];t=f[:,[0,2,6,7,9,10,11,12]]
    avg=t.copy();prev=t.copy()
    for j in range(len(f)):
        if j%80==0:continue
        avg[j]=avg[j-1]*.82+t[j]*.18
        prev[j]=t[j-1]
    diff=t-avg
    log=logit(np.clip(f[:,[0,9,10,11,12]],.005,.995))*.35
    groups[name]=([np.c_[np.ones(len(f)),f],log,np.c_[diff,avg,prev],np.c_[t*t,t[:,3:]*t[:,:1]]],y)
files=list(sorted(groups))
def get(group,kind):
    return np.vstack([np.column_stack([groups[name][0][k] for k in kind]) for name in group]),np.concatenate([groups[name][1] for name in group])
def stat(y,h):
    return (sum(y==h),sum((h==0)&(y==0)),sum((h==2)&(y==2)),sum((h==0)&(y>0)),sum((h>0)&(y==0)))
def learn(kind,k,train,test):
    x,y=get(train,kind)
    w=fit(x,np.minimum(2,y),3,k)
    t,z=get(test,kind)
    return t@w.T,z
def experiment():
    search=[]
    for kind,k in product([[0],[0,1],[0,2],[0,1,2],[0,1,2,3],[0,3]],[1.,2.5,10.]):
        folds=[learn(kind,k,sorted(TRAIN-{name}),[name]) for name in sorted(TRAIN)]
        out=np.vstack([a for a,b in folds]);truth=np.concatenate([b for a,b in folds])
        for zero,two in product([1.,1.15,1.4],[1.,1.3,1.5,1.8]):
            c,q,o,m,f=stat(truth,np.argmax(out+np.log([zero,1,two]),1))
            search.append((float(c+.3*q+.3*o-.3*m),kind,k,zero,two,tuple(map(int,(c,q,o,m,f)))))
    best=max(search)
    base=next(x for x in search if x[1:5]==([0],2.5,1.15,1.8))
    for x in (base,best):
        print(x)
        _,kind,k,zero,two,stats=x
        for test in ([name for name in files if name not in TRAIN and (original/(name+'.json')).is_file()],[name for name in files if not (original/(name+'.json')).exists()]):
            out,y=learn(kind,k,sorted(TRAIN),test)
            print(list(map(int,stat(y,np.argmax(out+np.log([zero,1,two]),1)))))
if __name__=='__main__':experiment()
