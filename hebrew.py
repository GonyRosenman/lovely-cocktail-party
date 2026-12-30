"""FLEURS he_il open-set negatives, no enrollment data from that corpus."""
import io, tarfile, subprocess, hashlib, json
from corpus import *
from stream_eval import init
URL='https://huggingface.co/datasets/google/fleurs/resolve/main/data/he_il/audio/test.tar.gz'
SHA='f09f2335973d7ff5469c0e88fc37b528e66ec2ff2af5346438daacb3fbd84a53'
def prepare():
    folder=CACHE/'he'
    folder.mkdir(exist_ok=True,parents=True)
    h=hashlib.sha256()
    with subprocess.Popen(['curl','-fLsS',URL],stdout=subprocess.PIPE) as proc:
        class Reader:
            def read(self,n):
                data=proc.stdout.read(n)
                h.update(data)
                return data
        r=Reader()
        with tarfile.open(fileobj=r,mode='r|gz') as tar:
            for item in tar:
                if not item.isfile() or not item.name.endswith('.wav'):continue
                x=read(io.BytesIO(tar.extractfile(item).read()))
                if len(x)<40000:continue
                i=(len(x)-40000)//2
                sf.write(folder/(Path(item.name).stem+'.flac'),x[i:i+40000],16000)
        while r.read(65536):pass
        assert proc.wait()==0 and h.hexdigest()==SHA,h.hexdigest()
    print(h.hexdigest(),len(list(folder.glob('*.flac'))))
    (folder/'verified').write_text(h.hexdigest())
def test():
    folder=CACHE/'he'
    assert (folder/'verified').read_text()==SHA
    s=init();out=[]
    for path in sorted(folder.glob('*.flac')):
        e=s.analyze(read(path))
        out.append(dict(clip=path.stem,route=e['route'],accepted=[a['identity'] for a in e['lanes'] if a['identity'] is not None],
            nearest_pct=max((a['nearest'][0]['similarity_pct'] for a in e['lanes']),default=None)))
    s.close()
    result=dict(total=len(out),with_candidates=sum(x['nearest_pct'] is not None for x in out),
        accepted=sum(bool(x['accepted']) for x in out),peak_pct=max(x['nearest_pct'] or 0 for x in out))
    print(result)
    (ROOT/'results/hebrew.json').write_text(json.dumps(dict(summary=result,clips=out),indent=2))
if __name__=='__main__':
    if not (CACHE/'he/verified').exists():prepare()
    if '--fetch-only' not in sys.argv:test()
