"""Native cache round-trip across actual process restart; use upstream synthetic GGUF."""
import argparse, hashlib, socket, subprocess, tempfile, time
from pathlib import Path
from cachebackup import Client, dump


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--server',required=True)
    ap.add_argument('--model',required=True)
    ap.add_argument('--output',default='NATIVE_FIXTURE_CACHE_RESULT.json')
    a=ap.parse_args()
    exe=Path(a.server).resolve(); model=Path(a.model).resolve(); out=Path(a.output).resolve()
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='native-cache-test-') as td:
        cache=Path(td)/'cache'; cache.mkdir()
        with socket.socket() as s:
            s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
        args=[str(exe),'-m',str(model),'--host','127.0.0.1','--port',str(port),'--parallel','1','--cache-ram','0','-c','256','--slot-save-path',str(cache),'--alias','cachebackup','-ngl','0','-t','2']
        c=Client(f'http://127.0.0.1:{port}')
        proof={'fixture':'upstream test-llama-archs -a ^llama$ -s 1; synthetic random weights, not a trained language model','model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'model_size':model.stat().st_size,'server_args':args}
        p=None; log=None
        def start(index):
            nonlocal p,log
            log=out.with_name(out.stem+f'_server_{index}.log').open('wb')
            p=subprocess.Popen(args,stdout=log,stderr=subprocess.STDOUT)
            for _ in range(100):
                if p.poll() is not None: raise RuntimeError(f'server quit {p.returncode}')
                try:
                    if c.call('/health').get('status')=='ok': return
                except Exception: pass
                time.sleep(.1)
            raise RuntimeError('health timeout')
        def stop():
            nonlocal p,log
            if p is not None:
                if p.poll() is None:
                    p.terminate()
                    try: p.wait(timeout=5)
                    except subprocess.TimeoutExpired: p.kill(); p.wait()
                p=None
            if log is not None: log.close(); log=None
        try:
            start(1)
            body={'prompt':[3+i%80 for i in range(64)],'n_predict':8,'id_slot':0,'cache_prompt':True,'temperature':0}
            proof['request']=body
            proof['first']=c.call('/completion',body)
            proof['save']=c.call('/slots/0?action=save',{'filename':'fixture.bin'})
            f=cache/'fixture.bin'; proof['cache_file']={'bytes':f.stat().st_size,'sha256':hashlib.sha256(f.read_bytes()).hexdigest()}
            stop()
            try: c.call('/health'); raise AssertionError('server still running')
            except OSError as e: proof['outage']=repr(e)
            start(2)
            proof['restore']=c.call('/slots/0?action=restore',{'filename':'fixture.bin'})
            proof['after']=c.call('/completion',body)
            first=proof['first']['timings']; after=proof['after']['timings']; saved=proof['save']; restored=proof['restore']
            assert saved['n_saved']>0 and restored['n_restored']==saved['n_saved']
            assert proof['cache_file']['bytes']==saved['n_written']==restored['n_read']
            assert first['cache_n']==0 and after['cache_n']>0 and after['prompt_n']<first['prompt_n'], (first,after)
            proof['result']='PASS'
            print('PASS: native process restart + disk cache restore', {'save':saved,'restore':restored,'before':first,'after':after})
        except Exception as e:
            proof['result']='FAIL'; proof['error']=repr(e); raise
        finally:
            stop(); dump(out,proof)

if __name__=='__main__': main()
