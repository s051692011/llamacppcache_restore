"""Real llama-server verification. Run only on an idle test server/slot 0."""
import argparse, uuid
from pathlib import Path
from cachebackup import Client, dump
p=argparse.ArgumentParser(); p.add_argument('--url',default='http://127.0.0.1:8080'); p.add_argument('--output',default='LIVE_CACHE_RESULT.json'); p.add_argument('--cache-dir',default='backup/cache'); a=p.parse_args()
c=Client(a.url); filename='live-test-'+uuid.uuid4().hex+'.bin'
body={'prompt':'Explain operating system checkpointing and recovery in detail. '*16,'n_predict':8,'id_slot':0,'cache_prompt':True,'temperature':0}
proof={}
try:
    proof['erase_before']=c.call('/slots/0?action=erase',{})
    proof['first']=c.call('/completion',body)
    proof['save']=c.call('/slots/0?action=save',{'filename':filename})
    file=Path(a.cache_dir)/filename
    proof['cache_file']={'path':str(file),'size':file.stat().st_size if file.is_file() else None}
    proof['erase']=c.call('/slots/0?action=erase',{})
    proof['restore']=c.call('/slots/0?action=restore',{'filename':filename})
    proof['after']=c.call('/completion',body)
    first=proof['first']['timings']; after=proof['after']['timings']; saved=proof['save']; restored=proof['restore']
    assert saved['n_saved']>0 and restored['n_restored']==saved['n_saved'], 'Save/restore count mismatch'
    assert proof['cache_file']['size']==saved['n_written']==restored['n_read'], 'Cache file byte count mismatch'
    assert first['cache_n']==0 and after['cache_n']>0 and after['prompt_n']<first['prompt_n'], 'No measured cache reuse'
    proof['result']='PASS'
except Exception as exc:
    proof['result']='FAIL'; proof['error']=repr(exc); raise
finally:
    dump(Path(a.output),proof)
print('PASS: cache file verified and restored; prompt processing reduced. Evidence:',a.output)
