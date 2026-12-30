"""Q17 read-only desktop check. Checks the original Reset and the native replay target."""
import hashlib
import json

from P2.tests.native_review import q, button
from .author import type_value, native_select
from .contract import ensure
from .inspect_trace import exit_player
from .verify import picture, product_painted

PRIMARY = '#t100-p2-dialog'
BATCH = '#product-batch-dialog'
DETAIL = '#product-module-evidence'


def _open(w, row, host):
    w.click(q('#product-batch' if host == BATCH else '#t100-p2-report'))
    w.wait(q(host)+'?.open')
    type_value(w,host+' input[type=search]','#'+str(row['slot']))
    if host == BATCH:
        native_select(w,host+' select[data-filter="ego"]',row['ego'])
        group = BATCH+' > section > section > details'
        w.click(q(group+' > summary'))
        w.click(q(group+' > details > summary'))
    target = host+' [data-module-run="'+row['run_id']+'"]'
    w.wait('!!'+q(target))
    ensure(w.js('document.querySelectorAll('+json.dumps(host+' [data-module-run]')+').length') == 1,
           '载入入口没有唯一绑定到本车实录')
    w.click(q(target))
    status = q(DETAIL+' > footer > output')
    text = w.wait('(()=>{const s='+status+'?.textContent;return s&&!s.startsWith("正在")&&s})()',timeout=120)
    ensure(w.js(q(DETAIL)+'?.dataset.moduleVerified') == row['run_id'],'实际载入缺证 · '+text)


def _raw(w, key):
    target = DETAIL+' details[data-module-raw="'+key+'"]'
    w.click(q(target+' > summary'))
    raw = json.loads(w.wait(q(target+' pre')+'?.textContent'))
    w.click(q(target+' > summary'))
    return raw


