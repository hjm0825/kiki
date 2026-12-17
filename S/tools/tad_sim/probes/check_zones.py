"""Join the renderer camera samples to SDK simulation time in a desktop test copy."""
from pathlib import Path
import json
import sqlite3
import sys


def check(root):
    rows=json.loads(next((root/'desktop-verification').glob('zone-drive-*.json')).read_text())['rows']
    folder=root/'runs'/rows[0]['run']
    snap=json.loads((folder/'manifest.json').read_text())['snapshot']
    assert len(rows)==4 and rows[0]['scene']==snap['scene_id']
    assert all(len({row[k] for row in rows})==1 for k in ('run','map','scene','owned'))
    assert all(a['t']<b['t'] for a,b in zip(rows,rows[1:]))
    assert rows[-2]['height']<rows[-1]['height']
    db=sqlite3.connect((folder/'history.db').as_uri()+'?mode=ro',uri=True)
    frames=[json.loads(v) for v, in db.execute('SELECT data FROM frames ORDER BY t')]
    assert [v['sim_ms'] for v in frames]==list(range(0,int(frames[-1]['sim_ms'])+1,snap['step_ms']))
    assert frames[-1]['sim_ms']>=rows[-1]['t']
    starts={v['task_start_ms'] for v in frames if v['task_start_ms'] is not None}
    start,=starts
    assert all(v['task_start_ms']==start for v in frames if v['sim_ms']>=start)
    assert sum(r['t']>=start for r in rows)>=2
    return dict(views=rows,frames=len(frames),last_ms=frames[-1]['sim_ms'],task_start_ms=start,
                max_speed=max(v['speed'] for v in frames),map_sha256=snap['map_sha256'],
                step_ms=snap['step_ms'],scene_digest=snap['scene_digest'])


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
