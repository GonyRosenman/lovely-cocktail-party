"""Streaming local room acoustics. Operates on raw 16 kHz samples only."""
import onnxruntime as ort
from engines import np,MODELS,read,Graph
import time
class Acoustics:
    def __init__(self):
        opt=ort.SessionOptions();opt.intra_op_num_threads=1;opt.inter_op_num_threads=1
        opt.add_session_config_entry('session.intra_op.allow_spinning','0')
        self.vad=ort.InferenceSession(str(MODELS/'silero.onnx'),opt,providers=['CPUExecutionProvider'])
        self.sr=np.array(16000,dtype=np.int64)
        self.reset()
    def reset(self):
        self.state=np.zeros((2,1,128),'f');self.buf=np.zeros(64,'f')
        self.prev=.0;self.levels=[];self.context=np.empty(0,'f')
    def step(self,chunk):
        self.buf=np.concatenate((self.buf,chunk))
        scores=[]
        while len(self.buf)>=576:
            p,self.state=self.vad.run(None,dict(input=self.buf[:576][None],state=self.state,sr=self.sr))
            scores.append(float(p[0,0]));self.buf=self.buf[512:]
        block=chunk[-4000:].reshape(10,400)
        env=np.sqrt((block*block).mean(axis=1)+1e-12)
        db=20*np.log10(float(env.mean()))
        self.levels=(self.levels+[db])[-32:]
        avg=sum(scores)/len(scores)
        features=[avg,max(scores),scores[-1],self.prev,avg-self.prev,db/50,
            (db-max(self.levels))/25,float(env.std()/env.mean()),float(np.log(env[-3:].mean()/env.mean()))]
        self.prev=avg
        self.context=np.concatenate((self.context,chunk))[-48000:]
        return features
    def stream(self,x,seg):
        f=self.step(x)
        p=seg(self.context)
        # Powerset posteriors from the most recent 250 ms and half-second.
        for count in (14,29):
            last=p[-count:]
            f.extend([float(1-last[:,0].mean()),float(last[:,4:].sum(axis=1).mean())])
        return np.array(f,'f')
if __name__=='__main__':
    import json,sys
    from pathlib import Path
    model=Acoustics()
    seg=Graph('pyannote',2)
    root=Path(sys.argv[1])
    for m in sorted(root.glob('*/case.json')):
        out=m.parent/'acoustics.npz'
        if out.exists():continue
        features=[];labels=[];times=[]
        for c in json.loads(m.read_text())['examples']:
            model.reset()
            x=read(m.parent/c['path'])
            for i,k in enumerate(c['truth']):
                tick=time.perf_counter()
                features.append(model.stream(x[i*4000:(i+1)*4000],seg))
                times.append((time.perf_counter()-tick)*1000)
                labels.append(len(k))
        np.savez(out,features=np.stack(features),truth=labels,runtime=times)
        print(m.parent.name,'ms',np.percentile(times,[50,95]),flush=True)
def presence_features(f,e,j):
    l=e['lanes'][j]
    split=e['route']=='overlap'
    energy=e['lane_rms'][j]/max(1e-7,max(e['lane_rms'])) if split else 1.
    return np.array([1.,f[0],f[2],f[4],f[6],f[7],f[8],f[9],f[10],f[11],f[12],energy,
        2*energy-1 if split else 0,(l['nearest'][0]['similarity_pct']-55)*.1,(l['margin'] or 0)*3, l['cam']-l['red'],e['activity']['tail_speech'],e['activity']['speech']])

class Conference:
    def __init__(self):
        import json
        self.model=Acoustics()
        self.weights=np.array(json.loads((MODELS/'room.json').read_text())['weights'],'f')
        self.presence=None
        try:self.presence=np.array(json.loads((MODELS/'presence.json').read_text())['weights'],'f')
        except Exception:pass
        self.seg=Graph('pyannote',2)
    def features(self,x,gap):
        tick=time.perf_counter()
        try:
            if gap:self.model.reset()
            f=self.model.stream(x,self.seg)
            return f,round(1000*(time.perf_counter()-tick),3)
        except Exception:
            self.model.reset()
            return None,None
    def apply(self,e,f,elapsed):
        import native as love
        if f is None:return
        p=np.zeros(3,'f')
        raw=love.room_vote(f,self.weights,p)
        if raw<0:return
        # The room posterior can neither create a name nor cancel an approved
        # identification. It can indicate overlap when separation is uncertain.
        visible=[l for l in e['lanes'] if l.get('display')]
        known=[l for l in visible if l.get('identity') is not None]
        original=int(e['active'])
        count=max(raw,len(known))
        if e['peak']==0:count=0
        e['room']=dict(available=True,zero=round(float(p[0]),4),single=round(float(p[1]),4),
           overlap=round(float(p[2]),4),silero=round(float(f[0]),4),original=original,
           segment_speech=round(float(f[9]),4),elapsed_ms=elapsed,estimate=raw)
        if count<len(visible):
            ranked=sorted(visible,key=lambda l:(l['identity'] is not None,l.get('track') is not None,
                l.get('session_similarity_pct',0),l['nearest'][0]['similarity_pct'] if l.get('nearest') else 0),reverse=True)
            for l in ranked[count:]:l['display']=False
        e['active']=count
        if count==2 and len(visible)==1 and len(e['lanes'])==2:
            for lane in e['lanes']:
                if lane['identity'] is None and lane['reason']!='duplicate':lane['display']=True
        # A separate assessment of stale names, only affects the warning on screen.
        # Never changes rank, gallery, enrollment, samples or the room vote.
        if self.presence is not None:
            for j,l in enumerate(e['lanes']):
                if l.get('display') and l['identity'] is not None:
                    z=float(self.presence @ presence_features(f,e,j))
                    l['current_score']=round(float(1/(1+np.exp(-np.clip(z,-30,30)))),4)
                    l['check_turn']=bool(z<0.)

