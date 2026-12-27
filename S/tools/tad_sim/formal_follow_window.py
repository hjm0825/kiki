"""直道跟车的观察终点。只在已核验前车从零时刻生效后使用。"""
from formal import require
from formal_follow import STEP, matches


class FollowWindow:
    def __init__(self,row):
        require(matches(row),'直道跟车范围')
        self.limit = row['params']['observe_s']*1000
        self.dispatch = None
        self.next_ms = 0

    def step(self,frame):
        t = frame['sim_ms']
        start = frame['task_start_ms']
        require(type(t) is int and t==self.next_ms,'观察窗起点、步长或已结束')
        if start is not None:
            require(type(start) in (int,float) and start==(t if self.dispatch is None else self.dispatch),
                    '派发时间不一致')
        else:
            require(self.dispatch is None,'派发回退')
        self.dispatch = int(start) if start is not None else None
        self.next_ms = None
        if frame['failed'] or frame['arrived']:
            return None  # 交由原有终止分支处理
        if t<self.limit:
            self.next_ms = t+STEP
            return None
        require(start is not None and start<t,'观察窗内没有派发后的记录')
        return dict(arrived=False,collision=frame['collision'],status='observed',reason='跟车观察期结束')
