"""内存反例不生成实机凭证或图片。实机页仅在报告、截图和关闭库一致时导出。"""
from html.parser import HTMLParser

import pytest

from desktop_index import CATEGORIES,REPORTS,group_positions,render


def fixture():
    source='test'
    rows=[]
    records=[]
    conditions={}
    data=dict(rows=rows,conditions=conditions,source=source,batch='batch',snapshot='snapshot-R1-local',
              reports={k:k+'.json' for k in REPORTS})
    proof=dict(source=source,viewer='test',batch='batch',signed_off=False,checked=records)
    for i,cat in enumerate(CATEGORIES,1):
        n=3*i-2
        token=f'{i:032x}'
        conditions[cat]=dict(category=cat,name='test',trigger='<script>bad()</script>')
        rows.append(dict(slot=n,cid=cat,rep=1,first=n,status='失败',reason='测量<0',token=token,platform='通过',
                         kind='原始',triggered=True,frames=[[150,['review.test'],0,0,.215,None,False]]))
        for action in ('formal-sample','formal-report'):
            records.append(dict(slot=n,category=cat,label='事件',action=action,ms=150,ego=1,error_m=.001,
                                triggered=True,arg=token,files={'报告.png':'x','回放.png':'x','复核.json':'x'}))
        rows.append(dict(slot=n+1,cid=cat,kind='原始',first=n,rep=2,status='不支持' if i<=7 else '待接入',reason='缺少依据'))
        rows.append(dict(slot=n+2,cid=cat,kind='原始',first=n,rep=3,status='待接入'))
        if i<=7:
            records.append(dict(slot=n+1,category=cat,label='gap',action='formal-gap',
                                files={'报告.png':'x','复核.json':'x'}))
    return data,proof


def test_desktop_index_separates_evidence():
    data,proof=fixture()
    page=render(data,proof)
    HTMLParser().feed(page)
    assert page.count('<img ')==9 and page.count('<details>')==9 and page.count('缺少依据')==7
    assert '&lt;script&gt;' in page and '<script>' not in page
    assert '实测 0.215 m/s' in page and '目标 未记录' in page and '待用户实机确认' in page
    assert '复算目标速度' in page and '不能代替控制指令' in page and 'NAV 已登记' in page
    assert '快照 snapshot-R1-local' in page and '正式基线报告与回放' in page and '全部场景' in page
    assert '实录关键帧' in page and '退出回放' in page and '回放截图' in page and '报告截图' in page
    assert '本类第 1 组（共 1 组）' in page and '位置 1 · 原始 #1' in page and f'{1:032x}' in page


def test_group_positions_follow_report_order_not_name_or_diagnostic_number():
    # 同名条件的摘要故意与首位置逆序。跨专项分组，附加位置不影响原始组号。
    conditions={cid:dict(category=cat,name='同名条件') for cid,cat in [('z','S08'),('a','S08'),('b','S09')]}
    rows=[dict(slot=n+i,cid=cid,kind='原始',first=n,rep=i+1)
          for cid,n in [('z',1),('b',4),('a',7)] for i in range(3)]
    rows.extend([dict(slot=4249,cid='z',kind='诊断'),dict(slot=4255,cid='z',kind='补测')])
    data=dict(conditions=conditions,rows=rows[::-1])
    assert group_positions(data)=={'z':(1,2),'a':(2,2),'b':(1,1)}
    with pytest.raises(ValueError,match='条件顺序'):
        group_positions(dict(data,conditions=dict(sorted(conditions.items()))))
    for change in (dict(rep=2),dict(first=7),dict(slot=2),dict(cid='a'),dict(kind='诊断')):
        with pytest.raises(ValueError):
            group_positions(dict(data,rows=[dict(rows[0],**change),*rows[1:]]))
    with pytest.raises(ValueError,match='集合'):
        group_positions(dict(data,rows=rows[3:]))


def test_same_frame_does_not_hide_permit_echo():
    from desktop_index import event_labels
    frame=[41900,['review.permit.valid','review.permit.echo']]
    point=dict(ms=41900,label='发出本次许可')
    assert event_labels('S05',frame,point)=='发出本次许可 · 收到许可回显'
    with pytest.raises(ValueError,match='关键帧'):
        event_labels('S05',frame,dict(point,label='后轴经过停车点'))
    with pytest.raises(ValueError,match='关键帧'):
        event_labels('S05',frame,dict(point,ms=41950))


