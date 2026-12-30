from verify import *
def evidence(x):
    a,b,_,d=x[:,:4].T
    c,e,_=x[:,27:30].T
    l=(a+b)/2
    s=(c+e)/2
    return l,s,np.minimum(a,b),np.minimum(c,e)
def gate(x,score,minsim=.4,each=.25,short=.20):
    l,s,le,se=evidence(x)
    ok=((l>=minsim)&(le>=each)&(s>=short))|((s>=minsim)&(se>=each))
    return score*ok
def measure_grid(model,data,key):
    x,y,rows=data
    p=model.predict_proba(x)[:,1]
    print('reference',key,measure(data))
    print('top2 always',key,measure(data,p,0)['pair_ok'])
    for args in [(.35,.25,.15),(.40,.25,.15),(.40,.25,.20),(.40,.25,.25),(.45,.30,.20),(.45,.3,.25),(.50,.3,.20)]:
        scores=gate(x,p,*args)
        for th in [.4,.5,.6,.65]:
            d=measure(data,scores,th)
            print(args,th,*[d[k] for k in ['true_name','false_name','exact','pair_ok','wrong_pair','stranger_fp']])
if __name__=='__main__':
    sets=lists()
    dev=read_set('dev',sets['dev']);omit=read_set('dev',sets['dev'],True)
    model=fit_aug(dev,omit,.25)
    for key in ['dev','test','more']:
        data=read_set(key,sets[key]);measure_grid(model,data,key)
