from copy import deepcopy

import pytest

from probes.formal_cargo_check import compare


def sample(n):
    return dict(barriers=str(n),frames=[dict(s_m=s,count=n if s>=25 else 0,world=str(n),
                messages={k:n if s>=25 else 0 for k in ('objects','grid','cloud')})
                for s in (20,25,35,45,47.5)])


@pytest.mark.parametrize('key',['objects','cloud','grid'])
def test_semantic_difference(key):
    one,both = sample(1),sample(2)
    door = deepcopy(both)
    compare(one,both,door)
    door['frames'][1]['messages'][key]=0
    with pytest.raises(ValueError):
        compare(one,both,door)
    one['frames'][2]['messages'][key]=2
    with pytest.raises(ValueError):
        compare(one,both,both)
