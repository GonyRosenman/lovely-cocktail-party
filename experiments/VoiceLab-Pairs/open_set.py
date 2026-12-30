"""Test-only counterfactual name probes on public embeddings, in RAM, without re-running the neural models."""
from collections import Counter
from pathlib import Path
import numpy as np
import native as love
from current_voice import CurrentVoice

def restore(names,db,e,xs,q):
    split=len(q)==2
    hits=[love.rank(db,x,e['window_ms'],split) for x in q]
    duplicate=love.resolve(hits[0][0],hits[1][0],hits[0][1],hits[1][1]) if split else 1
    stats=np.array([e['activity'][key] for key in love.STATS],'f')
    fading=love.fading(stats,2 if split else 1)
    lanes=[love.fields(h,names) for h in hits]
    for j,l in enumerate(lanes):
        if (j==0 and fading) or (duplicate>1 and j==3-duplicate):
            l['identity']=None
            l['reason']='duplicate' if duplicate>1 else 'weak_tail'
    e['active'],_=love.count(2 if split else 1,stats,xs,lanes)
    e['lanes']=lanes
    return hits

class Check:
    def __init__(self,room,other):
        self.room=room
        self.variants=[]
        labels=room.main.labels
        db=room.main.db
        self.variants.append(('control',None,labels,db,CurrentVoice()))
        self.variants.append(('foreign',None,['new'+str(i)for i in range(len(other))],other,CurrentVoice()))
        if len(labels)>=3:
            for j,omit in enumerate(labels):
                idx=[i for i in range(len(labels)) if i!=j]
                self.variants.append(('withheld',omit,[labels[i]for i in idx],db[idx],CurrentVoice()))
        self.metrics=Counter()
        self.models={}
        if getattr(getattr(room,'overlap_review',None),'duet',None):
            from pairs_runtime import PairReview
            for kind,missing,*_ in self.variants:self.models[kind,missing]=PairReview()
        self.last=None
        if room.current is None:room.current=CurrentVoice()
        original=room.current.choose
        def snapshot(db,labels,e,q,short,f,posterior):
            self.last=(dict(e),q,short,f,posterior)
            return original(db,labels,e,q,short,f,posterior)
        room.current.choose=snapshot
        self.original=original

    def close(self):
        self.room.current.choose=self.original
        self.last=None

    def evaluate(self,truth,shown):
        t=set(truth)
        review=getattr(self.room.engine,'overlap_review',None)
        rec=self.last
        self.last=None
        for kind,missing,labels,db,judge in self.variants:
            guess=set()
            if rec is not None:
                raw,q,short,f,p=rec
                e=dict(raw)
                xs=self.room.engine.last[0]
                hits=restore(labels,db,e,xs,q)
                judge.choose(db,labels,e,q,short,f,p)
                if review is not None:
                    from overlap_runtime import OverlapReview
                    shadow=OverlapReview()
                    shadow.available=True
                    shadow.decision=review.decision
                    shadow.posterior[:]=p
                    shadow.vad=float(f[0])
                    shadow.falling=review.falling
                    shadow.memory[:]=review.memory
                    shadow.timing={'history_ms':review.timing.get('history_ms',e['window_ms'])}
                    shadow.observe(hits,xs)
                    shadow.apply(e)
                    if self.models:
                        self.models[kind,missing].apply(shadow,e,db,labels,q,short,f)
                    if not e['lanes']:judge.previous={}
                guess={l['identity'] for l in e['lanes'] if l.get('identity') is not None}
            else:
                judge.previous={}
                if self.models:self.models[kind,missing].reset()
            if kind=='control':
                self.metrics.update(control_windows=1,control_mismatches=int(guess!=set(shown)))
            elif kind=='foreign':
                self.metrics.update(foreign_windows=1,foreign_names=len(guess),foreign_speech=int(bool(t)),foreign_false_speech=int(bool(t and guess)))
            elif t=={missing}:
                self.metrics.update(withheld_solo=1,withheld_solo_false=int(bool(guess)))
            elif missing in t and len(t)==2:
                self.metrics.update(withheld_pair=1,withheld_extra=len(guess-t),withheld_retained=len(guess&t))
