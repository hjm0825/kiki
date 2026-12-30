"""Actual receipt identities are independent of a compiled world program."""
from copy import deepcopy
from business_map import canonical
from formal import require


EXTERNAL={
    'Q26.1':'blockage', 'Q26.2':'blockage', 'Q26.3':'route_alternative',
    'Q26.4':'route_authorization', 'Q26.5':'authorization_invalidated',
    'Q26.6':'closure_lifetime', 'Q26.7':'manual_clear', 'Q26.8':'simulation_pause',
    'Q26.9':'recovery_budget',
    'Q27.1':'localization_switch', 'Q27.2':'localization_fault',
    'Q27.3':'protection_transition','Q27.4':'perception', 'Q27.5':'stream_loss',
    'Q27.6':'module_exit','Q27.7':'takeover','Q27.8':'emergency',
    'Q27.9':'invalid_recovery','Q27.10':'compound_fault',
}


def external_ops(row):
    category,clause,p=row['category'],row['clause'],row['params']
    if clause=='Q23.8':
        return ['legacy_global']+(['traffic_permit'] if any(
            m['topic']=='/ui/traffic_state' for m in p['messages']) else [])
    if clause=='Q24.6':return ['dock_distance','dock_fault']
    if clause=='Q23.1' and p.get('event')=='始终不放行':return ['traffic_wait']
    if clause=='Q23.4' and p.get('stop_match'):return ['traffic_stop_match']
    if clause=='Q22.14':
        return (['borrowing_permission'] if p.get('borrow') else [])+['actor_drive']
    if clause=='Q22.12' and 'permission_interval_s' in p:
        return ['traffic_permit']
    if category=='S05':
        return ['traffic_permit']
    if category=='S06':
        return ['dock_distance']
    if category=='S07':
        return ['obs_check']
    if clause=='Q26.8' and not p['freeze_clock']:
        return ['business_wait']
    if clause=='Q26.9' and p['fault']!='恢复预算耗尽':
        return ['replan_fault']
    if clause=='Q27.4' and p['fault']!='感知缺帧':
        return ['planner_failure']
    if clause in EXTERNAL:
        return [EXTERNAL[clause]]
    if clause=='Q22.24':
        return ['occlusion']
    if clause=='Q22.25':
        return ['junction']
    if category=='S04' and p.get('borrow'):
        return ['overtake_permission' if p.get('overtake') else 'borrowing_permission']
    return []


class Receipts:
    def __init__(self,case):
        self.case=case
        self.records={}

    def feed(self,ms,item):
        require(type(item) is dict and {'id','op','source_ms','status','reason','evidence'}<=item.keys(),
                '真实回执字段不完整')
        require(type(ms) is int and ms>=0 and ms%50==0 and type(item['source_ms']) is int and
                item['source_ms']==ms,'回执时刻与当前实际帧不符')
        require(all(type(item[x]) is str and item[x].strip() for x in ('id','op','reason')),
                '回执身份、操作或原因缺失')
        require(item['status'] in ('applied','rejected','unconfirmed') and
                type(item['evidence']) is dict and (item['status']=='unconfirmed' or item['evidence']),
                '回执状态或操作证据无效')
        for key in ('case_id','slot','cid','rep','case_sha256'):
            if key in item:
                require(item[key]==self.case[key], '真实回执不属于本次场景 '+key)
        key=item['id']
        if key in self.records:
            require(canonical(item)==canonical(self.records[key]),'同编号回执内容冲突')
            return False
        canonical(item)  # reject NaN and non-JSON data before updating the record
        self.records[key]=deepcopy(item)
        return True

    def summary(self):
        items=list(self.records.values())
        observed={r['op'] for r in items if r['status']!='unconfirmed'}
        return dict(receipts=deepcopy(items),missing_external_ops=sorted(set(self.case['external_ops'])-observed),
                    rejected=[r['id'] for r in items if r['status']=='rejected'],
                    unconfirmed=[r['id'] for r in items if r['status']=='unconfirmed'])
