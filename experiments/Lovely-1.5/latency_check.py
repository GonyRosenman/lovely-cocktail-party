"""Time one process on public 16 kHz meeting clips, with no device access."""
import resource_guard
resource_guard.enter()
import argparse,json
from pathlib import Path
import sys,struct
def main():
    p=argparse.ArgumentParser()
    p.add_argument("meeting",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--engine",type=Path)
    p.add_argument("--clips",nargs='+',default=['fixed','overlap'])
    a=p.parse_args()
    if a.engine and not (a.engine/'resource_guard.py').is_file():
        p.error('This old bundle has unbounded inference pools. Use archived results or a bounded engine.')
    if a.engine:sys.path.insert(0,str(a.engine.resolve()))
    import live_room
    from live_room import Room, read, np
    if a.engine:assert Path(live_room.__file__).parent.resolve()==a.engine.resolve()
    folder=a.meeting
    cases=json.loads((folder/'case.json').read_text())
    r=Room(':memory:')
    for ref in cases['refs']:
        try:r.engine.enroll(ref['speaker'],[read(folder/ref['path'])])
        except ValueError:continue
    result={}
    for case in a.clips:
        r.command(dict(op='begin',source='mic',conference=True,diagnostics=True))
        pcm=read(folder/(case+'.wav'))
        seconds=[];recent=[];routes={};splits=0
        for i in range(len(pcm)//4000):
            x=pcm[i*4000:i*4000+4000]
            e=r.feed(struct.pack('<II',i+1,0)+x.astype('<f4').tobytes())['event']
            assert 'recent_error' not in e
            seconds.append(e['runtime_ms'])
            if 'recent_ms' in e:recent.append(e['recent_ms'])
            splits+=e['route']=='overlap'
            routes.setdefault(e['route'],[]).append(e['runtime_ms'])
        def stats(seq):
            return dict(n=len(seq),p50=round(float(np.median(seq)),2),p95=round(float(np.percentile(seq,95)),2),
                        late=sum(v>250 for v in seq),duration_ratio=round(sum(seq)/len(seq)/250,4))
        result[case]=dict(overall=stats(seconds),recent=stats(recent)if recent else None,
                          by_route={k:stats(v)for k,v in routes.items()})
        print(case, result[case]['overall'],flush=True)
    r.close()
    a.out.write_text(json.dumps(result,indent=2))
if __name__=='__main__':main()
