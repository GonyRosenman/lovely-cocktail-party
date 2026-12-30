"""Fit only on named development sessions, never on a user's private archive."""
import resource_guard
resource_guard.enter()
import numpy as np,json,sys
from pathlib import Path
from scipy.optimize import minimize
from scipy.special import softmax
TRAIN={'AMI-ES2004b','AMI-ES2004c','AMI-EN2002b','ICSI-Bed003','ICSI-Bmr005'}
def fit(x,y,n,regularizer=4.):
    truth=np.eye(n)[y]
    def loss(w):
        w=w.reshape(n,-1)
        p=softmax(x@w.T,axis=1)
        cost=-np.sum(truth*np.log(np.maximum(1e-15,p)))+.5*regularizer*np.sum(w[:,1:]**2)
        grad=(p-truth).T@x;grad[:,1:]+=regularizer*w[:,1:]
        return cost,grad.ravel()
    res=minimize(loss,np.zeros(x.shape[1]*n),method='L-BFGS-B',jac=True,options={'maxiter':300})
    assert res.success,res.message
    return res.x.reshape(n,-1)
def metrics(t,a):
    return dict(frames=len(t),correct=int(np.sum(t==a)),quiet=int(np.sum(t==0)),quiet_ok=int(np.sum((t==0)&(a==0))),
        overlap=int(np.sum(t>=2)),overlap_ok=int(np.sum((t==a)&(t>=2))),missed_speech=int(np.sum((t>0)&(a==0))),
        confusion=[[int(np.sum((np.minimum(t,3)==i)&(a==j))) for j in range(3)] for i in range(4)])
def dataset(path):
    f=np.load(path)
    return np.c_[np.ones(len(f['truth'])),f['features']],f['truth']
def train(root,model):
    sources={p.parent.name:dataset(p) for p in sorted(root.glob('*/acoustics.npz'))}
    assert TRAIN<=sources.keys()
    x=np.vstack([v[0] for k,v in sources.items() if k in TRAIN])
    y=np.concatenate([v[1] for k,v in sources.items() if k in TRAIN])
    # Class weights make overlap and quiet frames visible in the decision space.
    x[:,6]=0  # remove absolute level so identical audio at a different gain is comparable
    w=fit(x,np.minimum(2,y),3,2.5)
    w[:,0]+=np.log([1.15,1,1.8])
    model.write_text(json.dumps(dict(features=13,trained_on=sorted(TRAIN),weights=w.tolist()),indent=2))
    for dev in (True,False):
        selection=[k for k in sources if (k in TRAIN)==dev]
        if not selection:continue
        actual=np.concatenate([sources[k][1] for k in selection])
        pred=np.vstack([sources[k][0] for k in selection])@w.T
        print('dev' if dev else 'test',selection,metrics(actual,np.argmax(pred,axis=1)))
if __name__=='__main__':train(Path(sys.argv[1]),Path(sys.argv[2]))
