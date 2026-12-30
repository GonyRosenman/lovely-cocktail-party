"""Audible example, hand-selected from replay pair 7. No microphone required."""
from engines import *
from corpus import clips
from segment_eval import pair
from service import *
import json
def build():
    folder=ROOT/'demo'; folder.mkdir(exist_ok=True)
    src={}
    def save(label,x,origin):
        sf.write(folder/(label+'.flac'),x,RATE)
        src[label]=origin
    p=Profiles(':memory:'); s=Pipeline(p)
    for uid,label in [(4077,'A'),(121,'B')]:
        refs,examples=clips(uid)
        for j,(path,x) in enumerate(refs):save(f'{label}{j}',x,path.stem)
        print(s.enroll(label,[x for f,x in refs]))
    a,b=clips(4077)[1][0],clips(121)[1][5]
    other=clips(5105)[1][0]
    save('solo-a',a[1],a[0].stem)
    save('solo-b',b[1],b[0].stem)
    save('guest',other[1],other[0].stem)
    x=pair(a[1],b[1],6)
    save('mix',x,'solo-a with solo-b, second voice +6 dB RMS')
    outs=[]
    e=s.analyze(read(folder/'mix.flac'),lambda xs:outs.extend(xs))
    print(e)
    for i,y in enumerate(outs):
        name=e['lanes'][i]['identity'] or str(i)
        save('isolated-'+name,y*(.85/np.abs(y).max()),'Conv-TasNet estimate from mix, peak normalized')
    audio=[]
    for name in ['solo-a','guest','solo-b','mix']:
        audio.extend([read(folder/(name+'.flac')),np.zeros(8000,'f')])
    save('session',np.concatenate(audio),'A / guest / B / mix, 500 ms gaps')
    (folder/'sources.json').write_text(json.dumps(src,indent=2))
    p.close();s.close()
if __name__=='__main__':build()
