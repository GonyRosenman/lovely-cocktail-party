"""Build a portable, offline player for the recorded JSON events and their audio."""
from engines import *
import base64,io,json
def embedded(name):
    b=io.BytesIO()
    sf.write(b,read(ROOT/'demo'/f'{name}.flac'),RATE,format='WAV')
    return 'data:audio/wav;base64,'+base64.b64encode(b.getvalue()).decode()
def build():
    rows=[json.loads(line) for line in (ROOT/'results/demo.jsonl').read_text().splitlines()]
    assert len(rows)==48
    wave=np.abs(read(ROOT/'demo/session.flac')).reshape(480,-1).max(axis=1)
    peaks=(np.minimum(1,wave**.6*1.35)*100).astype(int).tolist()
    html=(ROOT/'viewer.template').read_text().replace('__TRACE__',json.dumps(rows)).replace('__PEAKS__',json.dumps(peaks))
    for name in ['session','isolated-A','isolated-B','mix']:
        html=html.replace('__'+name+'__',embedded(name))
    (ROOT.parent/'Lovely Cocktail Party.html').write_text(html)
if __name__=='__main__':build()
