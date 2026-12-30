"""Prepare and diff only a disposable sibling engine copy, never the main application."""
from pathlib import Path
import sys,shutil,difflib
here=Path(__file__).resolve().parent
scratch=here.parents[1]/'work'/'side-overlap'
orig=scratch/'original'
engine=scratch/'engine'
def replace(src,old,new):
    if src.count(old)!=1:raise ValueError('base changed: '+repr(old))
    return src.replace(old,new)
s=(orig/'service.py').read_text()
s=replace(s,'        self.fast=fast','        self.overlap_review=None\n        self.fast=fast')
s=replace(s,"            self.cam,self.red=Encoder('cam'),Encoder('red')",'''            # The Love executor policy serializes all red jobs. One bounded
            # model serves both shapes, with no second session or worker pool.
            self.cam,self.red=Encoder('cam'),Encoder('red')
            if getattr(self,'share_encoder',False) and _workers(0)==1:
                self.shortred=self.red''')
s=replace(s,'        status,stats=love.route(x,self.seg(x))\n        seg_ms=', '''        status,stats=love.route(x,self.seg(x))
        review=self.overlap_review if streaming and self.fast else None
        if review and review.select(status,ms):
            # Keep the input history for the next step. Only the neural
            # separation and matching consume the selected shorter window.
            x=x[-12000:]
            ms=len(x)//16
            status=2
        seg_ms=''')
s=replace(s,"            promoted=[]",'''            if review:review.observe(hits,xs)
            promoted=[]''')
l=(orig/'live_room.py').read_text()
l=replace(l,'    def __init__(self,path):','    def __init__(self,path,*,review_overlap=False):')
l=replace(l,'        self.lease=None;self.meter=None','''        self.lease=None;self.meter=None
        self.overlap_review=None
        if review_overlap:
            from overlap_runtime import OverlapReview
            self.overlap_review=OverlapReview()
            self.engine.share_encoder=True''')
l=replace(l,'        self.engine.reset()','''        self.engine.reset()
        if getattr(self,'overlap_review',None):self.overlap_review.reset()''')
l=replace(l,'        e=self.engine.step(x,gap=bool(header[1]))','''        review=self.overlap_review
        use_review=review is not None and self.engine.prefetch_recent and not changed and not header[1] and len(x)==4000
        if use_review:
            review.prepare(aux_job,self.conference.weights)
        elif review:review.reset()
        self.engine.overlap_review=review if use_review else None
        e=self.engine.step(x,gap=bool(header[1]))''')
l=replace(l,'        self.assign(e)','''        if use_review:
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
        self.assign(e)''')
desktop=replace((orig/'build-desktop.sh').read_text(),'cp Map/review.json "$res/review.json"', 'cp overlap_runtime.py "$engine/"\ncp Map/review.json "$res/review.json"')
patch=[]
for name,content in [('build-desktop.sh',desktop),('service.py',s),('live_room.py',l),('overlap_runtime.py',(here/'overlap_runtime.py').read_text()),('core/overlap.blood',(here/'core/overlap.blood').read_text())]:
    file=orig/name
    ref=file.read_text() if file.exists() else ''
    patch.extend(difflib.unified_diff(ref.splitlines(True),content.splitlines(True),fromfile='a/'+name if file.exists() else '/dev/null',tofile='b/'+name))
    if name.endswith('.py'):
        (engine/name).write_text(content)
shutil.copy2(here/'liboverlap.dylib',engine/'liboverlap.dylib')
(here/'overlap.patch').write_text(''.join(patch))
