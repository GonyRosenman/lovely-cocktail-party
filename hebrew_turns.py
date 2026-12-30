"""Prepare whole public Hebrew FLEURS utterances for a local Purple interface test."""
import resource_guard
resource_guard.enter()
from pathlib import Path
import argparse,csv,subprocess,hashlib,tarfile,io,json
import numpy as np
import soundfile as sf
from hebrew import URL,SHA

def prepare(root):
    root.mkdir(exist_ok=True,parents=True)
    meta=subprocess.check_output(['curl','-fLsS',URL.replace('audio/test.tar.gz','test.tsv')]).decode()
    rows=list(csv.reader(io.StringIO(meta),delimiter='\t',quoting=csv.QUOTE_NONE))
    selected={r[1]:True for r in rows if '?' in r[2]}
    for r in rows:
        if len(selected)>=24:break
        selected.setdefault(r[1],False)
    raw=root/'test.tar.gz'
    if not raw.exists():subprocess.run(['curl','-fLsS',URL,'-o',raw],check=True)
    with raw.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=SHA:raise ValueError('unexpected audio archive')
    items=[]
    with tarfile.open(raw) as dataset:
        for item in dataset:
            key=Path(item.name).name
            if not item.isfile() or key not in selected:continue
            pcm,sr=sf.read(io.BytesIO(dataset.extractfile(item).read()),dtype='float32')
            assert sr==16000 and pcm.ndim==1 and len(pcm)<45*16000
            target=str(len(items))+'.f32'
            pcm.astype('<f4').tofile(root/target)
            items.append(dict(path=target,question=selected[key]))
    assert len(items)==len(selected)
    (root/'test.json').write_text(json.dumps(items))
    print(len(items),sum(int(i['question']) for i in items))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    prepare(p.parse_args().folder)
