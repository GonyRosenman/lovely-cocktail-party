"""Ablation: conservative rule using only existing outputs and a short, mixed embedding."""
from guards import *

def basic(x,rows,lower=.20,high=.49,base=True,second=.45):
    l,s,le,se=evidence(x)
    prior=np.asarray([float(k in h) for _,names,h,_ in rows for k in names])
    ok_prior=(prior>.5)&base
    overlap,single=x[:,13],x[:,14]
    support=(overlap>=.4)
    same=(x[:,3]>=.08)&(x[:,29]>=.08)
    label=(ok_prior&((s>=lower)|(support&(l>.5)&(x[:,6]>.2))))
    # A strong mixed voice with two independently agreeing embeddings.
    onset=(s>=high)&(se>.30)&(x[:,29]>=.09)&((l>=.20)|(s>.54))&(x[:,12]<.50)
    recover=(l>=second)&(le>.30)&(s>=.30)&same&(x[:,12]<.45)
    pair=(support&(l>=second)&(le>=.30)&(x[:,3]>=.08)&(s>.13)&(x[:,6]>.2))
    return (label|onset|recover|pair)*(l+s+prior*.1)

def chart(key,data):
    x,y,r=data
    print('base',key,measure(data))
    for lo in [.20,.25,.30]:
        for high in [.46,.50]:
            for second in [.42,.45,.48]:
                p=basic(x,r,lo,high,True,second)
                d=measure(data,p,.1)
                print(key,lo,high,second,*[d[k] for k in ['true_name','false_name','exact','pair_ok','wrong_pair','stranger_fp']])
if __name__=='__main__':
    for k,f in lists().items():
        if all((HERE/('all'+path.stem+'.npz')).exists() for path in f):
            chart(k,read_set(k,f))
