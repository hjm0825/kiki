"""The local-analysis endpoint never binds data from a stale or ambiguous selection."""
from types import SimpleNamespace
import unittest
from product.service import Empty, Product


class ReportRequest(unittest.TestCase):
    def test_reject_ambiguous_or_historical(self):
        ident='1'*32
        product=SimpleNamespace(catalog=object(),historical=False)
        for q in ({}, {'run_id':[]}, {'run_id':[ident,ident]}, {'run_id':['x']},
                  {'run_id':[ident],'other':['2']}, {'run_id':None}, {'run_id':ident}):
            with self.subTest(query=q), self.assertRaises(ValueError):
                Product.get(product,'/api/p2/lp-report',q)
        for historical,catalog in ((True,object()),(False,Empty('no recording'))):
            product.historical,product.catalog=historical,catalog
            with self.assertRaises(ValueError):
                Product.get(product,'/api/p2/lp-report',{'run_id':[ident]})
