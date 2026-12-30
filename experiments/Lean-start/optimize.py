# Build-time only, same pinned models and ONNX Runtime version as the worker.
import sys,os
from pathlib import Path
if not os.environ.get('VL_GUARD_PID') or not Path('.temporary-study').is_file():
    raise SystemExit('Use run.zsh in an isolated temporary copy')
import resource_guard
import onnxruntime as ort
for name in (['red'] if sys.argv[1]=='red' else ['red','pyannote','silero']):
    path=Path('models')/(name+'.onnx')
    tmp=path.with_name('.'+name+'.optimized.onnx')
    opt=ort.SessionOptions()
    opt.inter_op_num_threads=opt.intra_op_num_threads=1
    opt.add_session_config_entry('session.intra_op.allow_spinning','0')
    opt.optimized_model_filepath=str(tmp)
    opt.log_severity_level=3
    session=ort.InferenceSession(str(path),opt,providers=['CPUExecutionProvider'])
    print(name,os.stat(path).st_size,os.stat(tmp).st_size,flush=True)
    del session
    tmp.replace(path)
