"""Compare the very same model outputs with and without the online room estimator.
No future frames enter the estimator. Development and test sessions are disjoint."""
from meetings import *
from room_context import Conference
from fit_rooms import TRAIN
from scipy.special import softmax
def compare(root,cache,output,real):
    model=Conference();base=[];after=[];diff=[];confidence=[];byset={}
    for file in sorted(cache.glob('*.json')):
        meeting=file.stem
        sets='development' if meeting in TRAIN else 'test'
        rows=json.loads(file.read_text())
        feat=np.load(root/meeting/'acoustics.npz')
        actual=json.loads((real/file.name).read_text()) if real and (real/file.name).exists() else []
        assert len(rows)==len(feat['features'])
        for i,frame in enumerate(rows):
            assert len(frame['truth'])==feat['truth'][i]
            e=frame['event']
            base.append(frame)
            f=feat['features'][i];model.apply(e,f,round(float(feat['runtime'][i]),3))
            expected=softmax(model.weights@np.r_[np.float32(1),f])
            posterior=np.array([e['room'][k] for k in ('zero','single','overlap')])
            assert abs(posterior-expected).max()<.002
            labels=[l['identity'] for l in e['lanes'] if l.get('display') and l['identity'] is not None]
            x=dict(frame,active=e['active'],labels=labels)
            after.append(x)
            if actual:
                other=actual[i]
                assert other['at_ms']==x['at_ms'] and other['event']['room']['available']
                diff.append(int(x['active']!=other['active'] or set(labels)!=set(other['labels'])))
            key=sets+'_'+meeting.split('-')[0]
            for group in ['all',sets,key,meeting]:
                a,b=byset.setdefault(group,([],[]));a.append(frame);b.append(x)
    out=save(after,output.with_name('rooms-final.json'))
    warnings={}
    pairs={}
    import native as love
    for name in ['all','development','test']:
        known=[u for u in byset[name][1] if len(u['truth'])==2 and set(u['truth']).issubset(u['gallery'])]
        for u in known:love.pair_guess(u['event'])
        guesses=[u for u in known if u['event'].get('pair_hypothesis')]
        pairs[name]=dict(eligible=len(known),proposed=len(guesses),matched=sum({v['id'] for v in u['event']['pair_hypothesis']}==set(u['truth']) for u in guesses))
        wf=[(j['identity'] in r['truth'],bool(j.get('check_turn'))) for r in byset[name][1] for j in r['event']['lanes'] if j.get('display') and j.get('identity') is not None]
        warnings[name]=dict(correct=sum(a for a,b in wf),incorrect=sum(not a for a,b in wf),
            questionable_correct=sum(a and b for a,b in wf),questionable_incorrect=sum(not a and b for a,b in wf))
    # Export reference indices and errors for deterministic, headless regression.
    import csv
    with output.with_name('room-errors.csv').open('w') as log:
        w=csv.writer(log)
        w.writerow(['meeting','case','time_ms','truth','named','active','flagged_possible_previous'])
        for e in after:
            if set(e['labels'])!=set(e['truth']) or e['active']!=len(e['truth']):
                w.writerow([e['meeting'],e['clip'],e['at_ms'],'|'.join(e['truth']),'|'.join(e['labels']),e['active'],int(any(l.get('check_turn') for l in e['event']['lanes']))])
    from fit_rooms import metrics
    import native as love
    standalone={}
    for p in sorted(root.glob('*/acoustics.npz')):
        z=np.load(p);probs=np.zeros(3,'f')
        a=np.array([love.room_vote(f,model.weights,probs) for f in z['features']])
        t=z['truth']
        for k in range(4):
            sl=slice(k*80,k*80+80)
            key=p.parent.name+'-'+str(k)
            standalone[key]=dict(meeting=p.parent.name,condition=['fixed','overlap','turns','pauses'][k],dev=p.parent.name in TRAIN,additional=p.parent.name not in byset,**metrics(t[sl],a[sl]))
    additional=[v for v in standalone.values() if v['additional']]
    output.with_name('room-activity.json').write_text(json.dumps(dict(cases=list(standalone.values()),
        all_count=sum(v['correct'] for v in standalone.values()),all_frames=len(standalone)*80,
        extra_count=sum(v['correct'] for v in additional),extra_frames=len(additional)*80),indent=1))
    score=dict(summary={key:dict(before=summarize(a),after=summarize(b)) for key,(a,b) in byset.items()},
      pairs=pairs,warnings=warnings,full_pipeline_windows=len(diff),mismatches_against_cached_votes=sum(diff),cases=len(out['cases']),
      zero_error_cases=sum(c['frames']==c['exact'] for c in out['cases']))
    output.write_text(json.dumps(score,indent=2))
    for k in ['all','test','development']:
        if k in byset:
            print(k,[{j:r[j] for j in ['frames','count_ok','quiet','quiet_ok','overlap','overlap_ok','exact','false_labels','correct_labels']} for r in score['summary'][k].values()])
    print('Full pipeline',len(diff),'differences',sum(diff))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('data','cache','report','verify'):p.add_argument(k,type=Path)
    a=p.parse_args();compare(a.data,a.cache,a.report,a.verify)
