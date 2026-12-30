"""Native click, invalid selection retention, checked goal and archival proof."""
import hashlib
import json
import math

from P2.tests.native_review import button, q
from .author import point
from .contract import ensure, token
from .exercise import FOLLOW
from .verify import append, picture
from .world_exercise import key


def original(catalog,ident,slot,goal):
    from native_scene import loaded_inputs
    from xml.etree import ElementTree as ET
    run=catalog.get(ident)
    d=catalog.state
    root=d/'runs'/ident
    manifest=json.loads((root/'manifest.json').read_text())
    source,=(d/'sessions'/ident/'input/scene').glob('*.sim')
    loaded=d/'sessions'/ident/'data/scenario/scene'/source.name
    def targets(path):
        tree=ET.parse(path)
        return [(e.tag,e.attrib) for e in tree.iter() if e.tag in ('route','InputPath')]
    original_targets=targets(source)
    case=catalog.bindings[ident].cases[slot]
    route=json.loads((root/'route.json').read_text())
    target=case['destination']['pose']
    actual=route['reply']['route']['goal']
    accepted=route['request']['request']['destination']
    snap=manifest['snapshot']
    ensure(run.status=='complete' and run.audit()['status']=='verified' and
           case['layer']=='新增' and case['supplement'].startswith('S-goal-v1-') and
           case==manifest['condition'] and target==goal and
           case['destination']['original']['pose']!=case['positions']['goal']['pose'] and
           case['destination']['bundle_id']==snap['bundle_id']==case['bundle_id'] and
           original_targets and original_targets==targets(loaded) and
           manifest['loaded_inputs']==loaded_inputs(loaded) and
           hashlib.sha256(source.read_bytes()).hexdigest()==snap['native_scene_digest'] and
           route['reply']['check']['ok'] and
           route['request']['request']['header']['context']['task']==ident and
           all(abs(accepted[k]-actual[k])<1.e-8 and abs(actual[k]-target[k])<1.e-8 and
               abs(actual[k]-snap['goal_pose'][j])<1.e-8 for j,k in enumerate(('x','y','yaw'))),
           '目标、场地、原生输入、GP 请求或路线回读不一致')
    last=run.at(manifest['last_ms'])['frame']
    p=last['p2']
    nav=p['decision']['permission']
    ack=p['control']['receipt']
    distance=math.hypot(last['x']-target['x'],last['y']-target['y'])
    ensure(run.outcome['arrived'] and not run.outcome['collision'] and run.outcome['measured_stop'] and
           nav['phase']=='arrived' and not nav['move'] and p['context']==ack['header']['context'] and
           ack['header']['stamp_ms']==last['sim_ms'] and ack['grant']==nav['grant'] and
           ack['accepted'] and ack['stopped'] and not last['failed'],'缺少本次到达和 C1 停稳回执')
    return dict(run_id=ident,slot=slot,state=str(d),received=target,gp=actual,source=digest_source(case),
                achieved={k:last[k] for k in ('x','y','yaw','speed','sim_ms')},
                end_error_m=distance,frames=manifest['frame_count'],outcome=run.outcome)


def digest_source(case):
    return dict(source_sha256=case['destination']['source_sha256'],case_sha256=case['case_sha256'],
                bundle_id=case['bundle_id'],native_goal=case['positions']['goal'])


def drive(w,service,slot):
    catalog=service.catalog
    ensure(slot in (1,4,271) and not catalog.preflight and not catalog.bindings and
           not catalog.process and {'check','start'}<=set(service.actions.supported),
           '只允许在新工程桌面的静态单向场地核验目标')
    w.call('Emulation.setDeviceMetricsOverride',width=1600,height=960,deviceScaleFactor=1,mobile=False)
    w.click(q('#product-config'))
    w.wait(q('#product-mission select[name=choice]')+'?.options.length===1343')
    field=q('#product-mission input[name=condition]')
    w.click(field)
    key(w,'a',65,modifiers=2)
    w.call('Input.insertText',text=str(slot))
    w.wait(q('.p2-description strong')+'?.textContent.includes("位置 '+str(slot)+' · ")')
    w.click(q('#product-mission input[name=custom]'))
    section=q('#product-mission .p2-goal-road')
    canvas=q('#product-mission .p2-goal-road canvas')
    w.wait(section+'.dataset.ready==='+json.dumps(str(slot))+' && !'+canvas+'.hidden',12)
    road=service.get('/api/p2/goal-road',dict(slot=[str(slot)]))
    start=road['origin'][0]
    length=road['limit'][0]-start
    ensure(length>30 and not catalog.process,'不具备足够直道或已经派发')
    def location(where):
        return w.js("""(()=>{const c=%s,r=c.getBoundingClientRect()
          const x=r.left+r.width*%s,y=r.top+r.height*%s
          if(document.elementFromPoint(x,y)!==c)throw Error('实际点击位置被遮挡')
          return {x,y}})()"""%(canvas,where[0],where[1]))
    scale=688/length
    center=(68+(road['left']-road['right'])*scale/2)/140
    first=location(((56+17*scale)/800,center))
    point(w,first)
    w.wait(section+'.dataset.x && '+section+'.querySelector("p").dataset.error==="false"')
    selected=float(w.js(section+'.dataset.x'))
    ensure(abs(selected-start-17.)<.25,'点击与本车道坐标不一致')
    goal=dict(x=selected,y=road['origin'][1],yaw=0.)
    picture(w,'destination-selected',goal=goal,mouse=first)
    offroad=location((.57,.08))
    point(w,offroad)
    w.wait(section+'.querySelector("p").textContent.includes("已保留上次目标")')
    ensure(float(w.js(section+'.dataset.x'))==selected and not catalog.process,
           '无效点击改变了目标或触发派发')
    picture(w,'destination-retained',goal=goal,mouse=offroad)
    check=button('#product-mission','发车检查')
    w.wait('!'+check+'.disabled')
    w.click(check)
    w.wait(q('#product-mission footer output')+'.dataset.status==="applied"',45)
    ensure(catalog.checked and catalog.checked[2]['destination']['pose']==goal and
           catalog.checked[2]['destination']['source_sha256']==road['source_sha256'] and
           not catalog.process,'发车检查未绑定选点、地图与原始位置')
    picture(w,'destination-checked',goal=goal,checked=catalog.checked[2]['goal_profile'])
    print('DESTINATION_CHECKED',slot,goal,flush=True)
    w.click(button('#product-mission','确认导航'))
    w.wait('!!'+FOLLOW+' && !'+q('#product-mission')+' && !!'+q('#t100-decision.p2'),130)
    ident=catalog.current_id
    ensure(token(ident) and list(catalog.bindings)==[ident] and
           catalog.bindings[ident].freeze['interactive'] and not catalog.bindings[ident].freeze['acceptance'],
           '实收批次不是本次工程实例')
    print('DESTINATION_LIVE',ident,catalog.state,flush=True)
    w.wait(q('#t100-decision')+'?.dataset.run==='+json.dumps(ident)+' && Number('+
           q('.native-viewports')+'?.dataset.time)>=4000',25)
    picture(w,'destination-moving',run=ident,goal=goal)
    catalog.monitor.join(180)
    ensure(not catalog.monitor.is_alive() and catalog.process.returncode==0 and not catalog.pending and
           len(catalog.bindings)==1,'存在重复、额外操作或归档未完成')
    proof=original(catalog,ident,slot,goal)
    append(w.work,'destination.jsonl',proof)
    print('DESTINATION_ARCHIVE',ident,proof['frames'],proof['end_error_m'],flush=True)
