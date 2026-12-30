"""Validate native replay against the original recorded decisions in a meeting cache."""
from pathlib import Path
import tempfile,json,subprocess,argparse,itertools
from meetings import summarize
ROOT=Path(__file__).resolve().parent
def extract(rows):
    events=[];markers=[];prev=None;last_overlap=False;last_warning=False
    for i,r in enumerate(rows):
        e=dict(r['event'],record_ms=250*(i+1))
        visible=[l for l in e['lanes'] if l.get('display')]
        voices=[l.get('track') or l.get('identity') for l in visible]
        voices=[k for k in voices if k]
        curr=voices[0] if len(voices)==1 else None
        overlap=e.get('active',0)>=2
        warning=any(l.get('check_turn') for l in e['lanes'])
        bits=int(overlap and not last_overlap)+2*int(warning and not last_warning)+4*int(bool(curr and prev and curr!=prev))
        if bits:markers.append(dict(ms=e['record_ms'],mask=bits))
        last_overlap,last_warning,prev=overlap,warning,curr
        e.pop('recent_embedding_f32',None)
        for l in e['lanes']:l.pop('embedding_f32',None)
        events.append(e)
    return dict(rows=events,cues=markers)
def verify(files,exe):
    cases=[];scored=[];groups=[]
    for file in files:
        frames=json.loads(file.read_text());scored+=frames
        for clip,rows in itertools.groupby(frames,lambda r:r['clip']):
            rows=list(rows);cases.append(extract(rows))
            groups.append(dict(meeting=file.stem,clip=clip,**summarize(rows)))
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'timeline.json'
        path.write_text(json.dumps(cases))
        result=json.loads(subprocess.check_output([exe,'--verify-replay',path]))
        assert result['clips']==len(cases) and result['decisions']==len(scored)
    return dict(replay=result,recognition=summarize(scored),cases=groups)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('cache',type=Path)
    p.add_argument('--binary',type=Path,default=ROOT.parent/'Lovely Cocktail Party.app/Contents/MacOS/VoiceLab')
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    result=verify(sorted(args.cache.glob('*.json')),args.binary.resolve())
    args.out.write_text(json.dumps(result,indent=2))
    print(result['replay'],result['recognition'])
