#!/usr/bin/env python3
"""Local voice database, streaming audio and file I/O."""
import argparse, json, queue, sys, time
from pathlib import Path
from engines import ROOT, RATE, np, read, sf
from service import Profiles, Pipeline, HOP

def display(event,raw=False):
    if raw or 'lanes' not in event:
        print(json.dumps(event,ensure_ascii=False),flush=True)
        return
    parts=[]
    for lane in event['lanes']:
        winner=lane['identity'] or '?'
        candidates=' '.join(f"{r['id']} {r['similarity_pct']:.1f}%" for r in lane['nearest'])
        parts.append(f"{winner} [{lane['reason']}]  {candidates}")
    t=event.get('audio_ms',event['window_ms'])/1000
    print(f"{t:6.2f}s  {event['route']:<8}  {event['cpu_wall_ms']['total']:6.1f} ms   "+'   |   '.join(parts),flush=True)

def mic():
    import sounddevice as sd
    packets=queue.Queue(maxsize=4)
    def callback(data,frames,info,status):
        tick=time.monotonic()
        gap=bool(status)
        if packets.full():
            try:packets.get_nowait()
            except queue.Empty:pass
            gap=True
        packets.put_nowait((data[:,0].copy(),tick,gap))
    with sd.InputStream(samplerate=RATE,channels=1,dtype='float32',blocksize=HOP,callback=callback):
        while True:
            data,tick,gap=packets.get()
            blocks=[data]
            for _ in range(3):
                try:data,tick2,broken=packets.get_nowait()
                except queue.Empty:break
                if broken:
                    gap=True
                    blocks=[]
                blocks.append(data)
                tick=tick2
            yield np.concatenate(blocks),tick,gap

def pcm():
    while True:
        b=sys.stdin.buffer.read(HOP*2)
        if not b:return
        if len(b)%2:raise ValueError('truncated 16-bit PCM')
        yield np.frombuffer(b.ljust(HOP*2,b'\0'),dtype='<i2').astype('f')/32768.,time.monotonic(),False

def replay(x,paced):
    origin=time.monotonic()
    for j in range(0,len(x),HOP):
        block=x[j:j+HOP]
        end=origin+(j+HOP)/RATE
        if paced:time.sleep(max(0,end-time.monotonic()))
        yield np.pad(block,(0,HOP-len(block))),end if paced else time.monotonic(),False

def parse():
    a=argparse.ArgumentParser(description='16 kHz voice matching. Scores are cosine similarities, not probabilities.')
    a.add_argument('--db',type=Path,default=ROOT/'private/profiles.sqlite')
    a.add_argument('--json',action='store_true',help='JSON Lines with per-stage costs and decisions')
    a.add_argument('--consensus',action='store_true',help='experimental three-window agreement for 8–100 profiles')
    sub=a.add_subparsers(dest='cmd',required=True)
    for cmd in ['mic','list','pcm']:sub.add_parser(cmd)
    p=sub.add_parser('enroll')
    p.add_argument('label');p.add_argument('files',nargs='+',type=Path)
    p=sub.add_parser('forget');p.add_argument('label')
    p=sub.add_parser('clip');p.add_argument('audio',type=Path);p.add_argument('--stems',type=Path)
    p=sub.add_parser('stream');p.add_argument('audio',type=Path);p.add_argument('--paced',action='store_true')
    p=sub.add_parser('demo');p.add_argument('--fast',action='store_true')
    return a.parse_args()
def main():
    args=parse()
    p=Profiles(':memory:' if args.cmd=='demo' else args.db)
    s=None
    try:
        if args.cmd=='list':
            return display(dict(profiles=dict(zip(p.labels,p.counts))))
        if args.cmd=='forget':return display(p.forget(args.label))
        if not p.labels and args.cmd not in ('enroll','demo'):
            raise ValueError('empty gallery, use enroll or demo')
        s=Pipeline(p,consensus=args.consensus)
        if args.cmd=='enroll':
            return display(s.enroll(args.label,[read(f) for f in args.files]))
        if args.cmd=='clip':
            def export(xs):
                args.stems.mkdir(parents=True,exist_ok=False,mode=0o700)
                for i,x in enumerate(xs):
                    sf.write(args.stems/f'source-{i+1}.wav',x,RATE,subtype='FLOAT')
            return display(s.analyze(read(args.audio),export if args.stems else None),args.json)
        if args.cmd=='demo':
            for label in ['A','B']:
                s.enroll(label,[read(ROOT/'demo'/f'{label}{i}.flac') for i in range(3)])
            if not args.json:
                print('Lovely Cocktail Party   •   two enrolled voices   •   cosine similarity\n'
                      '0–2.5 s   A     3–5.5 s   guest     6–8.5 s   B     9–11.5 s   A + B\n'
                      '? = unknown or insufficient evidence. Each line is a new decision.\n',flush=True)
            source=replay(read(ROOT/'demo/session.flac'),not args.fast)
        elif args.cmd=='mic':source=mic()
        elif args.cmd=='pcm':source=pcm()
        else:source=replay(read(args.audio),args.paced)
        for block,tick,gap in source:
            event=s.step(block,gap=gap)
            event['input_gap']=gap
            event['arrival_to_end_ms']=round((time.monotonic()-tick)*1000,3)
            display(event,args.json)
    finally:
        if s:s.close()
        p.close()
if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:pass
    except (ValueError,RuntimeError,OSError) as e:sys.exit(str(e))
