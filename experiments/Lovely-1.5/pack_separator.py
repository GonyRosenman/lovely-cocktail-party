"""Build-only ONNX adapter for the exact FP32 Conv-TasNet distributed with VoiceLab."""
import resource_guard
resource_guard.enter()
from pathlib import Path
import hashlib
import onnx
from onnx import numpy_helper
import numpy as np
home=Path(__file__).resolve().parent/'models'
path=home/'tas.onnx'
if hashlib.sha256(path.read_bytes()).hexdigest()!='22185d8e13bf5251c0eeab09e52099ac76c063cd9a5e5df1f5c242f535f6f151':
    raise ValueError('separator does not match the validated operator layout')
d={w.name:numpy_helper.to_array(w) for w in onnx.load(path).graph.initializer}
out=[]
def add(name,transpose=False):
    v=d.pop(name)
    out.append((v[:,0,:].T if transpose else v).reshape(-1))
def conv(name):
    add(name+'.weight')
    add(name+'.bias')
def norm(name):
    add(name+'.gamma')
    add(name+'.beta')
add('encoder.filterbank._filters')
norm('masker.bottleneck.0')
conv('masker.bottleneck.1')
for i in range(24):
    b=f'masker.TCN.{i}.'
    s=b+'shared_block.'
    conv(s+'0')
    add('onnx::PRelu_'+str(1463+i*2))
    norm(s+'2')
    add(s+'3.weight',True)
    add(s+'3.bias')
    add('onnx::PRelu_'+str(1464+i*2))
    norm(s+'5')
    conv(b+'skip_conv')
    if i<23:conv(b+'res_conv')
add('onnx::PRelu_1511')
conv('masker.mask_net.1')
add('decoder.filterbank._filters')
assert not d
p=np.concatenate(out).astype('<f4')
print(len(p),hashlib.sha256(p.tobytes()).hexdigest())
p.tofile(home/'tas.f32')
