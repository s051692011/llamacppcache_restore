"""Single-session llama.cpp task checkpoint manager (standard library only)."""
import argparse, base64, json, os, shutil, sys, time, urllib.request, uuid
from pathlib import Path


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp-' + uuid.uuid4().hex)
    try:
        with temp.open('wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def dump(path, obj):
    atomic(path, json.dumps(obj, ensure_ascii=False, indent=2).encode('utf-8'))


class Client:
    def __init__(self, url): self.url = url.rstrip('/')
    def call(self, route, body=None):
        req = urllib.request.Request(self.url + route, data=None if body is None else json.dumps(body).encode(), headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req, timeout=300) as r: return json.load(r)


OPS = {
    'list': ('List a directory', ['path']), 'read': ('Read UTF-8 file', ['path']),
    'write': ('Create or replace UTF-8 file, including scripts', ['path','content']),
    'mkdir': ('Create directory', ['path']), 'delete': ('Delete file or directory recursively', ['path']),
    'move': ('Move file or directory to a new path', ['path','destination']),
    'copy': ('Copy file or directory to a new path', ['path','destination']),
    'read_binary': ('Read file as base64', ['path']), 'write_binary': ('Write base64 file', ['path','content']),
    'recover': ('Restore a missing file from the latest backed-up version', ['path']),
    'read_backup': ('Read the latest saved UTF-8 file or intended write when a write failed', ['path','version'])
}
TOOLS = [{'type':'function','function':{'name':name,'description':desc,'parameters':{'type':'object','properties':{k:{'type':'string'} for k in keys},'required':keys,'additionalProperties':False}}} for name,(desc,keys) in OPS.items()]
SYSTEM = ('Complete the task in stages. Use the provided file tools to inspect and modify the authorized workspace; do not claim a file was written unless the tool succeeded. '
          'When continuing, use prior messages and tool results rather than repeating completed work. Scripts can be saved using write. '
          'If a file unexpectedly disappears use read_backup and recover. If writing fails, read_backup with version=intended can retrieve the intended content; retry only after the write problem is resolved. Return a final answer when the task is complete.')


class Workspace:
    def __init__(self, root, backup):
        self.root = Path(root).resolve(); self.backup = Path(backup).resolve()
        if self.root == self.backup or self.root in self.backup.parents or self.backup in self.root.parents:
            raise ValueError('Workspace and backup must be disjoint')
        self.root.mkdir(parents=True, exist_ok=True); self.backup.mkdir(parents=True, exist_ok=True)
    def path(self, name):
        p = Path(name)
        if p.is_absolute() or p.drive or '..' in p.parts or ':' in name: raise ValueError('Only relative workspace paths allowed')
        if os.name=='nt':
            for part in p.parts:
                if part.rstrip(' .')!=part or part.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}: raise ValueError('Reserved Windows path')
        p = self.root / p
        for part in [p, *p.parents]:
            if part == self.root: break
            if part.is_symlink() or getattr(part, 'is_junction', lambda:False)(): raise ValueError('Links/junctions not allowed')
            try:
                if getattr(part.lstat(), 'st_file_attributes', 0) & 0x400: raise ValueError('Reparse points not allowed')
            except FileNotFoundError: pass
        if not p.resolve().is_relative_to(self.root): raise ValueError('Outside workspace')
        return p
    def snapshot(self, p, tag):
        if not p.exists(): return
        if p.is_dir():
            for child in p.rglob('*'):
                self.path(str(child.relative_to(self.root)))
                if child.is_file(): self.snapshot(child, tag)
        else:
            rel = p.relative_to(self.root)
            atomic(self.backup / 'versions' / tag / rel, p.read_bytes())
            atomic(self.backup / 'latest_files' / rel, p.read_bytes())
    def execute(self, name, args, tag):
        if name not in OPS or set(args) != set(OPS[name][1]): raise ValueError('Unknown operation or arguments')
        p = self.path(args['path'])
        if p == self.root and name not in ('list',): raise ValueError('Cannot modify workspace root')
        if name == 'list': return sorted(x.name for x in p.iterdir())
        if name == 'read':
            text = p.read_text(encoding='utf-8'); self.snapshot(p, tag+'-read'); return text
        if name == 'read_binary':
            data = p.read_bytes(); self.snapshot(p, tag+'-read'); return base64.b64encode(data).decode()
        if name == 'read_backup':
            folders={'saved':'latest_files','intended':'latest_intended'}
            return (self.backup/folders[args['version']]/p.relative_to(self.root)).read_text(encoding='utf-8')
        if name == 'recover':
            if p.exists(): return 'Already exists; not overwritten'
            atomic(p, (self.backup/'latest_files'/p.relative_to(self.root)).read_bytes()); self.snapshot(p,tag+'-after'); return 'Restored'
        self.snapshot(p, tag+'-before')
        if name in ('write','write_binary'):
            data = args['content'].encode() if name=='write' else base64.b64decode(args['content'],validate=True)
            # Preserve intended content before attempting workspace write.
            atomic(self.backup/'intended'/tag/p.relative_to(self.root),data)
            atomic(self.backup/'latest_intended'/p.relative_to(self.root),data)
            atomic(p,data)
        elif name == 'mkdir': p.mkdir(parents=True,exist_ok=True)
        elif name == 'delete':
            if p.is_dir(): shutil.rmtree(p)
            else: p.unlink(missing_ok=True)
        elif name in ('move','copy'):
            dest = self.path(args['destination'])
            if dest.exists() or dest == self.root or p in dest.parents: raise ValueError('Invalid or existing destination')
            dest.parent.mkdir(parents=True,exist_ok=True)
            if name=='move': shutil.move(str(p),str(dest))
            elif p.is_dir(): shutil.copytree(p,dest)
            else: shutil.copy2(p,dest)
            self.snapshot(dest,tag+'-after')
        self.snapshot(p,tag+'-after')
        return 'OK'


