#!/bin/zsh
# Only uses the previously prepared public FLEURS set. No personal recordings.
set -eu
: "${VL_GUARD_PID:?run through resource_guard.py}"
: "${RUN:?fresh directory needed}"
cd "${0:A:h}/.."
export UV_THREADPOOL_SIZE=1 NODE_DISABLE_COMPILE_CACHE=1
python3 -B - <<'CHECK_PUBLIC_LABELS'
import numpy as np, soundfile as sf, json, pathlib,tarfile,io,csv,os
r=pathlib.Path('../../work/fresh/hebrew')
rows=list(csv.reader((r/'test.tsv').read_text().splitlines(),delimiter='\t',quoting=csv.QUOTE_NONE))
s={v[1]:v[2] for v in rows if '?' in v[2]}
for v in rows:
 if len(s)>=24:break
 s.setdefault(v[1],v[2])
refs=[]
with tarfile.open(r/'test.tar.gz')as f:
 for item in f:
  name=pathlib.Path(item.name).name
  if name not in s:continue
  x,sr=sf.read(io.BytesIO(f.extractfile(item).read()),dtype='float32')
  assert sr==16000 and np.array_equal(x,np.fromfile(r/(str(len(refs))+'.f32'),'<f4'))
  refs.append(s[name])
assert len(refs)==24
(pathlib.Path(os.environ['RUN'])/'references.json').write_text(json.dumps(refs))
print('Matched 24 public labels by PCM identity')
CHECK_PUBLIC_LABELS
/bin/zsh optional/assets.zsh "$RUN/reference"
native="$PWD/../Lovely Cocktail Party Context.app/Contents/Resources/optional"
node --v8-pool-size=1 optional/fixture.mjs "$native" native "$RUN/references.json" > "$RUN/native.json"
node --v8-pool-size=1 optional/fixture.mjs "$RUN/reference" wasm "$RUN/references.json" > "$RUN/wasm.json"
python3 -B - <<'COMPARE'
import json,os,pathlib
n,w=(json.loads((pathlib.Path(os.environ['RUN'])/(a+'.json')).read_text())for a in ['native','wasm'])
for r in [n,w]:
 print({k:v for k,v in r.items() if k not in ('final_digest','all_digest','matches','errors')})
print('same final',sum(x==y for x,y in zip(n['matches'],w['matches'])), 'diffs',[(i,x,y)for i,(x,y)in enumerate(zip(n['errors'],w['errors'])) if x!=y])
COMPARE
