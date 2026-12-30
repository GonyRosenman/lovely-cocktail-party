"""Process/OS adapter. Admission, inference budgets and abort decisions live in Love."""
import os,sys,time,signal,subprocess,ctypes,fcntl,json,contextlib
from pathlib import Path

ROOT=Path(__file__).resolve().parent
LOCKS=Path.home()/'Library/Caches/VoiceLab'
ENV={name:'1' for name in ('OMP_NUM_THREADS','OMP_THREAD_LIMIT','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS',
    'BLIS_NUM_THREADS','VECLIB_MAXIMUM_THREADS','NUMEXPR_NUM_THREADS','RAYON_NUM_THREADS','BLOOD_JOBS','BLOOD_THREADS','BLOOD_JOBSERVER_SLOTS')}
os.environ.update(ENV)
def native_live():
    return os.environ.get('VL_NATIVE')=='1' and not os.environ.get('VL_GUARD_PID')
def trim():
    import gc
    gc.collect()
    if sys.platform=='darwin':
        release=ctypes.CDLL(None).malloc_zone_pressure_relief
        release.argtypes=[ctypes.c_void_p,ctypes.c_size_t]
        release.restype=ctypes.c_size_t
        release(None,0)

def lease(name):
    LOCKS.mkdir(mode=0o700,parents=True,exist_ok=True)
    f=(LOCKS/(name+'.lock')).open('a+')
    try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        return None
    return f

def occupied(name):
    f=lease(name)
    if not f:return True
    f.close()
    return False

def enter():
    # Never enqueue a second suite. The worker inside a guarded test inherits
    # the supervisor ID. Native capture takes precedence over background work.
    if os.environ.get('VL_GUARD_PID') or os.environ.get('VL_NATIVE')=='1':return
    if not sys.argv or not sys.argv[0].endswith('.py'):return
    path=Path(sys.argv[0]).resolve()
    if path.parent!=ROOT:return
    os.execv(sys.executable,[sys.executable,'-B',str(ROOT/'resource_guard.py'),'--',sys.executable,'-B',str(path),*sys.argv[1:]])

def policy():
    lib=ctypes.CDLL(str(ROOT/'libvoice.dylib'))
    watch=lib.voice_watch
    watch.argtypes=[ctypes.c_float]+[ctypes.c_int32]*4
    watch.restype=ctypes.c_int32
    return watch

def cpu(p):
    v=p.cpu_times()
    return v.user+v.system

class SessionMeter:
    """On audio hops only. Include a reader started or stopped mid-session."""
    def __init__(self,window=None):
        import psutil
        worker=psutil.Process()
        parent=window or worker.parent()
        self.parent=parent if window or (parent and parent.name()=='VoiceLab') else None
        self.base={worker}
        if self.parent:self.base.add(self.parent)
        self.last=self.started=time.monotonic()
        self.prev={p:cpu(p) for p in self.base}
        self.used=self.high=self.peak=0.
        self.snapshot={}

    def sample(self):
        import psutil
        now=time.monotonic()
        if now-self.last<.45:return self.snapshot
        procs=self.base.copy()
        if self.parent:
            with contextlib.suppress(psutil.Error):
                for p in children_of(self.parent):
                    with contextlib.suppress(psutil.Error):
                        if p.name()=='VoiceReader' and p.ppid()==self.parent.pid:procs.add(p)
        current={}
        used=rss=reader=memory=0.
        for p in procs:
            with contextlib.suppress(psutil.Error):
                with p.oneshot():
                    v=cpu(p)
                    mib=p.memory_info().rss/1048576
                current[p]=v
                delta=max(0.,v-self.prev.get(p,0.))
                used+=delta
                rss+=mib
                if p not in self.base:reader+=delta;memory+=mib
        dt=now-self.last
        pct=100*used/dt
        self.used+=used
        self.peak=max(self.peak,pct)
        self.high=max(self.high,rss)
        self.last=now;self.prev=current
        self.snapshot=dict(cpu=round(pct,1),cpu_peak=round(self.peak,1),
            cpu_avg=round(100*self.used/(now-self.started),1),rss_mib=round(rss,1),
            rss_peak_mib=round(self.high,1),processes=len(current),reader_cpu=round(100*reader/dt,1),
            reader_rss_mib=round(memory,1))
        return self.snapshot

