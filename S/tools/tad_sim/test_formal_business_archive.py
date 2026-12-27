from collections import Counter
import json

from formal import digest
from probes.formal_business_archive_check import select
from test_formal_s03_scene import rows


def test_limits(rows):
    chosen = Counter()
    for row in rows:
        pair = select(row)
        if pair is None:
            continue
        points,draft = pair
        assert points['start']['road']==points['goal']['road']
        assert points['start']['pose'][0]<points['goal']['pose'][0]
        assert draft and digest(json.loads(json.dumps(draft)))==digest(draft)
        chosen[row['category']]+=1
    assert chosen=={'S04':112,'S05':20}
