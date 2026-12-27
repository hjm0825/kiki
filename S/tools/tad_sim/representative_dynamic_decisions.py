"""以首发决策序号、原始融合日志和实收帧复核 Q22。不向 P1 发送任何输入。"""
from collections import Counter
import re

from formal import digest
from recording_storage import logs,open_log


class Observed:
    """同一决策在相邻回调重发不算两次。冲突与断号另列，不能跨缺口外推跟随。"""
    def __init__(self):
        self.rows={}
        self.previous=0
        self.duplicates=0
        self.gaps=[]

    def accept(self,t,rec,b):
        seq=b.decision_sequence
        item=dict(ms=t,wire=rec['sequence'],observed=rec['observed_sdk_ms'],valid=b.decision_valid,
                  action=b.behavior_type,stop=b.need_stop,reason=b.decision_reason,
                  target=b.target_obstacle_id,target_speed=b.target_speed,
                  trajectory=b.source_trajectory_stamp_ns)
        if seq<=0:
            return False
        if seq in self.rows:
            old=self.rows[seq]
            if seq!=self.previous or any(old[k]!=item[k] for k in item if k not in ('ms','wire','observed')):
                self.gaps.append(dict(ms=t,seq=seq,reason='同序号内容变化或倒序'))
            else:
                self.duplicates+=1
            return False
        if seq!=self.previous+1:
            self.gaps.append(dict(ms=t,seq=seq,previous=self.previous,reason='决策序号不连续'))
        self.previous=seq
        self.rows[seq]=item
        return True

    def summary(self):
        return dict(unique=len(self.rows),duplicates=self.duplicates,gaps=self.gaps,
                    sha256=digest(self.rows))


def fusion(path):
    # glog 可能跨文件滚动。只从属于同一运行的原始本地决策日志取证。
    for file in logs(path,'glog/local_decision_2*'):
        with open_log(path,file) as stream:
            for n,line in enumerate(stream,1):
                if '[动态绕障] [最终融合]' in line:
                    fields=dict(re.findall(r'(?<!\S)(dynamic_called|seq|raw_valid|raw_action|final_action|final_stop)=([^\s]+)',
                                           line.partition(' final_reason=')[0]))
                    yield dict(file=str(file.relative_to(path)),line=n,
                               reason=line.partition(' final_reason=')[2].strip(),**fields)


def release(cycles,received,snapshots,params):
    """按 P1 S16 复算 STOP 后的有效清空计数。无效和跳过不增加，新的 STOP 清零。"""
    prefix='local_decision_node/dynamic_decision.'
    required=params.get(prefix+'stop_release_confirm_cycles')
    active=params.get(prefix+'authoritative_obstacle_behavior') is True
    if not active or type(required) is not int or required<1:
        return dict(verified=False,events=[],gaps=['缺少权威模式或有效释放次数参数'])
    held=False
    anchor=None
    clear=last=0
    events=[]
    counts=Counter()
    gaps=[]
    for log in cycles:
        if log.get('dynamic_called')=='0':
            counts['skipped']+=1
            continue
        if (log.get('dynamic_called')!='1' or log.get('raw_valid') not in ('0','1')
                or not log.get('seq','').isdigit() or not log.get('final_action','').isdigit()
                or log.get('final_stop') not in ('0','1') or not log.get('reason')):
            gaps.append(dict(log=log,reason='融合日志字段不完整'))
            continue
        seq=int(log['seq'])
        if seq!=last+1:
            gaps.append(dict(seq=seq,previous=last,reason='融合序号不连续'))
        last=seq
        if log['raw_valid']=='0':
            counts['invalid']+=1
            continue
        action=log.get('raw_action')
        if action not in ('STOP','KEEP','FOLLOW','OVERTAKE'):
            gaps.append(dict(seq=seq,reason='未识别原始动态结果'))
            continue
        counts['valid']+=1
        if action=='STOP':
            stage='stop' if not held or clear else 'continued'
            held=True
            clear=0
        elif held:
            clear+=1
            held=clear<required
            stage='hold' if held else 'release'
        else:
            continue
        counts[stage]+=1
        reply=received.get(seq)
        source=snapshots.get(seq)
        holding=log['reason'].startswith('authoritative_dynamic:stop_release_hold:')
        if ((stage=='hold')!=holding or held and log['final_stop']!='1'
                or stage=='release' and log['final_stop']!='0'):
            gaps.append(dict(seq=seq,reason='清空计数与实际停车指令未吻合'))
        matched=bool(reply and source and source.get('status')=='已核对' and reply['valid']
                     and 0<=source['sample_ms']<=reply['observed']<=reply['ms']
                     and reply['action']==int(log['final_action']) and reply['stop']==(log['final_stop']=='1')
                     and reply['reason']==log['reason'])
        if not matched:
            gaps.append(dict(seq=seq,reason='原始融合、源感知与实收决策未配对'))
        event=dict(seq=seq,phase=stage,clear=clear,log=log,matched=matched,
                   source_ms=source['sample_ms'] if matched else None,receipt=reply if matched else None)
        if action=='STOP':
            # 每次有效 STOP 都会改写稳定目标，解除只能追溯到最后一次有效停车。
            anchor=dict(seq=seq,ms=reply['ms'],source_ms=source['sample_ms'],target=reply['target'],
                        in_source=reply['target'] in source['ids']) if matched else None
        else:
            event['held_by']=anchor
            if not (matched and anchor and anchor['ms']<=reply['ms'] and
                    anchor['source_ms']<=source['sample_ms'] and
                    (stage!='hold' or anchor['target']==reply['target'])):
                gaps.append(dict(seq=seq,reason='停车保持或解除与最后有效停车的目标或时序不一致'))
        if stage!='continued':
            events.append(event)
    return dict(required=required,events=events,counts=dict(counts),gaps=gaps,
                verified=bool(counts['release'] and not gaps and not held))
