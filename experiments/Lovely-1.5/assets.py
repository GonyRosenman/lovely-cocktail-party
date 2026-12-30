"""Verify the four bundled models or fetch pinned benchmark conversions."""
from pathlib import Path
import hashlib, json, sys, subprocess, tarfile, io
root=Path(__file__).resolve().parent/'models'
def verify(path,digest):
    if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:raise ValueError('Model checksum failed: '+path.name)
def setup(research=False):
    for record in json.loads((root/'manifest.json').read_text()):
        path=root/record['file']
        if not research and not record['runtime']:continue
        if not path.is_file():
            print('Fetching',path.name)
            raw=subprocess.check_output(['curl','-fsSL','--retry','2',record['url']])
            if record.get('member'):
                with tarfile.open(fileobj=io.BytesIO(raw),mode='r:bz2') as tf:
                    raw=tf.extractfile(record['member']).read()
            tmp=path.with_suffix('.partial')
            tmp.write_bytes(raw)
            verify(tmp,record['sha256'])
            tmp.replace(path)
        verify(path,record['sha256'])
        print('Verified',path.name)
if __name__=='__main__':setup('--research' in sys.argv)
