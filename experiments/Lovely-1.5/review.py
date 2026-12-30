"""Local recording intake. Treat inferred speaker changes as review cues, never labels."""
import os,json,wave,fcntl,argparse,struct
from pathlib import Path
def save(path,payload):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2))
    tmp.replace(path)
def rows(path):
    if path.exists():
        with path.open() as f:
            for line in f:
                try:yield json.loads(line)
                except ValueError:pass
def inspect(folder,meta):
    with wave.open(str(folder/'input.wav')) as f:
        length=round(f.getnframes()*1000/f.getframerate())
    cues=[];last=set();seen=set();times=[];vectors=0;count=0;pair=0
    def flag(t,why):
        cues.append(dict(at_ms=t,listen_from_ms=max(0,t-2200),reason=why))
    resources=None;gaps=0
    for e in rows(folder/'events.jsonl'):
        if e.get('resources'):resources=e['resources']
        t=e['record_ms'];count+=1;times.append(e.get('runtime_ms',0))
        ids={l['track_number'] for l in e['lanes'] if l.get('track_number')}
        vectors+=sum('embedding_f32' in l for l in e['lanes'])
        if ids-seen:flag(t,'new_track')
        if e.get('gap'):
            gaps+=1
            flag(t,'inference_gap')
        if e.get('active')==2:
            pair+=1
            if len(last)<2 and len(ids)==2:flag(t,'pair')
        if ids and last and len(last)==len(ids)==1 and ids!=last:flag(t,'switch')
        if (e.get('ambient',{}).get('background') or 0)>.72 and e['active'] and not count%4:flag(t,'stationary_signal')
        seen|=ids;last=ids
    for m in rows(folder/'marks.jsonl'):flag(m['at_ms'],m['kind'])
    return dict(id=folder.name,status=meta.get('status'),source=meta['source'],duration_ms=length,
      events=count,gap_events=gaps,resources=resources,embeddings=vectors,tracks=len(seen),pair_frames=pair,labels='unverified',
      p95_ms=sorted(times)[int(.95*(len(times)-1))] if times else None,
      audio=folder.name+'/input.wav',review=folder.name+'/review.json',cues=sorted(cues,key=lambda a:a['at_ms']))
def intake(root):
    root.mkdir(exist_ok=True,parents=True,mode=0o700)
    with (root/'.review.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        idx=[];errors=[]
        for path in sorted(root.glob('*/session.json'),reverse=True):
            folder=path.parent
            if folder.is_symlink():continue
            try:
                meta=json.loads(path.read_text())
                if meta['status']=='open':
                    try:os.kill(int(meta['pid']),0);continue
                    except ProcessLookupError:meta['status']='interrupted'
                out=folder/'review.json'
                if not out.exists() or out.stat().st_mtime_ns<max(p.stat().st_mtime_ns for p in [path,folder/'events.jsonl',folder/'marks.jsonl',folder/'input.wav'] if p.exists()):
                    info=inspect(folder,meta)
                    save(out,info)
                else:info=json.loads(out.read_text())
                idx.append({k:v for k,v in info.items() if k!='cues'})
            except (OSError,ValueError,KeyError,EOFError,TypeError,wave.Error) as err:
                errors.append(dict(id=folder.name,issue=str(err)))
        save(root/'index.json',dict(count=len(idx),recordings=idx,errors=errors))
        out=root/'queue.jsonl'
        tmp=out.with_suffix('.tmp')
        tmp.write_text(''.join(json.dumps(info)+'\n' for info in idx))
        tmp.replace(out)
        return idx
def replay(folder):
    from live_room import Room,np
    room=Room(':memory:')
    meta=json.loads((folder/'session.json').read_text())
    room.command(dict(op='begin',source='demo' if meta['source']!='mic' else 'mic',sensitivity=meta.get('sensitivity',50),conference=meta.get('conference',False)))
    with wave.open(str(folder/'input.wav')) as f,(folder/'reanalysis.jsonl').open('w') as out:
        seq=0
        while len(b:=f.readframes(4000))==8000:
            seq+=1
            x=np.frombuffer(b,'<i2').astype('<f4')/32768
            e=room.feed(struct.pack('<II',seq,0)+x.tobytes())['event']
            print(json.dumps(e,ensure_ascii=False),file=out)
    room.close()
if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path)
    parser.add_argument('--replay',action='store_true')
    a=parser.parse_args()
    if a.replay:replay(a.folder)
    else:intake(a.folder)
