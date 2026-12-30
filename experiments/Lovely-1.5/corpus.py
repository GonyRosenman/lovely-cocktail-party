"""Reproducible LibriSpeech test-clean split. WAVs are never sent anywhere."""
from engines import *
import os, time, json
DATA = Path(os.getenv('LIBRISPEECH',ROOT/'../../work/data/LibriSpeech/test-clean')).resolve()
CACHE = Path(os.getenv('VOICE_CACHE',ROOT/'../../work/features')).resolve()
DEV = [260,1320,5639,6930,1995,2094,2961,3575,7127,7729,1284,8463]
TEST = [61,672,908,1089,1188,2300,2830,4077,121,237,1221,1580,3570,3729,4446,4507,
        5105,7021,7176,8224,8230,8455,4970,4992,5142,5683,6829,8555]
DUR = [500,1000,1500,2500]
def clips(uid):
    # First chapter for enrollment. Prefer an entirely different chapter for evaluation.
    fs=sorted((DATA/str(uid)).glob('*/*.flac'),key=lambda p: (int(p.parent.name),p.name))
    assert fs, uid
    first=fs[0].parent
    enroll=[]; probes=[]; fallback=[]
    for f in fs:
        a=read(f)
        if len(a)<42000:continue
        if len(enroll)<3 and len(a)>=64000:
            enroll.append((f,a[:64000]))
        else:
            (fallback if f.parent==first else probes).append((f,a[1600:41600]))
    tests=[v for v in (probes+fallback) if v[0].parent not in {x[0].parent for x in enroll}]
    tests+= [v for v in (probes+fallback) if v[0].parent in {x[0].parent for x in enroll}]
    assert len(enroll)==3 and len(tests)>=16,(uid,len(tests))
    return enroll,tests[:16]
def cached(name,u):
    return np.load(CACHE/f'{name}-{u}.npz',allow_pickle=False)
def features(name,ids):
    CACHE.mkdir(parents=True,exist_ok=True)
    emb=Encoder(name,3 if name in ['eres','res'] else 2)
    for uid in ids:
        path=CACHE/f'{name}-{uid}.npz'
        if path.exists():continue
        enroll,tests=clips(uid)
        ref=np.stack([emb(a) for f,a in enroll])
        out=[]; lat=[]
        for f,a in tests:
            row=[]; ms=[]
            for d in DUR:
                start=time.perf_counter()
                row.append(emb(a[:16*d]))
                ms.append((time.perf_counter()-start)*1000)
            out.append(row);lat.append(ms)
        np.savez(path,ref=ref,out=out,lat=lat,files=[f.stem for f,a in enroll+tests])
        print(name,uid,np.round(np.median(lat,axis=0),2),flush=True)
if __name__=='__main__':
    for name in sys.argv[2:]:features(name,DEV if sys.argv[1]=='dev' else TEST)
