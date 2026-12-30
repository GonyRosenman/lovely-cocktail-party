"""Build offline drawing fixtures from public demo audio. No device, audio output or GUI."""
from pathlib import Path
import argparse, json, struct, subprocess, sys, wave
from live_room import Room,read
ROOT=Path(__file__).resolve().parent
def build(out,source=None):
    out.mkdir(parents=True,exist_ok=True)
    room=Room(':memory:')
    if source:
        x=read(source/'overlap.wav')
        for ref in json.loads((source/'case.json').read_text())['refs']:
            try:room.engine.enroll(ref['speaker'],[read(source/ref['path'])])
            except ValueError:continue
        start=room.command(dict(op='begin',source='mic',diagnostics=True,conference=True))
    else:
        start=room.command(dict(op='begin',source='demo',diagnostics=True))
        x=read(ROOT/'demo/session.flac')
    x=x.astype('<f4')
    (out/'input.f32').write_bytes(x.tobytes())
    with wave.open(str(out/'input.wav'),'wb') as target:
        target.setparams((1,2,16000,0,'NONE',''))
        target.writeframes((x*32768).clip(-32768,32767).round().astype('<i2').tobytes())
    msgs=[]
    for i in range(len(x)//4000):
        m=room.feed(struct.pack('<II',i+1,0)+x[i*4000:i*4000+4000].tobytes())
        e=m['event'];e['record_ms']=(i+1)*250
        e.pop('recent_embedding_f32',None)
        for lane in e['lanes']:lane.pop('embedding_f32',None)
        msgs.append(m)
    (out/'events.json').write_text(json.dumps(dict(profiles=start.get('profiles',[]),messages=msgs,demo=not source)))
    (out/'marks.jsonl').write_text(json.dumps(dict(kind='review',at_ms=3320))+'\n')
    print(len(msgs),start.keys(),msgs[-1].keys(),[(i+1,m['event']['active']) for i,m in enumerate(msgs) if m['event']['active']>=2])
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    p.add_argument('--source',type=Path)
    p.add_argument('--film',action='store_true')
    p.add_argument('--binary',type=Path,default=ROOT.parent/'Lovely Cocktail Party.app/Contents/MacOS/VoiceLab')
    a=p.parse_args()
    out=a.folder.resolve()
    if out.exists() and any(out.iterdir()):sys.exit('use an empty output folder')
    build(out,a.source)
    subprocess.run([a.binary.resolve(),'--render-test',out]+(['--frames'] if a.film else []),check=True)
