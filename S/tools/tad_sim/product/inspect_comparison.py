"""Click and audit the two-clock S comparison using only completed native evidence.

The first requested slot must be a positive observation. A real negative
control is selected from the same batch when available. Never open a catalog
outside the user's batch except the sealed P1 original resolved by paired.
"""
from decimal import Decimal, ROUND_HALF_UP
import base64
import hashlib
import json
import math

from P2.tests.native_review import analysis, button, q

from .author import native_select, type_value
from .contract import ensure, token
from .inspect_trace import exit_player, lanes
from .verify import append, button_or_summary, picture, product_painted, verify_index

BATCH = '#product-batch-dialog'
DIALOG = '#product-window-dialog'
SLIDER = DIALOG + ' .p2-window-steps input[type=range]'
CURVE = DIALOG + ' select[aria-label="同窗实测曲线"]'
LAYER = DIALOG + ' select[aria-label="轨迹叠加类型"]'
SOURCES = '本帧 LD / LP 原始依据'
SIDES = ('p1', 'p2')
UNITS = dict(speed='m/s', acceleration='m/s²', jerk='m/s³', clearance='m')
COLUMNS = ('x', 'y', 'yaw', 'speed', 'acceleration', 'clearance')
STEP = 50


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, allow_nan=False,
                                    sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def fixed(x, places=3):
    """Match Number.toFixed, including halfway values and negative zero."""
    if x is None:
        return '缺测'
    ensure(type(x) in (int, float) and math.isfinite(x), '观测量不是有限数')
    return str(Decimal.from_float(float(x or 0)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def signed(value):
    if value is None:
        return '缺测'
    text = fixed(value)
    if value and Decimal(text) == 0:
        # Preserve the sign of sub-milliscale changes without displaying +0.
        mantissa, exponent = format(float(value), '.2e').split('e')
        text = mantissa+'e'+str(int(exponent))
    return ('+' if value > 0 else '')+text


def stamp(t):
    ensure(type(t) in (int, float) and t >= 0 and int(t) == t, '非整数时间戳')
    return fixed(t/1000)+' s'


def slot_row(rows, slot):
    selected = [r for r in rows if r.get('slot') == slot]
    ensure(len(selected) == 1, '批次没有唯一位置 '+str(slot))
    r, = selected
    ensure(r.get('complete') is True and r.get('engineering') is False and token(r.get('run_id')) and
           not any(r.get(k) for k in ('supplement','scope_issue','condition_issue','receipt_issue')) and
           r.get('layer') in ('核心','能力缺口','扩展'), '没有可核验的正式原位 '+str(slot))
    return r


def negative_slot(rows, prior, positions):
    """Prefer a genuine missing platform observation over an absent P1 record."""
    candidates = []
    by_slot = {}
    for r in rows:
        by_slot.setdefault(r['slot'], []).append(r)
    for n, group in by_slot.items():
        if n in positions:
            continue
        try:
            slot_row(group, n)
        except ValueError:
            continue
        if n not in prior:
            candidates.append((1, n))
        elif prior[n][0]['platform'] != '通过':
            candidates.append((0, n))
    return min(candidates)[1] if candidates else None


def _gp_at(data, side, index):
    a=data['samples'][side][index]
    key=a.get('gp')
    if key is None:
        return None
    paths=data['gp_paths'][side]
    ensure(type(key) is int and 0 <= key < len(paths) and a.get('gp_issue') is None,
           side+' 的 GP 索引或缺证标记冲突')
    return paths[key]


class _AuditGP:
    """Independent raw lookup. Never trust a point or delivery time from the UI."""

    def __init__(self, run, side, data):
        self.side, self.data, self.run = side, data, run
        self.route = self.start = self.artifact = None
        self.sources = set()
        self.available = 0
        self.bundle = run.manifest['snapshot']['bundle_id']
        ensure(self.bundle == data['proof']['comparison']['scene']['bundle'], 'GP 地图与原始场景不符')
        if side == 'p2':
            path = run.path / 'route.json'
            if path.is_file() and not path.is_symlink():
                body = path.read_bytes()
                self.artifact = json.loads(body)['reply']
                self.sha = hashlib.sha256(body).hexdigest()

    def observe(self, f):
        import view_messages as wire
        t = f['sim_ms']
        if self.side == 'p1':
            nav, out = f['navigation'], f['outputs']
            key = nav['task'], out['attempt_sdk_ms']
            status=f['wire_status']
            if key != self.start:
                self.route, self.start = None, key
            if (nav['active'] is not True or key[0] != out['applied_task'] or key[1] is None
                    or wire.GP not in status['watched'] or wire.GP in status['unsupported']):
                self.route = None
                return
            rows=f.get('wire',{}).get(wire.GP,[])
            if not rows:
                return
            self.route = None
            row=rows[-1]
            gp=wire.decode(None,{wire.GP:row},t).get('gp')
            if (not gp or len(gp['points'])<2 or gp['observed'] is None
                    or not key[1] <= gp['sample'] <= gp['observed'] <= t):
                return
            self.route=dict(source=wire.GP, task=key[0], attempt_ms=key[1], sequence=gp['sequence'],
                            source_ms=gp['sample'], observed_ms=gp['observed'], committed_ms=t,
                            sha256=hashlib.sha256(base64.b64decode(row['cdr_zlib'],validate=True)).hexdigest(),
                            points=[list(x) for x in gp['points']])
            return
        self.route=None
        if not self.artifact or not self.artifact.get('route'):
            return
        r=self.artifact['route']
        h, summary=r['header'],self.artifact['summary']
        p=f['p2']
        gp=p.get('gp') or {}
        mod=p['product'].get('gp') or {}
        if (not h['stamp_ms']<=t<h['expires_ms'] or h['context']!=p['context']
                or p['map']['id']!=self.bundle or gp.get('ok') is not True or gp.get('edges')!=r['edges']
                or h['sequence']!=gp.get('route_rev') or mod.get('state')!='planned'
                or mod.get('version')!='P2.0.0' or mod.get('instance')!=self.run.run_id or
                mod.get('output')!=summary or mod.get('source_ms')!=h['stamp_ms']):
            return
        if self.start is None:
            self.start=t
        self.route=dict(source='route.json', task=h['instance'], sequence=h['sequence'],
                        source_ms=h['stamp_ms'], expires_ms=h['expires_ms'], committed_ms=self.start,
                        digest=summary['digest'], sha256=self.sha,
                        points=[[p['pose']['x'],p['pose']['y']] for p in r['samples']])

    def check(self, index):
        shown=_gp_at(self.data,self.side,index)
        a=self.data['samples'][self.side][index]
        ensure((shown is None)==(self.route is None), self.side+' GP 观测有无与原件不符')
        if shown is None:
            ensure(a.get('gp_issue'), self.side+' GP 缺证未说明原因')
            return
        ensure(shown == dict(self.route, run_id=self.run.run_id, bundle=self.bundle,
                             version=self.side.upper()+'.0.0') and shown['committed_ms']<=a['ms'],
               self.side+' GP 归档时刻、原件摘要、来源或坐标不符')
        self.sources.add(shown['sha256'])
        self.available+=1


def audit_stream(run, side, data):
    """Read every native clock and coordinate independently of the UI export."""
    clock = data['window']
    t0 = clock[side+'_start_ms']
    count = clock['samples']
    samples = data['samples'][side]
    ensure(len(samples) == count and count >= 2 and clock['duration_ms'] == STEP*(count-1)
           and run.status == 'complete' and run.manifest['step_ms'] == STEP, '窗口、采样数或录制状态不一致')
    accel = None
    plans = checked = 0
    gp = _AuditGP(run,side,data) if 'gp_paths' in data else None
    fields = {'world', 'decision', 'plan'}
    if gp and side=='p1':
        from view_messages import GP
        fields.update(('navigation','wire:'+GP))
    for f in run.frames(fields):
        if gp:
            gp.observe(f)
        if f['sim_ms'] < t0:
            continue
        a = samples[checked]
        if gp:
            gp.check(checked)
        t = t0 + checked*STEP
        ensure(t == f['sim_ms'] == f['sdk_ms'] == a['ms'] and all(a[k] == f[k] for k in COLUMNS),
               f'{side} {t} ms 车辆实测值或时钟与原件不符')
        jerk = None if accel is None else (f['acceleration']-accel)*20
        ensure(a['jerk'] == jerk, f'{side} {t} ms Jerk 不是窗内连续加速度差分')
        accel = f['acceleration']
        if side == 'p2':
            ensure(f['p2']['context']['task'] == run.run_id, 'P2 主车上下文变化')
            for key in ('ld','lp'):
                block = f['p2']['product'].get(key) or {}
                ensure(all(a[key].get(k)==block.get(k) for k in ('source_ms','state','reason')),
                       f'{t} ms 的 {key} 回执错配')
        else:
            ld = f['outputs'].get('ld') or {}
            ensure(a['ld'] == dict(state=ld.get('behavior'), source_ms=ld.get('sdk_ms'),
                                   reason=ld.get('reason'), valid=ld.get('valid'))
                   and a['lp']['state']==f.get('plan_status') and a['lp']['source_ms']==f.get('plan_ms'),
                   f'{t} ms 的 P1 决策错配')
        points = f.get('trajectory') or []
        valid = (f.get('plan_valid') is True and len(points) >= 2 and
                 type(f.get('plan_ms')) in (float,int) and 0 <= f['plan_ms'] <= t)
        pointset = a['plan']
        ensure(valid == (pointset is not None), f'{side} {t} ms 的规划可用状态不符')
        if valid:
            selected = pointset['points']
            ensure(pointset['ms'] == f['plan_ms'] and pointset['total'] == len(points)
                   and 2 <= len(selected) <= min(25, len(points)) and
                   selected[0] == points[0][:2] and selected[-1] == points[-1][:2], '轨迹端点或来源不符')
            stream = iter(points)
            ensure(all(any(p[:2] == x for p in stream) for x in selected), '展示轨迹存在非原始点或顺序不符')
            plans += 1
        checked += 1
        if checked == count:
            break
    ensure(checked == count, '完整同窗没有足够的原始帧')
    return dict(id=run.run_id, first_ms=t0, last_ms=samples[-1]['ms'], frames=checked,
                frames_with_gp=gp.available if gp else 0, gp_sources=sorted(gp.sources) if gp else [],
                frames_with_plan=plans, frames_without_plan=count-plans, samples_sha256=digest(samples))


def audit_inputs(service, row, data, prior):
    from history import read_run
    from p2_product.catalog import hash_file, secure
    from p2_product.scenarios import S

    n = row['slot']
    old, _, _, origin = prior[n]
    proof = data['proof']
    path = S/'runs'/origin['source']/'S/runs/tad-sim/runs'/old['run_id']
    ensure(token(old['run_id']) and path.resolve(strict=True).is_relative_to((S/'runs').resolve()),
           '原始 P1 目录越界')
    first = read_run(path.parent, path.name)
    second = service.catalog.get(row['run_id'])
    state = service.catalog.state
    ensure(data['p1_id'] == first.run_id == old['run_id'] and data['run_id']==second.run_id and
           data['cid']==old['cid']==row['condition_hash'] and data['repeat']==old['repeat']==row['repeat'] and
           data['slot']==old['slot']==n and data['p1_result']==old['algorithm'] and
           data['p2_result']==row['verdict'] and data['control']=='C1.0.0' and
           data['sample_ms']==STEP and data['window']['anchor']=='first_received_objects',
           '两侧原判、主车、条件或重复身份变化')
    ensure(proof['assessment']==hash_file(secure(state/'assessment.json',state)) and
           proof['freeze']==hash_file(secure(state/'freeze.json',state)) and
           proof['comparison']['p1_manifest']==origin['recording']==hash_file(secure(path/'manifest.json',path))
           and proof['comparison']['p2_manifest']==hash_file(secure(second.path/'manifest.json',second.path)),
           '观测窗与绑定原始文件不符')
    ensure(set(data.get('gp_paths', {})) == set(SIDES), '没有分别登记两侧 GP 来源')
    return {k:audit_stream(run,k,data) for k,run in zip(SIDES,(first,second))}


def open_observation(w, row):
    n = row['slot']
    w.click(q('#product-batch'))
    w.wait(q(BATCH)+'?.open')
    type_value(w, BATCH+' input[type=search]', '#'+str(n))
    group = BATCH+' > section > section > details'
    w.click(q(group+' > summary'))
    w.click(q(group+' > details > summary'))
    item = BATCH+' .p2-item[data-slot="'+str(n)+'"]'
    ensure(w.js('document.querySelectorAll("#product-batch-dialog .p2-item").length') == 1 and
           row['verdict'] in w.js(q(item+' > strong')+'.textContent'), '精确筛选后出现错位或原判变化')
    launch = q(item+' button[data-window-run="'+row['run_id']+'"]')
    w.click(launch)
    w.wait(q(DIALOG)+'?.open')
    footer = q(DIALOG+' > footer > output')
    msg = w.wait('(()=>{const s='+footer+'?.textContent;return s&&!s.startsWith("正在")&&s})()', timeout=180)
    ensure('位置 '+str(n)==w.js(q(DIALOG+' > header strong')+'.textContent.split(" · ").pop()'),
           '同窗标题位置与原位不符')
    return msg


def unavailable(w, row, data, message):
    ensure(data['status'] in ('缺证','仅列原判') and message == data['status'] and
           data['reason'] and data['reason'] == w.js(q(DIALOG+' > section > p')+'?.textContent')
           and data['run_id']==row['run_id'] and not any(k in data for k in ('metrics','samples','window'))
           and not w.js('!!'+q(DIALOG+' :is(canvas,table,input,select,button[data-window-replay])')),
           '缺证提示、原始原因或禁用状态不符')
    picture(w, 'comparison-'+str(row['slot'])+'-unavailable', slot=row['slot'], **data)
    w.click(q(DIALOG+' .p2-close'))
    w.wait('!'+q(DIALOG))
    w.click(q(BATCH+' .p2-close'))
    w.wait('!'+q(BATCH))
    ensure(not w.js('!!'+q('#t100-history')), '缺证同窗打开了未验证的联动回放')
    append(w.work, 'comparison.jsonl', dict(data, slot=row['slot'], p2_result=row['verdict'],
           native_openings=0, curves=False, deltas=False))


def check_proof(w, row, data):
    title = '来源、版本与逐项复算依据'
    key = button_or_summary(DIALOG, title)
    w.click(key)
    # Other evidence panes may stay expanded behind another tab.
    shown = json.loads(w.wait(key+'?.closest("details[open]")?.querySelector(":scope > pre")?.textContent'))
    raw = dict(P1=data['p1_id'], P2=row['run_id'], condition=row['condition_hash'],
               window=data['window'], metrics=data['metrics'], proof=data['proof'])
    ensure(shown==json.loads(json.dumps(raw, allow_nan=False)),
           '同窗明细与原始资料、控制身份或物理量复算依据不一致')
    displayed = w.js("""[...document.querySelectorAll('#product-window-dialog tr')].slice(1).map(
      tr=>({cols:[...tr.cells].map(n=>n.textContent.trim()), buttons:[...tr.querySelectorAll('button')].map(
      n=>({peak:n.dataset.peak,disabled:n.disabled,title:n.title}))}))""")
    titles = dict(clearance='最小净距', collision='碰撞次数', accel='纵向加速度绝对峰值',
                  lat_acc='横向加速度绝对峰值', jerk='Jerk 绝对峰值',
                  steer_jitter='相邻转角变化绝对峰值', curvature_change='相邻曲率变化绝对峰值')
    ensure(w.js(q(DIALOG+' tr th:nth-child(4)')+'.textContent')=='统计差 P2−P1' and
           len(displayed)==len(data['metrics'])==len(titles),'统计差表头或同窗物理指标不符')
    for k, e in zip(titles, displayed):
        metric = data['metrics'][k]
        cols = e['cols']
        ensure(cols==[titles[k]+' '+metric['unit']]+[fixed(metric[s]['value'],4) for s in SIDES]+[
               signed(metric['delta']), metric['comparison']], '物理量、统计差或数值关系不符 '+k)
        expected = [dict(peak=s+'-'+k,disabled=False,
                         title=stamp(metric[s]['ms'])+' · '+str(metric[s]['samples'])+' 个样本')
                    for s in SIDES if metric[s]['value'] is not None]
        ensure(e['buttons']==expected, '缺失峰值误导跳转或样本时刻错误 '+k)
    w.js(q(DIALOG+' table')+'.scrollIntoView({block:"center"})')
    picture(w, 'comparison-'+str(row['slot'])+'-metrics', slot=row['slot'], metrics=displayed)
    w.click(key)
    return dict(metrics=displayed, source_sha256=digest(shown))


# Only read the rendered controls and their existing image buffers. No test
# context, canvas hook, or alternate playback implementation is installed.
_PIXELS = """(bounds=>{
  const box=document.getElementById('product-window-dialog')
  const colors=[[97,183,255],[255,178,88],[209,225,250],[214,164,255]]
  const input=box.querySelector('input[type=range]')
  const near=(data,i,c)=>data[i+3]>=66 && Math.abs(data[i]-c[0])<6 &&
    Math.abs(data[i+1]-c[1])<6 && Math.abs(data[i+2]-c[2])<6
  function read(canvas,b) {
    const width=canvas.clientWidth,height=canvas.clientHeight,W=canvas.width,H=canvas.height
    if(!width||!height||!W||!H)return null
    const buf=canvas.getContext('2d').getImageData(0,0,W,H).data
    const colorsSeen=colors.map(()=>0),centers=[0,0]
    let cursor=0
    const x0=(68+(width-88)*input.valueAsNumber/Number(input.max))*W/width
    const projected=[]
    if(b){
      const s=Math.min((width-24)/b.spanX,(height-36)/b.spanY)
      for(const f of b.cars)projected.push(f&&[(width/2+(f.x-b.x)*s)*W/width,(height/2-(f.y-b.y)*s)*H/height])
    }
    for(let i=0;i<buf.length;i+=4){
      if(buf[i+3]<66)continue
      const x=i/4%W,y=Math.floor(i/4/W)
      for(let j=0;j<colors.length;j++){
        if(!near(buf,i,colors[j]))continue
        colorsSeen[j]++
        if(!b&&j===2&&Math.abs(x-x0)<3)cursor++
        if(b&&j<2&&projected[j]&&Math.hypot(x-projected[j][0],y-projected[j][1])<=6*W/width)centers[j]++
      }
    }
    return {width,height,W,H,colors:colorsSeen,centers,projected,cursor}
  }
  const grid=box.querySelector('.p2-window-grid canvas').parentElement
  const layer=box.querySelector('select[aria-label="轨迹叠加类型"]')
  const evidence=box.querySelector('.p2-window-decisions')
  return {index:input.valueAsNumber,max:Number(input.max),field:box.querySelector('select[aria-label="同窗实测曲线"]').value,
    layer:layer.value,gpBlocked:layer.querySelector('[value=gp]').disabled,
    legend:[...box.querySelectorAll('.p2-window-grid > strong')].map(n=>getComputedStyle(n,'::before').borderTopStyle),
    reading:box.querySelector('.p2-window-reading').textContent,
    decisionsOpen:evidence.open,
    decisions:[...evidence.querySelectorAll('pre')].map(n=>JSON.parse(n.textContent)),
    delta:read(box.querySelector('.p2-window-delta'),null),
    focus:box.querySelector('.p2-window-steps output').textContent,
    footer:box.querySelector('footer output').textContent,
    labels:[...box.querySelectorAll('.p2-window-grid > strong')].map(n=>n.textContent),
    modules:[...box.querySelectorAll('.p2-window-grid > div')].map(n=>[...n.children].map(p=>p.textContent)),
    stacked:grid.classList.contains('stacked'),
    maps:[...grid.querySelectorAll('canvas')].map((c,i)=>read(c,bounds[i])),
    curve:read(box.querySelector('.p2-window-curve'),null)}
})(__WINDOW_BOUNDS__)"""


def bounds_for(data, index, stacked, follow, layer='own'):
    # Expected vehicle reference-point projections use the unrounded source
    # positions and each canvas's measured layout size, not a screenshot crop.
    areas = []
    for keys in ([SIDES] if stacked else [('p1',), ('p2',)]):
        cars = [dict(x=data['samples'][s][index]['x'], y=data['samples'][s][index]['y'])
                if s in keys else None for s in SIDES]
        paths = keys if layer=='own' else SIDES
        points = ([v for v in cars if v] if follow else
                  [v for s in paths for v in data['samples'][s]] + data['obstacles'])
        if not follow and layer=='gp':
            for side in paths:
                route=_gp_at(data,side,index)
                if route:
                    points.extend(dict(x=x,y=y) for x,y in route['points'])
        left, right = min(v['x'] for v in points), max(v['x'] for v in points)
        low, high = min(v['y'] for v in points), max(v['y'] for v in points)
        areas.append(dict(x=(left+right)/2,y=(low+high)/2,spanX=right-left+(20 if follow else 8),
                          spanY=high-low+(10 if follow else 8),cars=cars))
    return areas


def check_pixels(result, stacked):
    maps = result['maps']
    ensure(result['stacked'] is stacked and len(maps)==2 and maps[0] and bool(maps[1]) is not stacked,
           '并排或叠加视口没有正确切换')
    for j,side in enumerate(SIDES):
        canvas = maps[0 if stacked else j]
        ensure(canvas['width']>=80 and canvas['height']>=80 and canvas['centers'][j]>0,
               side+' 主车投影位置缺少对应颜色像素')
    curve = result['curve']
    ensure(curve and curve['width']>=100 and curve['height']>=60 and curve['cursor']>=curve['H']//3
           and all(n>0 for n in curve['colors'][:2]), '两侧运动曲线或所选时间游标没有实际绘出')


def check_text(result, data, i, field):
    clock=data['window']
    ensure(result['index']==i and result['max']==clock['samples']-1 and result['field']==field and
           result['focus']=='+'+stamp(i*STEP), '观测窗时基或曲线选项不符')
    ensure(result['footer']==f"位置 {data['slot']} · 第 {data['repeat']} 次 · C1.0.0　｜　P2 录制 "+
           stamp(clock['p2_start_ms']+i*STEP), '控制版本或原始 P2 时间显示不一致')
    for j,side in enumerate(SIDES):
        sample = data['samples'][side][i]
        t=clock[side+'_start_ms']+i*STEP
        value = fixed(sample[field]) + ('' if sample[field] is None else ' '+UNITS[field])
        expect = side.upper()+'.0.0 · '+stamp(t)+' · '+value+'　原判 '+data[side+'_result']
        ensure(result['labels'][j]==expect, side+' 时刻、曲线值或原判不符，预期 '+expect+'，实读 '+result['labels'][j])
        lines = result['modules'][j]
        for label, line in zip(('ld','lp'), lines[:2]):
            mod = sample[label]
            src = mod.get('source_ms')
            if type(src) in (int,float) and src==int(src) and 0<=src<=t:
                expected = {'evaluated':'已评估','AVOID':'绕障','FOLLOW':'跟踪','STOP':'停车',
                            'KEEP':'保持','missing':'缺测'}.get(mod.get('state'))
                if mod.get('valid') is False:
                    expected='无效'
                elif type(mod.get('state')) is int:
                    expected=str(mod['state'])
                ensure(line.startswith(label.upper()+'　') and line.endswith(' · '+stamp(src))
                       and (expected is None or line.startswith(label.upper()+'　'+expected+' · '))
                       and (not mod.get('reason') or ' · '+mod['reason']+' · ' in line),
                       side+' 决策来源时间或原因错配 '+line)
            else:
                ensure(line==label.upper()+'　来源时间缺证', '缺失的时间被显示为真实来源')
        plan=sample['plan']
        note = '无可展示的有效规划轨迹'
        if plan:
            counts = ' · 已绘 '+str(len(plan['points']))+' / '+str(plan['total'])+' 点'
            note = '规划 '+stamp(plan['ms'])+(' · 仅叠加实驶' if result.get('layer')=='actual' else counts)
        if result.get('layer')=='gp':
            r=_gp_at(data,side,i)
            note=('GP '+('旁路' if side=='p1' else '交付')+' · 来源 '+stamp(r['source_ms'])+
                  (' · 观测 '+stamp(r['observed_ms']) if side=='p1' else '')+
                  ' · 归档 '+stamp(r['committed_ms'])+' · '+str(len(r['points']))+' 点'
                  if r else 'GP 缺证 · '+sample['gp_issue'])
        ensure(len(lines)==3 and lines[2]==note, side+' 规划样本数量、缺失标记或来源时间不符')


def check_aligned(view, data, index, field, *, layer='own', delta=False, opened=False, follow=True):
    a, b = (data['samples'][s][index] for s in SIDES)
    amount = '缺测'
    if a[field] is not None and b[field] is not None:
        amount = signed(b[field]-a[field])+' '+UNITS[field]
    elif field=='jerk' and index==0:
        amount += ' · 首帧无窗内前值'
    ensure(view['reading']=='同刻差 P2−P1　'+amount, '同刻差值、符号、单位或缺测标记有误')
    graph = view['delta']
    ensure(bool(graph) is delta and (not delta or
           (graph['colors'][3]>0 and graph['cursor']>=graph['H']//3)), '差值曲线或同刻定位光标不符')
    raw = [dict(run_id=ident,ms=f['ms'],ld=f['ld'],lp=f['lp'])
           for ident,f in ((data['p1_id'],a),(data['run_id'],b))]
    ensure(view['decisionsOpen'] is opened and view['decisions']==raw,'LD/LP 原始依据或两侧来源身份错配')
    blocked=all(_gp_at(data,side,index) is None for side in SIDES)
    ensure(view['layer']==layer and view['gpBlocked'] is blocked and view['legend']==['solid','dashed'],
           '轨迹类型、缺失 GP 或颜色图例不符')
    if layer!='own':
        ensure(not view['stacked'] and all(view['maps']), '按类型叠加应保留两幅地图')
        # In full view the foreign colour can only be the second path. A
        # missing LP must not fall back to a vehicle, an old plan or history.
        if not follow:
            for j,side in enumerate(SIDES):
                present = bool(data['samples'][side][index]['plan']) if layer=='lp' else index>0
                if layer=='gp':
                    present=_gp_at(data,side,index) is not None
                ensure(bool(view['maps'][1-j]['colors'][j])==present, side+' 在对侧地图的轨迹有无不符')


def frame(w, data, phase, index, field='speed', *, stacked=False, follow=True, save=True,
          layer='own', delta=False, opened=False):
    w.wait(q(SLIDER)+'.valueAsNumber==='+str(index))
    bounds = bounds_for(data, index, stacked, follow, layer)
    shown = w.js(_PIXELS.replace("__WINDOW_BOUNDS__", json.dumps(bounds, allow_nan=False)))
    check_text(shown,data,index,field)
    check_pixels(shown,stacked)
    check_aligned(shown,data,index,field,layer=layer,delta=delta,opened=opened,follow=follow)
    t = {k:data['samples'][k][index]['ms'] for k in SIDES}
    item = dict(slot=data['slot'],run_id=data['run_id'],p1_id=data['p1_id'],phase=phase,
                t=t,elapsed_ms=index*STEP,follow=follow,screen=shown)
    append(w.work, 'comparison-frames.jsonl', item)
    if save:
        picture(w, f"comparison-{data['slot']}-{phase}", slot=data['slot'], run_id=data['run_id'],
                frame=index, t=t, stacked=stacked, follow=follow, field=field, layer=layer, delta=delta,
                reading=shown['reading'], decisions_open=opened)


def key_at(w, key, code):
    ensure(w.js('document.activeElement==='+q(SLIDER)), '时间轴未获得输入焦点')
    for kind in ('keyDown','keyUp'):
        w.call('Input.dispatchKeyEvent',type=kind,key=key,code=key,windowsVirtualKeyCode=code)


def exercise_clock(w, data):
    end=data['window']['samples']-1
    clock=data['window']
    info=w.js(q(DIALOG+' > section > p')+'.textContent')
    ensure('、'.join(clock['objects']) in info and 'P1 '+stamp(clock['p1_start_ms']) in info and
           'P2 '+stamp(clock['p2_start_ms']) in info and '共同观察 '+stamp(clock['duration_ms']) in info
           and ' · '+str(end+1)+' 帧' in info, '缺少实收目标、原始起点、帧数或共同窗口')
    frame(w,data,'first',0)
    ensure(w.js(button(DIALOG,'上一帧')+'.disabled'), '首帧允许越界')
    native_select(w,CURVE,'jerk')
    frame(w,data,'first-jerk',0,'jerk')
    w.click(button(DIALOG,'下一帧'))
    frame(w,data,'next',1,'jerk',save=False)
    w.click(button(DIALOG,'上一帧'))
    frame(w,data,'previous',0,'jerk',save=False)
    native_select(w,CURVE,'acceleration')
    w.click(button(DIALOG,'播放'))
    w.wait(q(SLIDER)+'.valueAsNumber>0')
    w.click(button(DIALOG,'暂停'))
    pause=w.js(q(SLIDER)+'.valueAsNumber')
    ensure(0<pause<end, '未观察到共同窗口内暂停')
    frame(w,data,'pause',pause,'acceleration')
    w.click(q(DIALOG+' .p2-window-curve'))
    j=w.js(q(SLIDER)+'.valueAsNumber')
    width=w.js(q(DIALOG+' .p2-window-curve')+'.clientWidth')
    ensure(0<j<end and abs(68+j*(width-88)/end-width/2)<=2+(width-88)/end,
           '曲线点击与实际时间比例不符')
    frame(w,data,'chart',j,'acceleration',save=False)
    w.click(q(SLIDER))
    middle=w.js(q(SLIDER)+'.valueAsNumber')
    ensure(abs(middle-end/2)<=max(2,end*.01), '滑块中点与观测窗实际帧不符')
    frame(w,data,'middle',middle,'acceleration')
    key_at(w,'End',35)
    frame(w,data,'last',end,'acceleration')
    ensure(w.js(button(DIALOG,'下一帧')+'.disabled'), '末帧允许越界')
    key_at(w,'Home',36)
    frame(w,data,'home',0,'acceleration',save=False)
    return dict(first=0,next=1,paused=pause,chart=j,middle=middle,last=end)


def peak(w,data,side,name,*,delta=False):
    metric=data['metrics'][name][side]
    index=(metric['ms']-data['window'][side+'_start_ms'])//STEP
    selector=DIALOG+' button[data-peak="'+side+'-'+name+'"]'
    w.click(q(selector))
    frame(w,data,side+'-'+name,index,name,delta=delta)
    return index


def check_gp(w, data, index):
    routes=[_gp_at(data,s,index) for s in SIDES]
    if not any(routes):
        ensure(w.js(q(LAYER+' option[value=gp]')+'.disabled'), '双方缺少 GP 却可选')
        return dict(index=index,available=[],opened=False)
    layer = q(LAYER)
    before = w.js('''(()=>{const x=%s; x.focus();return [x.value,document.activeElement===x,
                        x.options[x.selectedIndex+1]?.value]})()''' % layer)
    ensure(before==['lp',True,'gp'], 'GP 选择前的图层、焦点或顺序不一致')
    for kind in ('keyDown','keyUp'):
        w.call('Input.dispatchKeyEvent',type=kind,key='ArrowDown',code='ArrowDown',windowsVirtualKeyCode=40)
    w.wait(layer+'.value==="gp"')
    w.js('new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))')
    maps = w.js('''(()=>{
      const box=document.querySelector('#product-window-dialog > section')
      const b=box.getBoundingClientRect()
      return [...box.querySelectorAll('.p2-window-grid canvas')].map(c=>{
        const r=c.getBoundingClientRect()
        return {x:r.x,y:r.y,w:r.width,h:r.height,visible:r.width>0&&r.height>0&&
          r.top>=b.top&&r.bottom<=b.bottom&&r.left>=b.left&&r.right<=b.right&&
          c===document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)}
      })
    })()''')
    ensure(len(maps)==2 and all(m['visible'] for m in maps),'切换 GP 后两侧地图未完整显示')
    frame(w,data,'overlay-gp',index,'clearance',layer='gp',follow=False)
    summary=button_or_summary(DIALOG,'本帧 GP 路线原件与时刻')
    w.click(summary)
    selector=DIALOG+' .p2-window-gp[open] pre'
    w.wait('document.querySelectorAll('+json.dumps(selector)+').length===2')
    shown=w.js('[...document.querySelectorAll('+json.dumps(selector)+')].map(n=>JSON.parse(n.textContent))')
    for j,side in enumerate(SIDES):
        f=data['samples'][side][index]
        expected=dict(run_id=data['p1_id' if side=='p1' else 'run_id'],ms=f['ms'],
                      issue=f['gp_issue'],route=routes[j])
        ensure(shown[j]==expected,side+' GP 侧栏原件、时间或缺证理由不符')
    w.js(q(DIALOG+' .p2-window-gp')+'.scrollIntoView({block:"center"})')
    picture(w, 'comparison-'+str(data['slot'])+'-gp-source', slot=data['slot'],frame=index,
            gp=[dict(sha256=r['sha256'],points=len(r['points']),committed_ms=r['committed_ms'])
                if r else None for r in routes])
    w.click(summary)
    return dict(index=index,available=[s for s,r in zip(SIDES,routes) if r],opened=True,visible_maps=maps,
                readback_sha256=digest(shown))


def overlay(w, data):
    native_select(w,CURVE,'jerk')
    native_select(w,LAYER,'lp')
    w.click(button(DIALOG,'全程视野'))
    frame(w,data,'lp-start',0,'jerk',layer='lp',follow=False)
    native_select(w,LAYER,'own')
    w.click(button(DIALOG,'跟随车辆'))
    w.click(button(DIALOG,'显示差值曲线'))
    first=peak(w,data,'p1','jerk',delta=True)
    w.click(q(DIALOG+' .p2-window-delta'))
    selected=w.js(q(SLIDER)+'.valueAsNumber')
    width=w.js(q(DIALOG+' .p2-window-delta')+'.clientWidth')
    end=data['window']['samples']-1
    ensure(0<selected<end and abs(68+selected*(width-88)/end-width/2)<=2+(width-88)/end,
           '差值曲线定位未使用共同时间轴')
    frame(w,data,'delta-click',selected,'jerk',delta=True)
    w.click(button(DIALOG,'隐藏差值曲线'))
    second=peak(w,data,'p2','jerk')
    native_select(w,CURVE,'clearance')
    chosen=peak(w,data,'p2','clearance')
    w.click(button(DIALOG,'叠加到同一坐标'))
    frame(w,data,'stack',chosen,'clearance',stacked=True)
    w.click(button(DIALOG,'全程视野'))
    frame(w,data,'overview',chosen,'clearance',stacked=True,follow=False)
    w.click(button(DIALOG,'并排查看'))
    frame(w,data,'separate',chosen,'clearance',follow=False)
    for layer in ('actual','lp'):
        native_select(w,LAYER,layer)
        frame(w,data,'overlay-'+layer,chosen,'clearance',layer=layer,follow=False)
    raw=button_or_summary(DIALOG,SOURCES)
    w.click(raw)
    w.js(q(DIALOG+' .p2-window-decisions')+'.scrollIntoView({block:"center"})')
    frame(w,data,'decisions',chosen,'clearance',layer='lp',follow=False,opened=True)
    w.click(raw)
    gp=check_gp(w,data,chosen)
    native_select(w,LAYER,'own')
    w.click(button(DIALOG,'跟随车辆'))
    frame(w,data,'restored',chosen,'clearance',save=False)
    return dict(p1_jerk=first,p2_jerk=second,p2_clearance=chosen,gp=gp)


def native_jump(w, service, row, data, index):
    ident=row['run_id']
    sample=data['samples']['p2'][index]
    t=sample['ms']
    ensure(t==data['metrics']['clearance']['p2']['ms'], '计划定位帧未绑定 P2 峰值')
    w.click(q(DIALOG+' button[data-window-replay="'+ident+'"]'))
    w.wait('!'+q(DIALOG)+' && !'+q(BATCH))
    run=service.catalog.get(ident)
    view=product_painted(w,run,t)
    ensure(view['run_id']==ident and view['t']==t, '原生跳转不是选定 P2 实录的源时刻')
    picture(w, f"comparison-{row['slot']}-native",run_id=ident,ms=t,view=view)
    observed=analysis(w,run,t)
    raw=observed['raw']
    ensure(all(raw[k]==sample[k] for k in ('x','y','speed','acceleration')) and
           (not index or math.isclose(raw['jerk'],sample['jerk'],abs_tol=1e-9)),
           'P2 运动量或车辆坐标与原生回放不符')
    current=run.at(t)['frame']
    ensure(math.isclose(current['clearance'],sample['clearance'],abs_tol=1e-7) and
           math.isclose(sample['clearance'],data['metrics']['clearance']['p2']['value'],abs_tol=1e-6),
           '原生帧净距未对应同窗的 P2 最小净距')
    track=lanes(w,run,row,t,'comparison')
    markers=verify_index(w,service,run,row,'comparison')
    exit_player(w)
    return dict(at_ms=t,frame=index,clearance_m=sample['clearance'],view=view,
                analysis=observed,lanes=track,index=markers)


def run(w, service, positions):
    ensure(not service.historical and hasattr(service.catalog,'replay_index') and not service.actions.supported
           and not service.sessions and not service.catalog.freeze.get('supplement') and positions,
           '同窗点验须有正式只读原位目录')
    width,height=(1366,800) if positions[0]==1 else (1200,720)
    w.call('Emulation.setDeviceMetricsOverride',width=width,height=height,deviceScaleFactor=1,mobile=False)
    rows=service.get('/api/p2/report',{})['runs']
    planned=list(positions)
    ensure(len(planned)==len(set(planned)), '重复点验位置')
    first=slot_row(rows,planned[0])

    def reference(r):
        return service.get('/api/p2/window', {'run_id':[r['run_id']]})

    positive=reference(first)
    ensure(positive['status']=='同窗观测', '首位必须有同窗观测原件 · '+positive.get('reason',''))
    from p2_product import paired
    prior,_=paired._inventory(paired.PROJECT)
    if not any(n not in prior or prior[n][0]['platform']!='通过' for n in planned):
        added=negative_slot(rows,prior,planned)
        if added is not None:
            planned.append(added)
    validated, blocked = [], []
    for n in planned:
        r=slot_row(rows,n)
        data=positive if n==planned[0] else reference(r)
        msg=open_observation(w,r)
        if data['status']!='同窗观测':
            unavailable(w,r,data,msg)
            blocked.append(dict(slot=n,status=data['status'],reason=data['reason']))
            print('COMPARISON_LIMIT',n,data['status'],flush=True)
            continue
        ensure('C1.0.0' in msg and w.js('!!'+q(SLIDER)),
               '同窗计算或界面加载失败 · '+str(w.js(q(DIALOG+' > section > p')+'?.textContent')))
        source=audit_inputs(service,r,data,prior)
        from .inspect_camera import exercise as exercise_cameras
        clock=exercise_clock(w,data)
        clock['cameras']=exercise_cameras(w,data)
        from .inspect_curves import exercise as exercise_curves
        clock['curves']=exercise_curves(w,data)
        from .inspect_decisions import exercise as exercise_decisions
        clock['decisions']=exercise_decisions(w,data)
        proof=check_proof(w,r,data)
        peaks=overlay(w,data)
        jump=native_jump(w,service,r,data,peaks['p2_clearance'])
        ensure(not service.sessions and not service.actions.supported, '同窗检查出现派发或操作通道')
        append(w.work,'comparison.jsonl',dict(slot=n,run_id=r['run_id'],p1_id=data['p1_id'],
               status=data['status'],source=source,window=data['window'],proof=proof,clock=clock,
               peaks=peaks,native_openings=1,native=jump,p1_result=data['p1_result'],p2_result=data['p2_result']))
        validated.append(n)
        print('COMPARISON',n,data['window']['samples'],jump['at_ms'],flush=True)
    missing=any(entry['status']=='缺证' for entry in blocked)
    return dict(observations=len(planned), requested=list(positions), slots=planned,
                matched=validated, unavailable=blocked, openings=len(validated),
                missing_evidence_test='已核对' if missing else '本批未核实真实缺证反例')
