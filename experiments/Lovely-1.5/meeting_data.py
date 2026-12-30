"""Prepare unmodified room excerpts and independent enrollment speech. CC BY 4.0.
See STUDIO.md for corpus citations. Requires requests and duckdb on prepare only.
The resulting material is kept in work, never added to the user's gallery."""
import resource_guard
resource_guard.enter()
from pathlib import Path
import argparse,io,json,sys,requests,time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import soundfile as sf
ICSI='https://huggingface.co/datasets/ggfox00000/dia-ICSIMeetingCorpus-all/resolve/main/'
AMI='https://huggingface.co/datasets/diarizers-community/ami/resolve/main/sdm/'
def fetch(path,headers=None):
    for i in range(3):
        try:
            r=requests.get(path,headers=headers or {},timeout=45);r.raise_for_status()
            if headers:assert r.status_code==206 and r.headers['content-range'].startswith('bytes '+headers['Range'][6:]+'/')
            return r.content
        except Exception:
            if i==2:raise
            time.sleep(i+1)
def plan(root,corpus,name,segments,extract):
    path=root/(corpus+'-'+name)
    if (path/'case.json').exists():return
    path.mkdir(parents=True,exist_ok=True)
    labels=sorted({s for a,b,s in segments})
    n=int(max(b for a,b,s in segments))*100
    active=np.zeros((len(labels),n),bool)
    for a,b,s in segments:active[labels.index(s),round(a*100):round(b*100)]=True
    for mask in active:
        changes=np.diff(np.r_[False,mask,False].astype(int))
        for x,y in zip(np.nonzero(changes==-1)[0],np.nonzero(changes==1)[0][1:]):
            if 0<y-x<13:mask[x:y]=True
    count=active.sum(axis=0)
    refs=[];examples=[]
    split=n*40//100
    # Enrollment precedes every test by at least 10s, including in the same room.
    for j,mask in enumerate(active):
        valid=mask[:split]&(count[:split]==1)
        edges=np.nonzero(np.diff(np.r_[False,valid,False].astype(int)))[0]
        spans=[(a,b) for a,b in zip(edges[::2],edges[1::2]) if b-a>=215]
        for i,(a,b) in enumerate(sorted(spans,key=lambda p:p[0]-p[1])[:3]):
            start=int((a+b-min(b-a,370))//2);duration=int(min(b-a,370))
            refs.append(dict(speaker=str(j),start=start,duration=duration,path=f's{j}-{i}.wav'))
    # Three annotation-selected stress types and one time-selected slice.
    tests=range(((split+1000)//100)*100,n-2001,100)
    picks=[]
    options=[]
    for k in tests:
        w=count[k:k+2000];multi=np.sum(w>=2);sil=np.sum(w==0)
        people=np.sum(active[:,k:k+2000].sum(axis=1)>50)
        transitions=np.count_nonzero(np.any(active[:,k:k+2000:25][:,1:]!=active[:,k:k+2000:25][:,:-1],axis=0))
        options.append((k,[-abs(k-n*.57),multi+people*45,transitions+people*4,sil-abs(sil-900)+people*20]))
    for i,kind in enumerate(('fixed','overlap','turns','pauses')):
        eligible=[(scores[i],k) for k,scores in options if all(abs(k-p)>=2300 for p in picks)]
        if not eligible:continue
        k=max(eligible)[1];picks.append(k)
        truth=active[:,k:k+2000].reshape(len(labels),80,25).sum(axis=-1)>=10
        examples.append(dict(kind=kind,start=k,duration=2000,path=kind+'.wav',truth=[[str(v) for v in np.flatnonzero(a)] for a in truth.T]))
    def write(row):
        if (path/row['path']).exists():return
        x=extract(160*row['start'],160*row['duration'])
        assert len(x)==160*row['duration']
        sf.write(path/row['path'],x,16000,subtype='PCM_16')
    with ThreadPoolExecutor(1) as pool:list(pool.map(write,refs+examples))
    (path/'case.json').write_text(json.dumps(dict(corpus=corpus,meeting=name,refs=refs,examples=examples),indent=1))
    print(name,len(labels),'speakers',len(refs),'references',len(examples),'cases',flush=True)
def ami(root,shard):
    import duckdb
    pq=root/f'test{shard}.parquet'
    if not pq.exists():pq.write_bytes(fetch(AMI+f'test-{shard:05d}-of-00003.parquet'))
    con=duckdb.connect(config={'threads':1})
    con.execute('select audio.path,audio.bytes,timestamps_start,timestamps_end,speakers from read_parquet(?)',[str(pq)])
    while row:=con.fetchone():
        fname,raw,starts,ends,spk=row
        source=io.BytesIO(raw)
        assert sf.info(source).samplerate==16000
        def extract(start,length):return sf.read(io.BytesIO(raw),start=start,frames=length,dtype='int16')[0]
        plan(root,'AMI',fname.split('.')[0],list(zip(starts,ends,spk)),extract)
    con.close()
def icsi(root,name):
    catalog=root/'icsi'
    if not catalog.exists():catalog.write_bytes(fetch('https://huggingface.co/api/datasets/ggfox00000/dia-ICSIMeetingCorpus-all'))
    paths=[r['rfilename'] for r in json.loads(catalog.read_text())['siblings'] if r['rfilename'].startswith('ICSI/Words/'+name+'.')]
    def segments(p):
        return [(float(w.get('starttime')),float(w.get('endtime')),p.split('.')[-3])
          for w in ET.fromstring(fetch(ICSI+p)) if w.tag=='w' and w.get('starttime') and w.get('endtime')]
    with ThreadPoolExecutor(1) as pool:words=sum(pool.map(segments,paths),[])
    url=ICSI+'Signals/'+name+'/'+name+'.interaction.wav'
    head=fetch(url,{'Range':'bytes=0-43'})
    assert head[:4]==b'RIFF' and head[36:40]==b'data' and int.from_bytes(head[24:28],'little')==16000 and head[22]==1
    def extract(start,length):
        x=44+start*2
        return np.frombuffer(fetch(url,{'Range':f'bytes={x}-{x+length*2-1}'}),'<i2')
    plan(root,'ICSI',name,words,extract)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--ami',type=int);p.add_argument('--icsi',nargs='+')
    a=p.parse_args();a.root.mkdir(exist_ok=True,parents=True)
    if a.ami is not None:ami(a.root,a.ami)
    for name in a.icsi or []:icsi(a.root,name)
