"""Bind each Q22.15 repetition to its original Q28-R1 case before reading evidence."""
from .scenarios import digest

# Compiled cases excluding only slot, display_id, rep and their recomputed digest.
# These fingerprints include layer, original program and both permission fields.
BASE={
    2278:'814b9901d8c373eb50c7d3a846ead3ef68c693af6c1c543442334b367cd52ab6',
    2281:'2d7acff02f5d4e03aee9c917bb7e04c219f1894fe7a810747a480cf0a9cc5d70',
    2284:'84566233a4ff2c998c3ef3a9be04b650a9d75d4ec057fcc55d5ac54993b7bd2d',
    2287:'78fa7db853b0f278a2bb6baece2848b5fd7ccadad920624432fb9966bdbbb3bc',
    2290:'cabdea812cffeaae35007ae520f07b33447893e35a07e35b3c0bf52e8dbac3a6',
    2293:'09af8a34e621953a705f51956512bfba15e543ff6982807037086d0b38d7ce99',
    2296:'bdf661c10214ac7c751026c3de83ad941f80f2c0eb37801963e9bbf4cfe3fbf6',
    2299:'42b2e7d3336141bc0bc8eb851aec73086b60d7e174d3a557db1096ad13f9d8fd',
}
SLOTS={n+i:n for n in BASE for i in range(3)}


def selected(case):
    return isinstance(case,dict) and type(case.get('slot')) is int and case['slot'] in SLOTS


def bound(case):
    if not selected(case):
        return False
    n=SLOTS[case['slot']]
    body={k:v for k,v in case.items() if k!='case_sha256'}
    plain={k:v for k,v in body.items() if k not in ('slot','display_id','rep')}
    if not (case.get('category')=='S04' and case.get('clause')=='Q22.15' and type(case.get('rep')) is int
            and case['rep']==case['slot']-n+1 and case.get('display_id')==f"P{case['slot']:04d}"
            and digest(case.get('condition'))==case.get('cid')
            and digest(body)==case.get('case_sha256') and digest(plain)==BASE[n]):
        raise ValueError('Q22.15 原始三次重复、条件、地图、车型或触发脚本失配')
    return True
