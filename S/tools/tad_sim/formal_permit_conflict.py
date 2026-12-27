"""Q23.8 两种 PointStamped 的隔离输入。无节点、无发布，不推断回调次序。"""
import re

from adapter.traffic_permits import TOPIC,wire
from formal import require
from formal_permits import disposition

GLOBAL = '/up_control'


class Conflict:
    """利用实际区域事件的发送记录，补齐同一访问上的全局刺激。"""

    def __init__(self,row):
        require(disposition(row)=='全局与区域回调','仅限冻结 Q23.8')
        p = row['params']
        self.entry = 'entry'+p['entry']
        self.stop = p['stop_point']
        self.schedule = tuple((m['topic'],m['point_x_code'] if m['topic']==GLOBAL else
                               {'A':23,'B':24}[m['zone']]) for m in p['messages'])
        self.next_ms = self.count = 0
        self.origin = None

    def step(self,ms,permit):
        require(type(ms) is int and ms==self.next_ms,'时钟不连续')
        visit = permit['visits']['A']
        if visit['inside']:
            require(visit['visit']==1 and visit['zone']==23 and visit['entry']==self.entry and
                    visit['entry_candidates']==[self.entry] and visit['stop']==self.stop,'访问或停车点不唯一')
            if self.origin is None:
                require(visit['entered_ms']==ms,'缺少入区帧')
                self.origin = ms
            require(visit['entered_ms']==self.origin,'访问起点变化')
        else:
            require(self.origin is None,'未完成探针前离区')
        due = (self.origin is not None and self.count<len(self.schedule)
               and ms==self.origin+100*self.count)
        topic,code = self.schedule[self.count] if due else (None,None)
        sends = permit['sends']
        require(len(sends)==int(topic==TOPIC),'区域事件缺失、额外或提前发送')
        if sends:
            s = sends[0]
            require(s['sent_ms']==ms and s['target']=='A' and s['visit']==visit and s['raw']==wire(code,ms)
                    and s['seq']==1 and s['replay_seq'] is None,'错误区域报文或代次')
        self.next_ms += 50
        if due:
            self.count += 1
            return dict(index=self.count,topic=topic,ms=ms,raw=sends[0]['raw'] if sends else wire(code,ms))

    def finish(self):
        require(self.count==len(self.schedule),'计划未发完')


def callbacks(lines):
    """仅按一份 move_base 日志自身的顺序提取，不能用发送记录补回调。"""
    for n,line in enumerate(lines,1):
        if '[move_base]:' not in line:
            continue
        msg = line.split('[move_base]:',1)[1].strip()
        if msg in ('got traffic run signal','got traffic wait signal'):
            yield dict(line=n,topic=GLOBAL,run=msg=='got traffic run signal')
        elif msg.startswith('robot_area_id:'):
            match = re.fullmatch(r'robot_area_id: (\S+), msg_id: s_(\d+), traffic_wait: ([01]), traffic_run_: ([01])',msg)
            require(match is not None,'区域回调格式变化')
            area,zone,wait,run = match.groups()
            yield dict(line=n,topic=TOPIC,area=area,zone=int(zone),wait=wait=='1',run=run=='1')
        elif msg in ('instop point no traffic allow','traffic allow run'):
            yield dict(line=n,check='allow' if msg=='traffic allow run' else 'wait')
        elif msg.startswith('localcurve end.'):
            yield dict(line=n,curve_end=msg)
