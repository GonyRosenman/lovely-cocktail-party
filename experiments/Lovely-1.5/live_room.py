"""Per-tab session. Temporary examples never enter SQLite without an explicit action."""
# Desktop transport can show the saved list before it needs any DSP library.
# The first complete request is handled through the normal, validated Room.
def _anonymous(label):
    s=label.removeprefix('דובר ')
    return s!=label and len(s)>=2 and s.isascii() and s.isdecimal()

def _cold_start(db):
    import sqlite3,sys,json,contextlib
    from pathlib import Path
    profiles=[]
    if db!=':memory:' and Path(db).exists():
        try:
            with contextlib.closing(sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True,timeout=.2)) as conn:
                rows=conn.execute('SELECT label,n FROM voices_v1 ORDER BY label')
                profiles=[dict(label=a,n=int(n),anonymous=_anonymous(a)) for a,n in rows]
        except (sqlite3.Error,TypeError,ValueError,OSError):
            # Use the original path for missing schema, recovery and failures.
            return False
    ready=dict(type='ready',source='mic',tracks=[],running=False,message='',consensus=True,profiles=profiles)
    sys.stdout.buffer.write(json.dumps(ready,separators=(',',':')).encode()+b'\n')
    sys.stdout.buffer.flush()
    if not sys.stdin.buffer.peek(1):raise SystemExit(0)
    return True

_sent_ready=False
if __name__=='__main__':
    import sys,resource_guard
    resource_guard.enter()
    _sent_ready=_cold_start(sys.argv[1])

from engines import ROOT,RATE,read,np,sf
from service import Pipeline,Profiles,millis
import native as love
import io,time,base64,secrets,resource_guard

def wav(x):
    b=io.BytesIO()
    sf.write(b,x,RATE,format='WAV',subtype='PCM_16')
    return b.getvalue()

class Room:
    def __init__(self,path,*,review_overlap=None):
        self.main=Profiles(path)
        self.demo=None
        self.conference=None;self.use_conference=False;self.current=None
        self.engine=Pipeline(self.main,consensus=True,fast=True)
        self.running=False
        self.source='mic'
        self.clear()
        self.lease=None;self.meter=None
        self.overlap_review=None
        if review_overlap is None:
            import os
            review_overlap=os.getenv('VL_OVERLAP_REVIEW','1')=='1'
        if review_overlap:
            from overlap_runtime import OverlapReview
            self.overlap_review=OverlapReview()
            self.engine.share_encoder=True

    @property
    def book(self):return self.engine.book

    def clear(self):
        self.engine.reset()
        if getattr(self,'overlap_review',None):self.overlap_review.reset()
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
            if self.overlap_review:self.overlap_review.reset()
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
        return dict(self.state('started'),overlap_enabled=bool(self.overlap_review and self.engine.consensus and self.use_conference and self.conference and 2<=len(self.book.labels)<=7),
                    prepared_red=self.engine.red.graph.prepared, shared_red=self.engine.shortred is self.engine.red)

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

    def feed(self,data):
        if not self.running:return {'type':'ignored'}
        if len(data) not in [16008,32008,48008,64008]:raise ValueError('גודל מקטע שגוי')
        start=time.perf_counter()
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
        e['review_enabled']=bool(use_review)
        e['seq']=int(header[0]);e['gap']=bool(header[1])
        e['peak']=round(float(np.abs(x).max()),5)
        e['rms_db']=round(10*np.log10(max(1e-10,float(np.mean(x*x)))),1)
        f=elapsed=None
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
                # A failed short check must never upgrade pending evidence.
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
        if getattr(self,'diagnostics',False):self.project(e);love.pair_guess(e)
        if self.meter:
            try:e['resources']=self.meter.sample()
            except Exception:self.meter=None
        e['runtime_ms']=millis(start)
        return {**self.state('event',include_profiles=changed),'event':e}

    anonymous=staticmethod(_anonymous)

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
            return self.state('stopped')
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
        if not _sent_ready:emit(room.state('ready'))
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

