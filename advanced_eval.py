"""Measure enrollment growth and consensus. Record a separate additional mixture set."""
from growth import learn
from stream_eval import *
def fresh():
    bank={u:clips(u)[1] for u in TEST}
    for typ,count in [('pair',32),('mixed',24),('neither',12)]:
        for i in range(count):
            a=TEST[i%16] if typ!='neither' else TEST[16+i%12]
            b=TEST[(i+6+(i//16)*5)%16] if typ=='pair' else TEST[16+(i+7)%12]
            db=[-6,0,6][i%3]
            x=pair(bank[a][9+i//16][1],bank[b][13+i//16][1],db)
            yield typ,i,[a,b],db,x
def run2():
    s=init()
    added=learn(s)
    assert all(len(samples)==3 for samples in added.values())
    s.consensus=True
    for name,source in [('updated',dataset),('fresh',fresh)]:
        file=ROOT/f'results/{name}.jsonl'
        with open(file,'w') as fp:
            for typ,i,ids,db,x in source():
                s.reset()
                events=[s.step(x[j:j+HOP]) for j in range(0,len(x),HOP)]
                fp.write(json.dumps(dict(group=typ,idx=i,speakers=ids,level_db=db,events=events))+'\n')
                fp.flush()
                if i%8==0:print(name,typ,i,flush=True)
        (ROOT/f'results/{name}.json').write_text(json.dumps(summarize(file),indent=2))
    s.close()
if __name__=='__main__':run2()
