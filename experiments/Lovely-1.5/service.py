"""Local host for model calls, SQL storage and timing. Decision API in voice.h."""
from engines import ROOT, RATE, Encoder, Graph, np, _workers, Separator
import native as love
import time, sqlite3, os, json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

HOP=4000
def millis(t):
    return round((time.perf_counter()-t)*1000,3)

class Profiles:
    def __init__(self,path):
        if str(path)!=':memory:':
            path=Path(path)
            path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            with os.fdopen(os.open(path,os.O_RDWR|os.O_CREAT,0o600),'rb+'):pass
        self.conn=sqlite3.connect(path)
        self.conn.execute('PRAGMA secure_delete=ON')
        self.conn.execute('CREATE TABLE IF NOT EXISTS voices_v1 (label TEXT PRIMARY KEY, n INTEGER, center BLOB, updated INTEGER)')
        self.load()
    def load(self):
        rows=list(self.conn.execute('SELECT label,n,center FROM voices_v1 ORDER BY label'))
        self.labels=[r[0] for r in rows]
        self.counts=[r[1] for r in rows]
        self.db=np.frombuffer(b''.join(r[2] for r in rows),dtype='<f4').reshape(len(rows),384)
        if not np.isfinite(self.db).all():raise ValueError('invalid profiles')
    def enroll(self,label,examples):
        if not label.strip() or not label.isprintable() or len(label)>80:raise ValueError('invalid name')
        with self.conn:
            self.conn.execute('BEGIN IMMEDIATE')
            self.load()
            n=0; c=np.zeros(384,'f')
            if label in self.labels:
                j=self.labels.index(label)
                n,c=self.counts[j],self.db[j]
            start=n
            for q in examples:
                c=love.add(c,q,n,0.45 if start else 0.40)
                n+=1
            if n==start:raise ValueError('no samples')
            self.conn.execute('INSERT OR REPLACE INTO voices_v1 VALUES(?,?,?,?)',(label,n,c.tobytes(),int(time.time())))
        self.load()
        return dict(id=label,previous=start,confirmed_samples=n)
    def rename(self,old,new):
        if not new.strip() or not new.isprintable() or len(new)>80:raise ValueError('invalid name')
        with self.conn:
            if not self.conn.execute('UPDATE voices_v1 SET label=?,updated=? WHERE label=?',(new,int(time.time()),old)).rowcount:
                raise ValueError('missing profile')
        self.load()
    def forget(self,label):
        with self.conn:
            deleted=self.conn.execute('DELETE FROM voices_v1 WHERE label=?',(label,)).rowcount
        self.load()
        return dict(id=label,removed=deleted)
    def close(self):
        self.conn.close()

