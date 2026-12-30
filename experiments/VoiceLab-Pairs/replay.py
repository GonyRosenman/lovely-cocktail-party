"""Headless causal replay, no devices, no persistent voice DB. Use the shared guard."""
import os,sys,json,time,struct,argparse
from pathlib import Path
from collections import Counter
if not os.environ.get('VL_GUARD_PID'):raise SystemExit('Use resource_guard.py first')
ap=argparse.ArgumentParser()
ap.add_argument('--baseline',action='store_true')
ap.add_argument('--merged',action='store_true')
ap.add_argument('--pace',action='store_true')
ap.add_argument('--trace',action='store_true')
ap.add_argument('--no-probes',action='store_true',help='Measure the single live path without shadow galleries')
ap.add_argument('--meeting',default='ICSI-Bns001')
ap.add_argument('--clips',nargs='+',default=['fixed','overlap'])
ap.add_argument('--gallery',choices=['known','foreign','missing'],default='known')
ap.add_argument('--omit')
ap.add_argument('--limit',type=int,default=80)
args=ap.parse_args()
side=Path(__file__).resolve().parent
work=side.parents[1]/'work'
lab=work/'side-pairs'
assert not(args.baseline and args.merged)
chosen=lab/('baseline' if args.baseline else 'merged' if args.merged else 'engine')
sys.path.insert(0,str(chosen))
from live_room import Room,read,np,love,ROOT
from meetings import summarize
from open_set import Check
import psutil
assert ROOT==chosen
out=Path(os.environ['RUN_DIR'])/'scores.json'
folder=work/'fresh/unseen'/args.meeting
if not folder.exists():folder=work/'meetings'/args.meeting
desc=json.loads((folder/'case.json').read_text())
source=lab/'cache'/args.meeting/'gallery.npz'
if not source.exists():source=work/'fresh-agent'/('all'+args.meeting+'.npz')
if args.gallery=='foreign':
    name='ICSI-Bro004' if args.meeting.startswith('AMI') else 'AMI-IS1009a'
    source=work/'fresh-agent'/('all'+name+'.npz')
def gallery(room):
    if not source.exists() and args.gallery!='foreign':
        # Reproduce the standard public evaluation setup if its cache is absent.
        for ref in desc['refs']:
            if args.gallery=='missing' and ref['speaker']==args.omit:continue
            try:room.engine.enroll(ref['speaker'],[read(folder/ref['path'])])
            except ValueError:continue
        room.main.load()
        assert 2<=len(room.main.labels)<=7
        return room.main.db.tobytes()
    with np.load(source) as z:
        db=z['db'] if 'db' in z else z['gallery']
        for i,(name,row) in enumerate(zip(z['labels'].tolist(),db)):
            if args.gallery=='missing' and name==args.omit:continue
            if args.gallery=='foreign':name='foreign'+str(i)
            room.main.conn.execute('INSERT INTO voices_v1 VALUES(?,?,?,0)',(name,1,row.tobytes()))
    room.main.conn.commit()
    room.main.load()
    assert 2<=len(room.main.labels)<=7
    return room.main.db.tobytes()
progress=love.bind('progress',[love.i]*4)
proc=psutil.Process()
def rss():return round(proc.memory_info().rss/1048576,1)
def pct(x):return round(float(np.percentile(x,95)),2)
def run(room,clip):
    ref=next(s for s in desc['examples'] if s['kind']==clip)
    wave=read(folder/ref['path'])
    n=min(args.limit,len(wave)//4000)
    room.command(dict(op='begin',source='mic',diagnostics=True,conference=True))
    other='ICSI-Bro004' if args.meeting.startswith('AMI') else 'AMI-IS1009a'
    probe=None
    if not args.no_probes:
        with np.load(work/'fresh-agent'/('all'+other+'.npz')) as bank:
            probe=Check(room,bank['gallery'])
    start=time.monotonic();cpu=time.process_time()
    rows=[]
    for i in range(n):
        deadline=start+.25*i
        if args.pace:time.sleep(max(0,deadline-time.monotonic()))
        x=wave[i*4000:(i+1)*4000]
        tick=time.monotonic()
        e=room.feed(struct.pack('<II',i+1,0)+x.astype('<f4').tobytes())['event']
        end=time.monotonic()
        labels=[l['identity']for l in e['lanes']if l['display'] and l['identity']!=None]
        assert len(labels)==len(set(labels)) and len(labels)<=e['active']
        assert 'recent_error' not in e and e['room']['available']
        assert progress(i+1,e['audio_ms'],int(e.get('dropped',0)),int(e['gap']))==1
        assert e['seq']==i+1 and e['hops']==1
        audit=e.get('overlap_review',{})
        if 'pair_review' in e:
            audit['pair_review']=e['pair_review']
        if 'cpu_wall_ms' in e:audit['cost']=e['cpu_wall_ms']
        if audit.get('plan'):assert not e['offer']
        owed=probe.metrics.get('withheld_solo_false',0) if probe else 0
        if probe:probe.evaluate(ref['truth'][i],labels)
        if args.trace:
            audit['lanes']=[{k:l.get(k)for k in ('identity','reason','original_identity','cam','red','margin','recent_top_pct','lane_support','freshness_veto','nearest')} for l in e['lanes']]
            audit['room']=e['room']
            audit['withheld_false']=bool(probe and probe.metrics.get('withheld_solo_false',0)>owed)
        rows.append(dict(ms=e['audio_ms'],labels=sorted(labels),active=e['active'],gallery=room.main.labels,
           truth=ref['truth'][i],wall=round((end-tick)*1000,2),response=round((end-(deadline if args.pace else tick))*1000,2),
           engine=e['runtime_ms'],route=e['route'],audit=audit))
    duration=time.monotonic()-start
    used=time.process_time()-cpu
    if probe:probe.close()
    result=dict(open_set=dict(probe.metrics) if probe else {},rows=rows,score=summarize(rows),p95=pct([x['wall'] for x in rows]),
        response95=pct([x['response'] for x in rows]),late=sum(x['response']>250 for x in rows),
        cpu_s=round(used,3),runtime=round(duration,3),rss_mib=rss(),samples=n*4000)
    print(clip,{k:v for k,v in result.items() if k not in ('rows','score')},flush=True)
    return result
r=Room(':memory:',review_overlap=True)
if not args.baseline:
    from pairs_runtime import enable_pairs
    enable_pairs(r.overlap_review)
try:
    initial=gallery(r)
    data=dict(settings=vars(args),clips={},before=rss())
    for clip in args.clips:
        data['clips'][clip]=run(r,clip)
        out.write_text(json.dumps(data))
    r.command(dict(op='stop'))
    r.main.load()
    assert initial==r.main.db.tobytes()
    data['after']=rss()
    data['score']=summarize([v for c in data['clips'].values() for v in c['rows']])
    out.write_text(json.dumps(data))
    print(data['score'],flush=True)
finally:r.close()
