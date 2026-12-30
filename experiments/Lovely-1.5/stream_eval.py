"""Real audio replay through the live scheduler. The segmentation model sees no labels."""
from service import *
from evaluate import gallery
from corpus import TEST, clips
from segment_eval import pair
import json
def init():
    profiles=Profiles(':memory:')
    profiles.labels=TEST[:16]
    profiles.db=gallery(profiles.labels)
    return Pipeline(profiles)
def dataset():
    bank={u:clips(u)[1] for u in TEST}
    for typ,count in [('single',64),('novel',48),('pair',48),('mixed',24),('neither',12)]:
        for i in range(count):
            a=TEST[16+i%12] if typ in ('novel','neither') else TEST[i%16]
            x=bank[a][i//(12 if typ=='novel' else 16)][1]
            ids=[a];db=0
            if typ in ('pair','mixed','neither'):
                if typ=='pair':b=TEST[(i+1+(i//16)*4)%16]
                elif typ=='neither':b=TEST[16+(i+5)%12]
                else:b=TEST[16+i%12]
                db=[0,6,-6][i%3]
                x=pair(x,bank[b][5+i//16][1],db)
                ids.append(b)
            yield typ,i,ids,db,x
def run(file):
    s=init()
    with open(file,'w') as fp:
        for typ,i,ids,db,x in dataset():
            s.reset()
            events=[s.step(x[j:j+HOP]) for j in range(0,len(x),HOP)]
            fp.write(json.dumps(dict(group=typ,idx=i,speakers=ids,level_db=db,events=events))+'\n')
            fp.flush()
            if i%8==0:print(typ,i,flush=True)
    s.close()
def summarize(file):
    out={}
    rows=[json.loads(r) for r in open(file)]
    for typ in ['single','novel','pair','mixed','neither']:
        first=[]; false=0; novel=0; last=0; overlap=0; latency=[]; total=[]; worst=[]; slow=0
        complete=[]; first_any=[]
        for r in rows:
            if r['group']!=typ:continue
            truth=set(r['speakers']).intersection(TEST[:16])
            wrong=False; detected=False; seen=set(); first_t=None
            lag=0
            for e in r['events']:
                cost=e['cpu_wall_ms']['total']
                lag=max(0,lag-250)+cost
                now=e['audio_ms']+lag
                total.append(cost)
                if e['lanes']:latency.append(cost)
                if cost>250:slow+=1
                detected|=e['route']=='overlap'
                picks={l['identity'] for l in e['lanes'] if l['identity'] is not None}
                wrong|=bool(picks-truth)
                if picks & truth and not seen:first_any.append(now)
                seen.update(picks&truth)
                if truth and picks==truth and first_t is None:first_t=now
            if first_t is not None:first.append(first_t)
            last+=picks==truth
            false+=int(wrong);overlap+=int(detected)
            complete.append(seen==truth)
        if not complete:continue
        pct=lambda xx:np.round(np.percentile(xx,[50,95]),2).tolist() if xx else None
        out[typ]=dict(clips=len(complete),any_false_id=false,overlap_detected=overlap,final_exact=last,
                      all_known_ever_seen=sum(complete),all_in_same_tick=len(first),first_all_ms=pct(first),
                      first_any_ms=pct(first_any),active_compute_ms=pct(latency),ticks_over_250ms=slow,
                      ticks=len(total),compute_rtf=round(sum(total)/(250*len(total)),4))
    print(json.dumps(out,indent=2))
    return out
if __name__=='__main__':
    path=ROOT/'results/replay.jsonl'
    run(path)
    (ROOT/'results/replay.json').write_text(json.dumps(summarize(path),indent=2))
