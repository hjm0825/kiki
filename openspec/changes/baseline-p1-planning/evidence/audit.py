"""从 Git、实测和规格交叉核对。--write 更新两份 CSV，默认只校验。"""
from pathlib import Path
import csv, hashlib, io, json, re, subprocess, sys
from collections import Counter,defaultdict
E=Path(__file__).resolve().parent
C=E.parent
R=E.parents[3]
REV='81c170869044a542a3d734d70559b3d8e8f734d3'
def git(*args):
    return subprocess.check_output(['git',*args],cwd=R).decode('utf8')
def read(group,name='results'):
    return json.loads((E/group/(name+'.json')).read_bytes())
def emit(name,rows):
    buf=io.StringIO()
    csv.writer(buf,lineterminator='\n').writerows(rows)
    path=E/name
    if '--write' in sys.argv: path.write_bytes(buf.getvalue().encode('utf8'))
    assert path.read_text(encoding='utf8')==buf.getvalue(),name
assert not git('diff','--name-only',REV,'--','算法/P1')
paths=git('ls-tree','--name-only','-rz',REV,'算法/P1').strip('\0').split('\0')
actual={x.relative_to(R).as_posix() for x in (R/'算法/P1').rglob('*') if x.is_file()}
assert set(paths)==actual,set(paths)^actual
packages={x.split('/')[3] for x in paths if x.endswith('/package.xml')}
assert (len(paths),len(packages))==(533,30)
def kind(x):
    if x.endswith(('.msg','.srv','.action')):return 'interface'
    if re.search(r'/(test|tests)/|/test_[^/]*\.py$',x):return 'test'
    if x.endswith(('.cpp','.hpp','.h','.c','.cc','.py','.sh')):return 'code'
    return 'other'
assert sum(kind(x)=='interface' for x in paths)==188
meta=defaultdict(dict)
for group,count in [('gp',88),('ld',122),('diag',27)]:
    d=read(group)
    assert d['counts']==dict(passed=count,failed=0,skipped=0) and len(d['cases'])==count
    if group!='diag':assert all(c['result']=='passed' for c in d['cases'])
mb=read('mb')
assert len(mb['tests'])==25 and mb['timing_exit']==0 and mb['timeout_ms']>=499
with (E/'mb/observations.csv').open() as f: assert len(list(csv.DictReader(f)))==80
assert read('s')['original']['counts']==dict(passed=8,failed=2,skipped=1)
lp=read('lp')
assert len(lp['checks'])==99 and all(x['passed'] for x in lp['checks'])
for group in ['gp','mb','ld','lp']:
    files=read(group,'coverage')['files'] if group!='lp' else lp['cpp']['coverage']
    for path,item in files.items():
        if group=='lp':
            path,=[x for x in paths if x.endswith('/'+('local_path_planner.cpp' if path=='callbacks.inc' else path))]
        assert path in paths,path
        for val in item.values():assert 0<=val['covered']<=val['count']
        meta[path][group]=' '.join(str(item[m]['covered'])+'/'+str(item[m]['count']) for m in ['lines','functions','branches'])
rows=[['path','package','kind','sha256_worktree','execution','LLVM suite lines functions branches']]
for path in paths:
    stats=meta.get(path,{})
    hit=any(int(x.split('/')[0])>0 for x in stats.values())
    state='mapped-hit' if hit else 'mapped-zero' if stats else 'no-map'
    if path.endswith(('/move_base.cpp','/local_path_planner.cpp','/diagnostic_source.cpp')): state='slice'
    elif path.endswith('/package_gp.py'): state='python-adapted'
    package=path.split('/')[3] if path.startswith('算法/P1/src/') else '(root)'
    rows.append([path,package,kind(path),hashlib.sha256((R/path).read_bytes()).hexdigest(),state,
                 ' | '.join(k+' '+v for k,v in stats.items())])
emit('inventory.csv',rows)
summary=[['package','files','interface','test','code','other','mapped-hit','slice','python-adapted','mapped-zero','no-map']]
for name in sorted(packages|{'(root)'}):
    subset=[x for x in rows[1:] if x[1]==name]
    counts=Counter(y for x in subset for y in [x[2],x[4]])
    summary.append([name,len(subset)]+[counts[y] for y in summary[0][2:]])
emit('packages.csv',summary)
print('packages with observed logic:',[x[0] for x in summary[1:] if sum(x[6:9])])
print(dict(zip(summary[0][1:],map(sum,zip(*(x[1:] for x in summary[1:]))))))
if '--inventory-only' in sys.argv:sys.exit()
spec=(C/'specs/p1-planning-baseline/spec.md').read_text(encoding='utf8')
report=(C/'verification.md').read_text(encoding='utf8')
cases=re.findall(r'^#### Scenario: (.+)$',spec,re.M)
trace=re.findall(r'^\| S(\d\d) \| ([^|]+?) \| ([^|]+?) \| ([^|]+?) \| ([^|]+?) \|$',report,re.M)
assert len(cases)==len(trace)==25
assert [(i,name) for i,name,*_ in trace]==[(f'{i:02}',n) for i,n in enumerate(cases,1)]
for i,name,status,ref,gap in trace:
    assert status in ('通过','部分','未覆盖','环境限制','未通过')
    assert gap.strip() and ref.strip()
    for g,case in re.findall(r'\x60(gp|mb|ld|lp):([^\x60]+)\x60',ref):
        j=read(g)
        names=j['tests'] if g=='mb' else [x['name'] for x in j['checks' if g=='lp' else 'cases']]
        assert case in names,(i,case)
assert re.findall(r'^\| R([1-8]) \|',report,re.M)==list('12345678')
for link in re.findall(r'\]\(([^)]+)\)',report):
    if not link.startswith('http'):assert (C/link).exists(),link
print('scenarios:',dict(Counter(x[2] for x in trace)),'risks: 8')
