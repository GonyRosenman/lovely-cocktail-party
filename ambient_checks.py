"""Paired fail-open and acoustic stress checks. No profile writes or microphone."""
from live_room import Room,read,ROOT,np,love
import json,struct,time
from unittest.mock import patch
def run():
    room=Room(':memory:');rng=np.random.default_rng(4117)
    x=read(ROOT/'demo/solo-a.flac')[:40000]
    n=len(x);t=np.arange(n)/16000
    noise=rng.normal(0,.014,n)
    air=.012*np.sin(t*2*np.pi*120)+np.convolve(noise,np.ones(10)/10,mode='same')
    scenarios=dict(silence=x*0,static=noise,fan=air,voice=x,soft=x*.04,far=x*.12+.22*air)
    results={}
    for name,signal in scenarios.items():
        samples=np.asarray(signal,dtype='<f4')
        def observe(setting):
            room.command(dict(op='begin',source='mic',sensitivity=setting))
            keys=[];aux=[];traces=[]
            for j in range(0,n,4000):
                e=room.feed(struct.pack('<II',1+j//4000,0)+samples[j:j+4000].tobytes())['event']
                keys.append((e['route'],e['active'],[(l.get('identity'),l.get('track_number')) for l in e['lanes']]))
                aux.append(e['ambient'])
                traces.append(e['activity']['tail_speech'])
            return keys,aux,traces
        prev,_,_=observe(-1)
        current,aux,traces=observe(50)
        assert prev==current
        assert all(a['available'] for a in aux)
        results[name]=dict(identical=True,blocks=len(prev),active=sum(bool(k[1]) for k in prev),
             median_background=round(float(np.median([a['background'] for a in aux])),4),
             speech=round(float(np.mean(traces)),4),adjusted=round(float(np.mean([a['adjusted'] for a in aux])),4))
        if name=='soft':
            with patch.object(love,'ambience',side_effect=RuntimeError('injected failure')):
                failed,aux,_=observe(0)
                assert failed==prev and all(not a['available'] for a in aux)
    room.close()
    state=np.zeros(8,'f');times=[];a=x[:4000].copy();before=a.copy()
    for setting in range(101):
        for k in range(10):
            start=time.perf_counter_ns()
            score=love.context(a,.33,setting,state)
            times.append((time.perf_counter_ns()-start)/1000)
            assert .03<score['adjusted']<=.33 and np.array_equal(a,before)
    state.fill(np.nan)
    assert not love.context(a,.4,80,state)['available']
    results['timing_us']=dict(p50=round(float(np.median(times)),1),p95=round(float(np.percentile(times,95)),1))
    results['injected_failure']='no change';results['unchanged_pcm']=True
    print(json.dumps(results,indent=2))
if __name__=='__main__':run()
