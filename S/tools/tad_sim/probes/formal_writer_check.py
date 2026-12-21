"""仅在临时目录复写历史双流，验证人为慢写后的顺序和内容。不得接入正式台账。"""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

import evidence_blocks as blocks
from formal_writer import FormalArchive, FormalDiagnostics, verify_queue, diagnostics_proof
from history import read_run


def packets(run):
    samples = run.channel('diagnostics',-1,run.manifest['last_ms']+60000)['samples']
    return [(s['sample_ms'],s['value']['packet']) for s in sorted(samples,key=lambda s:s['block'])]


def fingerprint(samples):
    h=sha256()
    for row in samples:
        h.update(json.dumps(row,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n')
    return h.hexdigest()


def verify(path):
    source=read_run(path.parent,path.name)
    assert source.locked and source.status=='complete' and source.audit()['status']=='verified'
    original=source.manifest
    manifest={k:original[k] for k in ('step_ms','snapshot','version','record','recording','mode')}
    manifest['formal']={'offline_verification':True}
    raw=packets(source)
    assert raw[-1]==(None,{'end':True,'error':''})
    original_commit=blocks.Writer.commit
    delays={'sdk':1.5,'diagnostics':.3}
    def delay(self,*args,**kwargs):
        if self.stream in delays:
            time.sleep(delays.pop(self.stream))
        return original_commit(self,*args,**kwargs)
    with tempfile.TemporaryDirectory(prefix='s-offline-writer-') as tmp, patch.object(blocks.Writer,'commit',delay):
        root=Path(tmp).resolve()
        diag=FormalDiagnostics(root/'test')
        for packet in raw[:1]:
            diag.append(packet[1],packet[0])
        sdk=FormalArchive(root,manifest,'test')
        for stamp,packet in raw[1:-1]:
            diag.append(packet,stamp)
        for e in source.events:
            sdk.event(e['sim_ms'],e['object_id'],e['action'],e['params'])
        for frame in source.frames():
            sdk.append(frame)
        sdk.finish({'test':True})
        diag.close('')
        run=read_run(root,'test')
        assert not delays and run.status=='complete' and run.audit()['status']=='verified'
        assert verify_queue(run.manifest)['committed']==original['frame_count']+original['event_count']
        diagnostics_proof(run,diag.writer.stats)
        assert run.events==source.events and packets(run)==raw
        frames=fingerprint(source.frames())
        assert frames==fingerprint(run.frames())
        return dict(usage='历史数据临时重写校验，不是正式采集，不计入次数。诊断接收墙钟重新取值。',
                    source=source.run_id, sdk_delay_ms=1500, diagnostics_delay_ms=300,
                    frames=original['frame_count'], diagnostics=len(raw), events=len(run.events),
                    frames_sha256=frames, event_sha256=fingerprint(run.events),
                    diagnostics_sha256=fingerprint(raw), audit=run.audit()['status'],
                    sdk_queue=run.manifest['write_queue'],diagnostics_queue=diag.writer.stats)


if __name__=='__main__':
    import sys
    print(json.dumps(verify(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
