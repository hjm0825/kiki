"""Q28.5 从封存速度、控制和协调器消息复算平顺性与性能，不使用报告作输入。"""
import argparse
import json
import math
from pathlib import Path

import yaml

from first_trace import T100
from formal import BATCH, digest, require
from formal_archive import Catalog
from probes.isolated import ROOT
from release_store import digest_file


def _point(value,ms,n):
    return dict(value=value,ms=ms,samples=n)


def motion(frames,vehicle):
    """用实速差重建加速度和加加速度，以执行转角与轴距交叉核对横摆。"""
    limit=vehicle['equivalent_front_steer_limit_deg']
    wheelbase=vehicle['dimensions']['wheelbase_m']
    peaks={}
    prior=None
    jerk_pair=None
    missing={}
    def peak(key,value,latest=False):
        require(math.isfinite(value) and value>=0,'指标值 '+key)
        item=peaks.setdefault(key,_point(value,t,0))
        item['samples']+=1
        if value>item['value'] or (latest and value==item['value']):
            item.update(ms=t,value=value)
        return item['ms']==t
    for i,f in enumerate(frames):
        t=i*50
        require(f['sim_ms']==t==f['sdk_ms'],'运动帧顺序')
        control=f['control']
        speed=f['speed']
        steer=control['steer']*limit
        yaw=-speed*math.tan(math.radians(steer))/wheelbase
        acceleration=(speed-prior['speed'])/.05 if prior else 0.
        require(math.isclose(acceleration,f['acceleration'],abs_tol=1.e-10)
                and math.isclose(steer,f['outputs']['steer_deg'],abs_tol=1.e-10)
                and math.isclose(yaw,f['yaw_rate'],abs_tol=1.e-10),'实速、执行转角、加速度或横摆角速度')
        # 核实原值后沿用录制精度确定峰值帧，避免等值时浮点重算改换时刻。
        sample=dict(ms=t,speed=speed,acceleration=f['acceleration'],steer_deg=f['outputs']['steer_deg'],
                    curvature=f['yaw_rate']/speed if abs(speed)>.01 else None,
                    accepted=control['accepted'],brake=control['brake'],throttle=control['throttle'],
                    tracker=f['tracker_reason'],sequence=control['sequence'])
        peak('accel',abs(sample['acceleration']))
        peak('lat_acc',abs(speed*f['yaw_rate']))
        for name in ('cpu_pct','rss_mib'):
            val=f['resources'].get(name)
            if val is None:
                if t or name!='cpu_pct':
                    missing[name]=missing.get(name,0)+1
            else:
                peak(name,val)
        if prior:
            if peak('jerk',abs(acceleration-prior['acceleration'])*20,True):
                jerk_pair=[prior,sample]
            peak('steer_jitter',abs(sample['steer_deg']-prior['steer_deg']),True)
            if sample['curvature'] is not None and prior['curvature'] is not None:
                peak('curvature_change',abs(sample['curvature']-prior['curvature']),True)
        prior=sample
    require(jerk_pair is not None,'不足两帧，无法复核相邻差分')
    peaks.setdefault('curvature_change',_point(None,None,0))
    for key in missing:
        peaks[key]=_point(None,None,peaks.get(key,{}).get('samples',0))
    return peaks,jerk_pair


def cycles(samples,frames):
    """结束反馈不是一次新调度。末步只调度规划时，控制的分母少一。"""
    planning=[]
    control=[]
    last=(frames-1)*50
    require(len(samples)==frames and frames>=2,'诊断与运动帧数')
    for i,s in enumerate(samples):
        t=i*50
        p=s['value']['packet']
        final=t==last
        require(s['source']=='coordinator' and not s['gaps'] and
                s['sim_ms']==s['sample_ms']==p['stepMessage']['timestamp']==t
                and p['ec']==(900 if final else 0),'诊断来源、时间或终态')
        seen=set()
        for item in p['moduleStatus']:
            name=item['name'].removeprefix('Ego_001-')
            if name not in ('P1_Planning','C1_Control') or item.get('feedback'):
                continue
            is_plan=name=='P1_Planning'
            value=item['elapsedTime']
            require(name not in seen and item['ec']==int(is_plan and final)
                    and type(value) in (int,float) and math.isfinite(value) and value>=0,'调度重复、缺值或异常退出')
            seen.add(name)
            (planning if is_plan else control).append((value,t))
        require('P1_Planning' in seen and (final or 'C1_Control' in seen),'缺少调度周期')
    data={}
    for name,values in [('planning',planning),('control',control)]:
        values.sort()
        n=len(values)
        for q,label in ((95,'p95'),(99,'p99'),(100,'max')):
            value,t=values[(q*n-1)//100]
            data[name+'.'+label]=_point(value,t,n)
        data[name+'.mean']=_point(math.fsum(v for v,_ in values)/n,last,n)
    return data


def compare(metrics,recomputed):
    for name,row in recomputed.items():
        v=metrics[name]
        require(v['samples']==row['samples'] and v.get('ms')==row['ms'] and
                (v['value']==row['value'] or (v['value'] is not None and row['value'] is not None
                 and math.isclose(v['value'],row['value'],rel_tol=1e-12,abs_tol=1e-12))),
                '指标样本、时刻或原值不符 '+name)


def check(run,entry,result):
    m=run.manifest
    require(run.locked and run.status=='complete' and m['recording']=='locked' and m['mode']=='formal'
            and result['audit']=='verified' and result['executed'] and entry['result']==digest(result)
            and result['run_id']==run.run_id==m['request_id'] and m['campaign']==entry['campaign']
            and m['campaign']['batch']==BATCH and entry['slot']==m['campaign']['slot']
            and entry['manifest']==digest_file(run.path/'manifest.json')
            and m['step_ms']==50 and m['last_ms']==(m['frame_count']-1)*50,'封存记录或运行身份')
    values,pair=motion(run.frames({'motion','decision','control'}),yaml.safe_load(T100.read_bytes()))
    require(values['accel']['samples']==m['frame_count']==result['frame_count'],'实际运动帧数')
    diag=run.channel('diagnostics',0,m['last_ms'])
    require(diag['status']=='ok','诊断取样失败')
    values.update(cycles(diag['samples'],m['frame_count']))
    compare(result['metrics'],values)
    return dict(entry=entry,token=run.run_id,frames=m['frame_count'],metrics=values,
                jerk_pair=pair,visible_ms=result.get('review',{}).get('frames',{}).get('visible'),
                platform=result['platform'],algorithm=result['algorithm'])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('closed',type=Path)
    args=parser.parse_args()
    folder=args.closed.resolve(strict=True)
    require((folder/'before.json').read_bytes()==(folder/'after.json').read_bytes(),'须先退出并核对来源')
    catalog=Catalog(folder/'S/runs/tad-sim',ROOT)
    print(json.dumps([check(catalog.recorded_run(k),v,catalog.results[k])
                      for k,v in catalog.entries.items()],ensure_ascii=False,allow_nan=False))
