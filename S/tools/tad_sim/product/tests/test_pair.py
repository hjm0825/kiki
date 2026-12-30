"""Offline comparison guards, independent of acceptance recordings."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from product import conditions
from product.channels import compare


def source(ident, baseline=None):
    slot = conditions.resolve(dict(slot=1,rep=1))['slot']
    meta = dict(case_id=slot['id'],repeat=1,condition_hash=slot['cid'],slot=1,
                controller_version='C1.0.0',ego='Ego_001')
    manifest = dict(snapshot=dict(bundle_id='A',p2_product=meta),step_ms=50,baseline_id=baseline)
    return SimpleNamespace(status='complete',run_id=ident,manifest=manifest)


class Pair(TestCase):
    def test_incomplete_foreign_or_mismatched_pairs_are_not_sent_to_renderer(self):
        a,b = source('a'*32),source('b'*32,'a'*32)
        copies = [
            (b,'status','recording'),(a,'status','interrupted'),(b,'run_id',a.run_id),
            (b.manifest,'baseline_id','c'*32),(b.manifest,'step_ms',100),
            (b.manifest,'condition',dict(supplement='new-version')),
            (a.manifest['snapshot']['p2_product'],'layer','新增'),
            (b.manifest['snapshot'],'bundle_id','B'),
            (b.manifest['snapshot']['p2_product'],'ego','Ego_002'),
            (b.manifest['snapshot']['p2_product'],'repeat',2),
            (a.manifest['snapshot']['p2_product'],'condition_hash',None)]
        with patch('comparison.review') as review:
            for record,key,value in copies:
                with self.subTest(field=key):
                    target=record if isinstance(record,dict) else vars(record)
                    with patch.dict(target,{key:value}), self.assertRaises(ValueError):
                        compare(a,b,{})
            for item in (a,b):
                item.manifest['snapshot']['p2_product']['controller_version']='other'
            with self.assertRaises(ValueError):
                compare(a,b,{})
            review.assert_not_called()

    def test_no_delta_for_one_sided_gaps_missing_or_nonfinite_data(self):
        a,b = source('a'*32),source('b'*32,'a'*32)
        def side(t,v,status='ok',**gaps):
            return dict(t=t,status=status,values=dict(speed=v),states=[None]*7,marks=[],gaps=gaps)
        snapshots=[dict(t=0,sides=[side(0,1.),side(0,1.5)]),
                   dict(t=50,sides=[side(50,1.),side(50,1.2,motion='missing')]),
                   dict(t=100,sides=[side(100,1.),side(100,1.2,'已结束')]),
                   dict(t=150,sides=[side(150,1.),side(150,float('nan'))])]
        with patch('comparison.review',return_value=dict(rows=snapshots)):
            rows=compare(a,b,dict(start=['0']))['rows']
        self.assertEqual([r['delta'] for r in rows],[{'speed':.5},{},{},{}])
