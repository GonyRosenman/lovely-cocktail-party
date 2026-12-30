"""Replay current and candidate name policies from public audio and cached features.
No private archive, microphone, UI or persistent voice gallery.
"""
from pathlib import Path
from concurrent.futures import Future
import os,sys,json,base64,argparse
from collections import Counter
assert os.environ.get('VL_GUARD_PID')
root=Path(__file__).resolve().parents[2]/'work'
lab=root/'side-pairs'
sys.path.insert(0,str(lab/'engine'))
from engines import np,read,Separator,Encoder,MODELS
from current_voice import CurrentVoice
from overlap_runtime import OverlapReview
from open_set import restore
from meetings import summarize
import native as love

def compare(name):
    path=next(p for p in (root/'meeting-cache'/(name+'.json'),root/'inspo/additional'/(name+'.json')) if p.exists())
    rows=json.loads(path.read_text())
    folder=root/'meetings'/name
    with np.load(root/'fresh-agent'/('all'+name+'.npz'))as archive:
        db=archive['gallery'];labels=archive['labels'].tolist();shorts=archive['q']
    with np.load(folder/'acoustics.npz') as source:features=source['features']
    assert len(features)==len(rows)==len(shorts) and rows[0]['gallery']==labels
    assert 2<=len(labels)<=7
    review=OverlapReview()
    old=CurrentVoice();new=CurrentVoice()
    before=[];after=[];changed=[];stats=Counter()
    bank=[]
    energy_cache={}
    prior={}
    for directory in args.energy:
        file=Path(directory)/(name+'.energy.json')
        if file.exists():prior=json.loads(file.read_text())
    for i,r in enumerate(rows):
        e=r['event']
        if not i or r['clip']!=rows[i-1]['clip']:
            review.reset();old.previous={};new.previous={}
            pcm=read(folder/(r['clip']+'.wav'))
        t=e['audio_ms'];n=e['window_ms']
        end=t*16
        f=features[i];post=np.empty(3,'f')
        count=love.room_vote(f,weights,post)
        assert count>=0
        job=Future();job.set_result((f,0))
        review.prepare(job,weights)
        decision=review.select(love.ROUTES.index(e['route']),n)
        assert review.available
        long=[np.frombuffer(base64.b64decode(l['embedding_f32']),'<f4') for l in e['lanes']]
        def labels_of(state):
            return {l['identity'] for l in state['lanes'] if l.get('identity') is not None}
        original=dict(e,lanes=[dict(l)for l in e['lanes']])
        if long:old.choose(db,labels,original,long,shorts[i],f,post)
        else:old.previous={}
        shown=labels_of(original)
        updated=dict(e,lanes=[dict(l)for l in e['lanes']])
        # Old and new take the same recorded slot and the same acoustic classifier.
        if decision:
            x=pcm[end-min(750,n)*16:end]
            lanes=separator(x)
            rr=red.pair(lanes)
            q=[love.template(cam(y),v)for y,v in zip(lanes,rr)]
            updated.update(route='overlap',window_ms=len(x)//16,lane_rms=[float(np.sqrt(np.mean(y*y)))for y in lanes])
            hits=restore(labels,db,updated,lanes,q)
            vals=np.zeros(4,'f')
            a=np.array([updated['activity'][k]for k in love.STATS],'f')
            _,vals=love.count(2,a,lanes,updated['lanes'])
            updated.update(balance=float(vals[2]),correlation=float(vals[3]))
            review.observe(hits,lanes)
            stats['reroutes']+=1
        else:q=long
        if q:
            new.choose(db,labels,updated,q,shorts[i],f,post)
            if not decision and (labels_of(updated) or len(q)==2):
                x=pcm[max(0,end-n*16):end]
                hits=[love.rank(db,y,n,True)for y in q] if len(q)==2 else []
                if len(q)==2 and str(i) in prior:
                    review.strength[:]=prior[str(i)]
                    assert np.isfinite(review.strength).all()
                    review.classify(hits)
                    stats['reused_energy']+=1
                else:
                    if len(q)==1:lanes=[x]
                    else:
                        lanes=separator(x)
                        stats['energy_reconstructions']+=1
                    review.observe(hits,lanes)
                if len(q)==2:energy_cache[i]=review.strength.tolist()
            review.apply(updated)
            if not updated['lanes']:new.previous={}
        else:new.previous={}
        now=labels_of(updated)
        n=len(updated['lanes'])
        u=np.zeros((3,384),'f')
        if n:
            u[:n]=np.asarray(q)
            u[2]=shorts[i]
        # Hold scoring labels outside the model input. The hidden bit counts
        # any extra unregistered speaker. No names or raw audio are written.
        mask=sum(1<<labels.index(k) for k in now)
        truth=sum(1<<labels.index(k) for k in r['truth'] if k in labels)
        hidden=len(set(r['truth'])-set(labels))
        veto=any(l.get('freshness_veto') or l.get('withheld_identity') is not None for l in updated['lanes'])
        rms=list(updated['lane_rms'])if n==2 else [1.,0.]
        rms=[t/max(1e-6,max(rms))for t in rms]
        activity=[updated['activity'][k]for k in love.STATS]
        meta=np.array([n,updated['window_ms']/2500,post[0],post[2],*f,*rms,*activity,updated.get('correlation',0)],'f')
        en=review.strength.copy() if n==2 else np.array([1.,0.,1.,0.],'f')
        bank.append((u, np.r_[meta,en].astype('f'), np.asarray([mask,truth,hidden,max(count,len(now)),int(veto),int(t==250),decision],dtype='i')))
        
        if updated.get('overlap_review',{}).get('pair_applied'):stats['new_pair_decisions']+=1
        def frame(h):return dict(labels=sorted(h),truth=r['truth'],gallery=labels,active=max(count,len(h)))
        before.append(frame(shown));after.append(frame(now))
        if now!=shown:
            changed.append(dict(clip=r['clip'],at=t,plan=decision,truth=r['truth'],before=sorted(shown),after=sorted(now),edge=review.timing.get('transition'),veto=[l.get('freshness_veto') for l in updated['lanes']],p=post.tolist(),vad=float(f[0]),energy=review.strength.tolist()))
    u,meta,ref=map(np.stack,zip(*bank))
    np.savez(Path(os.environ['RUN_DIR'])/(name+'.npz'),db=db,q=u,meta=meta,ref=ref)
    return dict(before=summarize(before),after=summarize(after),stats=dict(stats),changes=changed)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('names',nargs='+')
    p.add_argument('--energy',action='append',default=[],help='Same-input public energy cache directory')
    args=p.parse_args()
    weights=np.array(json.loads((MODELS/'room.json').read_text())['weights'],'f')
    separator=Separator()
    cam=Encoder('cam',1);red=Encoder('red',1)
    result={}
    for name in args.names:
        result[name]=compare(name)
        (Path(os.environ['RUN_DIR'])/'cache.json').write_text(json.dumps(result))
        print(name,[(k,result[name][k]['both_labels'],result[name][k]['false_labels'],result[name][k]['missed_labels']) for k in ('before','after')],result[name]['stats'],flush=True)

