"""将门洞各条来源投影到原始录制帧。原始、接收及动作时间不互相替代。"""
from formal import require


def timeline(trace,metrics):
    p = trace['passage']
    last = p['final']['ms']
    points = {'start':0,'last':last,**trace['marks']}
    def add(name,t):
        require(name not in points or points[name]==t,'重复帧名不一致')
        points[name] = t
    for name,row in p['marks'].items():
        add(name,row['ms'])
    for name,event in trace['signals'].items():
        require(event['source_ms']<=event['ms'] and event['observed_ms']<=event['ms'],'源或接收时刻错误')
        add(name,event['ms'])
        add(name+'.source',event['source_ms'])
    for key,item in trace['objects'].items():
        if 'forwarded' in item:
            require('visible' in item and item['visible']<=item['forwarded'],'墙体未见即转发')
        for k,t in item.items():
            add('object.'+key+'.'+k,t)
    for i,stop in enumerate(p['stops']):
        require(stop['first']['ms']+1000==stop['confirmed']['ms']<=stop['last']['ms']
                and ('resumed' not in stop or stop['resumed']['ms']==stop['last']['ms']+50),'停车时序')
        for k,s in stop.items():
            add('stop.'+str(i)+'.'+k,s['ms'])
    for name,section in trace['sweep']['minimum'].items():
        add('minimum.'+name,section['ms'])
    for k,v in trace['sweep']['violations'].items():
        add('violation.'+k,v['ms'])
        if 'interval_start' in v:
            add('interval.'+k,v['interval_start'])
    for i,s in enumerate(trace['sweep']['unresolved']):
        add('unresolved.'+str(i),s['ms'])
    for k,v in metrics['values'].items():
        if v.get('ms') is not None:
            add('metric.'+k,v['ms'])
    for k,t in metrics['failures'].items():
        require(metrics['verdicts'][k]=='失败' and points.get('metric.'+k)==t,'指标失败缺定位帧')
    if 'metric.jerk' in points:
        add('jerk.previous',points['metric.jerk']-50)
    require(all(type(t) in (int,float) and 0<=t<=last and t%50==0 for t in points.values()),'时刻越界或不在录制帧')
    return {k:int(v) for k,v in points.items()}


def replay(run,mapping):
    samples = {}
    for ms in sorted(set(mapping.values())):
        data = run.at(ms,observed=True)
        require(data['status']=='ok' and not data['gaps'] and data['sample_ms']==ms,'录制回读')
        frame = data['frame']
        require(frame['sim_ms']==frame['sdk_ms']==ms and frame['world']['token']==run.run_id,'场次或时钟变化')
        samples[str(ms)] = {k:frame[k] for k in ('x','y','yaw','speed','acceleration','target_speed','collision')}
    return samples
