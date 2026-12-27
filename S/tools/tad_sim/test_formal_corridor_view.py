from copy import deepcopy
import pytest
from probes.formal_corridor_view_check import differences,SAMPLES,TOPICS,verify


def test_nested():
    assert list(differences({'a':[1.,2.]},{'a':[1.,3.]}))==[('.a[1]',2.,3.)]
    with pytest.raises(ValueError):
        list(differences([1],[1,2]))


def sample(width):
    original,shortened,comparison = [],[],[]
    for s in SAMPLES:
        a = dict(s_m=s,contact=width==1.4,fields={k:'a' for k in TOPICS},ends=[[1,2],[1,2]],
                 cloud_sorted='x',cloud_count=22)
        b = deepcopy(a)
        if not 45.25<=s<=54.75:
            b['fields'] = {k:'b' for k in TOPICS}
        original.append(a)
        shortened.append(b)
        comparison.append(dict(s_m=s,same=[k for k in TOPICS if a['fields'][k]==b['fields'][k]]))
    return dict(width=width,original=original,shortened=shortened,comparison=comparison)


@pytest.mark.parametrize('bad',['cloud','grid','end','object','contact'])
def test_counterfactual(bad):
    data = [sample(i/10) for i in range(14,27)]
    verify(data)
    b = data[0]['shortened'][5]
    c = data[0]['comparison'][5]
    if bad=='cloud':
        b['cloud_sorted']='other'
        c['cloud_hausdorff_m']=.01
    elif bad=='grid':
        b['fields'][TOPICS[1]]='other'
        c['same'].remove(TOPICS[1])
    elif bad=='end':
        b['ends'][0][0]+=1
    elif bad=='object':
        b['fields'][TOPICS[0]]='other'
        c['same'].remove(TOPICS[0])
        c['object_differences']=[('.objects[0].dimensions.x',30,40)]
    else:
        b['contact']=False
    with pytest.raises(ValueError):
        verify(data)
