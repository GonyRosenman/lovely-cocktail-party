"""Local packaging helper. Never replace the original ONNX weights."""
import resource_guard
resource_guard.enter()
from pathlib import Path
import hashlib,json,platform,os
import onnxruntime as ort

def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,"sha256").hexdigest()

def metadata(source,graph):
    return dict(runtime=ort.__version__,machine=platform.machine(),
                source=digest(source),prepared=digest(graph))

def validated(folder):
    source,graph=folder/'red.onnx',folder/'red.prepared.onnx'
    try:
        previous=json.loads((folder/'red.prepared.json').read_text())
        if previous==metadata(source,graph):return graph
    except (ValueError,OSError):pass

def prepare(folder):
    source=folder/'red.onnx'
    if validated(folder):return
    tmp=folder/f'.red.{os.getpid()}.onnx'
    opts=ort.SessionOptions()
    opts.inter_op_num_threads=opts.intra_op_num_threads=1
    opts.add_session_config_entry('session.intra_op.allow_spinning','0')
    opts.optimized_model_filepath=str(tmp)
    opts.log_severity_level=3
    try:
        ort.InferenceSession(str(source),opts,providers=['CPUExecutionProvider'])
        info=metadata(source,tmp)
        tmp.replace(folder/'red.prepared.onnx')
        (folder/'red.prepared.json').write_text(json.dumps(info,indent=2)+'\n')
        print('Checked local CPU graph',info['runtime'],info['machine'])
    finally:tmp.unlink(missing_ok=True)

if __name__=="__main__":
    import sys
    prepare(Path(sys.argv[1]))
