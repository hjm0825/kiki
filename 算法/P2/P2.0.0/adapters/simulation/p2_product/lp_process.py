"""Independent identity evidence for a private LP process in the isolated simulator."""
import os
from pathlib import Path

IDS={True:'919b62807d20ac6ef57ed254bd1a6087b61d41392b199a2e5577973aac8665f2',
     False:'060c28cf49424059df31a08841c64e0afd29ff9b2c8d608f623c2a056c491042'}


def identity(pid,parent):
    if type(pid) is not int or pid<=1 or pid==parent:raise ValueError('LP 子进程号无效')
    proc=Path('/proc')/str(pid)
    item=(proc/'stat').read_text()
    fields=item[item.rindex(')')+2:].split()
    if (item[item.index('(')+1:item.rindex(')')]!='p2_lp' or fields[0]=='Z'
            or int(fields[1])!=parent or not os.path.samefile(proc/'exe',Path('/proc')/str(parent)/'exe')):
        raise ValueError('LP 非本次私有计算进程或镜像不符')
    return dict(pid=pid,parent=parent,start_ticks=int(fields[19]),same_image=True)


class Proof:
    def __init__(self,case):
        from .lp_stall import matches
        self.timeout_trial=matches(case)
        self.restart=False if self.timeout_trial else case['condition']['params']['restart']
        if not self.timeout_trial and (type(self.restart) is not bool or case['cid']!=IDS[self.restart]):
            raise ValueError('LP 退出输入与冻结版本不符')
        self.exit=None
        self.last=None
        self.identity=None

    def bind(self,parent,value):
        who=identity(value['pid'],parent)
        if (not value['online'] or value['generation']!=1 or who['start_ticks']!=value['start_ticks']
            or value['parent']!=parent or value['plans']!=0):raise ValueError('LP 启动证据不符')
        if self.timeout_trial and (value['protocol']!='local-lp-deadline-v1' or
                value['timeout']['state']!='ready' or value['timeout']['start_ticks']!=who['start_ticks']):
            raise ValueError('LP 限时试验身份不符')
        self.initial=who
        self.identity=who
        self.last=value

    def check(self,parent,ms,decision):
        product=decision['product']
        item=product['lp_instance']
        if (item['slot_clock_ms']!=ms or item['parent']!=parent or
            item['task']!=decision['permission']['context']['task'] or item['commit']!=product['commit']):
            raise ValueError('LP 的任务、代次、提交点或时钟失配')
        if self.timeout_trial and (item['online'] is not True or item['generation']!=1
                or item['protocol']!='local-lp-deadline-v1'
                or item['timeout']['state'] not in ('ready','pending','discarded')
                or item['timeout']['pid']!=self.initial['pid']
                or item['timeout']['start_ticks']!=self.initial['start_ticks']):
            raise ValueError('LP 限时试验进程或状态变化')
        if item['online']:
            who=identity(item['pid'],parent)
            if who['start_ticks']!=item['start_ticks']:raise ValueError('LP 实例身份不一致')
            if who!=self.identity:
                if (self.identity is not None or self.exit is None or not self.restart or
                        ms-self.exit!=1000 or item['generation']!=2 or who['pid']==self.initial['pid']):
                    raise ValueError('未授权的 LP 重启')
                self.identity=who
            product['lp_process_observed']=who
        else:
            if self.exit is None:
                if (item['old_pid']!=self.initial['pid'] or item['exit_status']!=75 or
                        item['exit_ms']!=ms or item['old_start_ticks']!=self.initial['start_ticks']):
                    raise ValueError('未能证明本次 LP 异常退出')
                self.exit=ms
                self.identity=None
            if (Path('/proc')/str(self.initial['pid'])).exists():
                raise ValueError('原 LP 实例仍存在或进程号被复用')
            product['lp_process_observed']=dict(absent=True,prior=self.initial,checked_ms=ms)
        self.last=item