def children_of(parent):
    # proc_listchildpids avoids a full walk of the Mac process table per tick.
    import psutil
    if sys.platform!='darwin':return parent.children(recursive=True)
    native=ctypes.CDLL('/usr/lib/libproc.dylib').proc_listchildpids
    native.argtypes=[ctypes.c_int,ctypes.c_void_p,ctypes.c_int]
    native.restype=ctypes.c_int
    ids=(ctypes.c_int*256)()
    result=[];todo=[parent.pid]
    while todo:
        pid=todo.pop()
        count=native(pid,ids,ctypes.sizeof(ids))
        for i in range(min(count,len(ids))):
            child=ids[i]
            if child<1:continue
            with contextlib.suppress(psutil.Error):
                p=psutil.Process(child)
                if p.ppid()==pid:
                    result.append(p);todo.append(child)
    return result

def build_slice(proc,owned):
    # Pace individual owned compiler PIDs. A group STOP can hit a newly forked
    # subprocess just as it changes groups, leaving it unable to receive CONT.
    import psutil
    until=time.monotonic()+.12
    root=next(p for p in owned if p.pid==proc.pid)
    while proc.poll() is None and time.monotonic()<until:
        time.sleep(.003)
        with contextlib.suppress(psutil.Error):
            owned.update(children_of(root))
        paused=[]
        try:
            for p in list(owned):
                with contextlib.suppress(psutil.Error):
                    if p.is_running() and p.status()!=psutil.STATUS_ZOMBIE:
                        p.suspend()
                        paused.append(p)
            with contextlib.suppress(psutil.Error):
                for p in children_of(root):
                    if p not in owned:
                        owned.add(p)
                        p.suspend()
                        paused.append(p)
            if paused:
                for t in paused:
                    with contextlib.suppress(psutil.Error):
                        if t.num_threads()>3 and t.pid not in build_slice.seen:
                            print('compiler helper',t.pid,t.name(),t.num_threads(),flush=True)
                            build_slice.seen.add(t.pid)
            time.sleep(.023 if any(t.pid in build_slice.seen for t in paused) else .009)
        finally:
            for p in reversed(paused):
                with contextlib.suppress(psutil.Error):p.resume()
build_slice.seen=set()

