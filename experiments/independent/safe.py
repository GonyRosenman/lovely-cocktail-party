from simple import *
def conservative(x,rows,lower=.25,high=.50,first=.48,second=.42,support=.40,mode=0):
    l,s,le,se=evidence(x)
    prior=np.asarray([float(k in h) for _,names,h,_ in rows for k in names])
    overlap=x[:,13]>=support
    label=(prior>.5)&((s>=lower)|(overlap&(l>.50)&(x[:,6]>.2)))
    onset=(s>=high)&(se>.30)&(x[:,29]>=.09)&((l>=.20)|(s>.54))&(x[:,12]<.50)
    recover=(l>=first)&(le>=.30)&(s>=.30)&(x[:,3]>=.08)&(x[:,29]>=.08)&(x[:,12]<.45)
    anchor=label|onset|recover
    counts=np.array([len(r[1]) for r in rows])
    trusted=np.repeat(np.add.reduceat(anchor.astype(int),np.cumsum(counts)-counts),counts)>0
    pair=(overlap&(l>=second)&(le>=.30)&(x[:,3]>=.08)&(s>.13)&(x[:,6]>.2)&trusted)
    return (anchor|pair)*(l+s+prior*.1)
if __name__=='__main__':
    for key,fs in lists().items():
        d=read_set(key,fs);x,y,r=d;print(key,measure(d))
        for first in [.44,.45,.47,.48]:
            for second in [.37,.39,.42]:
                p=conservative(x,r,first=first,second=second)
                m=measure(d,p,.1)
                print(key,first,second,*[m[k] for k in ['true_name','false_name','exact','pair_ok','wrong_pair','stranger_fp']])
