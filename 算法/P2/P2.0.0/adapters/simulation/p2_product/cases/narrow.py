"""Q21 extra slots. Bind static geometry and measured pose triggers separately."""
import formal_s03
from formal import require
import pilot

from .extensions import yard, program


def scenario(row):
    require(row['category']=='S03' and row['params']['preset_narrow'] is False,
            '窄通道不得预先指定规划模式')
    if row['clause'] in ('Q21.6','Q21.7'):
        from .curved import scenario as curved
        return curved(row)
    if row['clause']=='Q21.8':
        from .taper import program as tapered
        spec=tapered(row)
        data=dict(draft={},barriers=[],s03_walls=spec['formal_walls']['walls'])
        return yard(),pilot.positions(row),pilot.layout(row),data,spec,[]
    if not formal_s03.matches(row):
        if row['clause'] not in ('Q21.9','Q21.11','Q21.12','Q21.15','Q21.16'):
            return None
        from .narrow_motion import inputs
        data,spec=inputs(row)
        return yard(),pilot.positions(row),pilot.layout(row),data,spec,[]
    data=formal_s03.inputs(row)
    require(data['barriers'] and all(b['at_ms']==0 and b['command']['op']=='add'
                                    for b in data['barriers']) and not data['draft'],
            '固定窄道含未绑定的移动实体或事件')
    return yard(),formal_s03.positions(row),pilot.layout(row),data,program(data),[]