def run(w, service, positions):
    ensure(not service.historical and not service.sessions and not service.actions.supported and positions,
           '载入点验需要已结束的 P2 实录和只读工作台')
    rows = service.get('/api/p2/report',{})['runs']
    results = []
    for n in positions:
        row, = [r for r in rows if r['slot'] == n and r.get('complete')]
        ident = row['run_id']
        record = service.catalog.get(ident)
        row = dict(row,ego=record.manifest['binding']['ego'])
        _open(w,row,PRIMARY)
        picture(w,'modules-'+str(n)+'-identity')
        members = _raw(w,'members')
        proof = _raw(w,'proof')
        samples = _raw(w,'witnesses')
        state = record.path.parents[1]
        ensure(proof['campaign'] == state.name and
               proof['freeze'] == hashlib.sha256((state/'freeze.json').read_bytes()).hexdigest() and
               members == json.loads((record.path/'sdk-members.json').read_bytes()),'批次或双模块原件不符')
        for role in ('planning','control'):
            reset = (state/'sessions'/ident/(role+'-reset.json')).read_bytes()
            ensure(json.loads(reset) == members[role] and proof['resets'][role] == hashlib.sha256(reset).hexdigest()
                   and members[role]['identity'] == record.manifest['binding'][role]['identity'],
                   '出现异车或跨版本 Reset')
        params = members['control']['identity']['effective_parameters']
        edit = members['control']['identity'].get('engineering_edit')
        storage_tick = None
        if edit is not None:
            from p2_product.editor_origin import verify, verify_reset
            manifest = record.manifest
            freeze = json.loads((state/'freeze.json').read_bytes())
            original = _raw(w,'editor')
            scene = state/'sessions'/ident/'data/scenario/scene'
            sidecar, = scene.glob('*.t100.json')
            verify_reset(manifest,json.loads(sidecar.read_bytes()))
            receipt = verify(freeze,state.name,ident,manifest)
            trace = proof['tracker_readback']
            ensure(original == dict(profile=manifest['condition']['module_profile'], edit=edit,
                                    receipt=receipt,tracker=trace) and trace['frames']==manifest['frame_count']
                   and trace['controller_pid']==members['control']['pid'] and
                   trace['parameters_sha256']==edit['parameters_sha256'] and len(params)==7 and
                   proof['module_receipt']==receipt, '编辑原件、SDK 和逐拍跟踪记录不一致')
            text = w.js(q(DETAIL+' [data-tracker-run="'+ident+'"]')+'.textContent')
            ensure(text==f"C1 七项参数逐拍一致 {trace['frames']} 帧 · 接受 {trace['accepted_frames']} 帧 · "
                    f"跟踪器实际执行 {trace['tracker_frames']} 帧", '实收与执行次数混淆')
            first = trace['first_rejected']
            failure = q(DETAIL+' [data-rejected-at]')
            if first is None:
                ensure(not w.js('!!'+failure) and trace['accepted_frames']==trace['frames'],
                       '全帧实收不应出现拒绝提示')
            else:
                step = record.at(first['ms'])['frame']
                ctl = step['p2']['control']
                interval = ctl['diagnostics'].get('lease_gap_s')
                delay = '间隔缺证' if interval is None else f'续期间隔 {interval:.3f} s'
                ensure(step['sim_ms']==first['ms'] and ctl['receipt']['accepted'] is False and
                       first==dict(ms=step['sim_ms'],reason=ctl['reason'],lease_gap_s=interval) and
                       w.js(failure+'.dataset.rejectedAt')==str(first['ms']) and
                       w.js(failure+'.textContent')==f"首次拒绝 {first['ms']} ms · {delay} · {ctl['reason']}",
                       '拒绝时刻、续期间隔或原因与实收不同')
            picture(w,'modules-'+str(n)+'-editor',run_id=ident,origin=receipt,readback=trace)
            from .inspect_storage_timeline import expand
            storage_tick = expand(w,record,proof,_raw,n)
        shown = w.js('Object.fromEntries(Array.from(document.querySelectorAll("'+DETAIL+
                     ' [data-module-parameter]"), e=>[e.dataset.moduleParameter,Number(e.textContent)]))')
        ensure(params == shown,'显示的控制实载参数不同于 Reset')
        last = record.manifest['last_ms']
        ensure([s['ms'] for s in samples] == sorted({0,min(50,last),last}),'实录抽查时刻不符')
        for sample in samples:
            p = record.at(sample['ms'])['frame']['p2']
            z = p['control']['diagnostics']
            ensure(z['controller']['effective_parameters'] == params and p['planner_pid'] == sample['planner_pid']
                   and z['controller_pid'] == sample['controller_pid'] and
                   z['tracker_executed'] is sample['tracker_executed'] and p['control']['receipt'] == sample['receipt'],
                   '跟踪器执行或实际反馈与原始帧不符')
        if storage_tick is None:
            w.click(q(DETAIL+' .p2-close'))
            w.click(button(PRIMARY,'关闭'))
            w.wait('!'+q(PRIMARY)+' && !'+q(DETAIL))
        else:
            from .inspect_storage_timeline import AREA, lease_view
            storage_tick, field, focus, lease_table = storage_tick
            target = q(AREA+' [data-'+field+'-at="'+str(focus)+'"]')
            w.js(target+'.scrollIntoView({block:"center"})')
            w.click(target)
            observed = product_painted(w,record,focus)
            picture(w,'modules-'+str(n)+('-wait-frame' if field=='lease-start' else '-queue-frame'),view=observed)
            exit_player(w)
        _open(w,row,BATCH)
        ensure(_raw(w,'members') == members,'报告入口的进程身份不同')
        if edit is not None:
            ensure(_raw(w,'editor')==original and _raw(w,'proof')==proof,
                   '两个原生入口的编辑来源或回执不同')
        tick = next((s['ms'] for s in samples if s['tracker_executed']),0)
        if storage_tick is not None:
            w.click(q(AREA+' > summary'))
            tick = storage_tick
            ensure(lease_view(w,record,n,'list')==lease_table,'两入口的相邻回执和等待窗口不符')
            key = 'lease-next' if field=='lease-start' else 'storage'
            target = q(AREA+' [data-'+key+'-at="'+str(tick)+'"]')
            w.js(target+'.scrollIntoView({block:"center"})')
            w.click(target)
        else:
            w.click(q(DETAIL+' [data-module-at="'+str(tick)+'"]'))
        observed = product_painted(w,record,tick)
        picture(w,'modules-'+str(n)+'-frame',view=observed)
        exit_player(w)
        results.append(dict(slot=n,run_id=ident,ego=row['ego'],ms=tick,engineering=row['engineering'],
                            resets=proof['resets'],parameters=params))
        print('MODULE_EVIDENCE_OK',n,ident,flush=True)
    ensure(not service.sessions and not service.actions.supported,'只读点验中出现派发')
    return dict(slots=positions,results=results,openings=2*len(results))
