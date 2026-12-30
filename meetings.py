"""Headless, causal meeting evaluation. Frame scores include uncertainty and transitions."""
from pathlib import Path
from live_room import Room,np,read
import argparse,json,struct,time
from collections import Counter
def summarize(frames):
    acc=Counter()
    for e in frames:
        t=set(e['truth']);h=set(e['labels'])
        a=e['active'];n=len(t)
        acc.update(dict(frames=1,count_ok=int(a==n),overcount=int(a>n),undercount=int(a<n),
           quiet=int(n==0),quiet_ok=int(n==0 and a==0),overlap=int(n>=2),overlap_ok=int(n>=2 and a==n),
           speaker_frames=n,correct_labels=len(h&t),false_labels=len(h-t),missed_labels=len(t-h),
           exact=int(t==h and a==n),out_of_scope=int(n>2),both_labels=int(t==h and n==2),
           enrolled=sum(k in e['gallery'] for k in t),known_overlap=int(n==2 and t.issubset(e['gallery'])),
           unknown_frames=int(bool(t) and not t.intersection(e['gallery'])),
           false_on_unknown=int(bool(t) and not t.intersection(e['gallery']) and bool(h))))
    return dict(acc)
def test(room,folder,profiles=True,conference=False):
    meta=json.loads((folder/'case.json').read_text())
    room.main.conn.execute('DELETE FROM voices_v1');room.main.conn.commit();room.main.load()
    if profiles:
        for r in meta['refs']:
            try:room.engine.enroll(r['speaker'],[read(folder/r['path'])])
            except ValueError:continue
    frames=[]
    for sample in meta['examples']:
        room.command(dict(op='begin',source='mic',diagnostics=True,conference=conference))
        x=read(folder/sample['path'])
        for i,t in enumerate(sample['truth']):
            e=room.feed(struct.pack('<II',i+1,0)+x[i*4000:(i+1)*4000].astype('<f4').tobytes())['event']
            lanes=[l for l in e['lanes'] if l['display']]
            labels=[l['identity'] for l in lanes if l['identity'] is not None]
            frame=dict(clip=sample['kind'],meeting=folder.name,at_ms=sample['start']*10+i*250,
              truth=t,labels=labels,gallery=list(room.book.labels),active=e['active'],tracks=[l.get('track_number') for l in lanes],
              event=e)
            frames.append(frame)
    return frames
def save(rows,path):
    out={};splits={'all':rows}
    for key in ('meeting','clip'):
        for value in sorted({e[key] for e in rows}):splits[value]=[e for e in rows if e[key]==value]
    for c in ('AMI','ICSI'):
        sub=[e for e in rows if e['meeting'].startswith(c)]
        if sub:splits[c]=sub
    for key,v in splits.items():out[key]=summarize(v)
    out['cases']=[]
    for name,kind in sorted({(e['meeting'],e['clip']) for e in rows}):
        vs=[e for e in rows if (e['meeting'],e['clip'])==(name,kind)]
        out['cases'].append(dict(meeting=name,kind=kind,start_ms=vs[0]['at_ms'],gallery_size=len(vs[0]['gallery']),
          speakers=len(set(k for e in vs for k in e['truth'])),**summarize(vs)))
    out['runtime_ms']={str(i):round(float(np.percentile([e['event']['runtime_ms'] for e in rows],i)),2) for i in (50,95,99)}
    tmp=path.with_suffix('.partial')
    tmp.write_text(json.dumps(out,indent=2));tmp.replace(path)
    return out
def run(a):
    room=Room(':memory:');all_rows=[]
    a.cache.mkdir(exist_ok=True,parents=True)
    for p in sorted(a.root.glob('*/case.json')):
        folder=p.parent
        if a.only and folder.name not in a.only:continue
        file=a.cache/(folder.name+'.json')
        if file.exists():frames=json.loads(file.read_text())
        else:
            frames=test(room,folder,not a.empty,a.conference)
            file.write_text(json.dumps(frames))
        all_rows.extend(frames);out=save(all_rows,a.out)
        print(folder.name,len(out['cases']),out['all'],flush=True)
    room.close()
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path);p.add_argument('cache',type=Path);p.add_argument('out',type=Path)
    p.add_argument('--only',nargs='+');p.add_argument('--empty',action='store_true')
    p.add_argument('--conference',action='store_true')
    run(p.parse_args())
