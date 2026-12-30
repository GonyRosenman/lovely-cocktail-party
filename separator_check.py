"""Probe both implementations on identical PCM and report signal error without storing samples."""
import resource_guard
resource_guard.enter()
import time,json,sys
from pathlib import Path
from engines import Graph,MODELS,np,read
import native as love
def main(folder):
    x=read(folder/'overlap.wav')
    weights=np.fromfile(MODELS/'tas.f32',dtype='<f4')
    work=np.empty(1792*2499,'f')
    fn=love.bind('separator',love.buf*4)
    ref=Graph('tas')
    for i in (16000,32000,20825,40000):
        src=x[48000:48000+i]
        y=np.zeros((2,i),'f')
        tick=time.perf_counter()
        assert fn(src,weights,work,y)==1
        wall=(time.perf_counter()-tick)*1000
        tick=time.perf_counter()
        gold=ref(src)
        diff=np.linalg.norm(y-gold)/np.linalg.norm(gold)
        print(i,round(wall,1),round((time.perf_counter()-tick)*1000,1),float(diff),np.round(np.corrcoef(y,gold)[:2,2:].diagonal(),6),flush=True)
        if not diff<.005:raise RuntimeError("signal mismatch")
if __name__=='__main__':main(Path(sys.argv[1]))
