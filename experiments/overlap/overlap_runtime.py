"""Adapter for the Love overlap module. No audio capture, model loading or database writes."""
from pathlib import Path
import ctypes as c
from engines import np
import native as love

def bind(lib,method,args):
    fn=getattr(lib,'voice_overlap_'+method)
    fn.restype=c.c_int32
    fn.argtypes=args
    def call(*vs):
        args=[]
        for v in vs:
            if isinstance(v,np.ndarray): args.extend((v,v.size))
            else: args.append(v)
        rc=fn(*args)
        if lib.blood_last_trap_code():raise ValueError('overlap core error')
        return rc
    return call

def library():
    if hasattr(love.lib,'voice_overlap_plan'):return love.lib
    return c.CDLL(str(Path(__file__).with_name('liboverlap.dylib')))

lib=library()
plan=bind(lib,'plan',[love.i,love.i,love.f,love.f,love.f]+love.buf)
pair=bind(lib,'pair',love.buf*3)
energy=bind(lib,'energy',love.buf*3)
stale=bind(lib,'stale',[love.f]*5)

class OverlapReview:
    def __init__(self):
        self.memory=np.zeros(3,'f')
        self.posterior=np.zeros(3,'f')
        self.strength=np.zeros(4,'f')
        self.reset()

    def reset(self):
        self.memory[:]=(0.,0.,2000.)
        self.request=None
        self.decision=0
        self.available=False
        self.pair_ok=False
        self.timing={}

    def prepare(self,job,weights):
        self.request=(job,weights)
        self.decision=0
        self.available=False
        self.pair_ok=False
        self.timing={}

    def select(self,status,ms):
        if self.request is None:return 0
        job,weights=self.request
        self.request=None
        try:
            f,_=job.result()
            if f is None or love.room_vote(f,weights,self.posterior)<0:
                self.reset()
                return 0
            self.vad=float(f[0])
            self.decision=plan(status,ms,self.posterior[0],self.posterior[2],self.vad,self.memory)
            if self.decision<0:
                self.reset()
                return 0
            self.available=True
            self.timing=dict(plan=self.decision,history_ms=ms)
            return self.decision
        except Exception:
            self.reset()
            return 0

    def observe(self,hits,lanes):
        if not self.available or not len(lanes):return
        if not energy(lanes[0],lanes[-1],self.strength):
            self.available=False
            return
        if self.decision and len(hits)==2:
            self.pair_ok=bool(pair(hits[0][1],hits[1][1],self.strength))
        self.timing.update(fresh=[round(float(n),4) for n in self.strength],pair_ok=self.pair_ok)

    def apply(self,e):
        if not self.available or not e['lanes']:return
        audit=e['overlap_review']=self.timing
        lanes=e['lanes']
        if self.decision:
            e['offer']=0
            keys={l['identity'] for l in lanes if l['identity'] is not None}
            proposed={l['nearest'][0]['id'] for l in lanes if l['nearest']}
            if self.pair_ok and len(proposed)==2 and keys<=proposed and (self.decision==1 or keys):
                for l in lanes:
                    best=l['nearest'][0]
                    l.update(identity=best['id'],reason='fresh_pair',match_source='fresh_pair',
                             matched_similarity_pct=best['similarity_pct'])
                e['active']=2
                audit['pair_applied']=True
            elif self.decision==1:
                # Without a supported pair retain the original pending state.
                e.update(lanes=[],route='pending',active=0,lane_rms=[])
                audit['pending']=True
                return
        for j,l in enumerate(lanes):
            if l['identity'] is None:continue
            why=stale(self.posterior[0],self.vad,self.strength[j],self.strength[2+j],self.posterior[2])
            if why:
                l.update(withheld_identity=l['identity'],identity=None,reason='expired',freshness_veto=why)
                e['offer']=0
                audit['withheld']=True

