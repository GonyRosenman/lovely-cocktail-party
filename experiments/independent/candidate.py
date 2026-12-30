"""Causal evidence for current membership. No names, profile changes or training on input."""
import numpy as np

def pair_scores(db,query):
    """Each half of every 384-d vector has unit norm."""
    return (query[:,:192] @ db[:,:192].T,query[:,192:] @ db[:,192:].T)

def margin(scores):
    if scores.shape[-1]<2:return scores-.27
    second,first=np.partition(scores, -2,axis=-1)[...,-2:].T
    return scores-np.where(scores==first[:,None],second[:,None],first[:,None])

class Evidence:
    def __init__(self):
        self.reset()
    def reset(self):
        self.trail=[]
    def features(self, db, q, event, short, seg, acoustics, room):
        """Call once per 250ms with separated lanes, 700ms mixed embedding,
        pyannote posterior activities for the recent 3s, and room features."""
        n=len(db)
        if not n:return np.empty((0,0))
        if self.trail and len(self.trail[0])!=n:self.reset()
        split=len(q)==2
        energy=np.array(event['lane_rms'] if split else [1.])
        energy=energy/max(1e-7,energy.max())
        if not len(q):
            q=np.zeros((1,384),'f');energy*=0
        a,b=pair_scores(db,q)
        scores=(a+b)*.5
        idx=scores.argmax(axis=0)
        def take(x):return x[idx,np.arange(n)]
        top=take(scores)
        secondary=scores.min(axis=0) if split else np.zeros(n)
        diff=take(margin(scores))
        strength=energy[idx]
        sa,sb=pair_scores(db,short[None])
        st=(sa+sb)*.5
        sd=margin(st)[0]
        sa,sb,st=sa[0],sb[0],st[0]
        # Pyannote speaker slots are permutation-invariant within one segment.
        # Link earlier short embeddings to the current end only by co-activation.
        trail=np.stack([st]+self.trail[:9])
        self.trail=[st]+self.trail[:9]
        seg=seg[::-1]
        sums=np.vstack([np.zeros(3),np.cumsum(seg,axis=0)])
        k=np.arange(len(trail))*15
        prev=(sums[k+40]-sums[k])/40
        tail=sums[14]/14
        attn=prev@tail
        weight=attn**2
        average=(weight @ trail + .25*st)/(.25+np.sum(weight))
        change=st-trail[min(2,len(trail)-1)]
        recent=trail[:4].mean(axis=0)
        z,s,o=room
        f=acoustics
        pred=event['activity']
        columns=[
           # similarity per long/separated lane
           take(a),take(b),secondary,diff,np.minimum(diff,0),np.abs(take(a)-take(b)),strength,
           top*strength,top*split,top*o,top*s,strength*s,
           # speech activity
           z,o,s, f[0],f[4],f[6],f[7],f[8],f[9],f[10],f[11],f[12],
           pred['tail_speech'],pred['tail_overlap'],event['window_ms']/3000,
           # current short mixed segment
           sa,sb,sd,np.minimum(sd,0),np.abs(sa-sb),st*s,st*o,np.maximum(0,top-st),np.minimum(st,top),
           # history
           change,recent,average,average-recent,average*o,trail.max(axis=0),
           # reset at turn boundaries
           (tail@prev[0]),sum(tail),max(tail),tail@prev[-1],st*(tail@prev[0]),
        ]
        return np.asarray(np.broadcast_arrays(*columns),dtype='f').T
