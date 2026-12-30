"""Test the live audio protocol and profile lifecycle on bundled examples."""
import base64, struct, tempfile, unittest
from pathlib import Path
from live_room import Room, ROOT, read, np
from service import Profiles,HOP

class LiveChecks(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'test.sqlite'
        self.room=Room(self.path)
        self.addCleanup(self.room.close)

    def cmd(self,op,**rest):return self.room.command(dict(op=op,**rest))

    def play(self,name,source='mic'):
        self.cmd('begin',source=source)
        x=read(ROOT/'demo'/(name+'.flac'))
        seq=range(len(x)//HOP)
        packets=[struct.pack('<II',i+1,0)+x[i*HOP:(i+1)*HOP].astype('<f4').tobytes() for i in seq]
        return [self.room.feed(packet)['event'] for packet in packets]

    def test_empty_room(self):
        es=self.play('session')
        self.assertTrue(all(not l['identity'] for e in es for l in e['lanes']))
        self.assertTrue(any(e['active']==2 and len({l.get('track') for l in e['lanes'] if l.get('track')})==2 for e in es))
        stop=self.cmd('stop')
        self.assertEqual(len(stop['tracks']),3)
        self.assertTrue(all(t['ready'] for t in stop['tracks']))
        self.assertEqual(stop['profiles'],[])
        self.cmd('dismiss',key=stop['tracks'][0]['key'])
        self.assertEqual(len(self.cmd('list')['tracks']),2)
        self.assertFalse(self.cmd('clear')['tracks'])

    def test_lifecycle(self):
        self.play('solo-a')
        key=self.cmd('list')['tracks'][0]['key']
        with self.assertRaises(ValueError):self.cmd('preview',key=key)
        self.cmd('stop')
        self.assertTrue(base64.b64decode(self.cmd('preview',key=key)['audio']).startswith(b'RIFF'))
        new=self.cmd('save',key=key,name=' ')
        self.assertEqual(new['profiles'],[dict(label='דובר 01',n=1,anonymous=True)])
        self.assertFalse(new['tracks'][0]['ready'])
        with self.assertRaises(ValueError):self.cmd('save',key=key)
        self.cmd('rename',old='דובר 01',name='שם חדש')
        check=Profiles(self.path)
        self.assertEqual(check.labels,['שם חדש'])
        check.close()
        es=self.play('solo-a')
        self.assertTrue(any(l['identity']=='שם חדש' for e in es for l in e['lanes']))
        track=self.cmd('stop')['tracks'][0]
        self.assertEqual(self.cmd('improve',key=track['key'])['profiles'][0]['n'],2)
        self.play('solo-b')
        other=self.cmd('stop')['tracks'][0]['key']
        with self.assertRaises(ValueError):self.cmd('save',key=other,name='שם חדש')
        with self.assertRaises(ValueError):self.cmd('improve',key=other,target='שם חדש')
        self.cmd('save',key=other,name='B')
        with self.assertRaises(ValueError):self.cmd('rename',old='B',name='שם חדש')
        self.cmd('delete',old='B')
        self.assertEqual(self.cmd('delete',old='שם חדש')['profiles'],[])

    def test_remove_name_keeps_voice_and_delete_removes_it(self):
        self.play('solo-a')
        t=self.cmd('stop')['tracks'][0]
        self.cmd('save',key=t['key'],name='Noa')
        self.play('solo-a')
        active=self.cmd('stop')['tracks'][0]
        self.cmd('improve',key=active['key'])
        self.play('solo-b')
        other=self.cmd('stop')['tracks'][0]
        self.cmd('save',key=other['key'],name='')
        events=self.play('solo-a')
        tracked=next(t for t in self.cmd('list')['tracks'] if t['label']=='Noa')
        original=self.room.book
        def dump():return {k:(n,blob)for k,n,blob in original.conn.execute('SELECT label,n,center FROM voices_v1')}
        before=dump()
        with self.assertRaises(ValueError):self.cmd('rename',old='Noa',name='  ')
        self.assertEqual(before,dump())
        out=self.cmd('clear_name',old='Noa')
        self.assertEqual(out['operation'],'clear_name')
        self.assertEqual(dump(),{'דובר 01':before['דובר 01'],'דובר 02':before['Noa']})
        self.assertEqual(before['Noa'][0],2)
        self.assertEqual(next(t for t in out['tracks'] if t['key']==tracked['key'])['label'],'דובר 02')
        self.cmd('clear_name',old='דובר 02')
        self.assertEqual(dump()['דובר 02'],before['Noa'])
        with self.assertRaises(ValueError):self.cmd('delete',old='Noa')
        self.cmd('stop')
        self.assertTrue(any(l['identity']=='דובר 02' for e in self.play('solo-a') for l in e['lanes']))
        self.cmd('rename',old='דובר 02',name='Leah')
        self.assertEqual(dump()['Leah'],before['Noa'])
        clock=self.room.engine.offset
        removed=self.cmd('delete',old='Leah')
        self.assertFalse(any(t['label']=='Leah'for t in removed['tracks']))
        self.assertEqual(clock,self.room.engine.offset)
        self.assertEqual(len(self.room.engine.buf),0)
        self.assertEqual(dump(),{'דובר 01':before['דובר 01']})
        again=Profiles(self.path)
        try:self.assertEqual(again.labels,['דובר 01'])
        finally:again.close()
        self.assertFalse(any(l['identity'] for e in self.play('solo-a') for l in e['lanes']))

    def test_demo_is_separate(self):
        es=self.play('session','demo')
        self.assertTrue(any({l['identity'] for l in e['lanes'] if l['display']}=={'קול A','קול B'} for e in es))
        t=next(t for t in self.cmd('stop')['tracks'] if t['label'] is None)
        self.cmd('save',key=t['key'],name='אורח')
        self.assertEqual(len(self.cmd('list')['profiles']),3)
        self.assertEqual(self.cmd('clear')['profiles'],[])

    def test_input(self):
        self.assertEqual(self.room.feed(b'')['type'],'ignored')
        self.cmd('begin',source='mic')
        with self.assertRaises(ValueError):self.room.feed(b'abc')
        with self.assertRaises(ValueError):self.room.feed(bytes(8)+np.full(HOP,np.nan,'f').tobytes())
        msg=self.room.feed(struct.pack('<II',9,1)+bytes(HOP*4))
        self.assertTrue(msg['event']['gap'])
        self.assertEqual(msg['event']['active'],0)
        self.assertFalse(msg['tracks'])

if __name__=='__main__':unittest.main()
