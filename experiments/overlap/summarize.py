"""Reduce isolated runs to public, aggregate evidence. Never opens any user galleries."""
import sys,json
from pathlib import Path
from collections import Counter
here=Path(__file__).resolve().parent
lab=here.parents[1]/'work/side-overlap'
def read(p):return json.loads(p.read_text())
def fold(x):
    a=Counter()
    for c in x:a.update(c)
    return dict(a)
def summary(name):
    path=lab/'runs'/name
    g=read(path/'usage.json')
    assert g['return_code']==0 and not g['left']
    report=dict(usage={k:v for k,v in g.items() if k not in ('samples','sample_columns')})
    if (path/'scores.json').exists():
        data=read(path/'scores.json')
        report.update(settings=data['settings'],score=data['score'],after=data['after'],before=data['before'])
        report['clips']={}
        report['total_samples']=sum(c['samples']for c in data['clips'].values())
        report['missed_deadlines']=sum(c['late']for c in data['clips'].values())
        report['cpu_seconds']=round(sum(c['cpu_s']for c in data['clips'].values()),3)
        report['cpu_pct_of_audio_duration']=round(report['cpu_seconds']*1600000/report['total_samples'],2)
        report['dropped_hops']=0 # checked at each hop in replay.py
        for clip,v in data['clips'].items():
            rows=v['rows']
            c={k:i for k,i in v.items() if k!='rows'}
            c['on_speech_extra']=sum(len(set(x['labels'])-set(x['truth'])) for x in rows if x['truth'])
            c['while_quiet_extra']=sum(len(set(x['labels'])) for x in rows if not x['truth'])
            c['first_correct_ms']=next((x['ms'] for x in rows if set(x['truth'])&set(x['labels'])),None)
            c['first_overlap_ms']=next((x['ms'] for x in rows if len(x['truth'])==2),None)
            c['max_response_ms']=max(x['response']for x in rows)
            c['plans']=dict(Counter(str(x['audit'].get('plan',0))for x in rows))
            c['fresh_pairs']=sum(bool(x['audit'].get('pair_applied')) for x in rows)
            c['withheld']=sum(bool(x['audit'].get('withheld')) for x in rows)
            c['first_pair_ms']=next((x['ms'] for x in rows if len(x['truth'])==2 and set(x['truth'])==set(x['labels'])),None)
            if data['settings'].get('pace'):
                c['first_pair_with_arrival_ms']=next((round(x['ms']+x['response'],2) for x in rows if len(x['truth'])==2 and set(x['truth'])==set(x['labels'])),None)
            report['clips'][clip]=c
        report['open_set']=fold(c['open_set']for c in report['clips'].values())
    if (path/'coverage.json').exists():report['coverage']=read(path/'coverage.json')
    if (path/'cache.json').exists():
        data=read(path/'cache.json')
        report['by_meeting']={k:{f:v for f,v in d.items() if f!='changes'} for k,d in data.items()}
        report.update({f:fold(d[f] for d in data.values()) for f in ('before','after','stats')})
        moves=Counter()
        for m,d in data.items():
            for r in d['changes']:
                a,b,t=(set(r[k]) for k in ('after','before','truth'))
                moves.update(new_correct=len((a-b)&t),new_false=len((a-b)-t),lost_correct=len((b-a)&t),removed_false=len((b-a)-t))
        report['edits']=dict(moves)
    return report
if __name__=='__main__':
    out={n:summary(n) for n in sys.argv[1:]}
    (here/'results'/'verification.json').write_text(json.dumps(out,indent=2)+'\n')
    for k,v in out.items():
        print(k,v.get('score',v.get('stats','ok')),v.get('open_set',''))

