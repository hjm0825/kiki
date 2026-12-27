"""由冻结选样、103 台账与当前接入结果三方复核待接入位置。不会派车或写入判定。"""
import json
from formal import approved,require,digest
from representative import CHANGE,SOURCE,read
from representative_coverage import SELECTION
from representative_stages import inventory
from release_store import digest_file


# 每类阻断都须有独立的重新接入条件。历史局部检查不作本次实测。
RECOVERY={
    '原生跨线和借道权限须独立核实，不适用静障例外':(
        'evidence/formal/scope-approval.json',
        '同一地图核对主车方向、线型、道路连接，提取 GP 及 LP 实收的单侧跨线和借道许可。'),
    '须独立证明超车许可语义及其实际输入':(
        'evidence/formal/overtake-check-4092.json',
        '成对回读可借可超和可借禁超，证明仅变超车权时实际输入有可核实的差异。'),
    '对向参考线未获双向占道及换道连接证明':(
        'evidence/formal/opposite-check-4092.json',
        '在原生地图及规划实际接收图分别确认两条反向参考线之间的连接、占用权与返回条件。'),
    '缺叉车实际外廓、类别和消息接收依据':(
        'representative/s04/scenes.json',
        '接入有来源的叉车类别和实测外廓，核对真实实体、可见轮廓、预测及转发的类别和同一编号。'),
    '缺 P1 探行事件、已验证停车余量及对应实驶起点':(
        'representative/s04/README.md',
        '定位同一遮挡事件和实际起点，连续核对已驶距离、制动余量、到限等待与重入后的剩余额度。'),
    '缺红绿灯有效输入及对应接收回执':(
        'representative/s04/scenes.json',
        '绑定本路口信号与相位，核对由红转绿的实际接收时间、停车线和全部停因。'),
    '须复核实际路口优先级、提前减速及独立强停配置的加载来源':(
        'evidence/formal/s04-index-4092.json',
        '回读 10 m 提前减速、冲突区前 2 m 停车线、限速和本次访问强停秒数，逐次核实让行权及清空条件。'),
    '恢复预算耗尽注入及计次回读':(
        'evidence/formal/wait-branch-check-4092.json',
        '核查冻结版可重试的具体分支、上限和计次起点，保留各次同源失败、累计及耗尽升级回执。'),
    '保护区侵入和解除期间的二次侵入触发':(
        'evidence/formal/lp-risk-check-4092.json',
        '取得保护区几何与同一对象进出事件到实际风险信号的映射，核实解除期间再次侵入即中止恢复。'),
    '接管移位、重新定位与用户本次选择':(
        'evidence/formal/lp-takeover-check-4092.json',
        '在实际平台验证控制源切换、移位后的重新定位和停稳，取得本次任务的用户确认后重核执行权限。'),
}


def records(plan,intake,waiting):
    require(digest(plan)==SELECTION==intake['selection'],'冻结选样摘要不同')
    initial={v['first']:v for v in intake['records']}
    require(len(initial)==len(intake['records'])==90,'初始接入记录重复或遗漏')
    result=[]
    done=set()
    for g in plan['groups']:
        cid=g['cid']
        if cid not in waiting:
            continue
        r=waiting[cid]
        row=g['condition']
        n=r['first']
        prior=initial[n]
        require(row['category']==r['category']==prior['category'] and cid==digest(row)==prior['cid']
                and n==g['first'] and r['slots']==g['slots']==prior['slots']==list(range(n,n+3))
                and r['reasons'] and set(r['reasons'])<=set(prior['blockers']) and cid not in done,
                '阻断条件跨组、位置或初始依据不符')
        todo=[]
        for reason in r['reasons']:
            require(reason in RECOVERY,'未提供恢复办法 '+reason)
            path,test=RECOVERY[reason]
            todo.append(dict(reason=reason,reference=path,verification=test))
        for i,slot in enumerate(r['slots'],1):
            require(slot in plan['positions']['待接入'],'错列延期、原有记录或首段位置')
            result.append(dict(slot=slot,rep=i,first=n,category=r['category'],condition=row['id'],
                        clause=row['clause'],cases=row['cases'],cid=cid,params=row['params'],
                        seed=row['seed'],sensor_seed=row['sensor_seed'],trigger=row['trigger'],
                        initial_receipt=prior['receipt'],bundle=prior['bundle'],status='待接入',checks=todo))
        done.add(cid)
    require(done==waiting.keys() and len(result)==len({v['slot'] for v in result})==3*len(done),
            '阻断清单遗漏或重复')
    return result


def verify():
    folder=CHANGE/'representative'
    origin=folder/'intake.json'
    require(digest_file(origin)=='7136338c9e33f9f1643ad8a4475d6f39439aea954d8254265ca50120570ae4aa',
            '初始交接记录摘要变化')
    rows,candidates,_,_=approved(SOURCE/'S/runs/tad-sim')
    stages,waiting=inventory(rows,candidates)
    result=records(read(folder/'selection.json'),read(origin),waiting)
    files={c['reference'] for r in result for c in r['checks']}
    require(all((CHANGE/v).is_file() for v in files),'缺少引用文件')
    enabled={n for part in stages for g in part.values() for n in g['slots']}
    require(len(enabled)+len(result)==311 and enabled.isdisjoint(r['slot'] for r in result),
            '实跑候选与待接入混用')
    return result


if __name__=='__main__':
    for entry in verify():
        print(json.dumps(entry,ensure_ascii=False,allow_nan=False,separators=(',',':')))
