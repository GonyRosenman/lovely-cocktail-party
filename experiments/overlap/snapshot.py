"""Prepare the private test tree. Never writes to the two source locations."""
from pathlib import Path
from shutil import copy2
import os
here=Path(__file__).resolve().parent
app=here.parent/'VoiceLab Studio 1.4.app'/'Contents/Resources/engine'
project=here.parent/'VoiceLab'
lab=here.parents[1]/'work/side-overlap'
for sub in ('original','engine','runs','build'):
    (lab/sub).mkdir(parents=True,exist_ok=True)
for sub in ('original','engine'):
    for file in ('libvoice.dylib','current_voice.py','service.py','live_room.py','engines.py','native.py','room_context.py','resource_guard.py','resource_check.py','meetings.py','build-desktop.sh'):
        if sub=='engine' and file=='build-desktop.sh':continue
        target=lab/sub/file
        if target.exists():continue
        source=(app if (app/file).is_file() else project)/file
        copy2(source,target)
    for name in ('demo','models','vendor'):
        target=lab/sub/name
        if not target.exists():target.symlink_to(app/name,target_is_directory=True)
for name in ('libvoice.dylib','resource_guard.py'):
    path=lab/'build'/name
    if not path.exists():copy2(project/name,path)
print('Prepared',lab)
