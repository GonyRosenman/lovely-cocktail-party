"""Inspect pair risk while withholding people. Never sends an identity back to the recognizer."""
from study import *
def alternate(data,omit=False):
    alt={}
    for name,bank in data.items():
        db,q,m,r=bank
        if omit and len(db)<3:continue
        for i in (range(len(db)) if omit else [-1]):
            groupname=group(name)
            src=next((n for n in data if n.startswith('ICSI')!=name.startswith('ICSI')))
            gallery=data[src][0]if not omit else np.delete(db,i,axis=0)
            x=rows(bank,replace=gallery)
            tags=r.copy()
            if not omit:
                tags[:,2]+=bit[tags[:,1]]
                tags[:,1]=0
                tags[:,0]=0
            else:
                def remove(p):
                    return (p&((1<<i)-1))|((p>>(i+1))<<i)
                tags[:,2]+=((tags[:,1]>>i)&1)
                tags[:,1]=remove(tags[:,1]);tags[:,0]=remove(tags[:,0])
            # No help from previous decisions on counterfactual galleries.
            tags[:,4]=0
            alt[name+':'+str(i)]=(x,m,tags,len(gallery),None,None)
    return alt
def detail(flat):
    v,m,r,x=flat
    base=r[:,0];t=r[:,1]
    pa,ok,strong,weak,i,j=options(flat)
    u=np.arange(len(i))
    for b in (.15,.5,.7,.85):
        for threshold in (0.,1.,2.,3.):
            good=ok&(strong>1.75)&(weak>=threshold)&(m[:,3]>b)
            h=np.where(good,pa,base)
            z=metrics(r,h)
            added=h&~base
            print('p2',b,'w',threshold,'pair',z['pair'],'ok+',sum(bit[added&t]),'wrong+',sum(bit[added&~t]),'stranger+',sum((added>0)&(t==0)&(r[:,2]>0)),'silent+',sum((added>0)&(t==0)&(r[:,2]==0)))
def main():
    data=load(Path(sys.argv[1]));ds=design(data)
    groups=set(map(group,ds))
    omit={g:fit(ds,groups-{g})for g in groups}
    for name in ('original','foreign','omitted'):
        variant=ds if name=='original' else alternate(data,name=='omitted')
        variant={k if name=='original' else k.split(':')[0]+'_'+k.split(':')[-1]:v for k,v in variant.items()}
        print(name,flush=True)
        def select(g):
            if g in omit:return omit[g]
            return omit[group(g.split('_')[0])]
        detail(flatten(variant,select))
if __name__=='__main__':main()