def supervise(command,seconds,report,build=False):
    import psutil
    watch=policy()
    lock=lease('tests')
    if not lock or occupied('live'):
        print('VoiceLab is busy. No job was queued.',file=sys.stderr)
        return 73
    me=psutil.Process()
    parent=os.getppid()
    stop=0
    def cancel(s,frame):
        nonlocal stop
        stop=s
    for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP):signal.signal(sig,cancel)
    mine=ROOT.parents[3] if ROOT.name=='engine' and ROOT.parent.name=='Resources' else ROOT.parent
    # Include idle app copies and their engine children in the aggregate.
    apps=[]
    for p in psutil.process_iter(['pid','name']):
        if p.pid!=me.pid and (p.info['name'] or '').lower().startswith(('python','v12','node')):
            with contextlib.suppress(psutil.Error,OSError):
                args=p.cmdline()
                if any(Path(x).name in ('meetings.py','latency_check.py','v12.py','resource_check.py','live_checks.py','lab.py') for x in args[1:]):
                    if Path(p.cwd()).is_relative_to(mine.parent) or any('ICSI-' in arg or 'AMI-' in arg for arg in args):
                        print('Another meeting test is running. No job was queued.',file=sys.stderr)
                        return 73
        if p.info['name']!='VoiceLab':continue
        with contextlib.suppress(psutil.Error):
            if Path(p.exe()).is_relative_to(mine):
                apps.append(p)
                apps.extend(p.children(recursive=True))
    archive=mine/'VoiceLab/private/Recordings'
    def recording():
        if occupied('live'):return True
        if not archive.is_dir():return False
        for file in sorted(archive.glob('*/session.json'))[-4:]:
            try:
                r=json.loads(file.read_text())
                if r.get('status')=='open' and r.get('pid') in {p.pid for p in apps}:return True
            except (ValueError,OSError):continue
        return False
    if recording():return 73
    samples=[];owned=set();start=last=time.monotonic()
    old={p:cpu(p)for p in [*apps,me] if p.is_running()}
    why=0;rc=1
    proc=subprocess.Popen(command,start_new_session=True,env={**os.environ,**ENV,'VL_GUARD_PID':str(os.getpid()),'VL_NATIVE':'0'})
    try:
        root=psutil.Process(proc.pid)
        owned.add(root)
        while True:
            if proc.poll() is None:
                if build:build_slice(proc,owned)
                else:time.sleep(.12)
            now=time.monotonic()
            with contextlib.suppress(psutil.Error):owned.update(children_of(root))
            used=0.;rss=threads=0;total=0
            for p in {*owned,me,*apps}:
                try:
                    with p.oneshot():
                        if not p.is_running():continue
                        v=cpu(p);used+=max(0,v-old.get(p,0.));old[p]=v
                        rss+=p.memory_info().rss;threads+=p.num_threads();total+=1
                except psutil.Error:pass
            dt=now-last;last=now
            if dt>=.04:
                load=100*used/dt
                samples.append([round(now-start,4),round(load,2),round(rss/1048576,2),threads,total])
                why=watch(load,int(rss/1048576),int((now-start)*1000),int(seconds*1000),int(bool(stop or os.getppid()!=parent)))
            if occupied('live') or (apps and len(samples)%4==1 and recording()):why=5
            if why:rc=128+stop if stop else 123+why;break
            if proc.poll() is not None:rc=proc.returncode;break
    finally:
        with contextlib.suppress(psutil.Error):
            if proc.poll() is None:owned.update(children_of(root))
        # Always sweep the original group, even if its leader has exited.
        for sig in (signal.SIGTERM,signal.SIGKILL):
            with contextlib.suppress(ProcessLookupError,PermissionError):os.killpg(proc.pid,sig)
            for p in owned:
                with contextlib.suppress(psutil.Error):
                    if p.is_running():p.send_signal(sig)
            if sig==signal.SIGTERM:
                with contextlib.suppress(subprocess.TimeoutExpired):proc.wait(timeout=.25)
                if any(p.is_running() for p in owned):time.sleep(.12)
        proc.wait()
        if len(owned)>1:psutil.wait_procs(list(owned),timeout=.4)
        survivors=[p.pid for p in owned if p.is_running() and p.status()!=psutil.STATUS_ZOMBIE]
        if survivors:rc=72
        if samples:
            stats=dict(return_code=rc,reason=['exit','cancel','timeout','cpu','memory','live'][why],
                cpu_avg=round(sum(r[1] for r in samples)/len(samples),1),cpu_peak=max(r[1]for r in samples),
                rss_peak_mib=max(r[2]for r in samples),threads_peak=max(r[3]for r in samples),
                elapsed_s=samples[-1][0],app_processes=len(apps),left=survivors)
            if report:report.write_text(json.dumps(dict(**stats,sample_columns=['sec','cpu','rss_mib','threads','processes'],samples=samples)))
            print('VoiceLab guard',stats,file=sys.stderr)
        lock.close()
    return rc

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--seconds',type=float,default=180)
    p.add_argument('--report',type=Path)
    p.add_argument('--build',action='store_true')
    p.add_argument('args',nargs=argparse.REMAINDER)
    a=p.parse_args()
    cmd=a.args[1:] if a.args[:1]==['--'] else a.args
    if not cmd or not 0<a.seconds<=3600:p.error('supply a command and timeout between 0 and 3600 seconds')
    raise SystemExit(supervise(cmd,a.seconds,a.report,a.build))
