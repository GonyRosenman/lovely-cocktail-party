"""Per-tab session. Temporary examples never enter SQLite without an explicit action."""
from engines import ROOT,RATE,read,np,sf
from service import Pipeline,Profiles,millis
import native as love
import io,time,base64,secrets,resource_guard

def wav(x):
    b=io.BytesIO()
    sf.write(b,x,RATE,format='WAV',subtype='PCM_16')
    return b.getvalue()

def build_duet_meta(e,xs,qs):
    """Shared 31-float duet feature metadata used by both live scoring and offline extraction."""
    n_src=len(qs)
    m=np.zeros(31,'f')
    m[0]=float(n_src)
    m[1]=float(e['window_ms'])/2500.0
    rm=e.get('room') or {}
    if rm.get('available'):
        z=float(rm.get('zero',0.0))
        b=float(rm.get('overlap',0.0))
    else:
        z=1.0-float(e['activity']['tail_speech'])
        b=max(float(e['activity']['overlap']),float(e['activity']['tail_overlap']))
    m[2]=min(1.0,max(0.0,z))
    m[3]=min(1.0-m[2],max(0.0,b))
    lrms=e.get('lane_rms') or []
    if len(lrms)==2 and max(lrms)>1e-8:
        hi=max(lrms);m[17]=float(lrms[0])/hi;m[18]=float(lrms[1])/hi
    else:
        m[17]=m[18]=1.0
    act=e['activity']
    for idx,k in enumerate(love.STATS):
        m[19+idx]=float(act[k])
    m[26]=float(e.get('correlation',0.0))
    fresh=(e.get('overlap_review') or {}).get('fresh')
    if fresh and len(fresh)==4:
        m[27:31]=[float(v) for v in fresh]
    elif n_src==2 and len(xs)==2:
        try:
            import overlap_runtime as ov
            en=np.zeros(4,'f')
            if ov.energy(xs[0],xs[1],en):m[27:31]=en
            else:m[27:31]=[1.0,1.0,0.5,0.5]
        except Exception:
            m[27:31]=[1.0,1.0,0.5,0.5]
    else:
        m[27:31]=[1.0,1.0,1.0,0.0]
    return m

def update_duet_features(db,e,xs,qs,recent_vec,hist):
    """Single shared feature-history update for live_room.py and gd_pair_eval.py.
    Advances hist identically on 1- and 2-source hops; clears on gap or invalid source/gallery count.
    """
    n_src=len(qs) if qs else 0
    n_spk=len(db) if db is not None else 0
    if e.get('gap') or n_src not in (1,2) or not (2<=n_spk<=7):
        hist.fill(0)
        return None,np.zeros(31,'f'),None,None,None
    m=build_duet_meta(e,xs,qs)
    qa=np.ascontiguousarray(qs[0],dtype='f')
    qb=np.ascontiguousarray(qs[1] if n_src==2 else qs[0],dtype='f')
    tail_q=np.ascontiguousarray(recent_vec if recent_vec is not None else qs[0],dtype='f')
    feats=np.zeros(n_spk*52,'f')
    if love.duet_features(db,qa,qb,tail_q,m,hist,feats)!=1:
        return None,m,qa,qb,tail_q
    return feats.reshape(n_spk,52),m,qa,qb,tail_q

def duet_withheld_state(e):
    """Return (blocked_hop, withheld_ids, blocked_lanes).
    Any vetoed, pending, or expired identity stays withheld even if GD proposes it.
    """
    ov=e.get('overlap_review') or {}
    blocked_hop=bool(e.get('route')=='pending' or ov.get('pending'))
    withheld_ids=set()
    blocked_lanes=set()
    for j,l in enumerate(e.get('lanes') or []):
        reason=l.get('reason')
        is_vetoed=bool(l.get('withheld_identity') is not None or l.get('freshness_veto') or reason in ('expired','freshness_veto','pending'))
        if is_vetoed:
            blocked_lanes.add(j)
            for k in ('withheld_identity','original_identity'):
                if l.get(k) is not None:withheld_ids.add(l[k])
            if l.get('nearest'):withheld_ids.add(l['nearest'][0]['id'])
        if l.get('pending_profile') is not None:
            withheld_ids.add(l['pending_profile'])
    return blocked_hop,withheld_ids,blocked_lanes

