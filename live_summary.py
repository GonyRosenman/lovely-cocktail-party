from corpus import TEST,ROOT,np,json
def visible(e):
    if not e['active']:return set()
    lanes=e['lanes']
    if e['active']==1 and len(lanes)==2:
        j=max(range(2),key=lambda j:(lanes[j]['identity'] is not None,e['lane_rms'][j]))
        lanes=[lanes[j]]
    return {l['identity'] for l in lanes if l['identity'] is not None}
def aggregate(path):
    rows=[json.loads(line) for line in path.open()]
    stats={}
    for group in dict.fromkeys(r['group'] for r in rows):
        take=[r for r in rows if r['group']==group]
        total=[];first=[];hits=0;err=0;two=0;raw=0;one=0;late=0;full=0
        for r in take:
            truth=set(TEST[:16])&set(r['speakers'])
            es=r['events']
            two+=any(e['active']==2 for e in es)
            raw+=any(e['route']=='overlap' for e in es)
            picks=[visible(e) for e in es]
            err+=any(p-truth for p in picks)
            one+=any(bool(p&truth) for p in picks)
            full+=picks[-1]==truth
            lag=0;ok=False
            for e,p in zip(es,picks):
                cost=e['cpu_wall_ms']['total']
                if e['lanes']:total.append(cost)
                late+=cost>250
                lag=max(0,lag-250)+cost
                if truth and p==truth and not ok:
                    first.append(e['audio_ms']+lag);ok=True;hits+=1
        pct=lambda x:np.round(np.percentile(x,[50,95]),1).tolist() if x else []
        stats[group]=dict(n=len(take),two=two,raw_overlap=raw,correct_together=hits if first else None,final_exact=full,
             at_least_one_known=one,wrong_identity=err,first_ms=pct(first),compute_ms=pct(total),over_budget=int(late))
    return stats
if __name__=='__main__':
    stats=aggregate(ROOT/'results/live_eval.jsonl')
    for key,v in stats.items():print(key,v)
    (ROOT/'results/live_summary.json').write_text(json.dumps(stats,indent=2))
