"""Forward measured sight events and the frozen waiting policy to NAV."""
from .scenarios import header, STEP


def bind(scene,frame,case,context,ms):
    sight=scene.get('sight')
    if not sight or not sight['started']:
        return
    action=(frame['world'].get('s04') or {}).get('probe_action') or {}
    wait=case['condition']['params']['comparison']['wait_s']*1000
    if type(wait) not in (int,float) or int(wait)!=wait or not 0<wait<=3600000:
        raise ValueError('遮挡等待配置不符')
    if action and (action.get('source_ms')!=ms or not action.get('id') or
                   action.get('action') not in ('reenter','replan','pause')):
        raise ValueError('探行事件动作跨帧、缺少身份或不是场景输入')
    event='warehouse/'+context['ego']+'/'+context['task']
    scene['probe_input']=dict(header=header(context,'navigation',ms,ms//STEP+1),
       event=event,cleared=sight['blocked'] is False,wait_ms=int(wait),
       action=action.get('action',''),id=action.get('id',''))
