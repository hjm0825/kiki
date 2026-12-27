import pytest
from probes.formal_ld_vehicle_check import parsed


def test_conversion():
    obj = dict(id=3221225494,x=2.,y=3.,length=2.5,width=1.4,prediction=[[2.,3.]]*101)
    line = '23000000000 map 3221225494 2 3 2.5 1.4'+' 2 3'*101
    got = parsed(line,obj)
    assert got['first']==got['last']==[2.,3.] and got['id']=='3221225494'


@pytest.mark.parametrize('i,bad',[(0,'22000000000'),(1,'base_link'),(2,'22'),(3,'4'),(5,'1.4'),(103,'3'),(208,'9')])
def test_reject_shift(i,bad):
    obj = dict(id=3221225494,x=2.,y=3.,length=2.5,width=1.4,prediction=[[2.,3.]]*101)
    fields = ('23000000000 map 3221225494 2 3 2.5 1.4'+' 2 3'*101).split()
    fields[i] = bad
    with pytest.raises(ValueError):
        parsed(' '.join(fields),obj)
