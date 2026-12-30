"""Causal short-window and separated-lane adapters for the Love core."""
import json
from engines import MODELS,np
import native as love

class CurrentVoice:
    def __init__(self):
        self.previous={}
        self.weights=np.asarray(json.loads((MODELS/'membership.json').read_text())['weights'],'f')
        if self.weights.shape!=(51,) or not np.isfinite(self.weights).all():raise ValueError('invalid membership weights')

    def choose(self,db,labels,e,q,short,f,posterior):
        """Pure decision until all evidence is complete. Never writes the gallery."""
        count=len(labels)
        if not 2<=count<=7 or not len(q):
            self.previous={}
            return
        previous={} if e.get('gap') or e.get('hops',1)!=1 else self.previous
        lanes=e['lanes'];n=len(lanes)
        if n!=len(q) or n>2:raise ValueError('mismatched source count')
        original=[l.get('identity') for l in lanes]
        if n==2 and e['active']==1:
            keep=max(range(2),key=lambda j:(original[j] is not None,e['lane_rms'][j]))
            original[1-keep]=None
        if not e['active']:original=[None]*n
        queries=np.vstack((np.asarray(q,'f'),short))
        cam=queries[:,:192]@db[:,:192].T
        red=queries[:,192:]@db[:,192:].T
        mean=(cam+red)*.5
        second,first=np.partition(mean,-2,axis=1)[:,-2:].T
        margin=mean-np.where(mean==first[:,None],second[:,None],first[:,None])
        possible=np.stack((cam,red,margin),-1)
        best=mean[:-1].argmax(axis=0)
        level=np.array(e['lane_rms'] if n==2 else [1.],'f')
        level/=max(1e-7,float(level.max()))
        rows=np.column_stack([possible[best,np.arange(count)],possible[-1],level[best],[k in original for k in labels]]).astype('f')
        out=np.zeros(count,'f')
        if love.near_review(rows,float(posterior[0]),float(posterior[2]),out)<0:raise ValueError('invalid short-window evidence')
        choices={}
        for i in np.argsort(-out):
            if not out[i]:break
            choices.setdefault(int(best[i]),(int(i),'recent'))
        top=mean[:-1].argmax(axis=1);activity=e['activity'];updated={};new=[]
        for j,l in enumerate(lanes):
            i=int(top[j]);k=labels[i];v=mean[j,i];a,b,m=possible[j,i]
            same=int(cam[j].argmax()==i and red[j].argmax()==i)
            old,hist=previous.get(k,(v,0))
            cross=(top[1-j]==i,1,mean[1-j].max(),mean[1-j,i]) if n==2 else (0,0,0,0)
            inp=np.array([v,m,a,b,same,level[j],*cross,e['window_ms']/2500,e['correlation'],
                         activity['tail_speech'],activity['tail_overlap'],activity['speech'],activity['overlap'],
                         activity['dominant_tail'],old,hist],'f')
            trace=np.zeros(3,'f')
            vote=love.membership(f,inp,self.weights,trace)
            if vote<0:raise ValueError('invalid lane evidence')
            if k not in updated or v>updated[k][0]:updated[k]=(v,trace[1])
            if vote==2 and j not in choices and i not in [ix for ix,why in choices.values()]:
                choices[j]=(i,'paired')
            new.append(dict(original_identity=l['identity'],original_reason=l['reason'],
                            lane_support=round(float(trace[0]),4),recent_top_pct=round(float(mean[-1,i])*100,2)))
        for j,l in enumerate(lanes):
            change=new[j]
            if j in choices:
                i,method=choices[j]
                change.update(identity=labels[i],match_source=method,
                    matched_similarity_pct=round(float(mean[j,i])*100,2),
                    recent_similarity_pct=round(float(mean[-1,i])*100,2))
                if l['identity']!=labels[i]:change['reason']=method
            elif l['identity'] is not None:
                change.update(identity=None,reason='expired')
        for lane,change in zip(lanes,new):lane.update(change)
        self.previous=updated
        e['raw_name_count']=sum(s is not None for s in original)
        e['active']=max(e['active'],len(choices))
