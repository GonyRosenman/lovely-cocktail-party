"""Paced, continuous audio with sharp speaker changes and sustained overlap."""
from service import *
from engines import read
from segment_eval import pair
from voice import replay
def test():
    get=lambda name:read(ROOT/'demo'/(name+'.flac'))
    p=Profiles(':memory:');s=Pipeline(p)
    for label in ['A','B']:s.enroll(label,[get(label+str(i)) for i in range(3)])
    a,b,g=get('solo-a'),get('solo-b'),get('guest')
    # Real time, no silence inserted between the first five phrases.
    wave=np.concatenate([a,g,b,a,g,np.zeros(8000,'f'),np.tile(get('mix'),4)])
    rows=[]
    for x,t,_ in replay(wave,True):
        e=s.step(x)
        e['arrival_to_end_ms']=round((time.monotonic()-t)*1000,3)
        rows.append(e)
    (ROOT/'results/continuous.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in rows))
    for i,e in enumerate(rows):
        print(e['audio_ms'],e['window_ms'],e['route'],[a['identity'] for a in e['lanes']],e['arrival_to_end_ms'])
    s.close();p.close()
if __name__=='__main__':test()