class Room:
    def __init__(self,path,*,review_overlap=False,use_duet_gd=False,duet_gd_shadow=False):
        self.main=Profiles(path)
        self.demo=None
        self.conference=None;self.use_conference=False;self.current=None
        self.engine=Pipeline(self.main,consensus=True,fast=True)
        self.running=False
        self.source='mic'
        self._trace_ring=np.zeros(512*8,'f')
        self._trace_meta=np.array([0.0,0.0,512.0,250.0],'f')
        self._sched_ring=np.zeros(512*8,'f')
        self._sched_meta=np.array([0.0,0.0,512.0,250.0],'f')
        self._trace_scratch=np.zeros(512,'f')
        self._trace_out=np.zeros(16,'f')
        self._sched_out=np.zeros(16,'f')
        self._trace_rec=np.zeros(8,'f')
        self._gap_hops=0
        self._dropped_samples=0
        self._last_recent_vec=None
        self.overlap_review=None
        if review_overlap:
            from overlap_runtime import OverlapReview
            self.overlap_review=OverlapReview()
            self.engine.share_encoder=True
        self.duet_gd=None
        self.use_duet_gd=bool(use_duet_gd)
        self.duet_gd_shadow=bool(duet_gd_shadow)
        self._duet_hist=np.zeros(28,'f')
        if self.use_duet_gd or self.duet_gd_shadow:
            import json
            p=ROOT/'models'/'duet_gd.json'
            if p.is_file():
                cfg=json.loads(p.read_text())
                t=cfg['thresholds']
                self.duet_gd=(
                    np.array(cfg['weights'],'f'),
                    np.array([t['strong_min'],t['weak_min'],t['both_min'],t['zero_max']],'f'),
                )
        self.clear()
        self.lease=None;self.meter=None

    @property
    def book(self):return self.engine.book

    def clear(self):
        self.engine.reset()
        if getattr(self,'overlap_review',None):self.overlap_review.reset()
        self._trace_meta[0]=0.0;self._trace_meta[1]=0.0
        self._sched_meta[0]=0.0;self._sched_meta[1]=0.0
        self._gap_hops=0;self._dropped_samples=0
        self._last_recent_vec=None
        self._duet_hist.fill(0)
        if self.conference:self.conference.model.reset()
        if self.current:self.current.previous={}
        self.tracks={}
        self.serial=0
        self.overlap_memory=np.zeros(1,'f');self.axes=None;self.pending=0;self.prev=-1;self.peak=-1.;self.distant=0
        self.db_version=self.main.conn.execute('PRAGMA data_version').fetchone()[0]

    def reload(self):
        version=self.main.conn.execute('PRAGMA data_version').fetchone()[0]
        if version!=self.db_version:
            self.main.load()
            if self.current:self.current.previous={}
            self.db_version=version
            if self.source=='mic':
                self.tracks.clear()
                self.engine.evidence.fill(0)
            return True
        return False

    def begin(self,source,consensus):
        if source not in ('demo','mic'):raise ValueError('מקור לא זמין')
        self.running=False
        self.engine.prepare()
        self.main.load()
        if self.conference and self.use_conference and consensus and 2<=len(self.main.labels)<=7:
            self.engine.prepare_short()
        self.engine.book=self.main
        if self.demo:
            self.demo.close()
            self.demo=None
        self.source=source
        self.clear()
        if source=='demo':
            self.demo=Profiles(':memory:')
            self.engine.book=self.demo
            for n in 'AB':
                self.engine.enroll('קול '+n,[read(ROOT/'demo'/f'{n}{j}.flac') for j in range(3)])
        self.engine.consensus=bool(consensus)
        self.running=True
        return self.state('started')

    def state(self,kind='state',message='',include_profiles=True):
        results=[]
        for key,t in self.tracks.items():
            results.append(dict(key=key,label=t['label'],number=t['number'],last=t['last'],
                                duration=t['duration'],split=t['split'],ready=t['sample'] is not None))
        result=dict(type=kind,source=self.source,tracks=results,running=self.running,
                    message=message,consensus=self.engine.consensus)
        if include_profiles:
            result['profiles']=[dict(label=l,n=int(n),anonymous=self.anonymous(l)) for l,n in zip(self.book.labels,self.book.counts)]
        return result

    def create(self,label,ms):
        self.serial+=1
        key=secrets.token_hex(6)
        self.tracks[key]=dict(number=self.serial,label=label,last=ms,sample=None,center=None,pcm=None,
                              split=False,duration=0,quality=0,used=-10000)
        return key

    def find(self,q,ms,split,used,window_ms,db,name):
        items=[(k,t) for k,t in self.tracks.items() if k not in used and
               (t['label'] is None or name is None) and t['center'] is not None]
        self.peak=-1.;self.distant=0
        if not items:return None,None,False
        refs=[t['center'] for k,t in items]
        if name is None:
            # Never promote a known name from room memory. This only links
            # temporary labels, with one rival per person regardless of history.
            for j,(_,t) in enumerate(items):
                if 'local' in t and love.local_reference(refs[j],t['local'],q):
                    refs[j]=t['local']
        _,trace=love.rank(np.stack(refs),q,2500)
        key,t=items[int(trace[0])]
        self.peak=float(trace[1]);self.distant=int(db<t.get('level',db)-5)
        if trace[11] and trace[1]>.27 and trace[7]>.05 and t.get('seen')!=ms:
            t['streak']=t.get('streak',0)+1 if t.get('seen')==ms-250 else 1
            t['seen']=ms
        run=t.get('streak',0) if t.get('seen')==ms else 0
        if love.revisit(trace,int(split),int(ms-t['last']<=500),run,window_ms,self.distant):
            return key,round(float(trace[1])*100,1),False
        return None,None,bool(love.wait_for_gap(trace) and self.peak>=.33)

    def project(self,e):
        for lane,q in zip(e['lanes'],self.engine.last[1]):
            if self.axes is None:
                a=q.copy()*2;b=a.copy();a[192:]=0;b[:192]=0;self.axes=(a,b)
            xy=np.zeros(2,'f')
            if love.coordinates(q,*self.axes,xy):
                lane.update(xcos=round(float(xy[0]),5),ycos=round(float(xy[1]),5),
                            embedding_f32=base64.b64encode(q.astype('<f4').tobytes()).decode('ascii'))

    def assign(self,e):
        xs,qs=self.engine.last
        ms=e['audio_ms']; split=e['route']=='overlap'
        lanes=e['lanes']
        for l in lanes:l.update(track=None,display=False)
        if e.get('gap'):
            self.pending=0;self.prev=-1
            for t in self.tracks.values():
                t['last']=-10000
                t.pop('seen',None)
        if not split or e.get('gap'):self.overlap_memory.fill(0)
        if split and e['active']==2:
            vote=love.overlap_support(e['activity']['overlap'],e['activity']['tail_overlap'],e['balance'],self.overlap_memory)
            e['overlap_support']=round(float(self.overlap_memory[0]),4)
            if vote<2 and sum(l['identity'] is not None for l in lanes)<2:
                e['provisional_pair']=True
        elif split:self.overlap_memory*=.52
        if not e['active'] or not lanes:return
        if split and e['active']==1:
            order=[max(range(2),key=lambda j:(lanes[j]['identity'] is not None,e['lane_rms'][j]))]
        else:
            anchors=[t['center'] for t in self.tracks.values() if t['center'] is not None]
            order=sorted(range(len(lanes)),key=lambda j:(lanes[j]['identity'] is None,
                -max((float(c@qs[j]) for c in anchors),default=0) if split else 0))
        used=set()
        for j in order:
            l=lanes[j];x=xs[j];q=qs[j];name=l['identity']
            l['display']=True
            anon,sim,wait=self.find(q,ms,split,used,e['window_ms'],e['rms_db'],name)
            key=None
            if name is not None:
                key=next((k for k,t in self.tracks.items() if t['label']==name),None)
                if key is None:
                    key=anon if anon and sim>=48 else self.create(name,ms)
                    self.tracks[key].update(label=name,sample=None,pcm=None,center=self.book.db[self.book.labels.index(name)].copy(),quality=0,duration=0)
                elif anon and anon!=key and sim>=54:
                    self.tracks.pop(anon,None)
            else:
                key=anon
                if key:l['session_similarity_pct']=sim
                if wait:l['temporary_status']='ambiguous'
                if key is None and not wait and e['offer'] and l['reason'] not in ('duplicate','weak_tail','ambiguous','disagreement'):
                    # Don't create a second temporary profile for a marginal known hit.
                    if not l['nearest'] or l['nearest'][0]['similarity_pct']<43:
                        self.pending=self.pending+1 if self.prev==ms-250 else 1
                        self.prev=ms
                        # Only weight *new*, unsupervised candidate evidence. Existing IDs
                        # and matching are independent of the environmental estimate.
                        aux=e.get('ambient',{})
                        reliability=1.-.009*max(0,100-aux.get('sensitivity',100))*(aux.get('background') or 0.)**3
                        support=round(e['window_ms']*reliability)
                        l['candidate_support_ms']=support
                        if len(self.tracks)<128 and love.new_person(support,int(split),len(self.tracks),self.pending,self.peak,self.distant):
                            key=self.create(None,ms)
                        else:l['temporary_status']='collecting'
            if not key:continue
            used.add(key)
            t=self.tracks[key]
            t['last']=ms;l['track']=key;l['track_number']=t['number']
            # Session continuity is weaker than identification. A tentative
            # hint is never a name for scoring, enrollment or speaker counts.
            if name is None and t['label'] is not None:
                l['pending_profile']=t['label']
            if getattr(self,'local_enabled',True) and not split and e['offer']==1 and e['route']=='single' and l['reason'] not in ('recent','paired','expired'):
                fresh='local' not in t
                local=np.zeros(384,'f') if fresh else t['local'].copy()
                trusted=t['label'] is None or name==t['label']
                if love.local_update(local,q,int(fresh),int(trusted),float(l.get('session_similarity_pct') or 0))==1:
                    t['local']=local
                    l['room_reference_updated']=True
            if split or not e['offer'] or ms-t['used']<2500:continue
            if sim is not None and sim<43:continue
            if t['label'] is not None and (split or name!=t['label'] or l['reason']!='accepted'):continue
            quality=(0 if split else 4)+e['window_ms']/1000+e['activity']['speech']*.25
            if quality>t['quality'] or (ms-t.get('captured',ms)>7000 and quality>=t['quality']-.2):
                t.update(quality=quality,duration=e['window_ms'],split=split,sample=q.copy(),pcm=x.copy(),captured=ms)
                t['level']=e['rms_db']
                if t['label'] is None:
                    t['center']=q.copy() if t['center'] is None else love.add(t['center'],q,1,.2)

        if e.get('provisional_pair') and sum(bool(l.get('track')) for l in lanes)<2:
            # Preserve both original lanes in telemetry. Keep the best supported candidate on screen.
            keep=max(order,key=lambda j:(lanes[j]['identity'] is not None,bool(lanes[j]['track']),e['lane_rms'][j]))
            e['raw_active']=2;e['active']=1
            for j in order:lanes[j]['display']=j==keep

    def telemetry(self):
        if not love.trace_summary(self._trace_ring,self._trace_meta,self._trace_scratch,self._trace_out):
            return dict(available=False)
        o=self._trace_out
        sched_count=int(self._sched_meta[1])
        sched_avail=bool(sched_count>0 and love.trace_summary(self._sched_ring,self._sched_meta,self._trace_scratch,self._sched_out))
        so=self._sched_out
        compute_clock=dict(
            budget_ms=round(float(self._trace_meta[3]),1),
            over_budget_hops=int(o[6]),
            mean_ms=round(float(o[9]),3),
            p50_ms=round(float(o[10]),3),
            p95_ms=round(float(o[11]),3),
            max_ms=round(float(o[12]),3),
        )
        scheduled_clock=dict(
            available=sched_avail,
            deadline_ms=round(float(self._sched_meta[3]),1),
            deadline_misses=int(so[6]) if sched_avail else None,
            mean_ms=round(float(so[9]),3) if sched_avail else None,
            p50_ms=round(float(so[10]),3) if sched_avail else None,
            p95_ms=round(float(so[11]),3) if sched_avail else None,
            max_ms=round(float(so[12]),3) if sched_avail else None,
        )
        return dict(
            available=True,
            hops=int(o[0]),
            routes=dict(solo=int(o[1]),overlap=int(o[2]),quiet=int(o[3]),pending=int(o[4]),turn=int(o[5])),
            compute_clock=compute_clock,
            scheduled_clock=scheduled_clock,
            stream_integrity=dict(gap_hops=int(self._gap_hops),dropped_samples=int(self._dropped_samples)),
            compute_over_budget_hops=int(o[6]),
            scheduled_deadline_misses=int(so[6]) if sched_avail else None,
            overlap_plan_triggers=int(o[7]),
            two_active_hops=int(o[8]),
            mean_ms=compute_clock['mean_ms'],
            p50_ms=compute_clock['p50_ms'],
            p95_ms=compute_clock['p95_ms'],
            max_ms=compute_clock['max_ms'],
            mean_top1_pct=round(float(o[13]),2),
            mean_margin_pct=round(float(o[14]),2),
            flagged_hops=int(o[15]),
        )

    def feed(self,data,*,scheduled_at=None):
        if not self.running:return {'type':'ignored'}
        if len(data) not in [16008,32008,48008,64008]:raise ValueError('גודל מקטע שגוי')
        start=time.perf_counter()
        mono_start=time.monotonic()
        self._last_recent_vec=None
        header=np.frombuffer(data,dtype='<u4',count=2)
        x=np.frombuffer(data,offset=8,dtype='<f4').copy()
        if not np.isfinite(x).all() or np.max(np.abs(x))>8:raise ValueError('נתוני שמע שגויים')
        changed=self.reload()
        aux_job=None
        if self.use_conference and self.conference:
            aux_job=self.engine.pool.submit(self.conference.features,x,bool(header[1]))
        self.engine.prefetch_recent=bool(aux_job and 2<=len(self.book.labels)<=7 and self.engine.consensus)
        review=self.overlap_review
        use_review=review is not None and self.engine.prefetch_recent and not changed and not header[1] and len(x)==4000
        if use_review:
            review.prepare(aux_job,self.conference.weights)
        elif review:review.reset()
        self.engine.overlap_review=review if use_review else None
        e=self.engine.step(x,gap=bool(header[1]))
        e['seq']=int(header[0]);e['gap']=bool(header[1])
        e['peak']=round(float(np.abs(x).max()),5)
        e['rms_db']=round(10*np.log10(max(1e-10,float(np.mean(x*x)))),1)
        f=elapsed=None
        recent_vec=None
        if self.use_conference:
            e['room']=dict(available=False)
            if aux_job:
                try:f,elapsed=aux_job.result()
                except Exception:pass
            if f is not None and 2<=len(self.book.labels)<=7 and self.engine.consensus:
                try:
                    if self.current is None:
                        from current_voice import CurrentVoice
                        self.current=CurrentVoice()
                    if e['lanes']:
                        now=time.perf_counter()
                        tail=self.conference.model.context[-11200:]
                        pair=self.engine.recent_pair
                        # A discontinuity in either time base invalidates speculative work.
                        if pair and np.array_equal(pair[0],tail):
                            short=love.template(pair[1].result(),pair[2].result())
                            e['recent_parallel']=True
                        else:short=self.engine.fingerprint(tail)
                        recent_vec=short
                        self._last_recent_vec=short.copy()
                        posterior=np.zeros(3,'f')
                        if love.room_vote(f,self.conference.weights,posterior)<0:raise ValueError('invalid acoustics')
                        self.current.choose(self.book.db,self.book.labels,e,self.engine.last[1],short,f,posterior)
                        e['recent_ms']=millis(now)
                        if self.diagnostics:
                            e['recent_window_ms']=len(tail)//16
                            e['recent_embedding_f32']=base64.b64encode(short.astype('<f4').tobytes()).decode('ascii')
                    else:self.current.previous={}
                except Exception as err:
                    e['recent_error']=type(err).__name__
                    if self.current:self.current.previous={}
            elif self.current:self.current.previous={}
        if use_review:
            if f is not None and 'recent_error' not in e:
                review.apply(e)
            elif review.decision:
                e['offer']=0
                for lane in e['lanes']:
                    lane.update(identity=None,reason='expired')
                if review.decision==1:
                    e.update(lanes=[],route='pending',active=0,lane_rms=[])
            if review.decision==1 and not e['lanes']:
                self.engine.evidence.fill(0)
                if self.current:self.current.previous={}
        self.assign(e)
        if self.use_conference and f is not None:
            try:self.conference.apply(e,f,elapsed)
            except Exception:e['room']=dict(available=False)
        if self.duet_gd is not None:
            try:
                xs,qs=self.engine.last if self.engine.last else ([],[])
                feats,m,_,_,_=update_duet_features(self.book.db,e,xs,qs,recent_vec,self._duet_hist)
                if feats is not None and len(qs)==2 and len(e.get('lanes') or [])==2:
                    w_raw,thr=self.duet_gd
                    out=np.zeros(6,'f')
                    if love.duet_score(np.ascontiguousarray(feats.ravel(),dtype='f'),w_raw,float(m[2]),float(m[3]),thr,out)==2:
                        pair=sorted([self.book.labels[int(out[0])],self.book.labels[int(out[1])]])
                        existing={l['identity'] for l in e['lanes'] if l['identity'] is not None}
                        lane0=int(feats[int(out[0]),51])
                        ordered=[self.book.labels[int(out[0])],self.book.labels[int(out[1])]] if lane0==0 else [self.book.labels[int(out[1])],self.book.labels[int(out[0])]]
                        blocked_hop,withheld_ids,blocked_lanes=duet_withheld_state(e)
                        target_lanes=[j for j,lane in enumerate(e['lanes']) if lane['identity']!=ordered[j]]
                        blocked_by_withheld=bool(blocked_hop or (set(pair)&withheld_ids) or any(j in blocked_lanes for j in target_lanes))
                        eligible=bool(existing<=set(pair) and len(existing)<2 and not blocked_by_withheld)
                        e['duet_gd_shadow']=dict(
                            pair=pair,
                            ordered=ordered,
                            eligible=eligible,
                            promoted=False,
                            blocked_by_withheld=blocked_by_withheld,
                            blocked_ids=sorted(set(pair)&withheld_ids),
                            blocked_lanes=sorted(blocked_lanes),
                            blocked_hop=blocked_hop,
                        )
                        if eligible and self.use_duet_gd and not self.duet_gd_shadow:
                            for j,lane in enumerate(e['lanes']):
                                if lane['identity']!=ordered[j]:
                                    lane.update(identity=ordered[j],reason='duet_gd',display=True)
                            e['active']=max(e['active'],2)
                            e['duet_gd_pair']=pair
                            e['duet_gd_shadow']['promoted']=True
            except Exception as err:
                e['duet_gd_error']=f'{type(err).__name__}: {err}'
        if getattr(self,'diagnostics',False):self.project(e);love.pair_guess(e)
        if self.meter:
            try:e['resources']=self.meter.sample()
            except Exception:self.meter=None
        e['runtime_ms']=millis(start)
        self._gap_hops+=int(bool(e.get('gap')))
        self._dropped_samples+=int(e.get('dropped',0))
        route_code=love.ROUTES.index(e['route']) if e['route'] in love.ROUTES else 0
        top1=max((l['nearest'][0]['similarity_pct'] for l in e['lanes'] if l.get('nearest')),default=0.0)
        margin=max(((l.get('margin') or 0.0)*100.0 for l in e['lanes']),default=0.0)
        plan=float(e.get('overlap_review',{}).get('plan',0))
        flag=1.0 if (e.get('gap') or any(l.get('reason') in ('freshness_veto','expired','duplicate','weak_tail') for l in e['lanes'])) else 0.0
        self._trace_rec[:]=(float(e['seq']),float(route_code),float(e.get('active',0)),float(e['runtime_ms']),float(top1),float(margin),plan,flag)
        love.trace_record(self._trace_rec,self._trace_ring,self._trace_meta)
        if scheduled_at is not None:
            resp_ms=max(float(e['runtime_ms']),(time.monotonic()-scheduled_at)*1000.0)
            e['response_ms']=round(resp_ms,2)
            self._trace_rec[3]=float(resp_ms)
            love.trace_record(self._trace_rec,self._sched_ring,self._sched_meta)
        return {**self.state('event',include_profiles=changed),'event':e}

    @staticmethod
    def anonymous(label):
        # Existing galleries use the same numbered default for blank saves.
        suffix=label.removeprefix('דובר ')
        return suffix!=label and len(suffix)>=2 and suffix.isascii() and suffix.isdecimal()

    def label(self,s,old=None):
        if not isinstance(s,str):raise ValueError('שם שגוי')
        name=' '.join(s.split())
        if not name:
            j=1
            while f'דובר {j:02d}' in self.book.labels:j+=1
            name=f'דובר {j:02d}'
        if len(name)>48 or not name.isprintable():raise ValueError('יש לבחור שם קצר יותר')
        if name!=old and any(x.casefold()==name.casefold() for x in self.book.labels):
            raise ValueError('השם כבר שמור. אפשר לבחור שם אחר או לעדכן את הקול הקיים.')
        return name

    def command(self,m):
        if not isinstance(m,dict):raise ValueError('בקשה שגויה')
        op=m.get('op')
        if op=='begin':
            if resource_guard.native_live() and not self.lease:
                self.lease=resource_guard.lease('live')
                if self.lease is None:raise ValueError('זיהוי כבר פועל בחלון אחר')
                # Give an older test time to notice the live lease and retire.
                if resource_guard.occupied('tests'):
                    for _ in range(30):
                        if not resource_guard.occupied('tests'):break
                        time.sleep(.05)
                    else:
                        self.release_lease()
                        raise ValueError('הניסוי עדיין נסגר, נסו שוב')
            try:
                self.use_conference=bool(m.get('conference',False)) and m.get('source')=='mic'
                if self.use_conference and self.conference is None:
                    try:
                        from room_context import Conference
                        self.conference=Conference()
                    except Exception:self.conference=None
                self.diagnostics=m.get('diagnostics',False)
                self.engine.sensitivity=max(-1,min(100,int(m.get('sensitivity',50))))
                if self.lease:
                    try:self.meter=resource_guard.SessionMeter()
                    except Exception:self.meter=None
                return self.begin(m.get('source'),m.get('consensus',True))
            except Exception:
                self.running=False
                self.engine.release()
                self.conference=None
                self.release_lease()
                raise
        if op=='stop':
            self.running=False
            self.engine.release()
            self.conference=None
            self.release_lease()
            return dict(self.state('stopped'),love_telemetry=self.telemetry())
        if op=='telemetry':
            return dict(type='telemetry',love_telemetry=self.telemetry())
        if op=='clear':
            self.running=False
            self.source='mic'
            self.engine.book=self.main
            if self.demo:self.demo.close();self.demo=None
            self.main.load();self.clear();self.engine.release();self.conference=None;self.release_lease()
            return self.state('cleared')
        if self.reload() and self.source=='mic':return self.state(message='המאגר השתנה בחלון אחר ועודכן')
        if op=='list':return self.state()
        t=self.tracks.get(m.get('key'))
        old=m.get('old')
        if op in ('rename','clear_name','delete') and old not in self.book.labels:raise ValueError('הפרופיל לא נמצא')
        if op=='preview':
            if self.running:raise ValueError('יש לעצור את ההאזנה לפני הנגינה')
            if not t or t['pcm'] is None:raise ValueError('אין דגימה זמינה')
            sample=t['pcm']
            data=wav(sample*(.76/max(.001,float(np.max(np.abs(sample))))))
            return dict(type='preview',key=m['key'],audio=base64.b64encode(data).decode('ascii'))
        if op in ('save','improve'):
            if not t or t['sample'] is None:raise ValueError('אין דגימה זמינה. נסו לדבר לבד למשך כמה שניות.')
            if op=='save':
                if t['label'] is not None:raise ValueError('הקול כבר רשום')
                name=self.label(m.get('name',''))
            else:
                name=t['label'] or m.get('target')
                if name not in self.book.labels or t['split']:raise ValueError('לעדכון נחוץ קטע דיבור נקי')
            try:self.book.enroll(name,[t['sample']])
            except ValueError:raise ValueError('הדגימה לא דומה מספיק לקול השמור. המאגר לא השתנה.')
            t.update(label=name,sample=None,pcm=None,center=self.book.db[self.book.labels.index(name)].copy(),quality=0,used=self.engine.offset//16,duration=0)
            for k,other in list(self.tracks.items()):
                if other is not t and other['label']==name:del self.tracks[k]
            msg='נשמר הקול '+name if op=='save' else 'החתימה עודכנה'
        elif op in ('rename','clear_name'):
            clear=op=='clear_name'
            if not clear and not str(m.get('name','')).strip():raise ValueError('להסרת השם יש לבחור בהסרת שם בלבד')
            if clear and self.anonymous(old):return self.state('changed','לקול כבר יש כינוי אוטומטי')
            name=self.label('' if clear else m.get('name'),old)
            self.book.rename(old,name)
            for item in self.tracks.values():
                if item['label']==old:item['label']=name
            msg=f'השם הוסר · כל דגימות הזיהוי נשמרו תחת {name}' if clear else 'השם עודכן'
        elif op=='delete':
            if not self.book.forget(old)['removed']:raise ValueError('הפרופיל לא נמצא')
            self.tracks={k:v for k,v in self.tracks.items() if v['label']!=old}
            # Don't turn the last part of a deleted sample into a new
            # enrolment suggestion. Keep the record clock and archive intact.
            self.engine.last=None
            self.engine.buf=np.empty(0,'f')
            if self.conference:self.conference.model.reset()
            self.pending=0;self.prev=-1
            self.overlap_memory.fill(0)
            msg='הקול וכל דגימות הזיהוי שלו נמחקו מהמאגר · ההקלטות נשמרו'
        elif op=='dismiss' and t and not t['label']:
            del self.tracks[m['key']]
            msg='הדגימה הוסרה'
        else:raise ValueError('פעולה לא זמינה')
        self.engine.evidence.fill(0)
        if self.current:self.current.previous={}
        return dict(self.state('changed',msg),operation=op)
    def release_lease(self):
        self.meter=None
        if self.lease:self.lease.close();self.lease=None
        resource_guard.trim()
    def close(self):
        self.clear();self.engine.close();self.release_lease()
        if self.demo:self.demo.close()
        self.main.close()

def desktop_pipe(db):
    """Private stdin/stdout transport for the macOS Love executable."""
    import sys, json, sqlite3, struct
    src=sys.stdin.buffer
    room=Room(db)
    def emit(message):
        sys.stdout.buffer.write(json.dumps(message,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()+b'\n')
        sys.stdout.buffer.flush()
    try:
        emit(room.state('ready'))
        while header:=src.read(5):
            if len(header)!=5:break
            mode,n=struct.unpack('<BI',header)
            if n>65536:break
            body=src.read(n)
            if len(body)!=n:break
            try:
                result=room.feed(body) if mode==1 else room.command(json.loads(body))
            except (ValueError,sqlite3.IntegrityError,TypeError,KeyError) as error:
                result=dict(type='error',message=str(error)[:160],input_error=mode==1)
            emit(result)
    finally:room.close()

if __name__=='__main__':
    import sys
    desktop_pipe(sys.argv[1])

