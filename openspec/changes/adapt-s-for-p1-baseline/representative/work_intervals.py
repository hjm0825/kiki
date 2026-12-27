"""记录实采命令前后的本次作业安排，只读对时，不代替系统负载监测。"""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
from time import monotonic_ns, time_ns

from review_index import check, source_directory, EVIDENCE, read, digest


def stamp():
    boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    return dict(boot=boot, ns=monotonic_ns(), wall_ns=time_ns(), end_ns=monotonic_ns())


def before(args):
    ck = read(EVIDENCE/f'checkpoint-R1-{args.source}.json')
    check(ck['source']==args.source and not ck['services'] and ck['before_after_equal']
          and not ck['pending_attempts'] and args.limit>0 and args.agents>=0, '前源未关闭或登记无效')
    return dict(source=args.source, checkpoint=digest(ck), previous_records=len(ck['records']),
                previous_budget=ck['representative']['budget'], planned_limit=args.limit,
                scope='本会话在命令前登记暂停本机回归、批量核查和重回放。不代表对外部进程的监测。',
                active_local_agents_declared=args.agents, begin=stamp())


def after(args):
    end = stamp()
    src = args.source
    part = source_directory(src)
    prior = read(args.begin)
    ticket = read(part/'dispatch')
    return dict(source=src, previous=digest(prior), parent=ticket['source'], ticket=digest(ticket),
                boot=ticket['boot'], status=args.status, end=end,
                log=hashlib.sha256((part/'progress.jsonl').read_bytes()).hexdigest())


def intervals(rows, start, end):
    """仅在同一开机期比较单调时钟。含初次归档的宽区间与采样区间分列。"""
    check(start['boot']==end['boot'] and 0<start['ns']<=start['end_ns']<end['ns']<=end['end_ns'],
          '登记不在同一开机期或时钟次序有误')
    jobs = []
    floor = start['end_ns']
    for i, event in enumerate(rows):
        if event['event']!='开始':
            continue
        check(i+2<len(rows), '缺少回读或归档')
        readback, posted = rows[i+1:i+3]
        check(readback['event']=='回读' and posted['event']=='归档对账'
              and event['token']==readback['token'] and event['slot']==readback['slot']
              and floor<event['ns']<readback['ns']<posted['ns']<end['ns'],
              '正式时序与两次登记范围或发车次序冲突')
        jobs.append(dict(slot=event['slot'], token=event['token'], start=event['ns'],
                         readback=readback['ns'], initial_receipt=posted['ns']))
        floor = posted['ns']
    return jobs


def audit(args):
    from representative_budget import history
    part = source_directory(args.source)
    first, last = read(args.begin), read(args.end)
    ticket = read(part/'dispatch')
    prior = read(EVIDENCE/f"checkpoint-R1-{first['source']}.json")
    ck = read(EVIDENCE/f"checkpoint-R1-{args.source}.json")
    chain = history(part.parent/'Q28-R1-budget.jsonl', True)
    marker, = [q['data'] for q in chain if q['hash']==ticket['budget']]
    check(marker['point']=='副本前' and marker['slot']==ticket['next'] and marker['source']==prior['source']
          and marker['previous']==prior['representative']['budget'], '副本前预算与关闭点不符')
    check(first['checkpoint']==digest(prior) and first['previous_records']==len(prior['records'])
          and first['previous_budget']==prior['representative']['budget']
          and ticket['source']==ck['previous']==prior['source']==first['source']==last['parent']
          and last['previous']==digest(first) and last['source']==ticket['out']==ck['source']==part.name
          and last['ticket']==digest(ticket)==ck['representative']['ticket']
          and first['active_local_agents_declared']==last['status']==0
          and ticket['pause_after']==first['planned_limit'] and last['boot']==ticket['boot']
          and first['begin']['boot']==ticket['boot']['id'] and ck['before_after_equal']
          and not ck['services'] and not ck['pending_attempts'], '声明、票据、终态或前后来源不符')
    data = (part/'progress.jsonl').read_bytes()
    check(hashlib.sha256(data).hexdigest()==last['log'], '关闭后日志变化')
    jobs = intervals([json.loads(v) for v in data.splitlines()], first['begin'], last['end'])
    record = {(r['slot'],r['token']) for r in ck['records'] if r['source']==args.source}
    check(len(jobs)==len(record)==len(ck['records'])-len(prior['records']) and len(jobs)<=first['planned_limit']
          and {(j['slot'],j['token']) for j in jobs}==record, '实录次数或身份不符')
    return dict(scope='核实本会话两次登记包含的实际采样区间，不排除外部负载或其他并行工作。',
                source=args.source, pre=digest(first), post=digest(last), external_load_unknown=True,
                observations=jobs)


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True)
    for func in (before, after, audit):
        cli = sub.add_parser(func.__name__)
        cli.set_defaults(invoke=func)
        cli.add_argument('source')
        if func==before:
            cli.add_argument('limit', type=int)
            cli.add_argument('agents', type=int)
        else:
            cli.add_argument('begin', type=Path)
            if func==after:
                cli.add_argument('status', type=int)
            else:
                cli.add_argument('end', type=Path)
    opts = parser.parse_args()
    print(json.dumps(opts.invoke(opts), ensure_ascii=False, allow_nan=False, indent=2))