class Session:
    def __init__(self, client, workspace, state_path, stage_tokens=512):
        self.client=client; self.ws=workspace; self.path=Path(state_path); self.stage_tokens=stage_tokens
        self.state=json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else None
    def save(self): dump(self.path,self.state)
    def start(self, task):
        if self.state is not None: raise ValueError('Session already exists; use resume or another ID')
        self.state={'messages':[{'role':'system','content':SYSTEM},{'role':'user','content':task}], 'stage':0,'pending':[], 'done':False,'cache':None,'events':[]}; self.save()
    def event(self, kind, value):
        self.state['events'].append({'kind':kind,'value':value,'time':time.time()}); self.save()
    def cache(self, action, filename):
        try:
            r=self.client.call('/slots/0?action='+action,{'filename':filename}); self.event('cache_'+action,r)
            return r
        except Exception as e: self.event('cache_'+action+'_error',str(e)); return None
    def pending(self):
        while self.state['pending']:
            c=self.state['pending'][0]; tag=f"{self.path.parent.name}-{self.state['stage']:06d}-{len(self.state['messages']):06d}-{uuid.uuid4().hex[:8]}"
            # A crashed operation is not automatically repeated; the model receives its uncertain status.
            if c.get('started'): result={'error':'Previous tool interrupted; inspect workspace and backup before retrying.'}
            else:
                c['started']=True; self.save()
                try: result={'result':self.ws.execute(c['function']['name'],json.loads(c['function']['arguments']),tag)}
                except Exception as e: result={'error':str(e)}
            self.state['messages'].append({'role':'tool','tool_call_id':c['id'],'content':json.dumps(result,ensure_ascii=False)})
            self.state['pending'].pop(0); self.save()
    def run(self, max_stages=30, resume=False):
        if self.state is None: raise ValueError('No session')
        if self.state['done']: return True
        if resume and self.state['cache']: self.cache('restore',self.state['cache'])
        self.pending()
        for _ in range(max_stages):
            try:
                r=self.client.call('/v1/chat/completions',{'model':'cachebackup','messages':self.state['messages'],'tools':TOOLS,'tool_choice':'auto','parallel_tool_calls':False,'max_tokens':self.stage_tokens,'stream':False,'id_slot':0,'cache_prompt':True})
                choice=r['choices'][0]; msg=choice['message']; finish=choice['finish_reason']
                if finish not in ('stop','length','tool_calls'): raise ValueError('Unexpected finish reason: '+str(finish))
                if finish=='tool_calls' and not msg.get('tool_calls'): raise ValueError('Missing tool calls')
            except Exception as e: self.event('inference_error',str(e)); return False
            self.state['stage']+=1
            # Store raw response before any tool executes.
            dump(self.path.parent/'responses'/f"{self.state['stage']:06d}.json",r)
            if finish=='length':
                # Preserve partial generation; do not execute truncated tool call arguments.
                msg={k:v for k,v in msg.items() if k!='tool_calls'}
            self.state['messages'].append(msg)
            self.state['pending']=msg.get('tool_calls') or []
            if finish=='length': self.state['messages'].append({'role':'user','content':'Continue from the saved partial response. Do not repeat completed work; if a tool call was truncated, issue it again in full.'})
            self.state['done']=finish=='stop' and not self.state['pending']; self.save()
            filename=self.path.parent.name+f"-{self.state['stage']:06d}.bin"
            saved=self.cache('save',filename)
            if saved and saved.get('n_saved',0)>0: self.state['cache']=filename; self.save()
            self.pending()
            dump(self.path.parent/'checkpoints'/f"{self.state['stage']:06d}.json",self.state)
            if msg.get('content'): print(msg['content'],flush=True)
            if self.state['done']: return True
        return False


def main():
    p=argparse.ArgumentParser(); p.add_argument('--url',default='http://127.0.0.1:8080'); p.add_argument('--workspace',default='workspace'); p.add_argument('--backup',default='backup'); p.add_argument('--session',default='demo'); p.add_argument('--stage-tokens',type=int,default=512); p.add_argument('--max-stages',type=int,default=30)
    sub=p.add_subparsers(dest='command',required=True); sub.add_parser('run').add_argument('task'); sub.add_parser('resume')
    a=p.parse_args()
    if not a.session.isascii() or not a.session.replace('-','').replace('_','').isalnum(): p.error('Invalid session ID')
    if a.stage_tokens<1 or a.max_stages<1: p.error('Positive stage limits required')
    ws=Workspace(a.workspace,a.backup); s=Session(Client(a.url),ws,ws.backup/'sessions'/a.session/'state.json',a.stage_tokens)
    if a.command=='run': s.start(a.task)
    ok=s.run(a.max_stages,resume=a.command=='resume'); print('Completed' if ok else 'Paused; use resume with same settings',file=sys.stderr); return 0 if ok else 2

if __name__=='__main__': sys.exit(main())