class Pipeline:
    def __init__(self,profiles,consensus=False,fast=False):
        self.overlap_review=None
        self.fast=fast
        self.sensitivity=50
        self.consensus=consensus
        self.book=profiles
        self.pool=None
        self.cam=self.red=self.seg=self.sep=self.shortred=None
        self.reset()
        if not fast:self.prepare()
    def prepare(self):
        if self.pool is None:
            # The Love executor policy serializes all red jobs. One bounded
            # model serves both shapes, with no second session or worker pool.
            self.cam,self.red=Encoder('cam'),Encoder('red')
            if getattr(self,'share_encoder',False) and _workers(0)==1:
                self.shortred=self.red
            self.seg=Graph('pyannote')
            self.sep=Separator()
            self.pool=ThreadPoolExecutor(max_workers=_workers(0))
    def prepare_short(self):
        if self.shortred is None:self.shortred=Encoder('red',1)
    def release(self):
        if self.pool is not None:self.pool.shutdown(wait=True,cancel_futures=True)
        self.pool=self.cam=self.red=self.seg=self.sep=self.shortred=None
        self.reset()
    def reset(self):
        self.last=None
        self.prefetch_recent=False
        self.recent_pair=None
        self.noise=np.zeros(8,"f")
        self.buf=np.empty(0,'f')
        self.offset=0
        self.evidence=np.zeros(8,"f")
    def fingerprint(self,x):
        # Run the two external ONNX models on separate CPU pools.
        self.prepare()
        r=self.pool.submit(self.red,x)
        a=self.cam(x)
        return love.template(a,r.result())
    def enroll(self,label,waves):
        self.prepare()
        qs=[]
        for x in waves:
            if not 32000<=len(x)<=160000:raise ValueError('use a separate 2–10 s single-speaker clip for each sample')
            _,stats=love.route(x,self.seg(x))
            if not love.enrollable(stats,len(x)):raise ValueError('need more clean, uninterrupted speech, profile unchanged')
            qs.append(self.fingerprint(x))
        return self.book.enroll(label,qs)
    def analyze(self,x,export=None,streaming=False):
        self.prepare()
        start=time.perf_counter()
        ms=len(x)//16
        if ms<250:raise ValueError('need >=250 ms')
        if ms>10000:raise ValueError('use streaming for long recordings')
        status,stats=love.route(x,self.seg(x))
        review=self.overlap_review if streaming and self.fast else None
        if review and review.select(status,ms):
            # Keep the input history for the next step. Only the neural
            # separation and matching consume the selected shorter window.
            x=x[-12000:]
            ms=len(x)//16
            status=2
        seg_ms=millis(start)
        event=dict(window_ms=ms,profiles=len(self.book.labels),route=love.ROUTES[status],
                   activity={k:round(float(v),5) for k,v in zip(love.STATS,stats)},lanes=[])
        stage={'segment':seg_ms,'separate':0,'embed':0,'search':0}
        if self.fast and streaming:
            event["ambient"]=love.context(x,float(stats[2]),self.sensitivity,self.noise)
        xs=[];qs=[]
        self.recent_pair=None
        if not streaming or status not in (1,2):self.evidence.fill(0)
        if status in (1,2):
            tick=time.perf_counter()
            xs=[x]
            if status==2:
                # Run the short comparison alongside separation. No extra work on
                # silence. Never submit a task which waits for its own executor.
                if streaming and self.prefetch_recent and len(x)>=11200:
                    tail=x[-11200:]
                    self.prepare_short()
                    self.recent_pair=(tail,self.pool.submit(self.cam,tail),self.pool.submit(self.shortred,tail))
                xs=self.sep(x)
                stage['separate']=millis(tick)
                if export:export(xs)
            tick=time.perf_counter()
            if self.fast and len(xs)==2:
                # Batch only the two outputs of this one separation.
                reds=self.pool.submit(self.red.pair,xs)
                cams=[self.cam(s) for s in xs]
                qs=[love.template(a,b) for a,b in zip(cams,reds.result())]
            else:
                qs=[self.fingerprint(s) for s in xs]
            stage['embed']=millis(tick)
            tick=time.perf_counter()
            hits=[love.rank(self.book.db,q,ms,status==2) for q in qs]
            if review:review.observe(hits,xs)
            promoted=[]
            if streaming and self.consensus:
                flags,self.evidence=love.streak(hits,self.evidence,len(self.book.labels))
                event['streaks']=[int(self.evidence[j*4+1]) for j in range(len(hits))]
                for j,(code,tr) in enumerate(hits):
                    if code==2 and flags & (1<<j):
                        promoted.append(j)
                        hits[j]=(1,tr)
            duplicate=love.resolve(hits[0][0],hits[1][0],hits[0][1],hits[1][1]) if status==2 else 1
            stage['search']=millis(tick)
            event['lanes']=[love.fields(h,self.book.labels) for h in hits]
            for j in promoted:event['lanes'][j]['reason']='consistent'
            if love.fading(stats,status) and event['lanes'][0]['identity'] is not None:
                event['lanes'][0].update(identity=None,reason='weak_tail')
            if duplicate>1:
                event['lanes'][3-duplicate].update(identity=None,reason='duplicate')
        if self.fast:
            n,detail=love.count(status,stats,xs,event['lanes'])
            offer=love.offer(status,ms,stats,n,detail)
            event.update(active=n,offer=offer,balance=round(float(detail[2]),4),correlation=round(float(detail[3]),4),
                         lane_rms=[round(float(v),6) for v in detail[:2]] if status==2 else [])
            self.last=(xs,qs)
        stage['total']=millis(start)
        event['cpu_wall_ms']=stage
        return event
    def step(self,chunk,gap=False):
        if len(chunk) not in (HOP,2*HOP,3*HOP,4*HOP):raise ValueError('expected 1–4 hops')
        n=love.history(len(self.buf),len(chunk),gap)
        if gap or len(chunk)>HOP:self.evidence.fill(0);self.noise.fill(0)
        x=np.concatenate((self.buf[-n:],chunk)) if n else chunk
        self.offset+=len(chunk)
        e=self.analyze(x,streaming=True)
        n=love.keep(len(x),love.ROUTES.index(e['route']),int(e['activity']['cut_samples']))
        self.buf=x[-n:].copy() if n else np.empty(0,'f')
        e.update(audio_ms=self.offset//16,keep_ms=n//16,hops=len(chunk)//HOP)
        return e
    def close(self):
        self.release()
