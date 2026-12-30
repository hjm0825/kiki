"""Recheck a real S desktop review, then reject conflicting in-memory copies.

Only read already completed MVP archives. Never dispatch, regrade, modify a
recording or write a review receipt. These counterexamples are not real runs.
"""
import argparse
import hashlib
import re
from unittest.mock import patch

from P2.tools import assess
from P2.tools.catalog import Catalog, read, require


def verify(batch, desktop):
    def folder(name, kind):
        path = assess.S/'runs'/name
        require(re.fullmatch('p2-'+kind+'-[a-z0-9_]+', name) and
                not path.is_symlink() and path.is_dir(), '仅支持本机原始批次与回执目录名')
        return path

    state = folder(batch,'mvp')
    review = folder(desktop,'review')
    report = read(state/'assessment.json')
    catalog = Catalog(state)
    ids = {x['run_id']:x for x in report['runs'] if x['complete']}
    result = assess.playback(catalog,report,review)
    require(result['complete']==36 and result['clicks']==72 and not list(review.glob('*failed*')),
            '先完成 36 次实录与双入口原生回放')
    print('PLAYBACK',result['complete'],result['clicks'],result['proof_sha256'],result['extras'])

    read_lines = assess.lines
    checks = []

    def conflict(name, change, expected, *, full=False):
        def copies(path):
            # JSON is parsed afresh for every check. Nothing is written back.
            rows = read_lines(path)
            if path.name == name+'.jsonl':
                change(rows)
            return rows
        try:
            with patch.object(assess,'lines',copies):
                if full:
                    assess.playback(catalog,report,review)
                else:
                    assess.extra_playback(catalog,ids,review)
        except ValueError as exc:
            if expected not in str(exc):
                raise
            checks.append(name)
        else:
            raise AssertionError('冲突证据没有被拒绝 '+name+' '+expected)

    for field,value in [('verdict','错误判定'), ('enabled',False),
                        ('recording','missing'), ('reason','旧报告')]:
        conflict('playback',lambda x:x[0]['entries']['report']['shown'].update({field:value}),
                 '桌面报告',full=True)
    conflict('decisions',lambda x:x.pop(),'缺少场景')
    conflict('decisions',lambda x:x.append(x[0]),'实测场景定位')
    conflict('decisions',lambda x:x[0]['view'].update(summary='缺少当前决策'),'桌面诊断')
    conflict('decisions',lambda x:x[0]['analysis']['raw'].update(pauses=['错误暂停源']),'桌面诊断')

    points = read_lines(review/'decisions.jsonl')
    faults = [i for i,p in enumerate(points)
              if p['analysis']['raw']['c1']=='c1_lease_expired_or_withheld' and
              p['analysis']['raw']['control']['accepted'] is False]
    if faults:
        i = faults[0]
        j = i+1
        require(points[j]['run_id']==points[i]['run_id'] and
                points[j]['at_ms']==points[i]['at_ms']+50,'控制拒绝缺少相邻拍')
        conflict('decisions',lambda x:x[j]['view'].update(origin=''),'桌面诊断')
        for field,value in [('brake',.35), ('throttle',.1), ('source_ms',points[i]['at_ms']-50)]:
            conflict('decisions',lambda x:x[j]['analysis']['raw']['applied'].update({field:value}),
                     '桌面诊断')
        if '已实收 · 未启用' in points[i]['view']['summary']:
            conflict('decisions',lambda x:x[i]['view'].update(
                summary=x[i]['view']['summary'].replace('已实收','?')),'租约实收')
        if '实收间隔　缺测' in points[i]['view']['decision']:
            conflict('decisions',lambda x:x[i]['view'].update(
                decision=x[i]['view']['decision'].replace('实收间隔','?')),'租约间隔')
    if result['extras'].get('braking'):
        k = next(i for i,p in enumerate(points) if p['case_id']=='M04' and p['at_ms']==46150)
        conflict('decisions',lambda x:x[k]['analysis']['raw'].update(lp='route_follow'),'桌面诊断')
        conflict('braking',lambda x:x[0]['analysis']['raw']['applied'].update(source_ms=4900),'撤权')
        conflict('braking',lambda x:x[0]['before'].update(token='错运行'),'撤权')

    hashes = {name+'.jsonl':data['sha256'] for name,data in result['extras'].items()}
    hashes['playback.jsonl'] = result['proof_sha256']
    require(all(hashlib.sha256((review/n).read_bytes()).hexdigest()==v for n,v in hashes.items()),
            '点验原件有变化')
    print('CONFLICTS REJECTED',len(checks),'ORIGINAL FILES VERIFIED',len(hashes))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('batch')
    parser.add_argument('desktop')
    args = parser.parse_args()
    verify(args.batch,args.desktop)
