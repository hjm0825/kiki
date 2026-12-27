"""从锁定原件解码指定窗口的 C1 请求、状态和实际执行回执。"""
import argparse
import json

from review_index import HERE, EVIDENCE, check, read, source_directory, sha


def decode_window(source, n, start, end):
    from history import read_run
    from pilot_readback import CMD, APPLIED, decode
    from representative_old_plan import STATUS
    ck=read(EVIDENCE/f'checkpoint-R1-{source}.json')
    rec,=[r for r in ck['records'] if r['slot']==n]
    token=rec['token']
    root=source_directory(rec['source'])/'S/runs/tad-sim/runs'
    run=read_run(root,token)
    check(n==run.manifest['campaign']['slot'] and run.locked and
          sha((root/token/'manifest.json').read_bytes())==rec['manifest_sha256'], '录制身份不符')
    frames=[]
    requests,states={},{}
    check(0<=start<end and start%50==end%50==0,'控制窗口必须对齐实际仿真步')
    for t in range(start,end+1,50):
        v=run.at(t,observed=True)
        f=v['frame']
        check(v['status']=='ok' and not v['gaps'] and v['sample_ms']==f['sim_ms']==f['sdk_ms']==t,
              '窗口内缺少原帧')
        identity=f['world']['epoch'],f['outputs']['applied_task']
        check(identity[1]==token+'/1','实收控制不属于本次任务')
        c=f['control']
        applied=[]
        for topic in (CMD,STATUS,APPLIED):
            for wire in f['wire'].get(topic,[]):
                msg=decode(wire)
                sample=dict(ms=t,observed_ms=wire['observed_sdk_ms'],ns=wire['monotonic_ns'],wire=wire['sequence'])
                if topic==STATUS:
                    state=json.loads(msg.data)
                    check((state['scene_epoch'],state['task_id'])==identity,'跟踪回执跨代次或跨任务')
                    seq=state['sequence']
                    check(seq not in states,'跟踪回执序号重复')
                    states[seq]=dict(sample,**{k:state.get(k) for k in (
                        'reason','target_speed','sim_time','odom_stamp','trajectory_stamp','received_trajectory_stamp')})
                    continue
                check((msg.scene_epoch,msg.task_id)==identity,'控制序号或代次错配')
                values={k:getattr(msg,k) for k in ('throttle','brake','steer')}
                stamp=msg.header.stamp
                check(stamp.sec*10**9+stamp.nanosec==wire['ros_ns'],'原始消息时戳错配')
                if topic==CMD:
                    check(msg.sequence not in requests,'同任务控制序号重复')
                    requests[msg.sequence]=dict(sample,**values,stamp_ms=wire['sdk_ms'])
                else:
                    check(msg.applied_frame==1+t//50 and wire['sdk_ms']==t
                          and all(c[k]==x for k,x in values.items()) and
                          (msg.source_sequence,msg.accepted,msg.reason)==(c['sequence'],c['accepted'],c['reason']),
                          '实收控制与实际施加回执不符')
                    applied.append(sample)
        receipt,=applied
        frames.append(dict(ms=t,speed=f['speed'],x=f['x'],y=f['y'],acceleration=f['acceleration'],
                           plan_valid=f['plan_valid'],plan_ms=f['plan_ms'],target_speed=f['target_speed'],
                           control=c,receipt=receipt,tracker=f['tracker_reason']))
    matched={}
    for seq in sorted(set(requests) | set(states)):
        cmd,status=requests.get(seq),states.get(seq)
        matched[str(seq)]=dict(command=cmd,tracker=status)
    return dict(source=source,slot=n,token=token,manifest=rec['manifest_sha256'],
                condition=run.manifest['campaign']['cid'],frames=frames,requests=matched)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source')
    for k in ('slot','start','end'):
        p.add_argument(k,type=int)
    args=p.parse_args()
    data=decode_window(args.source,args.slot,args.start,args.end)
    path=HERE/f'control-{args.slot}-{args.start}-{args.end}.json'
    if path.exists():
        check(read(path)==data,'控制窗口与已有证据不同')
    else:
        with path.open('x',encoding='utf-8') as out:
            json.dump(data,out,ensure_ascii=False,indent=2,allow_nan=False)
            out.write('\n')
    print(path,len(data['frames']),len(data['requests']))
