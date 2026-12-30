"""Isolated advisory adapter, no microphone, gallery changes or archive operations."""
from pathlib import Path
import ctypes as ct
import numpy as np

def bind(path=Path(__file__).with_name('libnear.dylib')):
    lib=ct.CDLL(str(path))
    arr=np.ctypeslib.ndpointer(dtype=np.float32,flags=('C_CONTIGUOUS','ALIGNED'))
    f=lib.voice_near_review
    f.argtypes=[arr,ct.c_size_t,ct.c_float,ct.c_float,arr,ct.c_size_t]
    f.restype=ct.c_int32
    def invoke(rows,zero,overlap):
        out=np.zeros(len(rows),'f')
        count=f(rows,rows.size,zero,overlap,out,out.size)
        if lib.blood_last_trap_code() or count<0 or count!=np.count_nonzero(out):
            raise ValueError('invalid near review')
        return out
    return invoke

def evidence(db,q):
    scores=np.stack((q[:,:192]@db[:,:192].T,q[:,192:]@db[:,192:].T),axis=-1)
    mean=scores.mean(axis=-1)
    if len(db)<2:margin=mean-.27
    else:
        second,first=np.partition(mean,-2,axis=1)[:,-2:].T
        margin=mean-np.where(mean==first[:,None],second[:,None],first[:,None])
    return mean,np.concatenate((scores,margin[:,:,None]),axis=-1)

def advise(invoke,db,names,lanes,short,energy,original,zero,overlap):
    if not 0<len(names)<=100:return []
    q=np.asarray(lanes,dtype='f').reshape(-1,384)
    if not len(q):return []
    mean,scores=evidence(db,np.vstack((q,short)))
    best=mean[:-1].argmax(axis=0)
    rel=np.array(energy if len(q)==2 else [1.],'f')
    rel/=max(1e-7,rel.max())
    rows=np.column_stack([scores[best,np.arange(len(db))],scores[-1],rel[best],
                          [s in original for s in names]]).astype('f')
    order=invoke(rows,zero,overlap)
    # A second suggestion must use a distinct separated lane.
    result=[]
    for i in np.argsort(-order):
        if not order[i]:break
        if any(a['lane']==best[i] for a in result):continue
        result.append(dict(id=names[i],lane=int(best[i]),recent=float(mean[-1,i]),
            long=float(mean[best[i],i]),original=names[i] in original))
    return result

def review_event(invoke,engine,event,context):
    """Optional diagnostic. Call after Room.assign and Conference.apply; pass
    Conference.model.context. Does not edit the event, gallery or history."""
    room=event.get('room') or {}
    if not room.get('available') or not engine.book.labels or len(engine.book.labels)>7:
        return None
    if not len(engine.last[1]) or len(context)<4000:return None
    original={v['identity'] for v in event['lanes'] if v.get('display') and v.get('identity') is not None}
    mixed=engine.fingerprint(context[-11200:])
    return advise(invoke,engine.book.db,engine.book.labels,engine.last[1],mixed,
                  event['lane_rms'],original,room['zero'],room['overlap'])
