import json, tempfile, unittest
from pathlib import Path
from cachebackup import Workspace, Session

class Fake:
    def __init__(self, replies): self.replies=iter(replies); self.calls=[]
    def call(self,route,body):
        self.calls.append((route,json.loads(json.dumps(body))))
        if 'action=save' in route: return {'n_saved':10}
        if 'action=restore' in route: return {'n_restored':10}
        r=next(self.replies)
        if isinstance(r,Exception): raise r
        return r

def reply(content='',finish='stop',calls=None):
    m={'role':'assistant','content':content}
    if calls: m['tool_calls']=calls
    return {'choices':[{'message':m,'finish_reason':finish}]}

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name); self.ws=Workspace(p/'work',p/'backup'); self.state=p/'backup'/'sessions'/'a'/'state.json'
    def test_crud_and_backup(self):
        w=self.ws; w.execute('mkdir',{'path':'dir'},'1'); w.execute('write',{'path':'dir/a.py','content':'print(1)'},'2'); self.assertEqual(w.execute('read',{'path':'dir/a.py'},'3'),'print(1)'); w.execute('write',{'path':'dir/a.py','content':'print(2)'},'4'); w.execute('copy',{'path':'dir/a.py','destination':'b.py'},'5'); w.execute('move',{'path':'b.py','destination':'c.py'},'6'); w.execute('delete',{'path':'dir'},'7'); w.execute('recover',{'path':'dir/a.py'},'8'); self.assertEqual(w.path('dir/a.py').read_text(),'print(2)'); self.assertEqual((w.backup/'versions/4-before/dir/a.py').read_text(),'print(1)'); self.assertEqual(w.path('c.py').read_text(),'print(2)')
    def test_existing_script_loss_and_restore(self):
        w=self.ws; script=w.root/'existing.py'; script.write_text('print(123)',encoding='utf-8')
        self.assertEqual(w.execute('read',{'path':'existing.py'},'read1'),'print(123)')
        script.unlink()  # loss outside the tool layer
        self.assertEqual(w.execute('read_backup',{'path':'existing.py','version':'saved'},'read2'),'print(123)')
        w.execute('recover',{'path':'existing.py'},'recover1')
        self.assertEqual(script.read_text(encoding='utf-8'),'print(123)')
    def test_binary_crud(self):
        import base64
        w=self.ws; content=base64.b64encode(bytes(range(256))).decode()
        w.execute('write_binary',{'path':'data.bin','content':content},'b1')
        self.assertEqual(w.execute('read_binary',{'path':'data.bin'},'b2'),content)
        w.execute('delete',{'path':'data.bin'},'b3'); self.assertFalse((w.root/'data.bin').exists())
        w.execute('recover',{'path':'data.bin'},'b4'); self.assertEqual((w.root/'data.bin').read_bytes(),bytes(range(256)))
    def test_escape(self):
        with self.assertRaises(ValueError): self.ws.path('../outside')
    def test_write_failure_intent(self):
        from unittest.mock import patch
        import cachebackup
        real=cachebackup.atomic
        def fail(p,d):
            if p==self.ws.root/'x.py': raise PermissionError('injected')
            return real(p,d)
        with patch('cachebackup.atomic',side_effect=fail):
            with self.assertRaises(PermissionError): self.ws.execute('write',{'path':'x.py','content':'abc'},'x')
        self.assertEqual((self.ws.backup/'intended/x/x.py').read_text(),'abc')
    def test_resume(self):
        c={'id':'call1','type':'function','function':{'name':'write','arguments':json.dumps({'path':'a.py','content':'print(1)'})}}
        f=Fake([reply('partial','length'),reply('', 'tool_calls',[c]),ConnectionError('injected disconnect')]); s=Session(f,self.ws,self.state); s.start('task'); self.assertFalse(s.run()); self.assertEqual(s.state['stage'],2); self.assertEqual(self.ws.path('a.py').read_text(),'print(1)')
        f2=Fake([reply('finished')]); s2=Session(f2,self.ws,self.state); self.assertTrue(s2.run(resume=True)); self.assertIn('restore',f2.calls[0][0]); messages=f2.calls[1][1]['messages']; self.assertTrue(any(m.get('content')=='partial' for m in messages)); self.assertTrue(any(m['role']=='tool' for m in messages)); self.assertEqual(s2.state['stage'],3)

if __name__=='__main__': unittest.main()
