"""Link each DDS observation to its two separate processes and SDK timer window."""
from ..catalog import read, secure, hash_file
from ..scenarios import digest
from .wall_array import FORMAT, SCHEMA_SHA256, inspect_binding, check
from .wall_prediction import enabled


def preflight(case, prefix):
    """Fail before dispatch if the selected interface prefix cannot provide S's original messages."""
    if not enabled(case):
        return
    from ..candidate import ROOT
    root = ROOT/'adapters/perception_fuse_msgs/msg'
    original = {p.stem:hash_file(p) for p in sorted(root.glob('*.msg'))}
    check(digest(original)==SCHEMA_SHA256, '工程源码未完整登记七项原始消息')
    for key, expected in original.items():
        path = prefix/'share/perception_fuse_msgs/msg'/(key+'.msg')
        check(path.is_file() and path.resolve()==path and hash_file(path)==expected,
              '仿真接口缺失或版本不符 · '+path.name)


def required(freeze, case):
    if not enabled(case):
        return False
    sources = freeze['versions']['sources']
    codes = ['adapters/simulation/p2_product/cases/'+name+'.py'
             for name in ('wall_dds','wall_array','wall_proof')]
    prefix = 'adapters/perception_fuse_msgs/msg/'
    messages = {path[len(prefix):-4]:value for path,value in sources.items()
                if path.startswith(prefix) and path.endswith('.msg')}
    flags = [k in sources for k in codes] + [bool(messages),'S/tools/tad_sim/s03_dds.py' in freeze['inputs']]
    if not any(flags):
        return False  # Historical recordings keep their original transport and result.
    check(all(flags) and digest(messages)==SCHEMA_SHA256,'候选未完整绑定原始预测接口')
    return True


def presence(binding, samples):
    moments = set()
    identities = set()
    for row in samples:
        count = row['processes'].get('s03_dds_pub',0)
        tree = row.get('wall_publishers',{})
        check(count==len(tree) and count<=1, '额外发布实例或主机进程记录缺失')
        for pid, item in tree.items():
            check(item['start_ticks']==binding['publisher']['start_ticks']
                  and item['parent_start_ticks']==binding['subscriber']['start_ticks'],
                  '主机发布进程或其 SDK 父进程代次不符')
            moments.add(row['monotonic_ns'])
            identities.add((pid,item['parent']))
    check(len(identities)==1, '主机无法核实唯一原始预测发布实例')
    return moments


def proof(freeze, run, frames, folder, members, times, resume):
    case = run.manifest['condition']
    activated = required(freeze,case)
    if not activated:
        check(not any((row.get('s03_prediction') or {}).get('format')==FORMAT for row in frames),
              '历史通道或非适用运行出现未登记的 DDS 数据')
        return {}
    execution = read(secure(run.path/'sdk-execution.json',run.path))
    life = execution['wall_dds']
    binding = life['binding']
    context = run.manifest['p2_context']
    fingerprint = inspect_binding(binding,case,context)
    path = secure(folder/'planning-deadlines.json',folder)
    steps = read(path)
    sdk = members['planning']
    token = run.run_id
    peer = binding['subscriber']
    check(context['task']==token==steps['token']==sdk['token']
          and steps['role']=='planning' and steps['pid']==peer['pid']==sdk['pid']
          and sdk['runtime_instance']==f"{token}/{peer['pid']}/{peer['start_ticks']}"
          and binding['publisher']['pid']!=members['control']['pid']
          and binding['clock']==steps['clock']['namespace']
          and isinstance(steps['steps'],list) and len(frames)==len(steps['steps'])
          ==execution['steps']==life['stop']['stopped']
          and life['exit_code']==0 and life['stop']['binding_sha256']==fingerprint
          and times['start_ns']<=life['start_ns']<life['ready_ns']<=resume['before_resume_ns']
          <=frames[0]['resources']['wall_ns']<=frames[-1]['resources']['wall_ns']
          <=life['stop']['stopped_ns']<=life['exited_ns']<=times['end_ns'],
          '发布进程生存期、Stop 回执或 SDK 绑定无效')
    last = life['ready_ns']
    peak_rss = last_cpu = max_delivery = 0
    for i,(row,step) in enumerate(zip(frames,steps['steps'],strict=True)):
        wire = row['s03_prediction']
        timer = step['timer']
        sent = wire['proof']
        check(wire['format']==FORMAT and wire['binding']==binding and sent['binding_sha256']==fingerprint
              and sent['sequence']==i+1==step['seq'] and step['sdk_ms']==row['sdk_ms']
              and step['completed'] is True and sent['cpu_ns']>last_cpu
              and last<=timer['arm_ns']<=timer['arm_done_ns']<=wire['submitted_ns']<=wire['received_ns']
              <timer['deadline_ns'] and wire['received_ns']<=row['resources']['wall_ns']
              <=timer['read_before_ns'], '实收与 SDK 身份、序号或单调时钟不符')
        last = timer['read_before_ns']
        peak_rss = max(peak_rss,sent['rss_bytes'])
        max_delivery = max(max_delivery,wire['received_ns']-wire['submitted_ns'])
        last_cpu = sent['cpu_ns']
    # Keep resource accounting separate from the existing planning-SDK metrics.
    return dict(wall_dds=dict(binding=binding,steps=len(frames),publisher_cpu_at_last_step_ns=last_cpu,
                               publisher_rss_peak_bytes=peak_rss,max_delivery_ns=max_delivery,
                               deadlines_sha256=hash_file(path),exit_code=life['exit_code']))
