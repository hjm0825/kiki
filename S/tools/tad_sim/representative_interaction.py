"""重放 S04 的实速、间距、跟随目标和停驶循环。规划目标与实际运动分开。"""
from math import isfinite,hypot
from types import SimpleNamespace

from adapter.editable_world import box,ego_box
from formal import digest,require
from formal_follow_motion import describe
from formal_curve_follow import Route
from representative_s04 import roads


class Interaction:
    def __init__(self,row,shape,thresholds):
        self.row,self.shape,self.axis=row,shape,roads.axis(row)
        self.thresholds=thresholds
        self.series=[]
        self.route=Route(row['params']['radius_m'],-1) if row['clause']=='Q22.7' else None

    def step(self,f):
        t=f['sim_ms']
        require(t==50*len(self.series),'交互帧序错误')
        ego=self.axis.local(SimpleNamespace(**{k:f[k] for k in ('x','y','yaw','speed')}))
        front=f['objects'][0]
        local=self.axis.local(SimpleNamespace(**front))
        actor=box(dict(front,x=local.x,y=local.y,yaw=local.yaw))
        ego_poly=ego_box(ego,self.shape)
        head=max(x for x,y in ego_poly)
        rear=min(x for x,y in ego_poly)
        near=min(x for x,y in actor)
        far=max(x for x,y in actor)
        lateral=[y for x,y in actor]
        if self.row['clause']=='Q22.7':
            gap=f['world']['s04']['longitudinal_m']
        elif self.axis.crossing is not None:
            gap=self.axis.crossing-head
        else:
            gap=min(x for x,y in actor)-head
        valid=f['plan_valid']
        require(all(isfinite(v) for v in (gap,local.speed,ego.speed,f['acceleration'])) and
                (not valid or f['plan_ms'] is not None and 0<=f['plan_ms']<=t and
                 all(x is not None and isfinite(x) for x in (f['plan_speed'],f['target_speed']))),
                '实际间距、速度或规划帧无效')
        ratio,low,high=self.thresholds
        self.series.append(dict(ms=t,id=str(front['id']),gap=gap,x=local.x,y=local.y,
            ego_in_lane=all(-1.5<=y<=1.5 for x,y in ego_poly),kind=front['kind'],
            lateral_overlap=min(lateral)<=max(y for x,y in ego_poly) and
                            max(lateral)>=min(y for x,y in ego_poly),
            lead=local.speed,speed=ego.speed,closing=ego.speed-local.speed,accel=f['acceleration'],
            occupied=min(lateral)<=1.5 and max(lateral)>=-1.5,
            crossed=head>=near if self.axis.crossing is not None else False,
            center_crossed=head>=self.axis.crossing if self.axis.crossing is not None else False,
            in_conflict=head>=near and rear<=far,cleared=rear>far,
            front_to_near=near-head,far_to_rear=far-rear,
            threshold=min(high,max(low,ratio*ego.speed)),plan_ms=f['plan_ms'],
            target=f['target_speed'] if valid else None,speed_at_plan=f['plan_speed'] if valid else None))
        if self.route:
            s=self.route.station((ego.x,ego.y))
            path=f['world']['s04']
            require(isfinite(s) and isfinite(path['clearance_m']),'弯道进度或净距')
            self.series[-1].update(ego_station=s,lead_station=path['station_m'],
                                   clearance=path['clearance_m'])

    def finish(self,data):
        rows=self.series
        require(rows and len(rows)==data['observed_frames'] and len({v['id'] for v in rows})==1,
                '交互记录与逐帧真值数量或目标身份不一致')
        begin=int(data['dispatch_ms'])
        current=[v for v in rows if v['ms']>=begin]
        require(current,'交互窗口无派发后样本')
        k=self.row['clause']
        follow=k not in ('Q22.22','Q22.23')
        lead=rows[0]['id']
        events=[]
        last_sign=0
        def first(step,predicate):
            return next((v['ms'] for v in rows[step//50:] if predicate(v)),None)
        stops=[]
        for a,b in zip(rows,rows[1:]):
            t=b['ms']
            if a['lead']>0 and b['lead']==0:
                stops.append(dict(stop=t))
            if stops and a['lead']==0 and b['lead']>0:
                stops[-1]['resume']=t
            delta=b['lead']-a['lead']
            sign=1 if delta>1e-8 else -1 if delta<-1e-8 else 0
            if sign and sign!=last_sign:
                events.append(dict(at=t,sign=sign,from_mps=a['lead']))
            last_sign=sign
        for index,event in enumerate(events):
            t=event['at']
            until=events[index+1]['at'] if index+1<len(events) else rows[-1]['ms']+50
            event['first_same_direction_ms']=first(t,lambda v:v['ms']<until and v['accel']*event['sign']>0)
        for item in stops:
            stop=item['stop']
            confirmed=next((s for s in data['stops'] if stop<=s['confirmed_ms']<item.get('resume',float('inf'))),None)
            if confirmed:
                item['ego_confirmed']=confirmed['confirmed_ms']
                resume=first(confirmed['confirmed_ms'],lambda v:v['speed']>.05)
                if resume is not None:
                    item['ego_resume']=resume
        fields=['lead','speed','gap','target','speed_at_plan','accel']
        if follow:
            fields.append('closing')
        stats={name:describe(current,name) for name in fields}
        summary=dict(samples=len(rows),leader=lead,changes=events,stops=stops,stats=stats,
                     actual_travel_m=sum(hypot(b['x']-a['x'],b['y']-a['y']) for a,b in zip(rows,rows[1:])),
                     first_ms=begin,first_ego_cross=first(0,lambda v:v['crossed']),
                     first_conflict=first(0,lambda v:v['occupied']),series_sha256=digest(rows))
        if follow:
            summary.update(thresholds=self.thresholds,near_samples=sum(0<=v['gap']<=v['threshold'] for v in current),
                           first_near_ms=first(begin,lambda v:0<=v['gap']<=v['threshold']),
                           first_follow_ms=data['ld']['first_follow'].get(lead,{}).get('ms'),
                           note='以实测净距、车速和跟随指令分别核对。进入近距范围不等于稳定跟随。')
            spans=data['ld']['follow_transitions']
            def aggregate(group):
                if not group:
                    return dict(samples=0)
                a,b=group[0]['ms'],group[-1]['ms']
                recognised=[s for s in spans if s['ms']<=b and s['last_ms']>=a and s['target']==lead]
                metrics=['speed','lead','gap','closing','accel']
                if self.route:
                    metrics+=['clearance','ego_station','lead_station']
                return dict(first=a,last=b,samples=len(group),follow_intervals=len(recognised),
                            first_match=max(a,recognised[0]['ms']) if recognised else None,
                            last_match=min(b,recognised[-1]['last_ms']) if recognised else None,
                            gap_change_m=group[-1]['gap']-group[0]['gap'],
                            stats={k:describe(group,k) for k in metrics})
            follow_runs=[s for s in spans if s['target']==lead and s['last_ms']>=begin]
            summary['follow_windows']=[aggregate(rows[max(begin,s['ms'])//50:s['last_ms']//50+1])
                                       for s in follow_runs]
            # 末段按最后一个有实际重复回执的同目标区间报告，不自设稳定距离或波动验收门槛。
            summary['retained']=bool(spans and spans[-1]['target']==lead and spans[-1]['calls']>1
                                     and spans[-1]['last_ms']>max(begin,spans[-1]['ms']))
            summary['last_decision_age_ms']=rows[-1]['ms']-spans[-1]['last_ms'] if spans else None
            if events:
                summary['before_change']=aggregate([v for v in current if v['ms']<events[0]['at']])
            if self.route:
                summary['phases']={}
                for actor in ('ego','lead'):
                    stages={'approach':[],'bend':[],'exit':[]}
                    for v in current:
                        position=v[actor+'_station']
                        stages['approach' if position<0 else 'bend' if position<self.route.length else 'exit'].append(v)
                    summary['phases'][actor]={name:aggregate(group) for name,group in stages.items()}
        if k=='Q22.12':
            # 前车先放行时，主车可前移至本路线停车点。回显之前的起步不能代替区域授权。
            replies=[t for e in data['visits']['sends'] if e['valid'] for t in e.get('responses',())]
            summary['moving_after_echo']=first(min(replies)+50,lambda v:v['speed']>.05) if replies else None
        if k=='Q22.23':
            summary.update(first_free=first(summary['first_conflict'],lambda v:not v['occupied'])
                           if summary['first_conflict'] is not None else None,
                           crossing_occupied=first(0,lambda v:v['in_conflict'] and v['occupied']),
                           first_center_cross=first(0,lambda v:v['center_crossed']),
                           first_rear_clear=first(0,lambda v:v['cleared']),
                           first_brake=first(data['trigger_ms'],lambda v:v['accel']<0)
                           if data['trigger_ms'] is not None else None)
            for name in ('first_conflict','first_free','first_ego_cross','first_rear_clear'):
                at=summary[name]
                if at is not None:
                    summary[name+'_sample']=rows[at//50]
        if k=='Q22.22':
            summary.update(first_shift=first(0,lambda v:abs(v['y']-rows[0]['y'])>1e-8),
                           final_y=rows[-1]['y'],entered_lane=any(v['occupied'] for v in rows))
            shifted=summary['first_shift']
            summary.update(first_overlap=first(0,lambda v:v['lateral_overlap']),
                           first_out=first(summary['first_conflict'],lambda v:not v['occupied'])
                                     if summary['entered_lane'] else None,
                           first_brake=first(shifted,lambda v:v['accel']<0.) if shifted is not None else None)
            for label,t in [('shift',shifted),('conflict',summary['first_conflict']),
                            ('overlap',summary['first_overlap']),('out',summary['first_out']),
                            ('trigger',data['trigger_ms'])]:
                if t is not None:
                    summary[label+'_sample']=rows[t//50]
        if k=='Q22.14':
            summary.update(first_out=first(0,lambda v:not v['ego_in_lane']),
                           vehicle_preserved=all(v['kind']=='vehicle' for v in rows),
                           final_gap=rows[-1]['gap'])
        return summary
