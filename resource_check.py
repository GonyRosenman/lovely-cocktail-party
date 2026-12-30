"""Feed a fixed meeting slice without a device. Only test profiles are loaded."""
import resource_guard
resource_guard.enter()
import argparse,json,struct,time
from pathlib import Path
from live_room import Room,read,np,love
from meetings import summarize
import psutil
def replay(folder,clips,limit,pace,engine,cache,out,review_overlap=False):
    proc=psutil.Process()
    def cpu():
        x=proc.cpu_times()
        return x.user+x.system
    def rss():return round(proc.memory_info().rss/1048576,2)
    progress=love.bind('progress',[love.i]*4)
    r=Room(':memory:',review_overlap=review_overlap)
    data={'initial_rss_mib':rss(),'engine':engine,'review_overlap':review_overlap,'clips':{}}
    meta=json.loads((folder/'case.json').read_text())
    cache=cache/folder.name
    cache.mkdir(parents=True,exist_ok=True)
    refs=cache/'gallery.npz'
    if refs.exists():
        with np.load(refs)as b:
            for label,n,c in zip(b['labels'],b['counts'],b['db']):
                r.main.conn.execute('INSERT INTO voices_v1 VALUES(?,?,?,0)',(str(label),int(n),c.tobytes()))
            r.main.conn.commit();r.main.load()
    else:
        for ref in meta['refs']:
            try:r.engine.enroll(ref['speaker'],[read(folder/ref['path'])])
            except ValueError:continue
        np.savez(refs,labels=r.main.labels,counts=r.main.counts,db=r.main.db)
    for clip in clips:
        desc=next(s for s in meta['examples'] if s['kind']==clip)
        pcm=read(folder/desc['path'])
        r.command(dict(op='begin',source='mic',conference=True,diagnostics=True))
        if engine=="reference":
            from engines import Graph
            r.engine.sep=Graph("tas")
        n=min(limit,len(pcm)//4000)
        runtime=[];internal=[];response=[];cpu_ms=[];rows=[];backend=[];processed=0
        t0=time.monotonic();c0=cpu()
        for i in range(n):
            schedule=t0+i*.25
            if pace:time.sleep(max(0.,schedule-time.monotonic()))
            x=pcm[i*4000:i*4000+4000]
            tick=time.monotonic();work=cpu()
            e=r.feed(struct.pack('<II',i+1,0)+x.astype('<f4').tobytes())['event']
            elapsed=time.monotonic()
            assert 'recent_error' not in e and e['room']['available']
            assert e['seq']==i+1 and e['hops']==1
            internal.append(e['runtime_ms'])
            assert progress(i+1,e['audio_ms'],int(e.get('dropped',0)),int(e['gap']))==1
            processed+=len(x)
            runtime.append(round((elapsed-tick)*1000,2));response.append(round((elapsed-(schedule if pace else tick))*1000,2))
            cpu_ms.append(round((cpu()-work)*1000,2))
            labels=[l['identity'] for l in e['lanes']if l['display'] and l['identity'] is not None]
            rows.append(dict(labels=sorted(labels),truth=desc['truth'][i],active=e['active'],gallery=r.main.labels))
            backend.append(e['cpu_wall_ms'])
        wall=time.monotonic()-t0
        report=dict(score=summarize(rows),rows=rows,processed=processed,ms=runtime,response=response,
            cpu_ms=cpu_ms,cpu_avg=round(100*(cpu()-c0)/wall,1),rss_mib=rss(),seconds=round(wall,3),
            engine_p95=round(float(np.percentile(internal,95)),2),engine_late=sum(x>250 for x in internal),
            deadline_misses=sum(x>250 for x in response),
            p50=round(float(np.median(runtime)),2),p95=round(float(np.percentile(runtime,95)),2),
            response_p95=round(float(np.percentile(response,95)),2),late=sum(x>250 for x in runtime),
            love_telemetry=r.telemetry(),
            stage={k:round(float(np.median([v[k] for v in backend if v['separate']])),2) for k in backend[0]} if any(v['separate'] for v in backend)else {})
        assert processed==n*4000
        data['clips'][clip]=report
        print(clip,{k:report[k]for k in ('cpu_avg','rss_mib','p50','p95','late','stage')},flush=True)
        out.write_text(json.dumps(data))
    r.command({'op':'stop'});data['stopped_rss_mib']=rss()
    r.close()
    out.write_text(json.dumps(data))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('folder','cache','out'):p.add_argument(k,type=Path)
    p.add_argument('--clips',nargs='+',default=['overlap'])
    p.add_argument('--limit',type=int,default=80)
    p.add_argument('--pace',action='store_true')
    p.add_argument('--engine',choices=['working-tree','reference'],default='working-tree')
    p.add_argument('--review-overlap',action='store_true')
    replay(**vars(p.parse_args()))
