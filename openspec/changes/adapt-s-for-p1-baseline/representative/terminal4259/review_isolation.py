"""离线对照的只读复验。所有判据作用于独立合成进程，不接入正式评分。"""
import argparse
from collections import Counter
import json
from pathlib import Path
from hashlib import sha256
from statistics import mean
from monitor_probe import E, W, EXECUTOR, check
from terminal4259.perf_observer import CASES, WRITER, sources
from terminal4259.terminal_cases import BASELINE, MODES, VALID, NEGATIVE, LAST, NAME
from terminal4259.verify_schedule import verify, verify_listener


def identity(report):
    check(report['synthetic'] is True and report['allow_continue'] is False and report['executor']==EXECUTOR,
          '样本来源或使用范围错误')


def performance(report, versions):
    identity(report)
    check(versions==report['versions'] and report['rejected']==0, '拒绝样本或版本变化')
    rows = report['samples']
    expected = [(n,case,v) for n,ab in ((1,('4259','candidate')),(2,('candidate','4259')))
                for case in CASES for v in ab]
    check([(r['repeat'],r['case'],r['version']) for r in rows]==expected, '交替的同工况样本不完整')
    check(len({r['pid'] for r in rows})==len(rows), '对照进程不独立')
    for r in rows:
        v, k = r['version'], r['case']
        new = v=='candidate'
        n = r['frames']
        check(n==r['sealed_frames']==41 and r['rejection'] is None and r['sha256']==versions[v]
              and not r['issues'] and not r['new_threads_after_finish']
              and r['prepared_threads']==(['Q26.8-monitor'] if new else [])
              and r['rmw']=='rmw_fastrtps_cpp', f'{k} 帧或线程、环境、数据异常')
        seq = r['sequence']
        check(seq['sent']==dict(empty=0,steady=40,freeze22=44,mixed=42,stress=408)[k]
              and seq['inside']+len(seq['outside'])+len(seq['crossing'])==seq['sent']
              and (not seq['sent'] or r['publishers']['ok'] is True), f'{k} 发送或端点不符')
        if new or k!='stress':
            check(seq['exact'] and seq['received']==seq['inside']==seq['sent']
                  and not any(seq[q] for q in ('outside','crossing','missing','duplicate','unexpected','unknown','inversions')),
                  f'{k} 时序未闭合 {seq}')
        if k=='freeze22':
            check(r['hold_ns']>=2*10**9 and r['held_sends']==40 and r['backlog_sends']==4
                  and r['held_takes']==0, '冻结保持期间的实际发送、取数不符')
        if k in ('mixed','stress'):
            side = r['side']
            check(not side['during_terminal'] and side['exactly_once'] and side['original_count']==3*n
                  and side['counts']==dict(task=n+1,subscription=n+1,guard=n+1)
                  and sorted(side['after_cut'])==[['guard',1],['subscription',-1],['task',-1]],
                  '其他回调被提前执行、遗漏或重复')
        resource = r['resources']
        check(resource['cpu_pct']['n']==n-1 and resource['rss_mib']['n']==n
              and 0<resource['cpu_pct']['maximum']<=100 and 0<resource['rss_mib']['maximum']<=512,
              '离线 CPU 或内存样本超过正式数值上限')
        h = r['handoff']
        if new:
            check(h['start_ns']<h['first_wait_ns']<h['first_wait_return_ns']<h['cut_ns']
                  ==r['last_stamp_ns']<h['returned_ns'] and h['rounds']>0
                  and h['sequences']==[x['seq'] for x in r['terminal'] if x['phase']=='post'],
                  '末帧交接凭证错配')
            for e in r['terminal']:
                if e['phase']=='post':
                    check(h['first_wait_return_ns'] < e['take_mono'] <= e['wire'] < e['wire_end']
                          < e['graph_end'] < e['callback_end'] < h['cut_ns'], '回调计算跨界或次序不符')
                else:
                    check(e['wire']<h['start_ns'] and e['callback_end'] is e['wire_end'] is e['graph_end'] is None,
                          '末步 pre 与 post 交接混用')
        else:
            check(h is None, '旧版不能有新交接')
    output = {}
    for v in versions:
        group = [r for r in rows if r['version']==v]
        output[v] = dict(samples=len(group), exact=sum(r['sequence']['exact'] for r in group),
            cpu_peak=max(r['resources']['cpu_pct']['maximum'] for r in group),
            rss_peak_mib=max(r['resources']['rss_mib']['maximum'] for r in group),
            last_cpu_mean=mean(r['resources']['last_cpu_pct'] for r in group),
            last_cpu_peak=max(r['resources']['last_cpu_pct'] for r in group),
            details=[dict(trial=r['repeat'],case=r['case'],inside=r['sequence']['inside'],
                outside=len(r['sequence']['outside']),crossing=len(r['sequence']['crossing']),
                seen=r['sequence']['received'],missing=r['sequence']['missing'],
                prepare_close_us=r['last_two_steps'][-2][-1],
                terminal_post_us=r['last_two_steps'][-1][2],
                terminal_close_us=r['last_two_steps'][-1][-1],
                terminal_cpu=r['resources']['last_cpu_pct'],
                terminal_rss_mib=r['resources']['last_rss_mib']) for r in group])
    return output