def test_diagnostic_shortage_has_a_recording_but_no_invented_decision():
    data,proof=fixture()
    row=dict(slot=4249,kind='诊断',cid='S08',status='证据不足',token='bad-evidence',reason='回调缺失',
             frames=[[0,['start']],[182300,['last','wait.cut']]],
             gap=dict(target='证据复查',requirement='核实回调与原录制。'))
    data['rows'].append(row)
    with pytest.raises(ValueError,match='实录缺证'):
        render(data,proof)
    entry=dict(slot=4249,category='S08',action='formal-evidence',arg=row['token'],ms=0,
               label='查看原始录制',error_m=.001,ego=1,files={'缺证报告.png':'x','缺证回放.png':'x','复核.json':'x'},
               evidence=dict(report='能力缺口',entry='查看原始录制',reason='回调缺失',
                             follow='证据复查 · 核实回调与原录制。'))
    proof['checked'].append(entry)
    page=render(data,proof)
    assert '9 个失败回放入口、1 个实录缺证入口和 7 类不支持依据' in page
    assert '录制首帧，未给出判定时刻' in page and '回调缺失' in page
    assert '核实回调与原录制。' in page and 'review.html#slot=4249' in page
    for change in (dict(ms=182300),dict(label='回放判定帧'),dict(action='formal-report')):
        proof['checked'][-1]=dict(entry,**change)
        with pytest.raises(ValueError):
            render(data,proof)
    proof['checked'][-1:]=[entry,entry]
    with pytest.raises(ValueError,match='实录缺证'):
        render(data,proof)


def test_formal_desktop_page_requires_review_bound_to_snapshot(monkeypatch,tmp_path):
    import desktop_index as index
    from unittest.mock import Mock
    monkeypatch.setattr(index,'HERE',tmp_path)
    monkeypatch.setattr(index,'build',lambda path:dict(source='synthetic'))
    monkeypatch.setattr(index,'main_page',lambda data:'offline')
    (tmp_path/'review.html').write_text('offline')
    monkeypatch.setattr(index,'read',lambda path:dict(viewer='viewer',missing=[],actions='a',ledger='l'))
    monkeypatch.setattr(index,'tasks',lambda path,demo:({'ledger':'l'},[]))
    folder=Mock(side_effect=ValueError('缺少快照绑定'))
    monkeypatch.setattr(index,'folder',folder)
    with pytest.raises(ValueError,match='快照绑定'):
        index.validated(tmp_path/'snapshot-R1-test')
    folder.assert_called_once_with('viewer',{'ledger':'l'},'snapshot-R1-test',require_review=True)


@pytest.mark.parametrize('fault',['missing','double','signed','gap','time','error','token','same_prefix','image','url','origin'])
def test_missing_or_misaligned_evidence_blocked(fault):
    data,proof=fixture()
    first=proof['checked'][0]
    if fault=='missing':
        del proof['checked'][0]
    if fault=='double':
        first['ego']=2
    if fault=='signed':
        proof['signed_off']=True
    if fault=='gap':
        data['rows'][1]['token']='x'
    if fault=='time':
        first['ms']=49
    if fault=='error':
        first['error_m']=.02
    if fault=='token':
        first['arg']='bad'
    if fault=='same_prefix':
        first['arg']=f'{2:032x}'
    if fault=='image':
        first['files'].pop('回放.png')
    if fault=='url':
        first['files']['https://example.invalid/回放.png']=first['files'].pop('回放.png')
    if fault=='origin':
        proof['source']='other'
    with pytest.raises(ValueError):
        render(data,proof)


def test_interruption_is_explanation_only_and_each_parent_is_bound():
    from representative_interruption import ALL
    from review_index import KINDS
    data,proof=fixture()
    data['conditions']['restart']=dict(category='S09',name='链',trigger='故障')
    data['rows'].append(dict(slot=3944,cid='restart',first=3943,rep=2,kind='原始',status='未触发'))
    for inc in ALL:
        data['rows'].append(dict(slot=inc.SLOT,cid='restart',first=3943,kind=KINDS[inc.KIND],
                                 rep=inc.repetition,parent=inc.PARENT,interruption=inc.marker(),status='执行中断'))
        proof['checked'].append(dict(slot=inc.SLOT,category='S09',action='formal-interruption',ms=inc.LAST,
                                     arg=inc.TOKEN,interruption=inc.PROOF,files={'报告.png':'x','凭证.json':'x'}))
    page=render(data,proof)
    assert '9 个失败回放入口、3 份中断说明（原始 2、补测 1，仅查依据）' in page
    assert '查看本类 3 份执行中断说明' in page and '补测 #2' in page
    assert page.count('无判定帧，无完整回放')==3 and '12 个失败回放入口' not in page
    assert '实录止于 38,100 ms，缺 38,150 ms 末帧' in page
    last=data['rows'][-1]
    for fault in (dict(parent=3943),dict(kind='原始'),dict(rep=1),dict(token='pretend'),dict(frames=[[0]])):
        data['rows'][-1]=dict(last,**fault)
        with pytest.raises(ValueError):
            render(data,proof)
    data['rows'][-1]=last
    proof['checked'][-1]=proof['checked'][-2]
    with pytest.raises(ValueError,match='重复'):
        render(data,proof)
