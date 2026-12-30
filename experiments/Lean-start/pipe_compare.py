from pathlib import Path
import tempfile,struct,psutil,subprocess,sys,sqlite3,json,time
old,new,r=map(lambda s:Path(s).resolve(),sys.argv[1:4])
def measure(base,db,do_start=False):
    t=time.monotonic()
    p=subprocess.Popen([sys.executable,'-E','-s','-B','-u','live_room.py',str(db)],cwd=base,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    proc=psutil.Process(p.pid)
    def msg():
        a=json.loads(p.stdout.readline())
        assert a['type']!='error'
        return a
    def send(m):
        b=json.dumps(m).encode()
        p.stdin.write(struct.pack('<BI',0,len(b))+b);p.stdin.flush()
    def ms():return round((time.monotonic()-t)*1000,2)
    def ram():return round(proc.memory_info().rss/1048576,2)
    try:
        ready=msg()
        result=dict(ready_ms=ms(),rss=ram())
        assert ready['type']=='ready' and not ready['running'] and not ready['tracks']
        if do_start:
            start=time.monotonic()
            send(dict(op='begin',source='mic',conference=True))
            assert msg()['type']=='started'
            result.update(start_ms=round((time.monotonic()-start)*1000,2),launch_to_start_ms=ms(),prepared_mib=ram())
            send(dict(op='stop'));assert msg()['type']=='stopped'
        elif db!=':memory:':
            send(dict(op='list'));send(dict(op='list'))
            assert msg()['profiles']==ready['profiles']==msg()['profiles']
        return ready,result
    finally:
        p.stdin.close()
        assert p.wait(timeout=6)==0
        assert not psutil.pid_exists(p.pid)
out={'baseline':[],'candidate':[]}
with tempfile.TemporaryDirectory() as folder:
    db=Path(folder)/'names with spaces.sqlite'
    con=sqlite3.connect(db)
    con.execute('create table voices_v1(label text primary key,n integer,center blob,updated integer)')
    for label in ('דובר 01','Sample'):
        con.execute('INSERT INTO voices_v1 VALUES(?,?,?,0)',(label,1,struct.pack('<384f',1.,*([0.]*383))))
    con.commit();con.close()
    for n in range(6):
        path=db if n%2 else ':memory:'
        pair=[]
        for base,key in ([(old,'baseline'),(new,'candidate')] if n%4 in (0,3) else [(new,'candidate'),(old,'baseline')]):
            a,v=measure(base,path,n>=2)
            out[key].append(v);pair.append(a)
            print(n,key,v,flush=True)
        assert pair[0]==pair[1]
(r/'pipe.json').write_text(json.dumps(out,indent=2))
