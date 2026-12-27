"""只用内存小样例测试整组口径。"""
import unittest
import stability_summary as report


def sample(first,results,*,selected=True,diff=False,retest=None,diag=0,pending=0):
    cid='id-'+str(first)
    base=[]
    idx=[]
    for k,status in enumerate(results):
        n=first+k
        executed=status not in ('待接入','延期','不支持','待采集')
        value=dict(algorithm=status,executed=executed) if executed or status=='不支持' else None
        row=dict(kind='原始',slot=n,status=status)
        if selected and n!=103:
            row['selection']='选样'
        if executed:
            row['token']=str(n)
        idx.append(row)
        base.append(dict(slot=n,kind='original',rep=k+1,cid=cid,result=value))
    extra=[dict(slot=10000+first*12+j,kind='diagnostic',rep=j+1,cid=cid,
                result=None if j>=diag-pending else dict(executed=True,algorithm='失败')) for j in range(diag)]
    if retest:
        extra.append(dict(slot=10000+first*12+9,kind='retest',cid=cid,result=dict(executed=True,algorithm=retest)))
    g=dict(slots=base+extra)
    if diff:
        g['metric_differences']={'cpu_pct':['失败','失败','通过']}
    return cid,idx,g


def combine(*samples):
    return {k:i for k,i,g in samples},{'S01':dict(groups=[g for k,i,g in samples])}


class Groups(unittest.TestCase):
    def test_all_outcomes_and_metric_only(self):
        data=combine(sample(1,['失败']*3,selected=False),sample(7,['未触发']*3,retest='通过'),
                     sample(10,['失败']*3,diff=True),sample(13,['证据不足']*3,diff=True,retest='失败'),
                     sample(16,['未触发','失败','证据不足'],diag=7,diff=True,retest='失败'),
                     sample(19,['通过']*3),sample(103,['失败','失败','证据不足'],diag=7))
        c,rows=report.aggregate(*data)
        self.assertEqual((c['沿用历史'],c['含本轮选样'],c['三次齐全']),(1,6,7))
        self.assertEqual((c['三次均失败'],c['总判定不同'],c['已实跑诊断']),(2,2,14))
        self.assertEqual((c['同判有单项差异'],c['同判仅有补测']),(2,1))
        self.assertEqual(rows[7][1],'三次均未触发')
        text='\n'.join(report.addendum(*data,'snapshot'))
        self.assertIn('去重后共 5 组',text)
        self.assertEqual(text.count('review.html#slot='),7)

    def test_unexecuted_excluded(self):
        c,_=report.aggregate(*combine(sample(1,['不支持']*3),sample(4,['延期']*3),
                                     sample(10,['待接入']*3),sample(13,['失败','未触发','待采集'])))
        self.assertEqual(c['三次齐全'],0)
        self.assertEqual([c[k] for k in ('不支持','待接入','延期','原始未齐')],[1]*4)

    def test_diagnostic_must_match_each_group(self):
        # 七个位置总数正确，实际错误地放在总判定相同的组内。
        with self.assertRaises(ValueError):
            report.aggregate(*combine(sample(1,['失败']*3,diag=7),sample(7,['未触发','未触发','失败'])))

    def test_registered_diagnostics_not_executed(self):
        c,_=report.aggregate(*combine(sample(1,['未触发','失败','失败'],diag=7,pending=7)))
        self.assertEqual((c['总判定不同'],c['已实跑诊断']),(1,0))

    def test_duplicate_diag_and_bad_index(self):
        case=sample(1,['未触发','失败','失败'],diag=7)
        case[2]['slots'][-1]['rep']=1
        with self.assertRaises(ValueError):
            report.aggregate(*combine(case))
        case=sample(1,['失败']*3)
        case[1][0]['status']='通过'
        with self.assertRaises(ValueError):
            report.aggregate(*combine(case))


if __name__=='__main__':
    unittest.main()
