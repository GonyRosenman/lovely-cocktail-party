"""CLI-only checks for the packaged Mac binary and its local worker. No device access."""
import json,sys,base64,subprocess,os,struct,tempfile,time,resource_guard
from pathlib import Path
from studio_checks import frames,rows,ROOT,np
from review import intake
from live_room import Room,read
from unittest.mock import patch
from room_context import Conference

def check(path):
    path=path.resolve()
    r=json.loads((path/'native.json').read_text())
    assert r['firstMic']==1 and r['lastMic']==0 and r['mixerBytes']==88044
    if (path/'clip.mov').exists():assert r['videoPCM']>120000
    record=path/'Recordings'
    session=next(f.parent for f in sorted(record.glob('*/mic-0.wav'),reverse=True))
    assert json.loads((session/'session.json').read_text())['injected']
    a,b,x=[frames(session/f) for f in ('mic-0.wav','mic-1.wav','input.wav')]
    assert len(a)==len(b)==len(x)==32000
    assert np.array_equal(x[:24000],b[:24000]) and np.array_equal(x[24000:],a[24000:])
    assert np.array_equal(a[:24000],np.zeros(24000)) and not np.array_equal(a,b)
    assert [m['at_ms'] for m in rows(session/'marks.jsonl') if m['kind']=='channel']==[0,1500]
    idx=intake(record)
    assert idx==intake(record) and len(idx)==len(list(rows(record/'queue.jsonl')))
    r.update(multichannel_pcm=True,index_idempotent=True)

    # Exercise packaged modules, after verifying that no actual device is selected.
    engine=ROOT.parent/os.environ.get('VOICELAB_NAME','Lovely Cocktail Party.app')/'Contents/Resources/engine'
    proc=subprocess.Popen([sys.executable,'-E','-s','-B','-u','live_room.py',':memory:'],cwd=engine,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    def recv():return json.loads(proc.stdout.readline())
    def send(value):
        pcm=isinstance(value,bytes)
        b=value if pcm else json.dumps(value).encode()
        proc.stdin.write(struct.pack('<BI',int(pcm),len(b))+b)
        proc.stdin.flush()
        msg=recv()
        assert msg['type']!='error',msg
        return msg
    try:
        assert recv()['type']=='ready'
        assert send(dict(op='begin',source='mic',diagnostics=True,conference=True))['type']=='started'
        raw=read(ROOT/'demo/solo-a.flac')
        for i in range(10):
            msg=send(struct.pack('<II',i+1,0)+raw[i*4000:i*4000+4000].tobytes())
            assert msg['event']['room']['available']
        assert send(dict(op='stop'))['type']=='stopped'
        assert send(dict(op='save',key=msg['tracks'][0]['key'],name=''))['profiles'][0]['label']=='דובר 01'
        assert send(dict(op='rename',old='דובר 01',name='Sam'))['profiles'][0]['label']=='Sam'
        cleared=send(dict(op='clear_name',old='Sam'))
        assert cleared['profiles']==[dict(label='דובר 01',n=1,anonymous=True)]
        assert cleared['tracks'][0]['label']=='דובר 01'
        assert send(dict(op='delete',old='דובר 01'))['profiles']==[]
        r.update(packaged_pipeline=True,clear_name_retained_profile=True,delete_removed_profile=True)
        assert send(dict(op='begin',source='demo',diagnostics=True))['type']=='started'
        demo=read(ROOT/'demo/session.flac');pairs=0
        for i in range(48):
            e=send(struct.pack('<II',i+1,0)+demo[i*4000:i*4000+4000].tobytes())['event']
            if e.get('pair_hypothesis'):
                assert len({j['id'] for j in e['pair_hypothesis']})==2
                pairs+=1
        assert pairs>0
        stop=send(dict(op='stop'))
        assert len(stop['tracks'])==3
        r.update(demo_events=48,joint_proposals=pairs,demo_tracks=3)
    finally:
        proc.stdin.close()
        proc.wait(timeout=15)
    room=Room(':memory:')
    def stream(enabled):
        room.command(dict(op='begin',conference=enabled,source='mic'))
        return [room.feed(struct.pack('<II',i+1,0)+raw[i*4000:i*4000+4000].tobytes())['event'] for i in range(10)]
    def decisions(events):
        return [(e['active'],e['route'],[l.get('track_number') for l in e['lanes']]) for e in events]
    normal=stream(False)
    with patch.object(Conference,'features',side_effect=ValueError('injected failure')):
        fallback=stream(True)
        assert all(not e['room']['available'] for e in fallback)
        assert decisions(normal)==decisions(fallback)
    r['room_failure_preserves_decisions']=True
    room.close()
    # Isolate the OS locks from any user session. Simulate a failed start
    # and concurrent windows without selecting, changing or opening a device.
    with tempfile.TemporaryDirectory() as temp, patch.object(resource_guard,'LOCKS',Path(temp)), patch.object(resource_guard,'native_live',return_value=True):
        room=Room(':memory:')
        try:
            try:room.command(dict(op='begin',source='invalid'))
            except ValueError:pass
            else:raise AssertionError('invalid mode accepted')
            assert not resource_guard.occupied('live')
            room.command(dict(op='begin',source='mic'))
            assert resource_guard.occupied('live') and resource_guard.lease('live') is None
            time.sleep(.5)
            msg=room.feed(struct.pack('<II',1,0)+raw[:4000].tobytes())
            meter=msg['event']['resources']
            assert meter['processes']>=1 and meter['rss_mib']>0 and meter['cpu_peak']>=0
            room.command(dict(op='stop'))
            assert not resource_guard.occupied('live') and room.engine.pool is None and room.meter is None
            r.update(live_exclusive=True,start_failure_released=True,meter_sampled=True)
        finally:room.close()
    print(json.dumps(r,indent=2))
if __name__=='__main__':check(Path(sys.argv[1]))
