from prepare import *
import base64
from candidate import Evidence
from scipy.special import softmax,expit
from sklearn.linear_model import LogisticRegression

def dataset(path,remove=None,override=None):
    folder=DATA/path.stem
    z=np.load(HERE/('all'+path.stem+'.npz'))
    db=z['gallery'];names=z['labels'].tolist()
    if remove:
        j=names.index(remove)
        names.pop(j)
        db=np.delete(db,j,axis=0)
    if override is not None:
        db=override;names=['external-'+str(i) for i in range(len(db))]
    features=np.load(folder/'acoustics.npz')['features']
    weights=np.array(json.loads((APP/'models/room.json').read_text())['weights'])
    room=softmax(np.c_[np.ones(len(features)),features]@weights.T,axis=1)
    cache=json.loads(path.read_text())
    model=Evidence()
    rows=[];x=[];y=[]
    mixed=z['q'];seg=z['seg']
    for i,row in enumerate(cache):
        if i%80==0:model.reset()
        e=row['event']
        q=np.array([np.frombuffer(base64.b64decode(l['embedding_f32']),dtype='<f4') for l in e['lanes']])
        f=model.features(db,q,e,mixed[i],seg[i],features[i],room[i])
        t=set(row['truth'])
        y.extend([s in t for s in names])
        x.extend(f)
        rows.append((t,names,set(row['labels']),int(room[i].argmax())))
    return np.stack(x),np.asarray(y),rows

def merge(data):
    x,y,rows=zip(*data)
    return np.vstack(x),np.concatenate(y),sum(rows,[])

def features(files,omit=False):
    data=[]
    for path in files:
        if not (HERE/('all'+path.stem+'.npz')).exists():continue
        if omit:
            names=np.load(HERE/('all'+path.stem+'.npz'))['labels'].tolist()
            if len(names)<2:continue
            for name in names:
                x,y,rows=dataset(path,name)
                mask=np.array([name in t for t,_,_,_ in rows])
                data.append((x[np.repeat(mask,len(names)-1)],y[np.repeat(mask,len(names)-1)],[r for i,r in enumerate(rows) if mask[i]]))
        else:data.append(dataset(path))
    if data:return merge(data)

def measure(data,p=None,threshold=.5):
    x,y,rows=data
    j=0;labels=0;correct=0;wrong=0;miss=0;pair=0;pair_ok=0;exact=0;stranger=0;stranger_fp=0;full=0;pair_fp=0
    for t,names,base,count in rows:
        scores=p[j:j+len(names)] if p is not None else None
        j+=len(names)
        h=base if p is None else {names[l] for l in np.argsort(-scores)[:2] if scores[l]>=threshold}
        a=max(count,len(h))
        exact+=int(t==h and a==len(t))
        correct+=len(h&t);wrong+=len(h-t)
        miss+=len(t-h);labels+=len(t)
        if len(t)==2 and t.issubset(names):
            pair+=1;pair_ok+=int(t==h)
        if len(h)==2:
            full+=1;pair_fp+=int(t!=h)
        if t and not t.intersection(names):
            stranger+=1;stranger_fp+=int(bool(h))
    return dict(frames=len(rows),true_name=correct,false_name=wrong,miss_name=miss,exact=exact,pair_ok=pair_ok,eligible=pair,wrong_pair=pair_fp,all_pairs=full,stranger_fp=stranger_fp,strangers=stranger)
def show(data,model,title):
    if data is None:return
    x,y,rows=data
    print(title,'base',measure(data))
    p=model.predict_proba(x)[:,1]
    for threshold in [.5,.6,.7,.8,.9,.95]:
        print(title,threshold,measure(data,p,threshold),flush=True)

if __name__=='__main__':
    dev=features([f for f in files if f.stem in TRAIN])
    test=features([f for f in files if f.stem not in TRAIN and f.parent.name=='meeting-cache'])
    other=features([f for f in files if f.parent.name=='additional'])
    model=LogisticRegression(C=3,max_iter=1000)
    model.fit(dev[0],dev[1])
    print('model',model.coef_,model.intercept_)
    for data,title in [(dev,'dev'),(test,'test'),(other,'extra')]:
        show(data,model,title)
