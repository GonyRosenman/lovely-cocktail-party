"""Replay a verified profile update from three more, disjoint, utterances."""
from stream_eval import *
from corpus import DATA,DUR,read,sf
from evaluate import joined, rank, template
import native as love

def learn(s):
    s.book.counts=[3]*16
    db=s.book.db.copy()
    extra={}
    for i,u in enumerate(TEST[:16]):
        avoid=set(joined(u)[1])
        fs=sorted((DATA/str(u)).glob('*/*.flac'))
        fs=[f for f in fs if f.stem not in avoid and sf.info(f).frames>=64000]
        samples=[]
        for f in reversed(fs):
            x=read(f)[:64000]
            _,stats=love.route(x,s.seg(x))
            if not love.enrollable(stats,len(x)):continue
            try:db[i]=love.add(db[i],s.fingerprint(x),3+len(samples),.45)
            except ValueError:continue
            samples.append(f.stem)
            if len(samples)==3:break
        extra[u]=samples
    s.book.db=db
    return extra

def measure(db):
    summary={}
    for k,d in enumerate(DUR):
        ok=bad=false=0
        for u in TEST:
            a,b=joined(u)[0][1]
            for row1,row2 in zip(a,b):
                status,tr=rank(db,template(row1[k],row2[k]),d)
                if status!=1:continue
                if u not in TEST[:16]:false+=1
                elif TEST[int(tr[0])]==u:ok+=1
                else:bad+=1
        summary[d]=dict(correct=ok,wrong=bad,false_accepts=false)
    return summary
if __name__=='__main__':
    s=init()
    initial=measure(s.book.db)
    updates=learn(s)
    outcome=dict(before=initial,after=measure(s.book.db),added=updates)
    print(json.dumps(outcome))
    (ROOT/'results/growth.json').write_text(json.dumps(outcome,indent=2))
    s.close()