def windows(report, versions):
    identity(report)
    rows = report['packets']
    check([(r['mode'],r['version']) for r in rows] ==
          [(m,v) for m in MODES for v in (('4259','candidate') if m in BASELINE else ('candidate',))],
          '控制组、正例或反例缺失')
    summary = []
    for r in rows:
        mode = r['mode']
        check(r['sha256']==versions[r['version']] and r['ordinary']==['pending','guard','task']
              and all(e[1]<=e[4] and e[2]<=e[3] for e in r['emitted']), '版本、普通回调或时钟异常')
        lo = [e[0] for e in r['emitted'] if e[4]<r['cut']]
        hi = [e[0] for e in r['emitted'] if e[1]>=r['cut']]
        check(lo==r['before_cut'] and hi==r['after_cut']
              and len(lo)+len(hi)==len(r['emitted']), '独立发布区间与末帧相交')
        check(hi=={'notification':['E','W'],'after':['W']}.get(mode,[]), '预期与实际的迟到不同')
        if mode in ('notification','graph_cross'):
            check(r['decision']=='跨界阻断' and not r['archived'] and '跨过原截止' in r['error']
                  and str(r['cut']) in r['error'] and 'cdr_zlib' in r['error'], '跨界原件不完整或被归档')
            evidence = json.loads(r['error'].split('未归帧监听原件 ',1)[1])
            rec = evidence[E][0]
            q = rec['q26_observer']
            check(q['callback_end_ns']>=r['cut'] and (q['take_mono_ns']>=r['cut'])==(mode=='notification'),
                  '截止反例与实际时间不符')
        else:
            p = r['packet']
            expected = list('EW'*(2 if mode=='adjacent' else int(mode!='empty')))
            check(r['archived'] and p['monotonic_ns']==r['cut'] and r['expected']==expected,'原截止或预期错配')
            actual = sorted((x['sequence'],k,x['q26_observer']) for k in (E,W) for x in p['wire'].get(k,()))
            check(['E' if k==E else 'W' for _,k,_ in actual]==r['observed'], '实际序号错配')
            for _,k,q in actual:
                check(sum(NAME[c]==k and x<=q['source_timestamp_ns']<=y and b<r['cut']
                          for c,a,x,y,b in r['emitted'])==1, '发布窗口没有唯一对应')
            if r['version']=='4259':
                check(r['observed']!=expected and lo==expected and r['decision']=='旧版缺口','旧版缺口未复现')
            else:
                try:
                    audited = verify(p,r['cut'],before_sequence=0,previous_stamp=r['previous'],
                                     frame_ms=LAST,expected_topics=expected,writer_name=WRITER)
                    binding = verify_listener(audited,p['wait_terminal_listener'])
                except ValueError as error:
                    check(mode in NEGATIVE and r['decision']=='独立拒绝' and str(error)==r['error'],
                          f'{mode} 误拒或拒绝原因变化 {error}')
                else:
                    check(mode in VALID and r['decision']=='按原序实收' and lo==expected and binding==r['handoff']
                          and json.loads(json.dumps(audited))==r['verification'], '误放行或验证回执变化')
        summary.append(dict(mode=mode,version=r['version'],result=r['decision'],in_window=lo,outside=hi,
                            observed=r.get('observed')))
    return summary


def review(directory):
    versions = {v:sources(v)[2] for v in ('4259','candidate')}
    artifact = {}
    def get(name):
        data = (directory/name).read_bytes()
        artifact[name] = sha256(data).hexdigest()
        return json.loads(data)
    perf = performance(get('performance.json'),versions)
    probes = [windows(get(f'window-{i}.json'),versions) for i in (1,2)]
    outcomes = [Counter(x['result'] for x in group) for group in probes]
    check(outcomes[0]==outcomes[1]==Counter({'旧版缺口':3,'按原序实收':6,'独立拒绝':5,'跨界阻断':2}),
          '重复实验判据不一致')
    return dict(synthetic=True,allow_continue=False,signed_off=False,
                scope='验证末步调度、原截止和两路取证。未验证整车资源、控制器时延或实采稳定性。',
                sha256=artifact,versions=versions,performance=perf,windows=probes,outcomes=outcomes)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    args = parser.parse_args()
    print(json.dumps(review(args.folder),ensure_ascii=False,allow_nan=False,indent=2))
