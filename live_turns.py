"""Revisit anonymous speakers across turns. Counts are for a whole session."""
from live_eval import excerpt,TEST,cached,ROOT,np,json,HOP
from live_room import Room
from corpus import DEV
from collections import defaultdict
import struct

def run():
    room=Room(':memory:')
    out=[]
    groups=[(TEST+DEV)[i:i+4] for i in range(0,40,4)]
    groups+=[TEST[j:24:6] for j in range(6)]
    for k,people in enumerate(groups):
        room.begin('mic',True)
        ticks=0
        def push(x):
            nonlocal ticks
            ticks+=1
            return room.feed(struct.pack('<II',ticks,0)+x.astype('<f4').tobytes())['event']
        histories=defaultdict(set)
        turns=[]
        for take in ((4,7,8,11) if k<4 else (1,5,9,15) if k<7 else (2,6,10,14) if k<10 else (3,12,13)):
            for a in (people[::-1] if k>=10 and take==12 else people):
                x=excerpt(cached('cam',a)['files'][3+take],True)
                numbers=[]
                for i in range(0,len(x),HOP):
                    e=push(x[i:i+HOP])
                    for l in e['lanes']:
                        if l['track']:
                            n=room.tracks[l['track']]['number']
                            histories[n].add(a)
                            numbers.append(n)
                turns.append(dict(speaker=a,take=take,tracks=numbers))
                for _ in range(2):push(np.zeros(HOP,'f'))
        summary=dict(group=k+1,tuning=k<10,expected=4,estimated=len(room.tracks),
          no_assignment=sum(not t['tracks'] for t in turns),
          shared_tracks=sum(len(ids)>1 for ids in histories.values()))
        print(summary,flush=True)
        out.append({**summary,'turns':turns})
    room.close()
    (ROOT/'results/live_turns.json').write_text(json.dumps(out,indent=2))
if __name__=='__main__':run()
