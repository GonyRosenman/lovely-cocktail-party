"""Sequential lifecycle probes. The disposable child only sleeps. No capture or model load."""
import os,sys,signal,time,subprocess,json,tempfile
from pathlib import Path
import psutil
guard=Path(__file__).resolve().with_name('resource_guard.py')
command=[sys.executable,'-B',str(guard)]
child="""import os,sys,subprocess,time,signal
from pathlib import Path
p=subprocess.Popen([sys.executable,'-c','import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(12)'])
Path(sys.argv[1]).write_text(str(p.pid))
time.sleep(.37 if sys.argv[2] in ('exit','failure') else 14)
sys.exit(5 if sys.argv[2]=='failure' else 0)
"""
def check(root,mode):
    pid=root/'nested'
    stats=root/'stats.json'
    pid.unlink(missing_ok=True)
    stats.unlink(missing_ok=True)
    limit=.7 if mode=='timeout' else 4
    p=subprocess.Popen(command+['--seconds',str(limit),'--report',str(stats),'--',sys.executable,'-c',child,str(pid),mode])
    try:
        for i in range(80):
            if pid.is_file() and pid.read_text().strip():break
            if p.poll() is not None:raise RuntimeError('job rejected')
            time.sleep(.025)
        nested=int(pid.read_text())
        if mode=='cancel':
            probe=subprocess.run(command+['--',sys.executable,'-c','pass'])
            assert probe.returncode==73,probe
            p.send_signal(signal.SIGINT)
        if mode=='terminate':p.terminate()
        code=p.wait(timeout=7)
        r=json.loads(stats.read_text())
        assert not r['left'] and code==dict(exit=0,failure=5,cancel=130,terminate=143,timeout=125)[mode],(code,r)
        for _ in range(20):
            if not psutil.pid_exists(nested):break
            time.sleep(.05)
        assert not psutil.pid_exists(nested)
        return dict(mode=mode,status=code,reason=r['reason'],child_gone=True)
    finally:
        if p.poll() is None:p.terminate();p.wait(timeout=3)
if __name__=='__main__':
    with tempfile.TemporaryDirectory() as t:
        print(json.dumps([check(Path(t),mode)for mode in ('exit','failure','timeout','terminate','cancel')],indent=2))
