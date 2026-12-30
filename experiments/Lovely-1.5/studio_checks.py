"""Audit native --smoke-test artifacts. Only accepts injected recordings."""
import argparse,json,base64,wave
from pathlib import Path
from review import intake,rows
from engines import np,ROOT
def frames(path):
    with wave.open(str(path)) as w:
        assert w.getframerate()==16000 and w.getsampwidth()==2 and w.getnchannels()==1
        v=w.readframes(w.getnframes())
        assert len(v)==2*w.getnframes()
        return np.frombuffer(v,'<i2')
def check(folder):
    r=json.loads((folder/'result.json').read_text())
    assert r['stage']==11 and r['pair'] and r['pcm'] and r['rename'] and r['delete'] and r['save'] and r['match']
    assert r['groups']==5 and r['events']==48 and r['dropped']==0 and r['tracks']==3
    assert 10500<=r['replay']<=11000 and 7300<=r['seek']<8500
    assert r['mixEvents']==11 and r['mixerBytes']==88044
    if 'firstMic' in r:assert (r['firstMic'],r['lastMic'])==(1,0)
    if 'videoPCM' in r:assert r['videoPCM']>0
    root=folder/'Recordings'
    original=json.loads((root/'index.json').read_text())
    assert not original['errors'] and original['count']>=4
    checks=[]
    for item in original['recordings']:
        sub=root/item['id']
        m=json.loads((sub/'session.json').read_text())
        assert m['injected'] and m['status']=='complete'
        x=frames(sub/'input.wav')
        assert m['samples']==len(x)
        ev=list(rows(sub/'events.jsonl'))
        assert item['events']==len(ev)
        assert all(e['record_ms']==250*e['seq']<=len(x)/16 for e in ev)
        for e in ev:
            for l in e['lanes']:
                assert len(base64.b64decode(l['embedding_f32']))==384*4
        if m['source']=='mixer':
            assert np.array_equal(x,frames(sub/'mix.wav'))
            assert any(v['kind']=='review' for v in rows(sub/'marks.jsonl'))
        if m['source']=='demo':
            assert len(x)==192000 and len(ev)==48
            assert np.array_equal(x,frames(ROOT.parent/'Lovely Cocktail Party.app/Contents/Resources/sample.wav'))
        if (sub/'mic-0.wav').exists():
            raw=[frames(sub/f'mic-{i}.wav') for i in (0,1)]
            assert len(x)==len(raw[0])==len(raw[1])==32000
            assert np.array_equal(x[:24000],raw[1][:24000]) and np.array_equal(x[24000:],raw[0][24000:])
        checks.append({k:item[k] for k in ('source','duration_ms','events','pair_frames','embeddings','p95_ms')})
    assert intake(root)==intake(root)==original['recordings']
    assert len(list(rows(root/'queue.jsonl')))==len(checks)
    print(json.dumps(dict(app={k:v for k,v in r.items() if k not in ('scores','notice')},recordings=checks,queue_idempotent=True,wav_verified=True),indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('folder',type=Path);check(p.parse_args().folder)
