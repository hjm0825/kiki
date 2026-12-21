"""通过本地编辑器服务创建可重开的 Q18 场景。重复调用仅复核，禁止覆盖已有场景。"""
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from first_cases import NAMES, BUNDLE, positions, observation, barriers, draft, require, weather


def api(route, **body):
    req=Request('http://127.0.0.1:8786/api/v2/'+route,data=json.dumps(body).encode(),
                headers={'Content-Type':'application/json'})
    try:
        with urlopen(req,timeout=90) as r:
            return json.load(r)
    except HTTPError as exc:
        raise ValueError(exc.read().decode()) from exc


def install(call=api):
    def maps(action,revision,**args):
        return call('maps',action=action,map_id='q18_v1',revision=revision,
                    request_id='q18_'+action+args.get('name','')[:3].encode().hex(),**args)

    maps('yard',0,name='Q18综合测试场',parameters={})
    version=maps('publish',1)
    require(version['bundle_id']==BUNDLE,'发布版本')
    results={}
    for case,name in NAMES.items():
        scene=maps('new_scene',2,name=name,objects=positions())
        ident=scene['scene_id']
        query=dict(scene_id=ident,ego='Ego_001')
        before=call('scenes',action='read',**query)
        if before['revision']==1:
            call('scenes',action='save',**query,request_id='q18_ego_'+case,revision=1,
                 defaults_revision=before['defaults_revision'],barriers=barriers(case),
                 changes=dict(observation=observation(),weather=dict(weather.factory(),override_file=True)))
        if case=='C' and not call('scenes',action='elements',scene_id=ident)['revision']:
            saved=call('scenes',action='save_elements',scene_id=ident,revision=0,
                       bundle=BUNDLE,draft=draft(case))
            require(not saved['issues'],str(saved['issues']))
        check=call('scenes',action='check_navigation',**query)
        require(not check['issues'],str(check['issues']))
        info=check['summary']
        require(info.get('first_case')==case and info['distance_m']==80,'任务')
        if case!='A':
            require(info['head_gap_m']==37.232 and (info['left_m'],info['right_m'])==
                    ((3.5,.5) if case=='B' else (0.,0.)),'初始净距与剩余宽度')
        results[case]=dict(scene_id=ident,revision=check['revision'],**info)
    return results


if __name__=='__main__':
    print(json.dumps(install(),ensure_ascii=False,indent=2))
