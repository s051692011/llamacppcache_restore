import json, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from cachebackup import Client, Session, Workspace
from test_cachebackup import reply

class HTTPTest(unittest.TestCase):
    def test_disconnect_over_http_and_resume(self):
        calls=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*a): pass
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                calls.append((self.path,body))
                if 'action=save' in self.path: result={'n_saved':12}
                elif 'action=restore' in self.path: result={'n_restored':12}
                elif any(m.get('role')=='assistant' for m in body['messages']): result=reply('continued')
                else: result=reply('first stage','length')
                data=json.dumps(result).encode(); self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
        class Server(HTTPServer): allow_reuse_address=True
        def start(port):
            server=Server(('127.0.0.1',port),Handler); thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start(); return server,thread
        def stop(pair): pair[0].shutdown(); pair[0].server_close(); pair[1].join()
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); ws=Workspace(root/'workspace',root/'backup'); state=ws.backup/'sessions'/'http'/'state.json'
            pair=start(0); port=pair[0].server_port; client=Client(f'http://127.0.0.1:{port}')
            try:
                s=Session(client,ws,state); s.start('test'); self.assertFalse(s.run(max_stages=1)); self.assertEqual(s.state['stage'],1)
            finally: stop(pair)
            s=Session(client,ws,state); self.assertFalse(s.run(resume=True)); self.assertEqual(s.state['stage'],1); self.assertEqual(s.state['events'][-1]['kind'],'inference_error')
            pair=start(port)
            try:
                s=Session(client,ws,state); self.assertTrue(s.run(resume=True)); self.assertEqual(s.state['stage'],2)
                self.assertTrue(any('action=restore' in path for path,_ in calls)); self.assertTrue(any(any(m.get('content')=='first stage' for m in b.get('messages',[])) for _,b in calls)); self.assertTrue((state.parent/'checkpoints'/'000002.json').exists())
            finally: stop(pair)
