from score import *
import pickle
def lists():
    sets={'dev':[f for f in files if f.stem in TRAIN],'test':[f for f in files if f.stem not in TRAIN and f.parent.name=='meeting-cache'],'more':[f for f in files if f.parent.name=='additional']}
    return sets

def read_set(k,F,omit=False,redo=False):
    path=HERE/(('omit-' if omit else 'base-')+k+'.pickle')
    if path.exists() and not redo:return pickle.loads(path.read_bytes())
    data=features(F,omit)
    if all((HERE/('all'+f.stem+'.npz')).exists() for f in F):path.write_bytes(pickle.dumps(data))
    return data
def grid(name,data,p,thresh=[.5,.6,.65,.7,.8,.9]):
    if data is None:return
    x,y,r=data
    print(name, 'true false exact pair wrongpair stranger/fp')
    for th in (thresh if "True" in name else [None,*thresh]):
        m=measure(data,p if th else None,th or .5)
        print(name,th,*[m[k] for k in ['true_name','false_name','exact','pair_ok','wrong_pair','strangers','stranger_fp']])
def fit_aug(dev,omit,aug=.5):
    x,y,_=merge([dev,omit])
    weight=np.r_[np.ones(len(dev[1])),np.ones(len(omit[1]))*aug]
    model=LogisticRegression(C=3,max_iter=1000)
    model.fit(x,y,sample_weight=weight)
    return model
if __name__=='__main__':
    sets=lists()
    dev=read_set('dev',sets['dev']);omit=read_set('dev',sets['dev'],True)
    print('augment',len(dev[0]),len(omit[0]),flush=True)
    model=fit_aug(dev,omit)
    print(model.coef_,model.intercept_,flush=True)
    for key in ['dev','test','more']:
        for rm in [False,True]:
            data=read_set(key,sets[key],rm)
            if not data:continue
            p=model.predict_proba(data[0])[:,1]
            grid(key+str(rm),data,p)
